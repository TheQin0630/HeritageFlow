#!/usr/bin/env python3
"""Controlled benchmark comparing Flat Text RAG vs Neo4j Graph-Constrained Retrieval on 30 frozen queries."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.kb.neo4j_store import Neo4jEvidenceStore
from src.kb.retriever import ArtifactHybridRetriever
from src.paths import EVAL_DIR, OUTPUTS_DIR
from src.planner.shot_plan import select_best_region

BENCH_PATH = EVAL_DIR / "v5_graph_retrieval_eval_30.json"

FLAT_DEFAULT_FULL_REGION: dict[str, str] = {
    "tang_gilt_silver_ewer": "ewer_full_clean",
    "tang_sancai_camel_musicians": "camel_full_clean",
    "qin_kneeling_archer": "archer_back_full",
}

ARTIFACT_NAMES_ZH: dict[str, str] = {
    "tang_gilt_silver_ewer": "唐代鎏金舞马衔杯纹银壶",
    "tang_sancai_camel_musicians": "唐三彩载乐骆驼俑",
    "qin_kneeling_archer": "秦始皇陵跪射武士俑",
}


def run_graph_vs_flat_benchmark(bench_path: Path = BENCH_PATH) -> dict[str, Any]:
    doc = json.loads(bench_path.read_text(encoding="utf-8"))
    queries = doc["queries"]

    retriever = ArtifactHybridRetriever()
    flat_rows: list[dict[str, Any]] = []
    graph_rows: list[dict[str, Any]] = []

    with Neo4jEvidenceStore() as store:
        # Ensure all 3 artifacts' claims and regions are synced idempotently
        store.import_silver_ewer_subgraph()
        store.import_multimodal_part_claims()
        store.import_artifact_v5_regions("tang_sancai_camel_musicians")
        store.import_artifact_v5_regions("qin_kneeling_archer")

        for item in queries:
            aid = item["artifact_id"]
            expect_missing = bool(item["expect_missing"])
            acceptable = set(item["acceptable_regions"])
            requires_local = bool(item["requires_local"])

            # 1. Flat Text RAG baseline (given the same artifact context so comparison is strictly fair):
            # retrieves artifact-level text chunks and only knows the artifact's default full-body image.
            flat_q = f"{ARTIFACT_NAMES_ZH[aid]} {item['query']}"
            pack = retriever.get_knowledge_pack(query=flat_q, top_k=3, mode="hybrid")
            flat_matched_aid = (pack.get("primary_artifact") or {}).get("artifact_id") if pack.get("matched") else None
            flat_region = FLAT_DEFAULT_FULL_REGION.get(flat_matched_aid) if flat_matched_aid else None
            flat_rejected = not bool(pack.get("matched"))
            chunks = pack.get("evidence_chunks") or []
            flat_has_source = bool(chunks and any(c.get("source_ids") or c.get("source_id") for c in chunks))
            flat_rows.append(
                {
                    "qid": item["qid"],
                    "category": item["category"],
                    "expect_missing": expect_missing,
                    "region": flat_region,
                    "region_correct": (not expect_missing) and (flat_region in acceptable),
                    "source_matched": (not expect_missing) and flat_has_source and (flat_matched_aid == aid),
                    "rejected": flat_rejected,
                }
            )

            # 2. Neo4j Graph-Constrained Retrieval
            qres = store.query_evidence_for_target(aid, item["target_query"])
            chosen_reg, sel_reason = select_best_region(
                qres.get("regions") or [],
                requires_local_region_evidence=requires_local,
            )
            g_region = chosen_reg["region_id"] if chosen_reg else None
            g_rejected = (not qres.get("found")) or (chosen_reg is None)
            g_has_source = bool(qres.get("claims") and any(c.get("source_id") for c in qres["claims"]))
            graph_rows.append(
                {
                    "qid": item["qid"],
                    "category": item["category"],
                    "expect_missing": expect_missing,
                    "region": g_region,
                    "selection_reason": sel_reason,
                    "region_correct": (not expect_missing) and (g_region in acceptable),
                    "source_matched": (not expect_missing) and g_has_source,
                    "rejected": g_rejected,
                }
            )

    def _summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
        normal = [r for r in rows if not r["expect_missing"]]
        missing = [r for r in rows if r["expect_missing"]]
        return {
            "total_queries": len(rows),
            "answerable_queries": len(normal),
            "missing_evidence_queries": len(missing),
            "region_top1_acc": round(sum(1 for r in normal if r["region_correct"]) / len(normal), 4),
            "region_top1_hits": sum(1 for r in normal if r["region_correct"]),
            "source_match_rate": round(sum(1 for r in normal if r["source_matched"]) / len(normal), 4),
            "missing_evidence_rejection_rate": round(sum(1 for r in missing if r["rejected"]) / len(missing), 4),
            "missing_evidence_rejections": sum(1 for r in missing if r["rejected"]),
            "false_rejection_rate": round(sum(1 for r in normal if r["rejected"]) / len(normal), 4),
            "false_rejections": sum(1 for r in normal if r["rejected"]),
        }

    report = {
        "schema_version": "v5_graph_vs_flat_report_1",
        "benchmark_path": str(bench_path),
        "flat_text_rag": _summarize(flat_rows),
        "neo4j_graph_constrained": _summarize(graph_rows),
        "details": {"flat": flat_rows, "graph": graph_rows},
    }
    out_path = OUTPUTS_DIR / "v5_graph_vs_flat_benchmark.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> None:
    rep = run_graph_vs_flat_benchmark()
    print(json.dumps({"flat_text_rag": rep["flat_text_rag"], "neo4j_graph_constrained": rep["neo4j_graph_constrained"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
