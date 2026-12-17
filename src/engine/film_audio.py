"""Prepare a frame-aligned spoken timeline (Gemini 3.8 TTS with macOS Tingting fallback), then duck music under narration."""

from __future__ import annotations

import base64
import json
import math
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from src.engine.av_composer import (
    ShotAudioSpec,
    probe_audio_duration_sec,
    validate_shot_audio_timeline,
)
from src.paths import ROOT

DEFAULT_GEMINI_TTS_MODEL = "gemini-3.8-flash-tts"
DEFAULT_GEMINI_TTS_VOICE = "Charon"
DEFAULT_GEMINI_TTS_STYLE = (
    "Calm, warm, reverent Mandarin Chinese museum documentary narrator in the style of "
    "CCTV 'Every Treasure Tells a Story' (如果国宝会说话), unhurried measured pace, "
    "gentle gravitas, crisp articulation"
)
GEMINI_INTERACTIONS_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"


def frames_for_voice(seconds, voice_seconds, fps, tail=0.36):
    if voice_seconds <= 0 or seconds <= 0:
        raise ValueError("Empty narration or invalid shot duration")
    return math.ceil(max(seconds, 0.36 + voice_seconds + tail) * fps)


def resolve_gemini_api_key(env_path: Path | None = None) -> str | None:
    """Resolve Gemini API key from environment variables or HeritageFlow/.env without printing secrets."""
    for name in ("GEMINI_API_KEY", "VLM_API_KEY"):
        val = (os.environ.get(name) or "").strip()
        if val:
            return val
    dotenv = env_path or (ROOT / ".env")
    if not dotenv.is_file():
        return None
    kv: dict[str, str] = {}
    for raw in dotenv.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        kv[k.strip()] = v.strip().strip('"').strip("'")
    for name in ("GEMINI_API_KEY", "VLM_API_KEY"):
        val = kv.get(name, "").strip()
        if val:
            return val
    return None


def _extract_audio_base64(payload: dict) -> str:
    """Extract base64 audio bytes from Gemini Interactions API response (both v1beta steps and helper formats)."""
    direct = payload.get("output_audio")
    if isinstance(direct, dict) and direct.get("data"):
        return direct["data"]
    for step in payload.get("steps") or []:
        if step.get("type") != "model_output":
            continue
        for item in step.get("content") or []:
            if item.get("type") == "audio" and item.get("data"):
                return item["data"]
    for item in payload.get("outputs") or []:
        if item.get("type") == "audio" and item.get("data"):
            return item["data"]
    raise RuntimeError("Gemini TTS response contained no audio payload")


def synthesize_gemini_tts(
    text: str,
    out_wav: Path,
    *,
    api_key: str,
    voice: str = DEFAULT_GEMINI_TTS_VOICE,
    model: str = DEFAULT_GEMINI_TTS_MODEL,
    style: str = DEFAULT_GEMINI_TTS_STYLE,
    timeout: int = 120,
    max_retries: int = 3,
) -> Path:
    """Synthesize a single Mandarin documentary narration line via Gemini 3.8 Flash TTS (v1beta REST)."""
    body = {
        "model": model,
        "input": [
            {
                "type": "user_input",
                "content": [
                    {
                        "type": "text",
                        "text": text,
                        "annotations": [
                            {
                                "type": "speech_metadata",
                                "style": style,
                            }
                        ],
                    }
                ],
            }
        ],
        "response_format": {"type": "audio"},
        "generation_config": {
            "speech_config": [{"voice": voice}],
        },
    }
    encoded_body = json.dumps(body).encode("utf-8")
    last_exc: Exception | None = None
    payload: dict | None = None

    for attempt in range(1, max(1, max_retries) + 1):
        req = urllib.request.Request(
            GEMINI_INTERACTIONS_URL,
            data=encoded_body,
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": api_key,
                "Connection": "close",
                "Accept-Encoding": "identity",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw_resp = resp.read()
                payload = json.loads(raw_resp.decode("utf-8"))
                break
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", errors="ignore")[:300]
            except Exception:
                detail = str(exc)
            # Only retry transient 429/5xx HTTP errors
            last_exc = RuntimeError(f"Gemini TTS HTTP {exc.code}: {detail}")
            if exc.code not in {429, 500, 502, 503, 504} or attempt >= max_retries:
                raise last_exc from exc
        except Exception as exc:
            last_exc = RuntimeError(f"Gemini TTS request failed: {exc}")
            if attempt >= max_retries:
                raise last_exc from exc
        time.sleep(min(4.0, 1.0 * attempt))

    if payload is None:
        raise last_exc or RuntimeError("Gemini TTS request failed with empty response")

    raw_bytes = base64.b64decode(_extract_audio_base64(payload))
    if len(raw_bytes) < 1024:
        raise RuntimeError("Gemini TTS returned an unexpectedly small audio clip")
    out_wav.write_bytes(raw_bytes)
    return out_wav


def _synthesize_macos_say(text: str, out_aiff: Path, voice: str, rate: int) -> Path:
    subprocess.run(
        ["say", "-v", voice, "-r", str(rate), "-o", str(out_aiff), text],
        check=True,
    )
    if out_aiff.stat().st_size < 1024:
        raise RuntimeError(
            "Empty macOS speech. Run say outside the sandbox or supply --recordings."
        )
    return out_aiff


def prepare_audio(
    shots,
    directory: Path,
    ffmpeg,
    voice,
    rate,
    recordings=None,
    fps=24,
    *,
    tts_engine: str = "auto",
    gemini_voice: str = DEFAULT_GEMINI_TTS_VOICE,
    gemini_model: str = DEFAULT_GEMINI_TTS_MODEL,
):
    specs = []
    offset = 0
    if tts_engine not in {"auto", "gemini", "say"}:
        raise ValueError(f"Unsupported tts_engine: {tts_engine}")

    api_key = None if (recordings or tts_engine == "say") else resolve_gemini_api_key()
    use_gemini = False
    fallback_reason = None
    if not recordings:
        if tts_engine == "gemini":
            if not api_key:
                raise RuntimeError(
                    "GEMINI_API_KEY / VLM_API_KEY not found for --tts-engine gemini."
                )
            use_gemini = True
        elif tts_engine == "auto":
            if api_key:
                use_gemini = True
            else:
                fallback_reason = "no_api_key"

    resolved_provider = f"recordings:{recordings}" if recordings else (
        f"{gemini_model} ({gemini_voice})" if use_gemini else f"macos-say:{voice}"
    )

    for k, shot in enumerate(shots, 1):
        wav = directory / f"voice_{k:02d}.wav"
        if recordings:
            source = Path(recordings) / wav.name
        elif use_gemini:
            raw_gemini = directory / f"voice_{k:02d}_raw.wav"
            try:
                source = synthesize_gemini_tts(
                    shot["line"],
                    raw_gemini,
                    api_key=api_key,
                    voice=gemini_voice,
                    model=gemini_model,
                )
            except Exception as exc:
                if tts_engine == "gemini":
                    raise
                fallback_reason = str(exc)
                print(
                    f"[film_audio] Gemini TTS unavailable ({exc}); falling back to macOS say ({voice}).",
                    file=sys.stderr,
                )
                use_gemini = False
                resolved_provider = f"macos-say:{voice} (fallback)"
                source = _synthesize_macos_say(
                    shot["line"], wav.with_suffix(".aiff"), voice, rate
                )
        else:
            source = _synthesize_macos_say(
                shot["line"], wav.with_suffix(".aiff"), voice, rate
            )

        subprocess.run(
            [
                ffmpeg,
                "-v",
                "error",
                "-y",
                "-i",
                str(source),
                "-af",
                "highpass=f=75,loudnorm=I=-16:TP=-2:LRA=7",
                "-ar",
                "48000",
                "-ac",
                "1",
                str(wav),
            ],
            check=True,
        )
        length = probe_audio_duration_sec(wav)
        tail = 1.25 if k == len(shots) else 0.60
        count = frames_for_voice(shot["seconds"], length, fps, tail)
        shot.update(
            frame_start=offset,
            frames=count,
            voice_start=round(offset / fps + 0.36, 3),
            voice_duration=round(length, 3),
        )
        specs.append(
            ShotAudioSpec(
                k, shot["voice_start"], count / fps - 0.36, wav, text_zh=shot["line"]
            )
        )
        offset += count

    report = validate_shot_audio_timeline(specs)
    for shot in shots:
        shot["tts_provider"] = resolved_provider
        if fallback_reason:
            shot["tts_fallback_reason"] = fallback_reason
    return report


def mix(ffmpeg, directory, shots, music, start, duration):
    """Mix centered stereo narration with stereo ducked BGM into 48kHz stereo mix.wav."""
    inputs = []
    filters = []
    for k, s in enumerate(shots):
        inputs.extend(["-i", str(directory / f"voice_{k + 1:02d}.wav")])
        filters.append(f"[{k}:a]adelay={round(s['voice_start'] * 1000)}:all=1[v{k}]")
    voices = "".join(f"[v{i}]" for i in range(len(shots)))
    filters.extend(
        [
            # Combine mono narration tracks, add subtle museum-hall ambience, center into stereo
            (
                f"{voices}amix=inputs={len(shots)}:normalize=0,apad=whole_dur={duration},"
                f"aecho=0.8:0.88:28:0.06,pan=stereo|c0=c0|c1=c0,asplit[voice][key]"
            ),
            # Preserve stereo soundstage for BGM with loudness normalization and smooth fades
            (
                f"[{len(shots)}:a]atrim=duration={duration},loudnorm=I=-26:TP=-5:LRA=9,"
                f"aresample=48000,aformat=channel_layouts=stereo,"
                f"afade=t=in:d=0.55,afade=t=out:st={max(0.0, duration - 2.0)}:d=2.0[bg]"
            ),
            "[bg][key]sidechaincompress=threshold=0.02:ratio=5:attack=40:release=520:makeup=1[bed]",
            "[voice][bed]amix=inputs=2:normalize=0:duration=first,alimiter=limit=0.88:level=0:latency=1[out]",
        ]
    )
    subprocess.run(
        [
            ffmpeg,
            "-v",
            "error",
            "-y",
            *inputs,
            "-ss",
            str(start),
            "-i",
            str(music),
            "-filter_complex",
            ";".join(filters),
            "-map",
            "[out]",
            "-t",
            str(duration),
            "-ar",
            "48000",
            "-ac",
            "2",
            str(directory / "mix.wav"),
        ],
        check=True,
    )
