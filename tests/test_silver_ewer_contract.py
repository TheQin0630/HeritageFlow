#!/usr/bin/env python3
"""Offline contract tests for T2: EvidenceBundle & silver ewer 3-shot artifact-only ShotPlan."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.kb.evidence import EvidenceBundle
from src.planner.shot_plan import (
    ENGINE_PRIVATE_FIELDS,
    PlanningConstraints,
    build_artifact_only_three_shot_plan,
    parse_planning_constraints,
)


class TestSilverEwerV5Contract(unittest.TestCase):
    def test_three_shot_artifact_only_request_is_strictly_honored(self) -> None:
        req = "请为唐代鎏金舞马衔杯纹银壶生成3个镜头，只介绍实物和舞马纹饰，不要历史复原"
        constraints = parse_planning_constraints(req)
        self.assertEqual(constraints.num_shots, 3)
        self.assertFalse(constraints.allow_historical_reconstruction)

        # Without registered local region evidence, Shot 2 must report missing_visual_evidence explicitly.
        plan = build_artifact_only_three_shot_plan(req)
        self.assertEqual(plan.artifact_id, "tang_gilt_silver_ewer")
        self.assertEqual(len(plan.shots), 3)
        self.assertEqual(
            [s.shot_role for s in plan.shots],
            ["artifact_overview", "motif_detail_closeup", "artifact_holistic_recap"],
        )

        # Ensure no engine-private fields leak into the semantic ShotPlan representation.
        plan_dict = plan.to_dict()
        for shot_d in plan_dict["shots"]:
            self.assertEqual(ENGINE_PRIVATE_FIELDS.intersection(shot_d.keys()), set())
            self.assertNotEqual(shot_d["evidence_boundary"], "speculative_reconstruction")
            self.assertTrue(shot_d["narration_zh"])
            self.assertGreater(shot_d["duration_sec"], 0)
            self.assertTrue(shot_d["verification_checks"])

        # Shot 2 requires local region crop and must NOT silently pretend to be ready.
        self.assertEqual(plan.shots[1].evidence_status, "missing_visual_evidence")
        self.assertIsNotNone(plan.shots[1].missing_evidence_reason)
        self.assertEqual(len(plan.unresolved_requirements), 1)

        # Once the annotated region is registered, all 3 shots become ready.
        plan_ready = build_artifact_only_three_shot_plan(
            req, available_region_ids={"ewer_full_clean", "ewer_belly_dancing_horse_crop"}
        )
        self.assertTrue(all(s.evidence_status == "ready" for s in plan_ready.shots))
        self.assertEqual(plan_ready.unresolved_requirements, [])

    def test_unsupported_shot_count_or_reconstruction_raises_explicitly(self) -> None:
        with self.assertRaises(ValueError):
            build_artifact_only_three_shot_plan(
                "银壶5个镜头",
                constraints=PlanningConstraints(num_shots=5, allow_historical_reconstruction=False),
            )
        with self.assertRaises(ValueError):
            build_artifact_only_three_shot_plan(
                "银壶3个镜头带宫廷复原",
                constraints=PlanningConstraints(num_shots=3, allow_historical_reconstruction=True),
            )

    def test_evidence_bundle_rejects_invalid_source_and_boundary(self) -> None:
        eb = EvidenceBundle(
            artifact_id="tang_gilt_silver_ewer",
            claim_id="c1",
            claim_text_zh="测试声明",
            source_id="NON_EXISTENT",
            evidence_boundary="made_up_boundary",
        )
        errs = eb.validate(valid_source_ids={"sxhm_ewer"})
        self.assertGreaterEqual(len(errs), 2)


if __name__ == "__main__":
    unittest.main()
