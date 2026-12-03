#!/usr/bin/env python3
"""Automatic evaluation suite for Artifact RAG retrieval & narrative plan ablation."""

import argparse
import json
import re
import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.kb.retriever import ArtifactHybridRetriever
from src.paths import ABLATION_REPORTS_DIR as ABLATION_DIR, EVAL_QUERIES_PATH


def evaluate_retrieval(backend: str = "tfidf", top_k: int = 5) -> dict:
    queries = json.loads(EVAL_QUERIES_PATH.read_text(encoding="utf-8"))
    retriever = ArtifactHybridRetriever(embedding_backend=backend)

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

            # Check if top-3 contains both expected artifact and expected aspect
            if any(
                h["artifact_id"] == expected_aid and h["chunk_type"].startswith(expected_aspect)
                for h in hits[:3]
            ):
                aspect_hit3 += 1

            # MRR@top_k (artifact level)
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


def _check_tag_format(neg_prompt: str) -> bool:
    """True if negative_prompt_en is formatted as comma-separated diffusion tags (not sentences)."""
    if not neg_prompt:
        return False
    return "." not in neg_prompt and "," in neg_prompt


def audit_ablation_markdown_reports() -> list[dict]:
    """Parse existing *_ablation.md reports and compute quantitative quality metrics."""
    rows = []
    if not ABLATION_DIR.exists():
        return rows

    for md_path in sorted(ABLATION_DIR.glob("*_ablation.md")):
        text = md_path.read_text(encoding="utf-8")
        json_blocks = re.findall(r"```json\n(.*?)\n```", text, flags=re.DOTALL)
        if len(json_blocks) < 2:
            continue
        no_rag_shots = json.loads(json_blocks[0])
        rag_shots = json.loads(json_blocks[1])

        def citation_rate(shots: list[dict]) -> float:
            if not shots:
                return 0.0
            cited = 0
            for s in shots:
                c = s.get("evidence_citation")
                if isinstance(c, list) and len(c) > 0:
                    cited += 1
                elif isinstance(c, str) and c.strip().lower() not in {"", "none", "无"}:
                    cited += 1
            return round(cited / len(shots), 4)

        def avg_prompt_words(shots: list[dict]) -> float:
            if not shots:
                return 0.0
            return round(sum(len(s.get("prompt_en", "").split()) for s in shots) / len(shots), 1)

        neg_match = re.search(r"\|\s*\*\*负向防幻觉约束\*\*\s*\|\s*(.*?)\s*\|\s*(.*?)\s*\|", text)
        rag_neg_str = neg_match.group(2) if neg_match else ""
        fact_match = re.search(r"\|\s*\*\*事实/演绎边界显式拆分\*\*\s*\|\s*(.*?)\s*\|\s*(.*?)\s*\|", text)
        rag_fact_split = bool(fact_match and "有" in fact_match.group(2))

        rows.append(
            {
                "report": md_path.name,
                "no_rag_citation_rate": citation_rate(no_rag_shots),
                "rag_citation_rate": citation_rate(rag_shots),
                "no_rag_avg_prompt_words": avg_prompt_words(no_rag_shots),
                "rag_avg_prompt_words": avg_prompt_words(rag_shots),
                "rag_fact_boundary_explicit": rag_fact_split,
                "rag_neg_tag_format_ok": _check_tag_format(rag_neg_str),
            }
        )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate Artifact RAG retrieval and ablation reports")
    parser.add_argument("--backend", type=str, default="tfidf", choices=["tfidf", "bge-m3", "openai"])
    args = parser.parse_args()

    ret_eval = evaluate_retrieval(backend=args.backend)
    print(f"=== Retrieval Ablation Benchmark (backend={ret_eval['backend']}, N=15 queries) ===")
    print("| Mode | Recall@1 | Recall@3 | Aspect-Hit@3 | MRR@5 |")
    print("| :--- | :---: | :---: | :---: | :---: |")
    for mode, m in ret_eval["results"].items():
        print(
            f"| `{mode}` | {m['recall_at_1']:.2%} | {m['recall_at_3']:.2%} | "
            f"{m['aspect_hit_at_3']:.2%} | {m['mrr_at_5']:.4f} |"
        )

    plan_audit = audit_ablation_markdown_reports()
    if plan_audit:
        print("\n=== DeepSeek Narrative Plan Ablation Audit ===")
        print("| Report | No-RAG Citation | RAG Citation | No-RAG Avg Words | RAG Avg Words | Fact Split | Neg Tag Format |")
        print("| :--- | :---: | :---: | :---: | :---: | :---: | :---: |")
        for r in plan_audit:
            print(
                f"| `{r['report']}` | {r['no_rag_citation_rate']:.0%} | {r['rag_citation_rate']:.0%} | "
                f"{r['no_rag_avg_prompt_words']} | {r['rag_avg_prompt_words']} | "
                f"{'Yes' if r['rag_fact_boundary_explicit'] else 'No'} | "
                f"{'OK' if r['rag_neg_tag_format_ok'] else 'Sentence'} |"
            )


if __name__ == "__main__":
    main()
