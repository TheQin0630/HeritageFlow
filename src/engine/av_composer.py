#!/usr/bin/env python3
"""T8: Audio-Visual timeline validator & synthesizer (narration + BGM mixing without silent truncation).

Design guarantees:
  1. Measures REAL audio duration via `wave` / macOS `afinfo` / `ffprobe` — never estimates from text length.
  2. Strict non-truncation rule: if any shot's narration duration exceeds its shot video window,
     raises `AudioTimelineOverflowError` explicitly instead of silently clipping the narration.
  3. Mixes shot-aligned narration tracks with optional attenuated BGM (fade-in/fade-out) into a
     lossless 44.1kHz stereo WAV using Python stdlib (`wave` + `array`) + `afconvert`/`ffmpeg`.
  4. When `ffmpeg` is available, muxes the mixed WAV onto the target MP4 (`-c:v copy -c:a aac`)
     and records full provenance + per-shot alignment margins in `av_timeline_report.json`.
"""

from __future__ import annotations

import argparse
import array
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.paths import AUDIO_REGISTRY_PATH, ROOT

SAMPLE_RATE = 44100
CHANNELS = 2


class AudioTimelineOverflowError(ValueError):
    """Raised when a narration audio track exceeds its assigned shot duration (refusing silent truncation)."""


@dataclass(frozen=True)
class ShotAudioSpec:
    shot_id: int
    shot_start_sec: float
    shot_duration_sec: float
    narration_path: Path
    audio_id: str = ""
    text_zh: str = ""


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class AudioToolingError(RuntimeError):
    """Raised when no installed audio probe/decode tool can process the requested media file."""


def check_audio_tooling() -> dict[str, str | None]:
    """Report available external audio/video CLI tools on the current host."""
    return {
        "afinfo": shutil.which("afinfo"),
        "afconvert": shutil.which("afconvert"),
        "ffprobe": shutil.which("ffprobe"),
        "ffmpeg": _find_ffmpeg(),
    }


def probe_audio_duration_sec(path: Path) -> float:
    """Measure exact audio duration in seconds using wave -> afinfo -> ffprobe with full diagnostics."""
    if not path.exists():
        raise FileNotFoundError(f"Audio file not found: {path}")

    if path.suffix.lower() == ".wav":
        with wave.open(str(path), "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate()
            if rate <= 0:
                raise AudioToolingError(f"Invalid sample rate in WAV: {path}")
            return round(frames / float(rate), 4)

    diagnostics: list[str] = []

    if shutil.which("afinfo"):
        try:
            proc = subprocess.run(["afinfo", str(path)], check=True, text=True, capture_output=True)
            m = re.search(r"estimated duration:\s*([0-9.]+)\s*sec", proc.stdout)
            if m:
                return round(float(m.group(1)), 4)
            diagnostics.append("afinfo succeeded but output lacked 'estimated duration'")
        except (subprocess.CalledProcessError, OSError) as exc:
            err_tail = getattr(exc, "stderr", "") or str(exc)
            diagnostics.append(f"afinfo failed: {err_tail.strip()[:200]}")
    else:
        diagnostics.append("afinfo not installed")

    if shutil.which("ffprobe"):
        try:
            proc = subprocess.run(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-show_entries",
                    "format=duration",
                    "-of",
                    "default=noprint_wrappers=1:nokey=1",
                    str(path),
                ],
                check=True,
                text=True,
                capture_output=True,
            )
            val = proc.stdout.strip()
            if val:
                return round(float(val), 4)
            diagnostics.append("ffprobe returned empty duration")
        except (subprocess.CalledProcessError, OSError, ValueError) as exc:
            err_tail = getattr(exc, "stderr", "") or str(exc)
            diagnostics.append(f"ffprobe failed: {err_tail.strip()[:200]}")
    else:
        diagnostics.append("ffprobe not installed")

    # imageio-ffmpeg may provide a decoder without an accompanying ffprobe.
    ffmpeg = _find_ffmpeg()
    if ffmpeg:
        with tempfile.TemporaryDirectory() as tmp:
            decoded = Path(tmp) / "probe.wav"
            try:
                subprocess.run([ffmpeg, "-v", "error", "-i", str(path), "-vn", "-ac", "1", str(decoded)],
                               check=True, capture_output=True)
                return probe_audio_duration_sec(decoded)
            except (subprocess.CalledProcessError, OSError, wave.Error) as exc:
                diagnostics.append(f"ffmpeg decode failed: {exc}")

    raise AudioToolingError(
        f"Unable to probe duration for '{path.name}' ({path.suffix}): " + "; ".join(diagnostics)
    )


def _find_ffmpeg() -> str | None:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def _decode_to_pcm_stereo_44k(src: Path, dst_wav: Path) -> None:
    """Decode any supported audio (wav/ogg/m4a/mp3) to 16-bit signed LE stereo 44.1kHz WAV with fallback."""
    diagnostics: list[str] = []

    # Fast pure-Python path for already-44.1kHz 16-bit mono/stereo WAV (zero external tool dependency)
    if src.suffix.lower() == ".wav":
        try:
            with wave.open(str(src), "rb") as wf:
                if wf.getframerate() == SAMPLE_RATE and wf.getsampwidth() == 2 and wf.getnchannels() in (1, 2):
                    raw = wf.readframes(wf.getnframes())
                    if wf.getnchannels() == 2:
                        shutil.copy2(src, dst_wav)
                    else:
                        mono = array.array("h")
                        mono.frombytes(raw)
                        stereo = array.array("h", [0] * (len(mono) * 2))
                        for i, s in enumerate(mono):
                            stereo[2 * i] = s
                            stereo[2 * i + 1] = s
                        with wave.open(str(dst_wav), "wb") as out_wf:
                            out_wf.setnchannels(2)
                            out_wf.setsampwidth(2)
                            out_wf.setframerate(SAMPLE_RATE)
                            out_wf.writeframes(stereo.tobytes())
                    return
        except Exception as exc:
            diagnostics.append(f"stdlib wave fast-path skipped: {exc}")

    if shutil.which("afconvert"):
        try:
            subprocess.run(
                ["afconvert", "-f", "WAVE", "-d", f"LEI16@{SAMPLE_RATE}", "-c", str(CHANNELS), str(src), str(dst_wav)],
                check=True,
                text=True,
                capture_output=True,
            )
            return
        except (subprocess.CalledProcessError, OSError) as exc:
            err_tail = getattr(exc, "stderr", "") or str(exc)
            diagnostics.append(f"afconvert failed: {err_tail.strip()[:200]}")
    else:
        diagnostics.append("afconvert not installed")

    ffmpeg_exe = _find_ffmpeg()
    if ffmpeg_exe:
        try:
            subprocess.run(
                [
                    ffmpeg_exe,
                    "-y",
                    "-i",
                    str(src),
                    "-ar",
                    str(SAMPLE_RATE),
                    "-ac",
                    str(CHANNELS),
                    "-sample_fmt",
                    "s16",
                    str(dst_wav),
                ],
                check=True,
                text=True,
                capture_output=True,
            )
            return
        except (subprocess.CalledProcessError, OSError) as exc:
            err_tail = getattr(exc, "stderr", "") or str(exc)
            diagnostics.append(f"ffmpeg failed: {err_tail.strip()[:200]}")
    else:
        diagnostics.append("ffmpeg not installed")

    raise AudioToolingError(
        f"Cannot decode audio '{src.name}' to 44.1kHz stereo WAV: " + "; ".join(diagnostics)
    )


def _read_stereo_samples(wav_path: Path) -> array.array:
    with wave.open(str(wav_path), "rb") as wf:
        if wf.getnchannels() != CHANNELS or wf.getsampwidth() != 2 or wf.getframerate() != SAMPLE_RATE:
            raise ValueError(
                f"Expected 44.1kHz 16-bit stereo WAV, got ch={wf.getnchannels()}, "
                f"sw={wf.getsampwidth()}, sr={wf.getframerate()}"
            )
        samples = array.array("h")
        samples.frombytes(wf.readframes(wf.getnframes()))
        return samples


def validate_shot_audio_timeline(
    shot_specs: list[ShotAudioSpec],
    *,
    tolerance_sec: float = 0.01,
) -> list[dict[str, Any]]:
    """Validate that every shot's measured narration fits within its shot window (no silent truncation)."""
    report: list[dict[str, Any]] = []
    for sp in shot_specs:
        dur = probe_audio_duration_sec(sp.narration_path)
        overflow = round(dur - sp.shot_duration_sec, 4)
        if overflow > tolerance_sec:
            raise AudioTimelineOverflowError(
                f"Shot {sp.shot_id} narration '{sp.narration_path.name}' is {dur:.3f}s, "
                f"exceeding shot duration {sp.shot_duration_sec:.3f}s by {overflow:.3f}s. "
                "Refusing to silently truncate narration audio; tighten script or extend shot frames."
            )
        report.append(
            {
                "shot_id": sp.shot_id,
                "audio_id": sp.audio_id,
                "narration_path": str(sp.narration_path),
                "narration_sha256": _sha256_file(sp.narration_path),
                "text_zh": sp.text_zh,
                "shot_start_sec": sp.shot_start_sec,
                "shot_end_sec": round(sp.shot_start_sec + sp.shot_duration_sec, 4),
                "shot_duration_sec": sp.shot_duration_sec,
                "measured_narration_duration_sec": dur,
                "headroom_margin_sec": round(sp.shot_duration_sec - dur, 4),
                "fits_without_truncation": True,
            }
        )
    return report


def compose_av_timeline(
    shot_specs: list[ShotAudioSpec],
    *,
    total_video_duration_sec: float,
    out_dir: Path,
    bgm_path: Path | None = None,
    bgm_gain: float = 0.14,
    narration_gain: float = 0.95,
    video_path: Path | None = None,
    output_stem: str = "silver_ewer_v2_narrated",
) -> dict[str, Any]:
    """Validate narration timeline, mix narration + BGM into WAV, and mux onto MP4 when ffmpeg is available."""
    alignment_rows = validate_shot_audio_timeline(shot_specs)
    out_dir.mkdir(parents=True, exist_ok=True)

    total_frames = int(round(total_video_duration_sec * SAMPLE_RATE))
    mix_buf = [0.0] * (total_frames * CHANNELS)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)

        # 1. Layer optional BGM (attenuated + 0.5s fade-in/out; trimming background bed is allowed, narration never)
        bgm_meta: dict[str, Any] | None = None
        if bgm_path is not None:
            bgm_dur = probe_audio_duration_sec(bgm_path)
            bgm_wav = tmp / "bgm_decoded.wav"
            _decode_to_pcm_stereo_44k(bgm_path, bgm_wav)
            bgm_samples = _read_stereo_samples(bgm_wav)
            fade_frames = int(0.5 * SAMPLE_RATE)
            usable_frames = min(total_frames, len(bgm_samples) // CHANNELS)
            for f in range(usable_frames):
                env = 1.0
                if f < fade_frames:
                    env = f / float(fade_frames)
                elif f > usable_frames - fade_frames:
                    env = max(0.0, (usable_frames - f) / float(fade_frames))
                g = bgm_gain * env
                mix_buf[2 * f] += bgm_samples[2 * f] * g
                mix_buf[2 * f + 1] += bgm_samples[2 * f + 1] * g
            bgm_meta = {
                "path": str(bgm_path),
                "sha256": _sha256_file(bgm_path),
                "original_duration_sec": bgm_dur,
                "gain": bgm_gain,
            }

        # 2. Layer shot-aligned narrations at exact shot_start_sec (with 0.15s lead-in if headroom allows)
        for sp, row in zip(shot_specs, alignment_rows):
            narr_wav = tmp / f"narr_shot_{sp.shot_id}.wav"
            _decode_to_pcm_stereo_44k(sp.narration_path, narr_wav)
            narr_samples = _read_stereo_samples(narr_wav)
            narr_frames = len(narr_samples) // CHANNELS

            lead_in = 0.15 if row["headroom_margin_sec"] >= 0.25 else 0.0
            start_sec = sp.shot_start_sec + lead_in
            start_frame = int(round(start_sec * SAMPLE_RATE))
            if start_frame + narr_frames > total_frames:
                raise AudioTimelineOverflowError(
                    f"Shot {sp.shot_id} narration overflows total video duration {total_video_duration_sec:.3f}s."
                )
            for f in range(narr_frames):
                dst_f = start_frame + f
                mix_buf[2 * dst_f] += narr_samples[2 * f] * narration_gain
                mix_buf[2 * dst_f + 1] += narr_samples[2 * f + 1] * narration_gain
            row["placed_start_sec"] = round(start_sec, 4)
            row["placed_end_sec"] = round(start_sec + (narr_frames / float(SAMPLE_RATE)), 4)

    # Soft clip & write mixed WAV
    out_samples = array.array("h", [0] * len(mix_buf))
    for i, val in enumerate(mix_buf):
        clamped = max(-32767, min(32767, int(round(val))))
        out_samples[i] = clamped

    mixed_wav_path = out_dir / f"{output_stem}_mixed.wav"
    with wave.open(str(mixed_wav_path), "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(out_samples.tobytes())

    mixed_dur = probe_audio_duration_sec(mixed_wav_path)
    mux_status = "audio_wav_only_no_video_input"
    muxed_mp4_path: Path | None = None

    if video_path is not None:
        ffmpeg_exe = _find_ffmpeg()
        if ffmpeg_exe:
            muxed_mp4_path = out_dir / f"{output_stem}.mp4"
            subprocess.run(
                [
                    ffmpeg_exe,
                    "-y",
                    "-i",
                    str(video_path),
                    "-i",
                    str(mixed_wav_path),
                    "-c:v",
                    "copy",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "192k",
                    "-map",
                    "0:v:0",
                    "-map",
                    "1:a:0",
                    str(muxed_mp4_path),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            mux_status = "muxed_mp4_ok"
        else:
            mux_status = "audio_wav_only_ffmpeg_not_found"

    report = {
        "schema_version": "v5_av_timeline_report_1",
        "total_video_duration_sec": total_video_duration_sec,
        "mixed_audio_path": str(mixed_wav_path),
        "mixed_audio_duration_sec": mixed_dur,
        "mixed_audio_sha256": _sha256_file(mixed_wav_path),
        "bgm": bgm_meta,
        "video_input_path": str(video_path) if video_path else None,
        "muxed_mp4_path": str(muxed_mp4_path) if muxed_mp4_path else None,
        "mux_status": mux_status,
        "shots": alignment_rows,
    }
    report_path = out_dir / f"{output_stem}_av_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def load_silver_ewer_default_audio_specs(
    registry_path: Path = AUDIO_REGISTRY_PATH,
    shot_duration_sec: float = 81 / 16.0,
) -> tuple[list[ShotAudioSpec], Path | None]:
    """Load the 3 verified silver ewer narration WAVs + modern guqin BGM from audio_registry.json."""
    reg = json.loads(registry_path.read_text(encoding="utf-8"))
    narrs = [
        a
        for a in reg.get("assets", [])
        if a.get("artifact_id") == "tang_gilt_silver_ewer" and a.get("role") == "narration"
    ]
    narrs.sort(key=lambda x: int(x["shot_id"]))
    specs: list[ShotAudioSpec] = []
    for idx, item in enumerate(narrs):
        specs.append(
            ShotAudioSpec(
                shot_id=int(item["shot_id"]),
                shot_start_sec=round(idx * shot_duration_sec, 4),
                shot_duration_sec=shot_duration_sec,
                narration_path=ROOT / item["rel_path"],
                audio_id=str(item["audio_id"]),
                text_zh=str(item.get("text_zh", "")),
            )
        )
    bgm_candidates = [
        a
        for a in reg.get("assets", [])
        if a.get("role") == "bgm" and "tang_gilt_silver_ewer" in (a.get("suitable_artifacts") or [])
    ]
    bgm_path = (ROOT / bgm_candidates[0]["rel_path"]) if bgm_candidates else None
    return specs, bgm_path


def main() -> None:
    parser = argparse.ArgumentParser(description="T8: Validate & compose silver ewer narration + BGM onto video")
    parser.add_argument("--video", type=Path, default=None, help="Input MP4 video path (optional)")
    parser.add_argument("--out-dir", type=Path, required=True, help="Output directory for mixed WAV / MP4 / report")
    parser.add_argument("--output-stem", type=str, default="silver_ewer_v2_narrated")
    parser.add_argument("--no-bgm", action="store_true", help="Compose narration without BGM")
    args = parser.parse_args()

    specs, bgm_path = load_silver_ewer_default_audio_specs()
    report = compose_av_timeline(
        specs,
        total_video_duration_sec=round(len(specs) * (81 / 16.0), 4),
        out_dir=args.out_dir,
        bgm_path=None if args.no_bgm else bgm_path,
        video_path=args.video,
        output_stem=args.output_stem,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
