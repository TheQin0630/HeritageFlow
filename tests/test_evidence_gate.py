import unittest

from src.evaluation.av_alignment import evaluate_av_evidence_alignment
from src.kb.evidence_gate import (
    gate_asset_for_purpose,
    select_shot_evidence_region,
)
from src.planner.film_narrative_planner import (
    _collect_evidence_packet,
    _select_primary_authentic_image,
    plan_documentary_film,
    solve_camera_trajectory,
)


class EvidenceGateAndAlignmentTests(unittest.TestCase):
    def test_hard_relation_gate_blocks_misuse(self):
        ok, _ = gate_asset_for_purpose("same_artifact_visible", "primary_subject")
        self.assertTrue(ok)
        ok, _ = gate_asset_for_purpose("same_category_motion_only", "primary_subject")
        self.assertFalse(ok)
        ok, _ = gate_asset_for_purpose("same_category_motion_only", "motion_reference")
        self.assertTrue(ok)
        ok, _ = gate_asset_for_purpose("same_site_context_only", "verification")
        self.assertFalse(ok)
        ok, _ = gate_asset_for_purpose("same_site_context_only", "context_shot")
        self.assertTrue(ok)
        ok, _ = gate_asset_for_purpose("timbre_or_bgm_reference", "original_artifact_sound")
        self.assertFalse(ok)
        ok, _ = gate_asset_for_purpose("timbre_or_bgm_reference", "timbre_demo")
        self.assertTrue(ok)

    def test_kneeling_archer_shoe_tread_switches_to_back_view(self):
        packet = _collect_evidence_packet("qin_kneeling_archer")
        primary = _select_primary_authentic_image("qin_kneeling_archer")

        # Baseline A (single_primary): stuck on front photo -> detects view mismatch
        res_a = select_shot_evidence_region(
            artifact_id="qin_kneeling_archer",
            shot_role="motif_narrative",
            focus_key="center_motif",
            narration_zh="再往下看，右脚鞋底还刻出了细密的针脚。",
            evidence_facts=["鞋底清晰可见的针脚与防滑纹路"],
            regions=packet["regions"],
            assets_by_id=packet["assets_by_id"],
            primary_image=primary,
            evidence_mode="single_primary",
        )
        self.assertTrue(res_a["grounding_trace"]["view_mismatch"])
        self.assertFalse(res_a["grounding_trace"]["gate_passed"])

        # Upgraded B/C (region_grounded): switches to back view & shoe region
        res_b = select_shot_evidence_region(
            artifact_id="qin_kneeling_archer",
            shot_role="motif_narrative",
            focus_key="center_motif",
            narration_zh="再往下看，右脚鞋底还刻出了细密的针脚。",
            evidence_facts=["鞋底清晰可见的针脚与防滑纹路"],
            regions=packet["regions"],
            assets_by_id=packet["assets_by_id"],
            primary_image=primary,
            evidence_mode="region_grounded",
        )
        self.assertEqual(res_b["resolved_region_id"], "archer_armor_pigment_shoe_crop")
        self.assertIn("authentic_02_wikimedia_commons.jpg", res_b["image_rel_path"])
        self.assertFalse(res_b["grounding_trace"]["view_mismatch"])
        self.assertTrue(res_b["grounding_trace"]["gate_passed"])
        self.assertTrue(res_b["grounding_trace"]["switched_from_primary"])

    def test_ultrawide_handscroll_uses_right_to_left_pan(self):
        start, end = solve_camera_trajectory(
            13898, 1200, [0.0, 0.0, 1.0, 1.0], scale="full", motion="push_in"
        )
        # Viewport width should be ~16:9 of scroll height (~2090px), not 13898px
        self.assertLess(start[2], 2500.0)
        # Traditional handscroll opens right -> left
        self.assertGreater(start[0], end[0])

    def test_av_alignment_metrics_distinguish_single_primary_vs_grounded(self):
        plan_a = plan_documentary_film(
            "qin_kneeling_archer", planner_mode="offline", evidence_mode="single_primary"
        )
        plan_b = plan_documentary_film(
            "qin_kneeling_archer", planner_mode="offline", evidence_mode="region_grounded"
        )
        # Inject a shoe-tread narration line into shot 3 of both plans to test controlled contrast
        plan_a["shots"][2]["line"] = "细看右脚鞋底，刻画着细密的针脚。"
        plan_a["shots"][2]["grounding_trace"]["view_mismatch"] = True
        plan_a["shots"][2]["grounding_trace"]["gate_passed"] = False

        plan_b["shots"][2]["line"] = "细看右脚鞋底，刻画着细密的针脚。"
        plan_b["shots"][2]["grounding_trace"]["view_mismatch"] = False
        plan_b["shots"][2]["grounding_trace"]["gate_passed"] = True

        sub_meta = {
            "cues": [
                {"index": 1, "shot_id": 1, "start_sec": 0.4, "end_sec": 4.2, "text": "秦代跪射武士俑"},
                {"index": 2, "shot_id": 2, "start_sec": 5.3, "end_sec": 8.5, "text": "泥质灰陶方形札甲"},
                {"index": 3, "shot_id": 3, "start_sec": 9.4, "end_sec": 14.5, "text": "细看右脚鞋底刻画着细密的针脚"},
                {"index": 4, "shot_id": 4, "start_sec": 15.3, "end_sec": 19.2, "text": "定格秦代军阵气象"},
            ]
        }
        m_a = evaluate_av_evidence_alignment(plan_a, sub_meta)
        m_b = evaluate_av_evidence_alignment(plan_b, sub_meta)

        self.assertEqual(m_a["wrong_view_or_object_count"], 1)
        self.assertLess(m_a["evidence_coverage_ratio"], 1.0)
        self.assertEqual(m_b["wrong_view_or_object_count"], 0)
        self.assertEqual(m_b["evidence_coverage_ratio"], 1.0)


if __name__ == "__main__":
    unittest.main()
