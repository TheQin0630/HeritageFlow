#!/usr/bin/env python3
"""Automatic evaluation suite for HeritageFlow retrieval & V3 narrative plan comparisons."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.kb.retriever import ArtifactHybridRetriever
from src.paths import ARTIFACTS_DIR, EVAL_QUERIES_PATH, OUT_OF_KB_EVAL_QUERIES_PATH, PLAN_COMPARISONS_DIR
from src.planner.planner import strip_negations


def evaluate_retrieval(
    backend: str = "tfidf",
    top_k: int = 5,
    include_extended: bool = False,
    queries_path: Path | None = None,
) -> dict:
    q_path = queries_path or EVAL_QUERIES_PATH
    queries = json.loads(q_path.read_text(encoding="utf-8"))
    retriever = ArtifactHybridRetriever(embedding_backend=backend, include_extended=include_extended)

    modes = ["bm25", "dense", "hybrid"]
    summary: dict[str, dict] = {}

    for mode in modes:
        r1 = 0
        r3 = 0
        aspect_hit3 = 0
        mrr_sum = 0.0
        misses = []

        for item in queries:
            hits = retriever.search(item["query"], top_k=top_k, mode=mode)
            hit_aids = [h["artifact_id"] for h in hits]
            expected_aid = item["expected_artifact_id"]
            expected_aspect = item["expected_aspect"]

            if hit_aids and hit_aids[0] == expected_aid:
                r1 += 1
            if expected_aid in hit_aids[:3]:
                r3 += 1
            else:
                misses.append({"qid": item["qid"], "expected": expected_aid, "got": hit_aids[:3]})

            if any(
                h["artifact_id"] == expected_aid and h["chunk_type"].startswith(expected_aspect)
                for h in hits[:3]
            ):
                aspect_hit3 += 1

            rr = 0.0
            for rank, aid in enumerate(hit_aids, 1):
                if aid == expected_aid:
                    rr = 1.0 / rank
                    break
            mrr_sum += rr

        n = len(queries)
        summary[mode] = {
            "queries": n,
            "recall_at_1": round(r1 / n, 4),
            "recall_at_3": round(r3 / n, 4),
            "aspect_hit_at_3": round(aspect_hit3 / n, 4),
            "mrr_at_5": round(mrr_sum / n, 4),
            "misses": misses,
        }

    return {"backend": backend, "results": summary}


def evaluate_out_of_kb_rejection(backend: str = "tfidf", include_extended: bool = False) -> dict | None:
    """Evaluate out-of-KB hard-gating rejection rate (True Negative Rate)."""
    if not OUT_OF_KB_EVAL_QUERIES_PATH.exists():
        return None
    queries = json.loads(OUT_OF_KB_EVAL_QUERIES_PATH.read_text(encoding="utf-8"))
    retriever = ArtifactHybridRetriever(embedding_backend=backend, include_extended=include_extended)
    rejected = 0
    false_positives = []
    for item in queries:
        pack = retriever.get_knowledge_pack(item["query"], top_k=4)
        if not pack.get("matched"):
            rejected += 1
        else:
            false_positives.append(
                {
                    "qid": item["qid"],
                    "query": item["query"],
                    "wrongly_matched": pack["primary_artifact"]["artifact_id"],
                }
            )
    n = len(queries)
    return {
        "queries": n,
        "rejected": rejected,
        "rejection_rate": round(rejected / n, 4) if n else 1.0,
        "false_positives": false_positives,
    }


def _check_tag_format(neg_prompt: str) -> bool:
    return bool(neg_prompt) and "." not in neg_prompt and "," in neg_prompt


def audit_plan_comparisons() -> list[dict]:
    """Audit structured *_plan_comparison.json files under outputs/plan_comparisons/."""
    rows = []
    if not PLAN_COMPARISONS_DIR.exists():
        return rows

    for jp in sorted(PLAN_COMPARISONS_DIR.glob("*_plan_comparison.json")):
        rec = json.loads(jp.read_text(encoding="utf-8"))
        no_rag_shots = rec.get("no_rag", {}).get("shots", [])
        rag_shots = rec.get("rag", {}).get("shots", [])

        def _load_valid_source_ids(artifact_id: str, record: dict) -> set[str]:
            sources = record.get("rag", {}).get("sources") or record.get("sources") or []
            valid_ids = {s.get("source_id") for s in sources if isinstance(s, dict) and s.get("source_id")}
            if not valid_ids:
                ap = ARTIFACTS_DIR / f"{artifact_id}.json"
                if ap.exists():
                    art = json.loads(ap.read_text(encoding="utf-8"))
                    valid_ids = {
                        s.get("source_id")
                        for s in art.get("metadata", {}).get("sources", [])
                        if isinstance(s, dict) and s.get("source_id")
                    }
            return valid_ids

        artifact_id = rec.get("artifact_id", jp.stem)
        valid_source_ids = _load_valid_source_ids(artifact_id, rec)

        def resolvable_citation_field_rate(shots: list[dict], key: str, check_valid: bool = False) -> tuple[float, int]:
            if not shots:
                return 0.0, 0
            resolved_cnt = 0
            unresolved_cnt = 0
            for s in shots:
                raw_ids = s.get(key) or []
                if isinstance(raw_ids, str):
                    raw_ids = [raw_ids]
                invalid_ids = s.get("invalid_evidence_source_ids") or []
                if check_valid and valid_source_ids:
                    valid_hits = [cid for cid in raw_ids if cid in valid_source_ids]
                    has_bad = bool(invalid_ids) or any(cid not in valid_source_ids for cid in raw_ids)
                else:
                    valid_hits = [cid for cid in raw_ids if cid]
                    has_bad = bool(invalid_ids)
                if valid_hits and not has_bad:
                    resolved_cnt += 1
                else:
                    unresolved_cnt += 1
            return round(resolved_cnt / len(shots), 4), unresolved_cnt

        def avg_words(shots: list[dict]) -> float:
            if not shots:
                return 0.0
            return round(sum(len(s.get("shot_prompt_en", "").split()) for s in shots) / len(shots), 1)

        def positive_only_rate(shots: list[dict]) -> float:
            if not shots:
                return 0.0
            clean_cnt = sum(1 for s in shots if not strip_negations(s.get("shot_prompt_en", ""))[1])
            return round(clean_cnt / len(shots), 4)

        fvi = rec.get("rag", {}).get("fact_vs_inference") or {}
        has_fact_split = bool(fvi.get("verified_facts") and fvi.get("reasonable_dramatization"))
        neg_tags = rec.get("rag", {}).get("audit_negative_tags_en", "")
        no_rag_cite_rate, _ = resolvable_citation_field_rate(no_rag_shots, "verified_source_ids", check_valid=False)
        rag_cite_rate, rag_unresolved_shots = resolvable_citation_field_rate(
            rag_shots, "evidence_source_ids", check_valid=True
        )

        rows.append(
            {
                "artifact_id": artifact_id,
                "num_shots": len(rag_shots),
                "no_rag_verified_cite": no_rag_cite_rate,
                "rag_verified_cite": rag_cite_rate,
                "rag_resolved_citation_field_rate": rag_cite_rate,
                "rag_unresolved_or_invalid_shots": rag_unresolved_shots,
                "semantic_fact_verified": False,
                "audit_note": "Checks source ID field presence/resolvability only; does NOT verify semantic entailment or video fidelity.",
                "no_rag_avg_words": avg_words(no_rag_shots),
                "rag_avg_words": avg_words(rag_shots),
                "rag_positive_only": positive_only_rate(rag_shots),
                "fact_split": has_fact_split,
                "neg_tag_ok": _check_tag_format(neg_tags),
            }
        )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate HeritageFlow retrieval and V3 narrative plan comparisons")
    parser.add_argument("--backend", type=str, default="tfidf", choices=["tfidf", "bge-m3", "openai"])
    parser.add_argument(
        "--include-extended",
        action="store_true",
        help="Evaluate on full extended KB (Tier 1+2+3, e.g. 3,060 artifacts)",
    )
    parser.add_argument(
        "--queries",
        type=str,
        default=None,
        help="Optional custom retrieval evaluation queries JSON path",
    )
    args = parser.parse_args()

    q_path = Path(args.queries).expanduser().resolve() if args.queries else EVAL_QUERIES_PATH
    ret_eval = evaluate_retrieval(
        backend=args.backend,
        include_extended=args.include_extended,
        queries_path=q_path,
    )
    n_q = ret_eval["results"]["hybrid"]["queries"]
    scope_tag = "extended (Tier 1+2+3)" if args.include_extended else "core (Tier 1+2)"
    print(f"=== Retrieval Benchmark (backend={ret_eval['backend']}, scope={scope_tag}, N={n_q} queries) ===")
    print("| Mode | Recall@1 | Recall@3 | Aspect-Hit@3 | MRR@5 |")
    print("| :--- | :---: | :---: | :---: | :---: |")
    for mode, m in ret_eval["results"].items():
        print(
            f"| `{mode}` | {m['recall_at_1']:.2%} | {m['recall_at_3']:.2%} | "
            f"{m['aspect_hit_at_3']:.2%} | {m['mrr_at_5']:.4f} |"
        )

    ook_eval = evaluate_out_of_kb_rejection(backend=args.backend, include_extended=args.include_extended)
    if ook_eval:
        print(
            f"\n=== Out-of-KB Gating Benchmark (N={ook_eval['queries']} negative queries) ===\n"
            f"- **Rejection Rate (True Negative)**: `{ook_eval['rejection_rate']:.2%}` "
            f"({ook_eval['rejected']}/{ook_eval['queries']})"
        )
        if ook_eval["false_positives"]:
            print(f"- **False Positives**: {json.dumps(ook_eval['false_positives'], ensure_ascii=False)}")

    plan_audit = audit_plan_comparisons()
    if plan_audit:
        print("\n=== Plan Comparison Field Audit (Source-ID Resolvability Only; Not Semantic/Video Factuality) ===")
        print("| Artifact | Shots | No-RAG Cite Field | RAG Resolved Source-ID | Unresolved Shots | No-RAG Words | RAG Words | Positive-Only | Fact Split | Neg Tags |")
        print("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
        for r in plan_audit:
            print(
                f"| `{r['artifact_id']}` | {r['num_shots']} | {r['no_rag_verified_cite']:.0%} | "
                f"{r['rag_resolved_citation_field_rate']:.0%} | {r['rag_unresolved_or_invalid_shots']} | "
                f"{r['no_rag_avg_words']} | {r['rag_avg_words']} | "
                f"{r['rag_positive_only']:.0%} | {'Yes' if r['fact_split'] else 'No'} | "
                f"{'OK' if r['neg_tag_ok'] else 'Fail'} |"
            )


if __name__ == "__main__":
    main()
