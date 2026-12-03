#!/usr/bin/env python3
"""
Knowledge-Enhanced Cultural Artifact Multi-Shot Router for CausVid (Wan2.1-T2V-1.3B).

Core algorithmic contribution (bridging Module 3 & Module 4):
  1. Reads structured multi-shot manifest exported by `HeritageFlow/src/plan_generator.py`.
  2. Segments shots into Causal Groups according to `transition_type` & `kv_cache_policy`:
       - `start` / `hard_cut` (`reset_kv_cache`):
           Isolates the new shot into a fresh KV-cache context (inspired by ShotAdapter's
           local prompt isolation), preventing museum-tabletop ghosting in historical scenes.
       - `continuous` / `continuous_return` (`keep_and_decay_kv`):
           Chains consecutive shots inside the same autoregressive rollout stream (inspired by
           CausVid streaming + History Guidance temporal continuity).
  3. Supports `--mode baseline_naive` vs `--mode routed_ours` for controlled ablation studies.
  4. Supports `--dry-run` on CPU/Mac to verify routing groups and exact CausVid CLI commands
     before launching GPU inference on `server3090-6`.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class CausalSegment:
    """A contiguous autoregressive rollout segment sharing one KV-cache lifecycle."""

    segment_id: int
    kv_action_at_entry: str
    shots: list[dict[str, Any]] = field(default_factory=list)

    @property
    def total_chunks(self) -> int:
        return sum(int(s.get("chunk_count", 2)) for s in self.shots)

    @property
    def shot_ids(self) -> list[int]:
        return [int(s["shot_id"]) for s in self.shots]

    @property
    def combined_prompts(self) -> list[str]:
        return [s["shot_prompt_en"] for s in self.shots]


def build_causal_segments(manifest: dict[str, Any], mode: str) -> list[CausalSegment]:
    """Partition multi-shot narrative manifest into KV-cache-isolated causal segments."""
    shots = manifest.get("shots", [])
    if not shots:
        raise ValueError("Manifest contains no shots.")

    if mode == "baseline_naive":
        # Ablation baseline: ignore transition_type, force all shots into one continuous rollout
        return [
            CausalSegment(
                segment_id=1,
                kv_action_at_entry="naive_single_stream",
                shots=list(shots),
            )
        ]

    segments: list[CausalSegment] = []
    current: CausalSegment | None = None

    for idx, shot in enumerate(shots):
        policy = shot.get("kv_cache_policy", "reset_kv_cache")
        transition = shot.get("transition_type", "hard_cut")

        if idx == 0 or current is None or policy == "reset_kv_cache" or transition == "hard_cut":
            action = "init_from_anchor" if idx == 0 else "reset_kv_cache (hard_cut isolation)"
            current = CausalSegment(
                segment_id=len(segments) + 1,
                kv_action_at_entry=action,
                shots=[shot],
            )
            segments.append(current)
        else:
            # continuous / continuous_return -> stay inside current KV cache stream
            current.shots.append(shot)

    return segments


def _build_causvid_command(
    causvid_repo: Path,
    config_path: str,
    checkpoint_folder: str,
    segment_out_dir: Path,
    prompt_file: Path,
    segment: CausalSegment,
) -> list[str]:
    """Build the official CausVid minimal_inference CLI command for a causal segment."""
    if len(segment.shots) == 1 and segment.total_chunks <= 3:
        script = causvid_repo / "minimal_inference" / "autoregressive_inference.py"
        return [
            sys.executable,
            str(script),
            "--config_path",
            config_path,
            "--checkpoint_folder",
            checkpoint_folder,
            "--output_folder",
            str(segment_out_dir),
            "--prompt_file_path",
            str(prompt_file),
        ]

    script = causvid_repo / "minimal_inference" / "longvideo_autoregressive_inference.py"
    return [
        sys.executable,
        str(script),
        "--config_path",
        config_path,
        "--checkpoint_folder",
        checkpoint_folder,
        "--output_folder",
        str(segment_out_dir),
        "--prompt_file_path",
        str(prompt_file),
        "--num_rollout",
        str(max(len(segment.shots), 2)),
    ]


def _concat_videos_ffmpeg(video_files: list[Path], final_output: Path) -> bool:
    """Concatenate segment MP4 outputs into a single multi-shot narrative video."""
    if not shutil.which("ffmpeg") or not video_files:
        return False
    concat_list = final_output.parent / "concat_list.txt"
    concat_list.write_text(
        "\n".join(f"file '{vf.resolve()}'" for vf in video_files) + "\n",
        encoding="utf-8",
    )
    cmd = [
        "ffmpeg",
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(concat_list),
        "-c",
        "copy",
        str(final_output),
    ]
    subprocess.run(cmd, check=True)
    return True


def run_router(args: argparse.Namespace) -> dict[str, Any]:
    manifest_path = Path(args.manifest).resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    segments = build_causal_segments(manifest, mode=args.mode)

    out_root = Path(args.output_dir).resolve() / f"{manifest['artifact_id']}_{args.mode}"
    out_root.mkdir(parents=True, exist_ok=True)
    causvid_repo = Path(args.causvid_repo).expanduser().resolve()

    execution_records: list[dict[str, Any]] = []
    generated_mp4s: list[Path] = []

    for seg in segments:
        seg_dir = out_root / f"segment_{seg.segment_id:02d}"
        seg_dir.mkdir(parents=True, exist_ok=True)
        prompt_file = seg_dir / "prompts.txt"
        prompt_file.write_text("\n".join(seg.combined_prompts) + "\n", encoding="utf-8")

        cmd = _build_causvid_command(
            causvid_repo=causvid_repo,
            config_path=args.config_path,
            checkpoint_folder=args.checkpoint_folder,
            segment_out_dir=seg_dir,
            prompt_file=prompt_file,
            segment=seg,
        )

        record: dict[str, Any] = {
            "segment_id": seg.segment_id,
            "shot_ids": seg.shot_ids,
            "transitions": [s["transition_type"] for s in seg.shots],
            "kv_action_at_entry": seg.kv_action_at_entry,
            "total_chunks": seg.total_chunks,
            "reference_anchor_required": any(s.get("reference_anchor_required") for s in seg.shots),
            "prompt_file": str(prompt_file),
            "command": " ".join(cmd),
            "status": "dry_run",
            "elapsed_sec": 0.0,
        }

        if not args.dry_run:
            t0 = time.time()
            subprocess.run(cmd, cwd=str(causvid_repo), check=True)
            record["elapsed_sec"] = round(time.time() - t0, 2)
            record["status"] = "completed"
            mp4s = sorted(seg_dir.glob("*.mp4"))
            record["output_videos"] = [str(p) for p in mp4s]
            generated_mp4s.extend(mp4s)

        execution_records.append(record)

    final_video = out_root / f"{manifest['artifact_id']}_{args.mode}_final.mp4"
    merged = False
    if not args.dry_run and generated_mp4s:
        merged = _concat_videos_ffmpeg(generated_mp4s, final_video)

    report = {
        "artifact_id": manifest["artifact_id"],
        "artifact_name_zh": manifest["artifact_name_zh"],
        "mode": args.mode,
        "dry_run": args.dry_run,
        "num_shots": len(manifest["shots"]),
        "num_causal_segments": len(segments),
        "global_negative_prompt_en": manifest["global_negative_prompt_en"],
        "segments": execution_records,
        "final_merged_video": str(final_video) if merged else None,
    }
    report_path = out_root / "router_execution_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Artifact RAG -> CausVid Multi-Shot Router")
    parser.add_argument("--manifest", required=True, help="Path to *_causvid_manifest.json")
    parser.add_argument(
        "--mode",
        choices=["routed_ours", "baseline_naive"],
        default="routed_ours",
        help="routed_ours (KV-cache transition routing) vs baseline_naive (single stream)",
    )
    parser.add_argument("--causvid-repo", default="~/projects/CausVid", help="Path to CausVid repo")
    parser.add_argument("--config-path", default="configs/wan_causal_dmd.yaml")
    parser.add_argument("--checkpoint-folder", default="checkpoints/causvid_1.3b/autoregressive_checkpoint")
    parser.add_argument("--output-dir", default="outputs/causvid_routed")
    parser.add_argument("--dry-run", action="store_true", help="Print routing plan without running GPU")
    args = parser.parse_args()

    report = run_router(args)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
