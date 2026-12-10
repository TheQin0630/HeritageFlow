#!/usr/bin/env python3
"""Unit tests for T4: V5 CausVid single-variable adapter."""

from __future__ import annotations

import copy
import json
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
from src.engine.run_v5_pipeline import run_v5_pipeline
from src.kb.neo4j_store import Neo4jConfig, Neo4jConnectionError, Neo4jEvidenceStore
from src.kb.region_evidence import list_registered_region_ids, materialize_region_assets
from src.planner.shot_plan import build_artifact_only_three_shot_plan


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


if __name__ == "__main__":
    unittest.main()
