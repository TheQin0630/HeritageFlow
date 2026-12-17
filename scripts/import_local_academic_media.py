#!/usr/bin/env python3
"""One-click importer for local academic-only (non-redistributable) artifact videos & audio.

Reads media dropped under:
  data/ingest/local_academic_only/<artifact_id>/*.(mp4|mov|mkv|webm|mp3|wav|m4a|ogg|flac)

Outputs (all gitignored):
  - Safari/Chrome-compatible H.264/AAC MP4 -> data/reference_videos/academic_local/<artifact_id>/
  - Extracted / transcoded AAC M4A         -> data/audio/academic_local/<artifact_id>/
  - Local-only registries                  -> data/reference_videos/local_academic_registry.json
                                              data/audio/local_academic_registry.json
  - Live Neo4j sync (VideoAsset & AudioAsset nodes with redistribution_allowed=False)
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import av
import imageio_ffmpeg

from src.kb.neo4j_store import Neo4jConnectionError, Neo4jEvidenceStore
from src.paths import ARTIFACTS_DIR, AUDIO_DIR, DATA_DIR, REFERENCE_VIDEOS_DIR

DROP_DIR = DATA_DIR / "ingest" / "local_academic_only"
OUT_VIDEO_DIR = REFERENCE_VIDEOS_DIR / "academic_local"
OUT_AUDIO_DIR = AUDIO_DIR / "academic_local"
LOCAL_VIDEO_REG = REFERENCE_VIDEOS_DIR / "local_academic_registry.json"
LOCAL_AUDIO_REG = AUDIO_DIR / "local_academic_registry.json"

VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"}
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac"}


def _slug(name: str) -> str:
    s = re.sub(r"[^\w\u4e00-\u9fff-]+", "_", name.strip())
    return s.strip("_") or "media"


def _sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _probe_dur(p: Path) -> float:
    with av.open(str(p)) as c:
        if c.duration:
            return round(c.duration / 1_000_000.0, 4)
    return 0.0


def _has_audio_stream(p: Path) -> bool:
    with av.open(str(p)) as c:
        return len(c.streams.audio) > 0


def main() -> None:
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    valid_aids = {p.stem for p in ARTIFACTS_DIR.glob("*.json")}
    DROP_DIR.mkdir(parents=True, exist_ok=True)
    OUT_VIDEO_DIR.mkdir(parents=True, exist_ok=True)
    OUT_AUDIO_DIR.mkdir(parents=True, exist_ok=True)

    video_assets: list[dict] = []
    audio_assets: list[dict] = []

    for sub in sorted(DROP_DIR.iterdir()):
        if not sub.is_dir():
            continue
        aid = sub.name
        if aid not in valid_aids:
            print(f"[SKIP] Unknown artifact_id folder: {aid}")
            continue
        for src in sorted(sub.iterdir()):
            if not src.is_file() or src.name.startswith("."):
                continue
            ext = src.suffix.lower()
            stem = _slug(src.stem)
            if ext in VIDEO_EXTS:
                dst_dir = OUT_VIDEO_DIR / aid
                dst_dir.mkdir(parents=True, exist_ok=True)
                mp4_path = dst_dir / f"{stem}.mp4"
                subprocess.run(
                    [
                        ffmpeg, "-y", "-i", str(src),
                        "-vf", "scale='min(1280,iw)':-2",
                        "-c:v", "libx264", "-preset", "fast", "-crf", "23", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
                        str(mp4_path),
                    ],
                    check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
                vid_id = f"local_vid_{aid}_{stem}"
                video_assets.append({
                    "video_id": vid_id,
                    "artifact_id": aid,
                    "title": f"{src.stem}（本机科研专用视频）",
                    "role": "local_academic_video",
                    "author": "Local Academic Collection (Non-Redistributable)",
                    "license": "Local Academic Research Only (Gitignored / Non-Redistributable)",
                    "source_url": "",
                    "scope": "local_academic_only",
                    "redistribution_allowed": False,
                    "historical_boundary_note": "本机科研实验专用导入视频，已写入 .gitignore 绝不公开发布。",
                    "rel_path": f"data/reference_videos/academic_local/{aid}/{stem}.mp4",
                    "duration_sec": _probe_dur(mp4_path),
                    "size_bytes": mp4_path.stat().st_size,
                    "sha256": _sha256(mp4_path),
                })
                if _has_audio_stream(mp4_path):
                    aud_dir = OUT_AUDIO_DIR / aid
                    aud_dir.mkdir(parents=True, exist_ok=True)
                    m4a_path = aud_dir / f"{stem}_extracted.m4a"
                    subprocess.run(
                        [ffmpeg, "-y", "-i", str(mp4_path), "-vn", "-c:a", "copy", str(m4a_path)],
                        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    )
                    audio_assets.append({
                        "audio_id": f"local_aud_{aid}_{stem}_extracted",
                        "artifact_id": aid,
                        "title": f"{src.stem} · 提取音轨（本机科研专用）",
                        "role": "expert_speech",
                        "license": "Local Academic Research Only (Gitignored / Non-Redistributable)",
                        "scope": "local_academic_only",
                        "redistribution_allowed": False,
                        "historical_boundary_note": "从本机科研专用视频无损提取的音轨，不公开发布。",
                        "rel_path": f"data/audio/academic_local/{aid}/{stem}_extracted.m4a",
                        "duration_sec": _probe_dur(m4a_path),
                        "sha256": _sha256(m4a_path),
                    })
                print(f"[OK][VIDEO] {aid}/{src.name} -> {mp4_path.name}")
            elif ext in AUDIO_EXTS:
                aud_dir = OUT_AUDIO_DIR / aid
                aud_dir.mkdir(parents=True, exist_ok=True)
                m4a_path = aud_dir / f"{stem}.m4a"
                subprocess.run(
                    [ffmpeg, "-y", "-i", str(src), "-c:a", "aac", "-b:a", "128k", str(m4a_path)],
                    check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
                audio_assets.append({
                    "audio_id": f"local_aud_{aid}_{stem}",
                    "artifact_id": aid,
                    "title": f"{src.stem}（本机科研专用音频）",
                    "role": "expert_speech",
                    "license": "Local Academic Research Only (Gitignored / Non-Redistributable)",
                    "scope": "local_academic_only",
                    "redistribution_allowed": False,
                    "historical_boundary_note": "本机科研实验专用导入音频，已写入 .gitignore 绝不公开发布。",
                    "rel_path": f"data/audio/academic_local/{aid}/{stem}.m4a",
                    "duration_sec": _probe_dur(m4a_path),
                    "sha256": _sha256(m4a_path),
                })
                print(f"[OK][AUDIO] {aid}/{src.name} -> {m4a_path.name}")

    LOCAL_VIDEO_REG.write_text(
        json.dumps({"schema_version": "heritageflow_local_academic_video_v1", "assets": video_assets}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    LOCAL_AUDIO_REG.write_text(
        json.dumps({"schema_version": "heritageflow_local_academic_audio_v1", "assets": audio_assets}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"Summary: imported {len(video_assets)} local videos, {len(audio_assets)} local audios.")

    try:
        with Neo4jEvidenceStore() as store:
            if video_assets:
                print("Neo4j local video sync:", store.import_video_assets(LOCAL_VIDEO_REG))
            if audio_assets:
                print("Neo4j local audio sync:", store.import_audio_assets(LOCAL_AUDIO_REG))
    except Neo4jConnectionError as exc:
        print(f"[WARN] Neo4j offline, local registries saved without graph sync: {exc}")


if __name__ == "__main__":
    main()
