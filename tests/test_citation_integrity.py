#!/usr/bin/env python3
"""Regression tests for T1: citation integrity & honest plan audit semantics."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.evaluation import evaluator
from src.planner.planner import compile_raw_shots


def _sample_artifact() -> dict:
    return {
        "artifact_id": "tang_gilt_silver_ewer",
        "name_zh": "鎏金舞马衔杯纹银壶",
        "name_en": "Gilt Silver Ewer with Dancing Horse Holding a Cup",
        "dynasty": "唐代（盛唐）",
        "museum": "陕西历史博物馆",
        "category": "金银器 / 酒器",
        "category_norm": "金银器",
        "visual_prompt_en": "Tang Dynasty gilt silver flask-shaped ewer with a gilded dancing horse relief.",
        "negative_constraints": ["禁止全金化"],
        "sources": [
            {"source_id": "sxhm_ewer", "title": "馆藏档案"},
            {"source_id": "hejiacun_report", "title": "何家村简报"},
        ],
    }


class TestCitationIntegrity(unittest.TestCase):
    def test_missing_and_invalid_citations_are_never_backfilled(self) -> None:
        artifact = _sample_artifact()
        raw_shots = [
            {
                "shot_role": "artifact_overview",
                "scene_summary_zh": "缺少引用来源的镜头",
                "key_entities": ["gilt_silver_ewer"],
                "primary_motion": "slow dolly-in",
            },
            {
                "shot_role": "motif_detail",
                "scene_summary_zh": "传入不存在的来源ID",
                "key_entities": ["gilt_silver_ewer"],
                "primary_motion": "macro inspection",
                "evidence_source_ids": ["DOES_NOT_EXIST"],
            },
            {
                "shot_role": "mixed_citation",
                "scene_summary_zh": "混合合法与非法来源ID",
                "key_entities": ["gilt_silver_ewer"],
                "primary_motion": "steady orbit",
                "evidence_source_ids": ["sxhm_ewer", "FAKE_ID", "sxhm_ewer"],
            },
            {
                "shot_role": "valid_citation",
                "scene_summary_zh": "全部合法来源ID",
                "key_entities": ["gilt_silver_ewer"],
                "primary_motion": "slow pull-back",
                "evidence_source_ids": ["sxhm_ewer", "hejiacun_report"],
            },
        ]

        compiled = compile_raw_shots(artifact, raw_shots, spec=None)
        self.assertEqual(len(compiled), 4)

        # 1. Missing citation
        self.assertEqual(compiled[0]["evidence_source_ids"], [])
        self.assertEqual(compiled[0]["raw_evidence_source_ids"], [])
        self.assertEqual(compiled[0]["invalid_evidence_source_ids"], [])
        self.assertEqual(compiled[0]["citation_status"], "missing")
        self.assertIsNotNone(compiled[0]["citation_issue"])

        # 2. Invalid citation
        self.assertEqual(compiled[1]["evidence_source_ids"], [])
        self.assertEqual(compiled[1]["raw_evidence_source_ids"], ["DOES_NOT_EXIST"])
        self.assertEqual(compiled[1]["invalid_evidence_source_ids"], ["DOES_NOT_EXIST"])
        self.assertEqual(compiled[1]["citation_status"], "invalid")
        self.assertIn("DOES_NOT_EXIST", compiled[1]["citation_issue"])

        # 3. Partial citation
        self.assertEqual(compiled[2]["evidence_source_ids"], ["sxhm_ewer"])
        self.assertEqual(compiled[2]["invalid_evidence_source_ids"], ["FAKE_ID"])
        self.assertEqual(compiled[2]["citation_status"], "partial")

        # 4. Valid citation
        self.assertEqual(compiled[3]["evidence_source_ids"], ["sxhm_ewer", "hejiacun_report"])
        self.assertEqual(compiled[3]["invalid_evidence_source_ids"], [])
        self.assertEqual(compiled[3]["citation_status"], "resolved")
        self.assertIsNone(compiled[3]["citation_issue"])

    def test_evaluator_flags_invalid_source_and_does_not_claim_semantic_fact_verification(self) -> None:
        fake_comparison = {
            "artifact_id": "tang_gilt_silver_ewer",
            "no_rag": {
                "shots": [
                    {"shot_prompt_en": "A silver pot in museum light.", "verified_source_ids": []},
                ]
            },
            "rag": {
                "sources": [{"source_id": "sxhm_ewer", "title": "馆藏档案"}],
                "fact_vs_inference": {
                    "verified_facts": ["出土于何家村"],
                    "reasonable_dramatization": ["镜头缓慢推进"],
                },
                "audit_negative_tags_en": "modern kettle, brass body",
                "shots": [
                    {"shot_prompt_en": "Tang silver ewer overview.", "evidence_source_ids": ["sxhm_ewer"]},
                    {"shot_prompt_en": "Dancing horse relief close-up.", "evidence_source_ids": ["DOES_NOT_EXIST"]},
                ],
            },
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            comp_dir = Path(tmpdir)
            (comp_dir / "tang_gilt_silver_ewer_plan_comparison.json").write_text(
                json.dumps(fake_comparison, ensure_ascii=False), encoding="utf-8"
            )
            with mock.patch.object(evaluator, "PLAN_COMPARISONS_DIR", comp_dir):
                rows = evaluator.audit_plan_comparisons()
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["rag_resolved_citation_field_rate"], 0.5)
        self.assertEqual(row["rag_unresolved_or_invalid_shots"], 1)
        self.assertFalse(row["semantic_fact_verified"])


if __name__ == "__main__":
    unittest.main()
