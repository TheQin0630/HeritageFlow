#!/usr/bin/env python3
"""Unit tests for T3: region evidence annotation validation & traceable derivation."""

from __future__ import annotations

import copy
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.kb.region_evidence import (
    list_registered_region_ids,
    load_region_registry,
    materialize_region_assets,
    validate_region_registry,
)
from src.planner.shot_plan import build_artifact_only_three_shot_plan


class TestRegionEvidence(unittest.TestCase):
    def test_silver_ewer_registry_is_valid_and_satisfies_v5_three_shot_contract(self) -> None:
        reg = load_region_registry("tang_gilt_silver_ewer")
        errs = validate_region_registry(reg, verify_hashes=True)
        self.assertEqual(errs, [], f"Unexpected registry errors: {errs}")

        region_ids = list_registered_region_ids("tang_gilt_silver_ewer")
        self.assertIn("ewer_full_clean", region_ids)
        self.assertIn("ewer_belly_dancing_horse_crop", region_ids)

        plan = build_artifact_only_three_shot_plan(
            "银壶3个镜头，只介绍实物和舞马纹饰，不要历史复原",
            available_region_ids=region_ids,
        )
        self.assertTrue(all(s.evidence_status == "ready" for s in plan.shots))
        self.assertEqual(plan.unresolved_requirements, [])

    def test_out_of_bounds_bbox_and_low_resolution_crop_are_rejected(self) -> None:
        reg = load_region_registry("tang_gilt_silver_ewer")

        bad_bbox = copy.deepcopy(reg)
        bad_bbox["regions"][1]["bbox_norm"] = [0.2, 0.5, 1.2, 0.8]
        errs_bbox = validate_region_registry(bad_bbox, verify_hashes=False)
        self.assertTrue(any("out of bounds" in e for e in errs_bbox))

        low_res = copy.deepcopy(reg)
        low_res["regions"][1]["bbox_norm"] = [0.40, 0.50, 0.45, 0.52]
        errs_res = validate_region_registry(low_res, verify_hashes=False)
        self.assertTrue(any("below minimum" in e for e in errs_res))

    def test_materialize_region_assets_creates_traceable_jpegs_without_touching_sources(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            out_base = Path(tmpdir)
            manifest = materialize_region_assets("tang_gilt_silver_ewer", out_base_dir=out_base)
            self.assertEqual(len(manifest["regions"]), 2)
            for item in manifest["regions"]:
                p = Path(item["derived_path"])
                self.assertTrue(p.exists())
                # Genuine JPEG SOI marker FF D8
                self.assertEqual(p.read_bytes()[:2], b"\xff\xd8")
                self.assertEqual(item["target_size_wh"], [832, 480])
                self.assertTrue(item["source_sha256"])
                self.assertTrue(item["derived_sha256"])
            self.assertTrue((out_base / "tang_gilt_silver_ewer" / "derived_manifest.json").exists())


if __name__ == "__main__":
    unittest.main()
