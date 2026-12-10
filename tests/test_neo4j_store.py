#!/usr/bin/env python3
"""Integration & contract tests for T5 (Neo4j silver ewer subgraph) and T6 (Neo4j-backed shot selection)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.kb.neo4j_store import Neo4jConfig, Neo4jConnectionError, Neo4jEvidenceStore
from src.planner.shot_plan import ENGINE_PRIVATE_FIELDS, build_silver_ewer_plan_from_neo4j


def _live_neo4j_available() -> bool:
    try:
        with Neo4jEvidenceStore() as store:
            return store.ping()
    except Neo4jConnectionError:
        return False


class TestNeo4jErrorHandling(unittest.TestCase):
    def test_disconnected_neo4j_raises_explicit_error_without_silent_fallback(self) -> None:
        bad_cfg = Neo4jConfig(
            http_url="http://127.0.0.1:19999",
            bolt_uri="bolt://127.0.0.1:19998",
            timeout_sec=1.0,
        )
        with Neo4jEvidenceStore(config=bad_cfg, prefer_bolt=False) as store:
            with self.assertRaises(Neo4jConnectionError):
                store.query_evidence_for_target("tang_gilt_silver_ewer", "舞马纹饰")
            with self.assertRaises(Neo4jConnectionError):
                build_silver_ewer_plan_from_neo4j(
                    "银壶3个镜头，只介绍实物和舞马纹饰，不要历史复原",
                    store=store,
                )


class TestNeo4jLiveSilverEwerClosedLoop(unittest.TestCase):
    @unittest.skipUnless(_live_neo4j_available(), "Live local Neo4j instance not reachable on 127.0.0.1:7474")
    def test_idempotent_import_multihop_query_and_t6_shot_selection(self) -> None:
        with Neo4jEvidenceStore() as store:
            stats1 = store.import_silver_ewer_subgraph()
            stats2 = store.import_silver_ewer_subgraph()
            self.assertEqual(stats1, stats2, "Repeated MERGE import must be strictly idempotent")
            self.assertEqual(stats1["artifacts"], 1)
            self.assertEqual(stats1["regions"], 2)
            self.assertGreaterEqual(stats1["claims"], 4)

            # Query "舞马纹饰" -> must return annotated dancing horse crop + source path
            q_horse = store.query_evidence_for_target("tang_gilt_silver_ewer", "舞马纹饰")
            self.assertTrue(q_horse["found"])
            self.assertEqual(q_horse["evidence_status"], "ready")
            self.assertEqual(q_horse["regions"][0]["region_id"], "ewer_belly_dancing_horse_crop")
            self.assertTrue(any("DEPICTED_IN-> Region:ewer_belly_dancing_horse_crop" in p.replace("-[", "").replace("]", "") or "ewer_belly_dancing_horse_crop" in p for p in q_horse["evidence_paths"]))
            self.assertTrue(any("sxhm_ewer" in p for p in q_horse["evidence_paths"]))

            # Unknown part/motif -> must return explicit missing_evidence (never full-body fallback)
            q_unknown = store.query_evidence_for_target("tang_gilt_silver_ewer", "凤鸟纹饰")
            self.assertFalse(q_unknown["found"])
            self.assertEqual(q_unknown["evidence_status"], "missing_evidence")
            self.assertEqual(q_unknown["regions"], [])
            self.assertIsNotNone(q_unknown["missing_evidence_reason"])

            # T6: Build 3-shot plan from Neo4j and verify explainable per-shot region binding
            plan = build_silver_ewer_plan_from_neo4j(
                "请为唐代鎏金舞马衔杯纹银壶生成3个镜头，只介绍实物和舞马纹饰，不要历史复原",
                store=store,
            )
            self.assertEqual(len(plan.shots), 3)
            self.assertEqual(plan.shots[0].target_region_id, "ewer_full_clean")
            self.assertEqual(plan.shots[1].target_region_id, "ewer_belly_dancing_horse_crop")
            self.assertEqual(plan.shots[2].target_region_id, "ewer_full_clean")
            self.assertTrue(all(s.evidence_status == "ready" for s in plan.shots))
            for shot_d in plan.to_dict()["shots"]:
                self.assertEqual(ENGINE_PRIVATE_FIELDS.intersection(shot_d.keys()), set())


if __name__ == "__main__":
    unittest.main()
