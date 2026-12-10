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
from src.kb.region_evidence import list_registered_region_ids, materialize_region_assets
from src.planner.shot_plan import build_artifact_only_three_shot_plan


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

    def test_export_v5_experiment_bundle_writes_isolated_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            out_dir = export_v5_experiment_bundle(run_id="unit_bundle", out_dir=Path(tmpdir) / "unit_bundle")
            for fname in (
                "shot_plan_v5.json",
                "V0_text_only_manifest.json",
                "V1_full_ref_all_manifest.json",
                "V2_region_bound_ref_manifest.json",
            ):
                p = out_dir / fname
                self.assertTrue(p.exists())
                json.loads(p.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
