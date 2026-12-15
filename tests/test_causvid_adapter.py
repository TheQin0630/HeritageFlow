#!/usr/bin/env python3
"""Unit tests for T4: V5 CausVid single-variable adapter."""

from __future__ import annotations

import copy
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.engine.causvid_adapter import (
    build_single_variable_manifests,
    export_v5_experiment_bundle,
    verify_single_variable_ablation,
)
from src.engine.engine_cli import V5_ENGINE_RUN_GROUP, validate_engine_argv, verify_variant_outputs
from src.engine.run_v5_pipeline import run_v5_pipeline
from src.kb.neo4j_store import Neo4jConfig, Neo4jConnectionError, Neo4jEvidenceStore
from src.kb.region_evidence import list_registered_region_ids, materialize_region_assets
from src.paths import ENGINE_SCRIPT_PATH
from src.planner.shot_plan import build_artifact_only_three_shot_plan, select_best_region


def _live_neo4j_available() -> bool:
    try:
        with Neo4jEvidenceStore() as store:
            return store.ping()
    except Neo4jConnectionError:
        return False


class TestCausVidV5Adapter(unittest.TestCase):
    def test_v0_v1_v2_manifests_satisfy_strict_single_variable_control(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            derived = materialize_region_assets("tang_gilt_silver_ewer", out_base_dir=tmp / "assets")
            plan = build_artifact_only_three_shot_plan(
                "银壶3个镜头，只介绍实物和舞马纹饰，不要历史复原",
                available_region_ids=list_registered_region_ids("tang_gilt_silver_ewer"),
            )
            manifests = build_single_variable_manifests(plan, derived, run_id="test_run_01", seed=42)
            self.assertEqual(set(manifests.keys()), {"V0_text_only", "V1_full_ref_all", "V2_region_bound_ref"})

            # Prompts & frame counts must be 100% identical across V0/V1/V2
            p0 = [s["shot_prompt_en"] for s in manifests["V0_text_only"]["shots"]]
            p1 = [s["shot_prompt_en"] for s in manifests["V1_full_ref_all"]["shots"]]
            p2 = [s["shot_prompt_en"] for s in manifests["V2_region_bound_ref"]["shots"]]
            self.assertEqual(p0, p1)
            self.assertEqual(p1, p2)

            # V1 vs V2 differ ONLY on Shot 2 reference_region_id
            self.assertEqual(manifests["V1_full_ref_all"]["shots"][1]["reference_region_id"], "ewer_full_clean")
            self.assertEqual(
                manifests["V2_region_bound_ref"]["shots"][1]["reference_region_id"],
                "ewer_belly_dancing_horse_crop",
            )
            self.assertEqual(manifests["V0_text_only"]["shots"][1]["actual_engine_action"], "independent_reset")
            self.assertEqual(
                manifests["V2_region_bound_ref"]["shots"][1]["actual_engine_action"],
                "reference_prefix_reanchor",
            )

            # Mutating one prompt in V2 must fail strict single-variable verification
            bad = copy.deepcopy(manifests)
            bad["V2_region_bound_ref"]["shots"][1]["shot_prompt_en"] += " extra"
            with self.assertRaises(ValueError):
                verify_single_variable_ablation(bad)

    def test_missing_local_region_evidence_refuses_silent_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            derived = materialize_region_assets("tang_gilt_silver_ewer", out_base_dir=tmp / "assets")
            # Pass empty available_region_ids -> Shot 2 becomes missing_visual_evidence
            plan = build_artifact_only_three_shot_plan(
                "银壶3个镜头，只介绍实物和舞马纹饰，不要历史复原",
                available_region_ids=set(),
            )
            with self.assertRaises(ValueError):
                build_single_variable_manifests(plan, derived, run_id="missing_ref_run", seed=42)

    def test_export_v5_experiment_bundle_local_writes_isolated_files_and_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            out_dir = export_v5_experiment_bundle(
                run_id="unit_bundle",
                out_dir=Path(tmpdir) / "unit_bundle",
                evidence_source="local",
            )
            for fname in (
                "shot_plan_v5.json",
                "run_snapshot.json",
                "V0_text_only_manifest.json",
                "V1_full_ref_all_manifest.json",
                "V2_region_bound_ref_manifest.json",
            ):
                p = out_dir / fname
                self.assertTrue(p.exists(), f"Missing expected output: {fname}")
                json.loads(p.read_text(encoding="utf-8"))

    def test_export_v5_neo4j_disconnect_raises_without_silent_fallback(self) -> None:
        bad_cfg = Neo4jConfig(
            http_url="http://127.0.0.1:19999",
            bolt_uri="bolt://127.0.0.1:19998",
            timeout_sec=1.0,
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            with Neo4jEvidenceStore(config=bad_cfg, prefer_bolt=False) as bad_store:
                with self.assertRaises(Neo4jConnectionError):
                    export_v5_experiment_bundle(
                        run_id="bad_neo4j_run",
                        out_dir=Path(tmpdir) / "bad_neo4j_run",
                        evidence_source="neo4j",
                        neo4j_store=bad_store,
                    )

    def test_t7_pipeline_dry_run_local_builds_execution_plan_and_frame_accounting(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            res = run_v5_pipeline(
                run_id="t7_local_dry",
                variant="V2_region_bound_ref",
                evidence_source="local",
                out_dir=Path(tmpdir) / "t7_local_dry",
                dry_run=True,
            )
            self.assertEqual(res["status"], "dry_run_ready")
            ep = res["execution_plan"]
            self.assertEqual(len(ep["variants"]), 1)
            fa = ep["variants"][0]["frame_accounting"]
            self.assertEqual(fa["total_expected_pixel_frames"], 243)
            self.assertEqual(fa["total_reference_prefix_pixel_frames"], 27)
            self.assertEqual(fa["total_effective_generated_pixel_frames"], 216)

    @unittest.skipUnless(_live_neo4j_available(), "Live local Neo4j instance not reachable on 127.0.0.1:7474")
    def test_t7_pipeline_dry_run_live_neo4j_drives_v2_region_binding_and_graph_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            run_dir = Path(tmpdir) / "t7_neo4j_dry"
            res = run_v5_pipeline(
                run_id="t7_neo4j_dry",
                variant="all",
                evidence_source="neo4j",
                out_dir=run_dir,
                dry_run=True,
            )
            self.assertEqual(res["status"], "dry_run_ready")
            self.assertEqual(res["evidence_source"], "neo4j")

            v2_manifest = json.loads((run_dir / "V2_region_bound_ref_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(v2_manifest["evidence_backend"], "neo4j")
            self.assertEqual(v2_manifest["shots"][0]["reference_region_id"], "ewer_full_clean")
            self.assertEqual(v2_manifest["shots"][1]["reference_region_id"], "ewer_belly_dancing_horse_crop")
            self.assertEqual(v2_manifest["shots"][2]["reference_region_id"], "ewer_full_clean")
            for shot in v2_manifest["shots"]:
                self.assertGreater(len(shot["evidence_graph_paths"]), 0)

            snapshot = json.loads((run_dir / "run_snapshot.json").read_text(encoding="utf-8"))
            self.assertEqual(snapshot["evidence_backend"], "neo4j")
            self.assertIsNotNone(snapshot["neo4j_import_stats"])

    def test_p0_engine_cli_flags_match_real_causvid_engine_in_both_ssh_and_local_modes(self) -> None:
        engine_src = ENGINE_SCRIPT_PATH.read_text(encoding="utf-8")
        defined_flags = set(re.findall(r'add_argument\(\s*"(--[a-z0-9-]+)"', engine_src))
        self.assertIn("--config-path", defined_flags)
        self.assertIn("--output-dir", defined_flags)
        self.assertIn("--runs", defined_flags)
        self.assertIn("--save-shot-clips", defined_flags)

        for server_profile in ("server3090-6", "local_gpu"):
            with tempfile.TemporaryDirectory() as tmpdir:
                run_dir = Path(tmpdir) / f"cli_check_{server_profile}"
                res = run_v5_pipeline(
                    run_id=f"cli_check_{server_profile}",
                    variant="all",
                    evidence_source="local",
                    server=server_profile,
                    out_dir=run_dir,
                    dry_run=True,
                )
                for vp in res["execution_plan"]["variants"]:
                    argv = vp["engine_argv"]
                    # Every flag token must exist in real causvid_multishot_engine.py source
                    used_flags = {tok for tok in argv if tok.startswith("--")}
                    self.assertTrue(
                        used_flags.issubset(defined_flags),
                        f"Unknown flags for {server_profile}/{vp['variant']}: {used_flags - defined_flags}",
                    )
                    ns = validate_engine_argv(argv)
                    self.assertEqual(ns.runs, [V5_ENGINE_RUN_GROUP])
                    self.assertTrue(ns.save_shot_clips)

                    # In local_gpu mode, every staged reference_image must be an existing absolute path
                    if server_profile == "local_gpu":
                        staged = json.loads(Path(vp["staged_manifest"]).read_text(encoding="utf-8"))
                        for shot in staged["shots"]:
                            if shot["reference_image"]:
                                p = Path(shot["reference_image"])
                                self.assertTrue(p.is_absolute(), f"Expected absolute path in local_gpu mode: {p}")
                                self.assertTrue(p.exists(), f"Staged local reference image missing: {p}")

    def test_p1_overwrite_protection_and_output_verification(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            run_dir = Path(tmpdir) / "no_overwrite_run"
            run_v5_pipeline(
                run_id="no_overwrite_run",
                variant="V2_region_bound_ref",
                evidence_source="local",
                out_dir=run_dir,
                dry_run=True,
            )
            with self.assertRaises(FileExistsError):
                run_v5_pipeline(
                    run_id="no_overwrite_run",
                    variant="V2_region_bound_ref",
                    evidence_source="local",
                    out_dir=run_dir,
                    dry_run=True,
                )

            # Empty video dir must be rejected by verify_variant_outputs
            empty_vid_dir = Path(tmpdir) / "empty_vid"
            empty_vid_dir.mkdir()
            with self.assertRaises(RuntimeError):
                verify_variant_outputs(empty_vid_dir)

            # Populated video dir with MP4, 3 shot clips, and sheet passes
            (empty_vid_dir / f"{V5_ENGINE_RUN_GROUP}.mp4").write_bytes(b"fake-mp4")
            clips_dir = empty_vid_dir / f"{V5_ENGINE_RUN_GROUP}_shots"
            clips_dir.mkdir()
            for i in range(1, 4):
                (clips_dir / f"shot_{i:02d}.mp4").write_bytes(b"fake-clip")
            (empty_vid_dir / f"{V5_ENGINE_RUN_GROUP}_sheet.jpg").write_bytes(b"fake-jpg")
            info = verify_variant_outputs(empty_vid_dir, expected_shots=3, require_contact_sheet=True)
            self.assertEqual(info["shot_clip_count"], 3)

    def test_p1_deterministic_region_selection_filters_unverified_and_wrong_view(self) -> None:
        candidates = [
            {"region_id": "a_unverified_crop", "view_type": "motif_detail_closeup", "human_verified": False},
            {"region_id": "b_full_view", "view_type": "full_artifact", "human_verified": True, "derived_sha256": "abc"},
            {
                "region_id": "z_verified_crop",
                "view_type": "motif_detail_closeup",
                "human_verified": True,
                "derived_sha256": "def",
                "source_id": "sxhm_ewer",
            },
        ]
        # Shuffled order must still deterministically pick verified closeup for local shot
        best, _ = select_best_region(candidates, requires_local_region_evidence=True)
        self.assertIsNotNone(best)
        self.assertEqual(best["region_id"], "z_verified_crop")

        # Full-only candidate list must be rejected when local closeup is required
        none_reg, reason = select_best_region([candidates[1]], requires_local_region_evidence=True)
        self.assertIsNone(none_reg)
        self.assertIn("only_full_artifact", reason)

        # Unverified-only list must be rejected
        none_unv, reason2 = select_best_region([candidates[0]], requires_local_region_evidence=False)
        self.assertIsNone(none_unv)
        self.assertIn("no_human_verified", reason2)

    def test_p1_generalized_v5_pipeline_supports_all_three_core_artifacts(self) -> None:
        expected_shot2_regions = {
            "tang_gilt_silver_ewer": "ewer_belly_dancing_horse_crop",
            "tang_sancai_camel_musicians": "camel_musicians_platform_crop",
            "qin_kneeling_archer": "archer_armor_pigment_shoe_crop",
        }
        for aid, shot2_reg in expected_shot2_regions.items():
            with tempfile.TemporaryDirectory() as tmpdir:
                res = run_v5_pipeline(
                    run_id=f"gen_{aid}",
                    artifact_id=aid,
                    variant="all",
                    evidence_source="local",
                    out_dir=Path(tmpdir) / aid,
                    dry_run=True,
                )
                self.assertEqual(res["status"], "dry_run_ready")
                v2 = [v for v in res["execution_plan"]["variants"] if v["variant"] == "V2_region_bound_ref"][0]
                self.assertEqual(v2["frame_accounting"]["per_shot"][1]["reference_region_id"], shot2_reg)
                self.assertEqual(v2["frame_accounting"]["total_expected_pixel_frames"], 243)


if __name__ == "__main__":
    unittest.main()
