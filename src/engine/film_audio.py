"""Prepare a frame-aligned spoken timeline, then duck the music under narration."""

from __future__ import annotations

import math
import subprocess
from pathlib import Path

from src.engine.av_composer import (
    ShotAudioSpec,
    probe_audio_duration_sec,
    validate_shot_audio_timeline,
)


def frames_for_voice(seconds, voice_seconds, fps, tail=0.36):
    if voice_seconds <= 0 or seconds <= 0:
        raise ValueError("Empty narration or invalid shot duration")
    return math.ceil(max(seconds, 0.36 + voice_seconds + tail) * fps)


def prepare_audio(shots, directory: Path, ffmpeg, voice, rate, recordings=None, fps=24):
    specs = []
    offset = 0
    for k, shot in enumerate(shots, 1):
        wav = directory / f"voice_{k:02d}.wav"
        if recordings:
            source = Path(recordings) / wav.name
        else:
            source = wav.with_suffix(".aiff")
            subprocess.run(
                ["say", "-v", voice, "-r", str(rate), "-o", str(source), shot["line"]],
                check=True,
            )
            if source.stat().st_size < 1024:
                raise RuntimeError(
                    "Empty macOS speech. Run say outside the sandbox or supply --recordings."
                )
        subprocess.run(
            [
                ffmpeg,
                "-v",
                "error",
                "-i",
                str(source),
                "-af",
                "highpass=f=75,loudnorm=I=-18:TP=-3:LRA=7",
                "-ar",
                "48000",
                "-ac",
                "1",
                str(wav),
            ],
            check=True,
        )
        length = probe_audio_duration_sec(wav)
        count = frames_for_voice(
            shot["seconds"], length, fps, 1 if k == len(shots) else 0.36
        )
        shot.update(
            frame_start=offset, frames=count, voice_start=round(offset / fps + 0.36, 3)
        )
        specs.append(
            ShotAudioSpec(
                k, shot["voice_start"], count / fps - 0.36, wav, text_zh=shot["line"]
            )
        )
        offset += count
    return validate_shot_audio_timeline(specs)


def mix(ffmpeg, directory, shots, music, start, duration):
    inputs = []
    filters = []
    for k, s in enumerate(shots):
        inputs.extend(["-i", str(directory / f"voice_{k + 1:02d}.wav")])
        filters.append(f"[{k}:a]adelay={round(s['voice_start'] * 1000)}:all=1[v{k}]")
    voices = "".join(f"[v{i}]" for i in range(len(shots)))
    filters.extend(
        [
            f"{voices}amix=inputs={len(shots)}:normalize=0,apad=whole_dur={duration},asplit[voice][key]",
            (
                f"[{len(shots)}:a]atrim=duration={duration},loudnorm=I=-25:TP=-5:LRA=9,aresample=48000,"
                f"afade=t=in:d=0.45,afade=t=out:st={duration - 1.8}:d=1.8[bg]"
            ),
            "[bg][key]sidechaincompress=threshold=0.025:ratio=4:attack=25:release=480:makeup=1[bed]",
            "[voice][bed]amix=inputs=2:normalize=0:duration=first,alimiter=limit=0.85:level=0:latency=1[out]",
        ]
    )
    subprocess.run(
        [
            ffmpeg,
            "-v",
            "error",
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
            str(directory / "mix.wav"),
        ],
        check=True,
    )
