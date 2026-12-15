#!/usr/bin/env python3
"""Zero-CUDA contract definitions for `causvid_multishot_engine.py` CLI & output verification.

Kept free of PyTorch/CUDA imports so local dry-runs, preflight checks, and unit tests can
validate generated engine commands and output directories on CPU-only machines.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

ENGINE_RUNS: tuple[str, ...] = (
    "01_baseline_no_rag",
    "02_rag_ref_no_routing",
    "03_rag_routed_no_ref",
    "04_ours_rag_routed_ref",
)

# Canonical run group for V5 single-variable manifests:
# - V0 shots have kv_cache_policy="reset_kv_cache" & reference_image=None -> 3x independent reset
# - V1/V2 shots have kv_cache_policy="init_from_reference"/"reanchor_reference" -> 3x reference anchor
V5_ENGINE_RUN_GROUP = "04_ours_rag_routed_ref"


def build_engine_arg_parser() -> argparse.ArgumentParser:
    """Mirror `causvid_multishot_engine.py`'s exact CLI parser without importing torch/CUDA."""
    parser = argparse.ArgumentParser(description="CausVid multi-shot comparison engine (V3)")
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--plan-comparison-json", "--ablation-json", dest="plan_comparison_json", default=None)
    parser.add_argument("--ref-root", default=None)
    parser.add_argument("--config-path", default="configs/wan_causal_dmd.yaml")
    parser.add_argument("--checkpoint-folder", default="checkpoints/causvid_1.3b/autoregressive_checkpoint")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--runs", nargs="+", default=list(ENGINE_RUNS), choices=list(ENGINE_RUNS))
    parser.add_argument("--max-carry-chain", type=int, default=1)
    parser.add_argument("--shot-latent-frames", type=int, default=None)
    parser.add_argument("--trim-reference-hold", action="store_true")
    parser.add_argument("--save-shot-clips", action="store_true")
    return parser


def validate_engine_argv(argv: list[str]) -> argparse.Namespace:
    """Strictly parse engine CLI args and verify V5 invariants (never triggers 01_baseline_no_rag)."""
    parser = build_engine_arg_parser()
    ns = parser.parse_args(argv)
    if "01_baseline_no_rag" in ns.runs and not ns.plan_comparison_json:
        raise ValueError("01_baseline_no_rag requires --plan-comparison-json; V5 runs must explicitly pass --runs 04_ours_rag_routed_ref.")
    return ns


def verify_variant_outputs(
    video_dir: Path,
    *,
    expected_run_group: str = V5_ENGINE_RUN_GROUP,
    expected_shots: int = 3,
    require_contact_sheet: bool = True,
) -> dict[str, Any]:
    """Verify that a completed variant directory contains real MP4, shot clips, and contact sheet."""
    if not video_dir.exists():
        raise FileNotFoundError(f"Expected video output directory missing: {video_dir}")

    mp4s = sorted(p for p in video_dir.glob("*.mp4") if p.is_file() and p.stat().st_size > 0)
    if not mp4s:
        raise RuntimeError(f"No non-empty output MP4 found in {video_dir}; refusing to mark run completed.")

    primary_mp4 = video_dir / f"{expected_run_group}.mp4"
    if not primary_mp4.exists():
        primary_mp4 = mp4s[0]

    shots_dir = video_dir / f"{primary_mp4.stem}_shots"
    shot_clips = sorted(shots_dir.glob("*.mp4")) if shots_dir.exists() else []
    if len(shot_clips) < expected_shots:
        raise RuntimeError(
            f"Expected at least {expected_shots} per-shot clips in {shots_dir}, found {len(shot_clips)}."
        )

    sheets = sorted(p for p in video_dir.glob("*_sheet.jpg") if p.is_file() and p.stat().st_size > 0)
    if require_contact_sheet and not sheets:
        raise RuntimeError(f"Expected contact sheet (*_sheet.jpg) in {video_dir}, found none.")

    return {
        "video_dir": str(video_dir),
        "primary_mp4": str(primary_mp4),
        "primary_mp4_bytes": primary_mp4.stat().st_size,
        "shot_clip_count": len(shot_clips),
        "contact_sheets": [str(s) for s in sheets],
    }
