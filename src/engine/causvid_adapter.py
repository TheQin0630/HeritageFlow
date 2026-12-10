#!/usr/bin/env python3
"""T4: CausVid adapter translating engine-agnostic V5 ShotPlan into single-variable RenderManifests.

Design principles:
  1. Engine-specific details (positive-only prompt compilation, 832x480 prefix latents,
     independent reset vs reference_prefix_reanchor) live here, NOT in ShotPlan.
  2. Honest action naming: every shot resets KV cache in CausVid; we record exact execution
     actions (`independent_reset` / `reference_prefix_reanchor`) while emitting legacy
     `kv_cache_policy` fields solely for wire compatibility with `causvid_multishot_engine.py`.
  3. Strict single-variable validation before launching GPU runs (V0 text-only, V1 full-ref,
     V2 full-ref + local motif region crop).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.kb.region_evidence import list_registered_region_ids, materialize_region_assets
from src.paths import EVIDENCE_ASSETS_DIR, OUTPUTS_DIR, ROOT
from src.planner.planner import strip_negations
from src.planner.shot_plan import NarrativePlanV5, ShotPlan, build_artifact_only_three_shot_plan

DEFAULT_V5_LATENT_FRAMES = 21  # 81 pixel frames (~5.06s @ 16 fps; first 9 frames = reference prefix)
DEFAULT_V5_SEED = 42

# Clean positive-only English prompts for the 3-shot silver ewer artifact-only contract.
# Kept IDENTICAL across V0, V1, and V2 so visual conditioning is the sole independent variable.
SILVER_EWER_V5_SHOT_PROMPTS_EN: dict[str, str] = {
    "artifact_overview": (
        "Museum documentary shot of an authentic Tang Dynasty gilt silver leather-pouch-shaped ewer "
        "standing upright on a dark matte pedestal: flat-oval brushed pure silver body on a short ring foot, "
        "small vertical spout with a gilded lotus-petal lid, a delicate silver chain linking the lid to a gilded "
        "arched handle, and a gilded embossed relief of a dancing horse holding a wine cup on the belly. "
        "Dark grey museum background, soft even side lighting, slow steady dolly-in while the ewer remains upright and still."
    ),
    "motif_detail_closeup": (
        "Macro museum close-up of the embossed gilded dancing horse relief on the matte pure silver belly "
        "of a Tang Dynasty silver ewer: the muscular gilded horse prances with streaming neck ribbons, raised tail, "
        "bent forelegs, and a small wine cup held firmly in its mouth, fine hammered silver texture and delicate "
        "silver chain visible beside the relief. Soft directional museum side light, very gentle micro-pan across the relief."
    ),
    "artifact_holistic_recap": (
        "Museum documentary medium shot slowly pulling back from the authentic Tang Dynasty gilt silver "
        "leather-pouch-shaped ewer standing upright in dark grey museum lighting: matte pure silver body, "
        "gilded arched handle, lotus-petal lid with fine silver chain, and embossed gilded dancing horse relief "
        "centered on the belly. Steady slow pull-back revealing the complete silhouette."
    ),
}


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def compile_v5_shot_prompt_en(shot: ShotPlan) -> tuple[str, list[str]]:
    """Compile a positive-only English prompt for CausVid without mutating the semantic ShotPlan."""
    raw = SILVER_EWER_V5_SHOT_PROMPTS_EN.get(shot.shot_role)
    if not raw:
        raw = f"Museum documentary shot of cultural artifact, {shot.camera_motion_en}."
    return strip_negations(raw)


def build_single_variable_manifests(
    plan: NarrativePlanV5,
    derived_manifest: dict[str, Any],
    *,
    run_id: str,
    seed: int = DEFAULT_V5_SEED,
    num_latent_frames: int = DEFAULT_V5_LATENT_FRAMES,
) -> dict[str, dict[str, Any]]:
    """Build V0 (text-only), V1 (full-ref all shots), and V2 (full-ref + local motif crop on Shot 2).

    Every non-visual variable (prompts, seed, latent frames, independent per-shot execution) is
    strictly identical across V0, V1, and V2.
    """
    regions_by_id = {r["region_id"]: r for r in derived_manifest.get("regions", [])}
    full_region = regions_by_id.get("ewer_full_clean")
    motif_region = regions_by_id.get("ewer_belly_dancing_horse_crop")
    if not full_region or not motif_region:
        raise ValueError("Derived manifest must include both 'ewer_full_clean' and 'ewer_belly_dancing_horse_crop'.")

    variants: dict[str, dict[int, dict[str, Any] | None]] = {
        "V0_text_only": {1: None, 2: None, 3: None},
        "V1_full_ref_all": {1: full_region, 2: full_region, 3: full_region},
        "V2_region_bound_ref": {1: full_region, 2: motif_region, 3: full_region},
    }

    manifests: dict[str, dict[str, Any]] = {}
    for var_name, shot_ref_map in variants.items():
        compiled_shots: list[dict[str, Any]] = []
        for shot in plan.shots:
            prompt_en, removed_neg = compile_v5_shot_prompt_en(shot)
            reg = shot_ref_map.get(shot.shot_id)
            if reg is not None:
                ref_path = reg["derived_path"]
                ref_region_id = reg["region_id"]
                ref_sha = reg["derived_sha256"]
                actual_action = "reference_prefix_reanchor"
                # Wire-compatible policy for causvid_multishot_engine.py (always resets KV, uses ref start_latents)
                compat_kv_policy = "init_from_reference" if shot.shot_id == 1 else "reanchor_reference"
                compat_transition = "opening" if shot.shot_id == 1 else "return_to_artifact"
            else:
                ref_path = None
                ref_region_id = None
                ref_sha = None
                actual_action = "independent_reset"
                compat_kv_policy = "reset_kv_cache"
                compat_transition = "opening" if shot.shot_id == 1 else "hard_cut"

            compiled_shots.append(
                {
                    "shot_id": shot.shot_id,
                    "shot_role": shot.shot_role,
                    "target_part_or_motif": shot.target_part_or_motif,
                    "target_claim_ids": list(shot.target_claim_ids),
                    "narration_zh": shot.narration_zh,
                    "shot_prompt_en": prompt_en,
                    "negations_removed": removed_neg,
                    "num_latent_frames": num_latent_frames,
                    "reference_prefix_pixel_frames": 9 if ref_path else 0,
                    "effective_generated_pixel_frames": 81 - (9 if ref_path else 0),
                    "reference_region_id": ref_region_id,
                    "reference_image": ref_path,
                    "reference_image_sha256": ref_sha,
                    "reference_fit": "pad" if ref_path else None,
                    "actual_engine_action": actual_action,
                    # Compatibility fields for causvid_multishot_engine.py
                    "transition_type": compat_transition,
                    "kv_cache_policy": compat_kv_policy,
                    "evidence_source_ids": sorted({eb.source_id for eb in shot.evidence_bundles}),
                }
            )

        manifests[var_name] = {
            "manifest_version": "causvid_multishot_v2",
            "adapter_version": "v5_single_variable_adapter_1",
            "run_id": run_id,
            "experiment_group": var_name,
            "artifact_id": plan.artifact_id,
            "seed": seed,
            "num_latent_frames_per_shot": num_latent_frames,
            "total_expected_pixel_frames": len(compiled_shots) * 81,
            "plan_snapshot_hash": _sha256_text(json.dumps(plan.to_dict(), ensure_ascii=False, sort_keys=True)),
            "shots": compiled_shots,
        }

    verify_single_variable_ablation(manifests)
    return manifests


def verify_single_variable_ablation(manifests: dict[str, dict[str, Any]]) -> None:
    """Assert that V0/V1/V2 share identical prompts, seeds, frame counts, and shot structure."""
    required = ("V0_text_only", "V1_full_ref_all", "V2_region_bound_ref")
    for k in required:
        if k not in manifests:
            raise ValueError(f"Missing required experiment group: {k}")

    base = manifests["V0_text_only"]
    base_prompts = [s["shot_prompt_en"] for s in base["shots"]]
    base_latents = [s["num_latent_frames"] for s in base["shots"]]

    for name in ("V1_full_ref_all", "V2_region_bound_ref"):
        m = manifests[name]
        if m["seed"] != base["seed"]:
            raise ValueError(f"Seed mismatch between V0 and {name}")
        if [s["shot_prompt_en"] for s in m["shots"]] != base_prompts:
            raise ValueError(f"Prompt mismatch between V0 and {name}; violates single-variable control.")
        if [s["num_latent_frames"] for s in m["shots"]] != base_latents:
            raise ValueError(f"Latent frame count mismatch between V0 and {name}.")

    # V1 and V2 must differ ONLY on Shot 2 reference_region_id
    v1_refs = [s["reference_region_id"] for s in manifests["V1_full_ref_all"]["shots"]]
    v2_refs = [s["reference_region_id"] for s in manifests["V2_region_bound_ref"]["shots"]]
    if v1_refs[0] != v2_refs[0] or v1_refs[2] != v2_refs[2] or v1_refs[1] == v2_refs[1]:
        raise ValueError(f"V1 vs V2 must differ ONLY on Shot 2 reference region: V1={v1_refs}, V2={v2_refs}")


def export_v5_experiment_bundle(
    run_id: str,
    out_dir: Path | None = None,
    seed: int = DEFAULT_V5_SEED,
) -> Path:
    """Materialize silver ewer region assets and write V0/V1/V2 manifests to an isolated run directory."""
    derived = materialize_region_assets("tang_gilt_silver_ewer")
    region_ids = list_registered_region_ids("tang_gilt_silver_ewer")
    plan = build_artifact_only_three_shot_plan(
        "请为唐代鎏金舞马衔杯纹银壶生成3个镜头，只介绍实物和舞马纹饰，不要历史复原",
        available_region_ids=region_ids,
    )
    manifests = build_single_variable_manifests(plan, derived, run_id=run_id, seed=seed)

    target_dir = out_dir or (OUTPUTS_DIR / "experiments" / run_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    (target_dir / "shot_plan_v5.json").write_text(
        json.dumps(plan.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    for var_name, m in manifests.items():
        (target_dir / f"{var_name}_manifest.json").write_text(
            json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return target_dir


def main() -> None:
    parser = argparse.ArgumentParser(description="Export V5 single-variable CausVid manifests for silver ewer")
    parser.add_argument("--run-id", type=str, required=True)
    parser.add_argument("--seed", type=int, default=DEFAULT_V5_SEED)
    args = parser.parse_args()
    out_dir = export_v5_experiment_bundle(run_id=args.run_id, seed=args.seed)
    print(f"Exported V5 single-variable manifests to: {out_dir}")


if __name__ == "__main__":
    main()
