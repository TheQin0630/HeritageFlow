#!/usr/bin/env python3
"""Automated Subtitle Alignment & Documentary SRT/ASS Generator (V6).

Uses `faster-whisper` (local CPU int8, zero external API key required) to extract
word-level timestamps from each shot's synthesized WAV narration, maps those
timestamps monotonically onto the verified Chinese script (0% typo guarantee),
splits lines to 14-18 Chinese characters, and exports:
  - `subtitles.srt` (editable standard SRT)
  - `subtitles.ass` (restrained museum documentary typography for FFmpeg libass)
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

_WHISPER_CACHE: dict[str, Any] = {}

CLAUSE_PUNCT_RE = re.compile(r"([，。！？；：、,.!?;:])")


@dataclass(frozen=True)
class SubtitleCue:
    index: int
    shot_id: int
    start_sec: float
    end_sec: float
    text: str
    alignment_engine: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def split_narration_clauses(text: str, max_chars: int = 16) -> list[str]:
    """Split Chinese narration into natural 10-18 char documentary subtitle lines."""
    clean = re.sub(r"\s+", "", (text or "").strip())
    if not clean:
        return []

    # Split at punctuation, keeping punctuation attached to preceding clause
    parts = CLAUSE_PUNCT_RE.split(clean)
    raw_clauses: list[str] = []
    buf = ""
    for part in parts:
        if not part:
            continue
        if CLAUSE_PUNCT_RE.fullmatch(part):
            buf += part
            if buf.strip():
                raw_clauses.append(buf.strip())
                buf = ""
        else:
            if buf.strip():
                raw_clauses.append(buf.strip())
            buf = part
    if buf.strip():
        raw_clauses.append(buf.strip())

    # Merge very short trailing fragments (<= 4 chars) and wrap overly long clauses
    merged: list[str] = []
    for clause in raw_clauses:
        stripped = re.sub(r"[，。！？；：、,.!?;:]+$", "", clause)
        if not stripped:
            continue
        if merged and len(merged[-1]) + len(stripped) <= max_chars and len(stripped) <= 5:
            merged[-1] = merged[-1] + " " + stripped
        else:
            merged.append(stripped)

    final_lines: list[str] = []
    for line in merged:
        if len(line) <= max_chars + 2:
            final_lines.append(line)
        else:
            # Split roughly in half for balanced two-cue pacing
            mid = len(line) // 2
            final_lines.append(line[:mid])
            final_lines.append(line[mid:])
    return [ln.strip() for ln in final_lines if ln.strip()]


def _get_whisper_model(model_size: str = "small"):
    if model_size not in _WHISPER_CACHE:
        from faster_whisper import WhisperModel  # type: ignore

        _WHISPER_CACHE[model_size] = WhisperModel(
            model_size,
            device="cpu",
            compute_type="int8",
        )
    return _WHISPER_CACHE[model_size]


def _load_wav_16k_float32(wav_path: Path):
    """Load a PCM WAV file as 16kHz mono float32 numpy array (bypasses PyAV version drift)."""
    import wave

    import numpy as np

    with wave.open(str(wav_path), "rb") as wf:
        sr = wf.getframerate()
        nch = wf.getnchannels()
        sw = wf.getsampwidth()
        raw = wf.readframes(wf.getnframes())

    if sw == 2:
        audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    elif sw == 4:
        audio = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
    else:
        raise ValueError(f"Unsupported WAV sample width: {sw}")

    if nch > 1:
        audio = audio.reshape(-1, nch).mean(axis=1)

    target_sr = 16000
    if sr != target_sr and len(audio) > 1:
        new_len = max(1, int(round(len(audio) * target_sr / float(sr))))
        x_old = np.linspace(0.0, 1.0, len(audio), endpoint=False)
        x_new = np.linspace(0.0, 1.0, new_len, endpoint=False)
        audio = np.interp(x_new, x_old, audio).astype(np.float32)
    return audio


def _extract_whisper_char_timeline(
    wav_path: Path,
    prompt_text: str,
    model_size: str = "small",
) -> list[tuple[float, float]]:
    """Return per-character (start, end) intervals in seconds within the shot WAV."""
    model = _get_whisper_model(model_size)
    audio_16k = _load_wav_16k_float32(wav_path)
    segments, _info = model.transcribe(
        audio_16k,
        language="zh",
        word_timestamps=True,
        initial_prompt=prompt_text,
        vad_filter=False,
        condition_on_previous_text=False,
    )
    char_spans: list[tuple[float, float]] = []
    for seg in segments:
        words = getattr(seg, "words", None) or []
        if words:
            for w in words:
                token = re.sub(r"[\s，。！？；：、,.!?;:]+", "", str(w.word or ""))
                if not token:
                    continue
                ws = float(w.start)
                we = max(ws + 0.04, float(w.end))
                step = (we - ws) / len(token)
                for idx in range(len(token)):
                    char_spans.append((ws + idx * step, ws + (idx + 1) * step))
        else:
            token = re.sub(r"[\s，。！？；：、,.!?;:]+", "", str(seg.text or ""))
            if not token:
                continue
            ss = float(seg.start)
            se = max(ss + 0.08, float(seg.end))
            step = (se - ss) / len(token)
            for idx in range(len(token)):
                char_spans.append((ss + idx * step, ss + (idx + 1) * step))
    return char_spans


def align_shot_narration(
    shot_id: int,
    narration_zh: str,
    wav_path: Path,
    *,
    shot_start_sec: float,
    voice_lead_in_sec: float,
    voice_duration_sec: float,
    shot_end_sec: float,
    aligner: str = "auto",
    whisper_model: str = "small",
) -> list[SubtitleCue]:
    """Align a single shot's verified Chinese narration to its WAV audio."""
    clauses = split_narration_clauses(narration_zh)
    if not clauses:
        return []

    char_spans: list[tuple[float, float]] = []
    engine_used = "proportional_fallback"

    if aligner in {"auto", "faster-whisper"} and wav_path.is_file():
        try:
            char_spans = _extract_whisper_char_timeline(
                wav_path, narration_zh, model_size=whisper_model
            )
            if char_spans:
                engine_used = f"faster-whisper-{whisper_model}"
        except Exception:
            if aligner == "faster-whisper":
                raise
            char_spans = []

    # Map verified clauses onto either Whisper char spans or proportional voice duration
    clause_lengths = [max(1, len(re.sub(r"\s+", "", c))) for c in clauses]
    total_chars = sum(clause_lengths)
    cues: list[SubtitleCue] = []
    cursor = 0

    for idx, (clause, clen) in enumerate(zip(clauses, clause_lengths)):
        frac_start = cursor / total_chars
        frac_end = (cursor + clen) / total_chars
        cursor += clen

        if char_spans:
            i0 = min(len(char_spans) - 1, int(round(frac_start * (len(char_spans) - 1))))
            i1 = min(len(char_spans) - 1, max(i0, int(round(frac_end * len(char_spans))) - 1))
            rel_s = char_spans[i0][0]
            rel_e = char_spans[i1][1]
        else:
            rel_s = frac_start * voice_duration_sec
            rel_e = frac_end * voice_duration_sec

        abs_s = max(shot_start_sec, shot_start_sec + voice_lead_in_sec + rel_s)
        abs_e = min(shot_end_sec - 0.08, shot_start_sec + voice_lead_in_sec + rel_e + 0.14)
        if abs_e <= abs_s + 0.25:
            abs_e = min(shot_end_sec - 0.04, abs_s + 0.45)

        cues.append(
            SubtitleCue(
                index=0,  # renumbered globally later
                shot_id=shot_id,
                start_sec=round(abs_s, 3),
                end_sec=round(abs_e, 3),
                text=clause,
                alignment_engine=engine_used,
            )
        )

    # Prevent overlaps between consecutive cues in the same shot
    for i in range(len(cues) - 1):
        if cues[i].end_sec > cues[i + 1].start_sec - 0.04:
            cues[i] = SubtitleCue(
                index=cues[i].index,
                shot_id=cues[i].shot_id,
                start_sec=cues[i].start_sec,
                end_sec=round(max(cues[i].start_sec + 0.25, cues[i + 1].start_sec - 0.04), 3),
                text=cues[i].text,
                alignment_engine=cues[i].alignment_engine,
            )
    return cues


def _fmt_srt_time(sec: float) -> str:
    ms = max(0, int(round(sec * 1000)))
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _fmt_ass_time(sec: float) -> str:
    cs = max(0, int(round(sec * 100)))
    h, rem = divmod(cs, 360_000)
    m, rem = divmod(rem, 6_000)
    s, cs = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _escape_ass_text(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace("{", "\\{")
        .replace("}", "\\}")
        .replace("\n", "\\N")
    )


def build_and_write_subtitles(
    plan: dict[str, Any],
    out_dir: Path,
    *,
    fps: int = 24,
    voice_lead_in_sec: float = 0.36,
    aligner: str = "auto",
    whisper_model: str = "small",
    serif_font: str = "Songti SC",
    sans_font: str = "PingFang SC",
) -> dict[str, Any]:
    """Align all shots and export `subtitles.srt` + `subtitles.ass` into `out_dir`."""
    all_cues: list[SubtitleCue] = []
    shot_windows: list[tuple[float, float, dict[str, Any]]] = []
    t_cursor = 0.0

    for idx, shot in enumerate(plan["shots"], 1):
        shot_dur = float(shot["frames"]) / float(fps)
        shot_start = t_cursor
        shot_end = t_cursor + shot_dur
        t_cursor = shot_end
        shot_windows.append((shot_start, shot_end, shot))

        wav_path = out_dir / f"voice_{idx:02d}.wav"
        voice_dur = float(shot.get("voice_seconds") or max(1.0, shot_dur - 0.72))
        cues = align_shot_narration(
            shot_id=idx,
            narration_zh=shot["line"],
            wav_path=wav_path,
            shot_start_sec=shot_start,
            voice_lead_in_sec=voice_lead_in_sec,
            voice_duration_sec=voice_dur,
            shot_end_sec=shot_end,
            aligner=aligner,
            whisper_model=whisper_model,
        )
        all_cues.extend(cues)

    # Renumber cues globally
    numbered: list[SubtitleCue] = [
        SubtitleCue(
            index=i,
            shot_id=c.shot_id,
            start_sec=c.start_sec,
            end_sec=c.end_sec,
            text=c.text,
            alignment_engine=c.alignment_engine,
        )
        for i, c in enumerate(all_cues, 1)
    ]

    # 1. Write editable SRT
    srt_lines: list[str] = []
    for c in numbered:
        srt_lines.append(
            f"{c.index}\n{_fmt_srt_time(c.start_sec)} --> {_fmt_srt_time(c.end_sec)}\n{c.text}\n"
        )
    srt_path = out_dir / "subtitles.srt"
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")

    # 2. Write styled documentary ASS (1920x1080)
    # Colors in ASS are &HAABBGGRR:
    #   Warm white: #FFF8E8 -> &H00E8F8FF
    #   Pale gold:  #E7C58A -> &H008AC5E7
    #   Muted sand: #D4BF9A -> &H009ABFD4
    ass_header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Narration,{sans_font},46,&H00E8F8FF,&H00E8F8FF,&H200B0A08,&H900A0908,0,0,0,0,100,100,2.5,0,1,2.0,2.2,2,160,160,54,1
Style: TitleMain,{serif_font},72,&H008AC5E7,&H008AC5E7,&H400B0A08,&H800A0908,0,0,0,0,100,100,10,0,1,1.2,2.2,1,84,110,235,1
Style: ArtifactInfo,{serif_font},28,&H009ABFD4,&H009ABFD4,&H400B0A08,&H800A0908,0,0,0,0,100,100,2.0,0,1,1.0,1.6,1,84,110,145,1
Style: ChapterTag,{serif_font},28,&H008AC5E7,&H008AC5E7,&H400B0A08,&H800A0908,0,0,0,0,100,100,3.0,0,1,1.0,1.4,7,84,110,52,1
Style: ReconBadge,{sans_font},24,&H209ABFD4,&H209ABFD4,&H500B0A08,&H900A0908,0,0,0,0,100,100,2.0,0,1,1.0,1.2,9,64,64,48,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events: list[str] = []

    # Opening / closing restrained museum info & title overlays (stacked left margin, zero artifact overlap)
    name_zh = str(plan.get("name") or plan.get("title") or "")
    dynasty_badge = str(plan.get("dynasty_badge") or plan.get("dynasty") or "").split("（")[0]
    museum = str(plan.get("museum") or "")
    line1 = "  ·  ".join(p for p in [dynasty_badge, f"{museum}藏" if museum else ""] if p)
    info_line = f"{name_zh}\n{line1}" if (name_zh and line1) else (name_zh or line1)

    if shot_windows:
        # Opening subtle title on shot 1
        s0_start, s0_end, _ = shot_windows[0]
        title_end = min(s0_end - 0.3, s0_start + 3.6)
        if title_end > s0_start + 1.0 and plan.get("title"):
            events.append(
                f"Dialogue: 1,{_fmt_ass_time(s0_start + 0.35)},{_fmt_ass_time(title_end)},"
                f"TitleMain,,0,0,0,,{{\\fad(550,450)}}{_escape_ass_text(str(plan['title']))}"
            )
            if info_line:
                events.append(
                    f"Dialogue: 1,{_fmt_ass_time(s0_start + 0.55)},{_fmt_ass_time(title_end)},"
                    f"ArtifactInfo,,0,0,0,,{{\\fad(500,450)}}{_escape_ass_text(info_line)}"
                )

        # Closing museum attribution on last shot
        sl_start, sl_end, _ = shot_windows[-1]
        if sl_end > sl_start + 1.2 and info_line:
            events.append(
                f"Dialogue: 1,{_fmt_ass_time(sl_start + 0.45)},{_fmt_ass_time(sl_end - 0.25)},"
                f"ArtifactInfo,,0,0,0,,{{\\fad(450,550)}}{_escape_ass_text(info_line)}"
            )

        # Per-shot restrained chapter tag + optional generative reconstruction badge
        for s_start, s_end, shot in shot_windows:
            label = str(shot.get("label") or "").strip()
            if label and shot.get("role") not in {"reveal", "closing_elevation"}:
                events.append(
                    f"Dialogue: 1,{_fmt_ass_time(s_start + 0.25)},{_fmt_ass_time(s_end - 0.25)},"
                    f"ChapterTag,,0,0,0,,{{\\fad(300,250)}}{_escape_ass_text(label)}"
                )
            if shot.get("render_mode") == "generative_i2v":
                events.append(
                    f"Dialogue: 2,{_fmt_ass_time(s_start + 0.1)},{_fmt_ass_time(s_end - 0.1)},"
                    f"ReconBadge,,0,0,0,,{{\\fad(200,200)}}艺术动态复原"
                )

    # Voice-aligned narration subtitles
    for c in numbered:
        events.append(
            f"Dialogue: 3,{_fmt_ass_time(c.start_sec)},{_fmt_ass_time(c.end_sec)},"
            f"Narration,,0,0,0,,{{\\fad(160,140)}}{_escape_ass_text(c.text)}"
        )

    ass_path = out_dir / "subtitles.ass"
    ass_path.write_text(ass_header + "\n".join(events) + "\n", encoding="utf-8")

    engines = sorted({c.alignment_engine for c in numbered})
    return {
        "srt_path": str(srt_path.relative_to(out_dir)),
        "ass_path": str(ass_path.relative_to(out_dir)),
        "cue_count": len(numbered),
        "alignment_engines": engines,
        "cues": [c.to_dict() for c in numbered],
    }
