#!/usr/bin/env python3
"""Unit tests for T9 (human video audit protocol) and T10 (VLM-assisted audit calibration)."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.evaluation.video_audit import (
    ShotAssessment,
    build_vlm_audit_prompt,
    compare_vlm_against_human,
    load_assessments,
    parse_vlm_audit_response,
    run_vlm_audit_for_image,
    summarize_human_assessments,
)
from src.paths import VIDEOS_DIR


class TestVideoAudit(unittest.TestCase):
    def test_silver_ewer_v5_human_audit_loads_and_shows_monotonic_gain_with_honest_limits(self) -> None:
        audit_path = VIDEOS_DIR / "silver_ewer_v5_single_var_20261210" / "human_video_audit.json"
        assessments = load_assessments(audit_path)
        self.assertEqual(len(assessments), 9)

        summary = summarize_human_assessments(assessments)
        self.assertLess(summary["V0_text_only"]["strict_pass_rate"], summary["V1_full_ref_all"]["strict_pass_rate"])
        self.assertLess(summary["V1_full_ref_all"]["strict_pass_rate"], summary["V2_region_bound_ref"]["strict_pass_rate"])
        # V2 must honestly keep its partial degradation tags (tiny cup attenuation on 1.3B)
        self.assertIn("tiny_cup_detail_attenuation_1.3b", summary["V2_region_bound_ref"]["failure_tags"])

    def test_timestamp_inside_reference_prefix_is_rejected(self) -> None:
        bad = ShotAssessment(
            experiment_group="V2_region_bound_ref",
            shot_id=1,
            shot_role="artifact_overview",
            target_part_or_motif="full_leather_pouch_body_and_handle",
            shot_start_sec=0.0,
            sampled_timestamps_sec=[0.0, 1.0],
            human_verdicts={
                "shape_material_fidelity": "pass",
                "motif_recognizability": "pass",
                "cross_shot_identity": "pass",
                "motion_naturalness": "pass",
                "narration_visual_alignment": "pass",
            },
            human_notes_zh="bad timestamp test",
        )
        errs = bad.validate()
        self.assertTrue(any("reference prefix" in e for e in errs))

    def test_vlm_parser_allows_uncertain_and_coerces_unknown_labels(self) -> None:
        prompt = build_vlm_audit_prompt("motif_detail_closeup", "gilt_dancing_horse_cup_relief", "舞马衔杯", ["是否可见舞马"])
        self.assertIn("uncertain", prompt)
        raw = """```json
        {
          "verdicts": {
            "shape_material_fidelity": "pass",
            "motif_recognizability": "uncertain",
            "cross_shot_identity": "pass",
            "motion_naturalness": "maybe",
            "narration_visual_alignment": "pass"
          },
          "rationale_zh": "小酒杯细节模糊，标记为不确定。"
        }
        ```"""
        parsed = parse_vlm_audit_response(raw)
        self.assertEqual(parsed["verdicts"]["motif_recognizability"], "uncertain")
        self.assertEqual(parsed["verdicts"]["motion_naturalness"], "uncertain")
        self.assertEqual(len(parsed["coerced_fields"]), 1)

    def test_compare_vlm_against_human_tracks_false_pass_and_false_fail(self) -> None:
        sa = ShotAssessment(
            experiment_group="V1_full_ref_all",
            shot_id=2,
            shot_role="motif_detail_closeup",
            target_part_or_motif="gilt_dancing_horse_cup_relief",
            shot_start_sec=5.0625,
            sampled_timestamps_sec=[6.0, 7.0],
            human_verdicts={
                "shape_material_fidelity": "fail",
                "motif_recognizability": "fail",
                "cross_shot_identity": "pass",
                "motion_naturalness": "partial",
                "narration_visual_alignment": "fail",
            },
            human_notes_zh="巨马畸变",
            vlm_verdicts={
                "shape_material_fidelity": "pass",   # false_pass!
                "motif_recognizability": "uncertain",
                "cross_shot_identity": "fail",       # false_fail!
                "motion_naturalness": "partial",
                "narration_visual_alignment": "fail",
            },
        )
        cmp = compare_vlm_against_human([sa])
        self.assertEqual(cmp["compared_items"], 5)
        self.assertEqual(cmp["exact_match"], 2)
        self.assertEqual(cmp["vlm_uncertain_count"], 1)
        self.assertEqual(len(cmp["false_pass_cases"]), 1)
        self.assertEqual(len(cmp["false_fail_cases"]), 1)

    def test_vlm_call_without_api_key_raises_instead_of_fabricating(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                run_vlm_audit_for_image(Path("/tmp/nonexistent.jpg"), "test")


if __name__ == "__main__":
    unittest.main()
