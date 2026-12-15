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
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.kb.neo4j_store import Neo4jEvidenceStore
from src.kb.region_evidence import list_registered_region_ids, materialize_region_assets
from src.paths import EVIDENCE_ASSETS_DIR, OUTPUTS_DIR, ROOT
from src.planner.planner import strip_negations
from src.planner.shot_plan import (
    NarrativePlanV5,
    ShotPlan,
    build_artifact_only_three_shot_plan,
    build_silver_ewer_plan_from_neo4j,
)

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
    evidence_backend: str = "local_spec",
) -> dict[str, dict[str, Any]]:
    """Build V0 (text-only), V1 (full-ref all shots), and V2 (plan/graph-driven region-bound refs).

    Every non-visual variable (prompts, seed, latent frames, independent per-shot execution) is
    strictly identical across V0, V1, and V2. For V2, each shot's reference region is resolved
    strictly from `shot.target_region_id` (populated by Neo4j or local spec) without silent
    fallback to a full-body image when local evidence is missing.
    """
    regions_by_id = {r["region_id"]: r for r in derived_manifest.get("regions", [])}
    full_region = regions_by_id.get("ewer_full_clean")
    if not full_region:
        raise ValueError("Derived manifest must include 'ewer_full_clean' for V1 full-reference baseline.")

    v2_shot_ref_map: dict[int, dict[str, Any]] = {}
    for shot in plan.shots:
        if shot.evidence_status != "ready":
            raise ValueError(
                f"Shot {shot.shot_id} ({shot.target_part_or_motif}) has evidence_status='{shot.evidence_status}': "
                f"{shot.missing_evidence_reason or 'missing visual evidence'}; refusing silent fallback."
            )
        if not shot.target_region_id or shot.target_region_id not in regions_by_id:
            raise ValueError(
                f"Shot {shot.shot_id} references unregistered target_region_id='{shot.target_region_id}'; "
                f"available={sorted(regions_by_id.keys())}"
            )
        v2_shot_ref_map[shot.shot_id] = regions_by_id[shot.target_region_id]

    variants: dict[str, dict[int, dict[str, Any] | None]] = {
        "V0_text_only": {shot.shot_id: None for shot in plan.shots},
        "V1_full_ref_all": {shot.shot_id: full_region for shot in plan.shots},
        "V2_region_bound_ref": v2_shot_ref_map,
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

            graph_paths = sorted({gp for eb in shot.evidence_bundles for gp in eb.graph_path})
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
                    "evidence_status": shot.evidence_status,
                    "evidence_boundary": shot.evidence_boundary,
                    "evidence_source_ids": sorted({eb.source_id for eb in shot.evidence_bundles}),
                    "evidence_graph_paths": graph_paths,
                }
            )

        manifests[var_name] = {
            "manifest_version": "causvid_multishot_v2",
            "adapter_version": "v5_single_variable_adapter_2",
            "evidence_backend": evidence_backend,
            "plan_contract_version": plan.contract_version,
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


DEFAULT_SILVER_EWER_QUERY = "请为唐代鎏金舞马衔杯纹银壶生成3个镜头，只介绍实物和舞马纹饰，不要历史复原"


def export_v5_experiment_bundle(
    run_id: str,
    out_dir: Path | None = None,
    seed: int = DEFAULT_V5_SEED,
    *,
    user_request: str = DEFAULT_SILVER_EWER_QUERY,
    evidence_source: str = "neo4j",
    sync_neo4j: bool = True,
    neo4j_store: Any = None,
    overwrite: bool = False,
) -> Path:
    """Materialize silver ewer region assets and write V0/V1/V2 manifests to an isolated run directory.

    When `evidence_source='neo4j'` (default for T7), per-shot claims and target visual regions are
    queried live from Neo4j without any silent fallback to local JSON specs.
    Refuses to overwrite an already-populated run directory unless `overwrite=True`.
    """
    if evidence_source not in ("neo4j", "local"):
        raise ValueError(f"Unsupported evidence_source '{evidence_source}'; expected 'neo4j' or 'local'.")

    target_dir = out_dir or (OUTPUTS_DIR / "experiments" / run_id)
    if not overwrite and target_dir.exists() and any(target_dir.iterdir()):
        raise FileExistsError(
            f"Run directory already exists and is non-empty: {target_dir}. "
            "Use a unique --run-id or pass overwrite=True explicitly to avoid mixing artifacts."
        )

    derived = materialize_region_assets("tang_gilt_silver_ewer")
    neo4j_import_stats: dict[str, int] | None = None

    if evidence_source == "neo4j":
        if neo4j_store is not None:
            if sync_neo4j:
                neo4j_import_stats = neo4j_store.import_silver_ewer_subgraph()
            plan = build_silver_ewer_plan_from_neo4j(user_request, store=neo4j_store)
        else:
            with Neo4jEvidenceStore() as store:
                if sync_neo4j:
                    neo4j_import_stats = store.import_silver_ewer_subgraph()
                plan = build_silver_ewer_plan_from_neo4j(user_request, store=store)
        backend_label = "neo4j"
    else:
        region_ids = list_registered_region_ids("tang_gilt_silver_ewer")
        plan = build_artifact_only_three_shot_plan(
            user_request,
            available_region_ids=region_ids,
        )
        backend_label = "local_spec"

    manifests = build_single_variable_manifests(
        plan,
        derived,
        run_id=run_id,
        seed=seed,
        evidence_backend=backend_label,
    )

    target_dir.mkdir(parents=True, exist_ok=True)
    (target_dir / "shot_plan_v5.json").write_text(
        json.dumps(plan.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    for var_name, m in manifests.items():
        (target_dir / f"{var_name}_manifest.json").write_text(
            json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    snapshot = {
        "schema_version": "v5_run_snapshot_1",
        "run_id": run_id,
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "artifact_id": plan.artifact_id,
        "user_request": user_request,
        "evidence_source": evidence_source,
        "evidence_backend": backend_label,
        "neo4j_import_stats": neo4j_import_stats,
        "seed": seed,
        "plan_snapshot_hash": manifests["V2_region_bound_ref"]["plan_snapshot_hash"],
        "derived_regions": [
            {
                "region_id": r["region_id"],
                "derived_path": r["derived_path"],
                "derived_sha256": r["derived_sha256"],
            }
            for r in derived.get("regions", [])
        ],
        "variants": {
            var_name: {
                "total_expected_pixel_frames": m["total_expected_pixel_frames"],
                "shots": [
                    {
                        "shot_id": s["shot_id"],
                        "target_part_or_motif": s["target_part_or_motif"],
                        "reference_region_id": s["reference_region_id"],
                        "reference_prefix_pixel_frames": s["reference_prefix_pixel_frames"],
                        "effective_generated_pixel_frames": s["effective_generated_pixel_frames"],
                        "actual_engine_action": s["actual_engine_action"],
                        "evidence_graph_path_count": len(s["evidence_graph_paths"]),
                    }
                    for s in m["shots"]
                ],
            }
            for var_name, m in manifests.items()
        },
    }
    (target_dir / "run_snapshot.json").write_text(
        json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return target_dir


def main() -> None:
    parser = argparse.ArgumentParser(description="Export V5 single-variable CausVid manifests for silver ewer")
    parser.add_argument("--run-id", type=str, required=True)
    parser.add_argument("--seed", type=int, default=DEFAULT_V5_SEED)
    parser.add_argument("--query", type=str, default=DEFAULT_SILVER_EWER_QUERY)
    parser.add_argument(
        "--evidence-source",
        type=str,
        choices=["neo4j", "local"],
        default="neo4j",
        help="Evidence source for per-shot claims & visual regions (default: neo4j, no silent fallback).",
    )
    parser.add_argument("--no-sync-neo4j", action="store_true", help="Skip idempotent Neo4j MERGE before query.")
    parser.add_argument("--out-dir", type=Path, default=None)
    args = parser.parse_args()
    out_dir = export_v5_experiment_bundle(
        run_id=args.run_id,
        out_dir=args.out_dir,
        seed=args.seed,
        user_request=args.query,
        evidence_source=args.evidence_source,
        sync_neo4j=not args.no_sync_neo4j,
    )
    print(f"Exported V5 single-variable manifests ({args.evidence_source}) to: {out_dir}")


if __name__ == "__main__":
    main()
