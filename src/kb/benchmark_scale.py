#!/usr/bin/env python3
"""Scalable retrieval benchmark (inverted-index BM25 + sparse/numpy TF-IDF + Hybrid RRF).

Designed to evaluate KB scaling (e.g. N=12 -> 60 -> 500 -> 2000+) cleanly without
touching `src/kb/retriever.py` or `src/evaluation/evaluator.py` during concurrent edits.

Examples:
  # Benchmark current core KB (chunks.jsonl)
  python3 -m src.kb.benchmark_scale

  # Benchmark extended KB (core + Tier-3 Bronze corpus)
  python3 -m src.kb.benchmark_scale --corpus extended
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.kb.build_index import EXTENDED_CHUNKS_PATH, tokenize_multilingual
from src.paths import CHUNKS_PATH, EVAL_QUERIES_PATH, OUTPUTS_DIR

KB_REPORTS_DIR = OUTPUTS_DIR / "kb_reports"


class FastScalableIndex:
    """Inverted-index BM25 + postings-list cosine TF-IDF for millisecond search at 10k+ chunks."""

    def __init__(self, chunks: list[dict]) -> None:
        self.chunks = chunks
        self.n_docs = len(chunks)
        self.doc_lens: list[int] = []
        self.postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        self.df: dict[str, int] = {}

        for idx, ch in enumerate(chunks):
            toks = tokenize_multilingual(ch["text"])
            self.doc_lens.append(len(toks))
            tf = Counter(toks)
            for tok, cnt in tf.items():
                self.postings[tok].append((idx, cnt))

        self.avg_dl = sum(self.doc_lens) / max(self.n_docs, 1)
        self.df = {tok: len(plist) for tok, plist in self.postings.items()}
        self.idf = {
            tok: math.log((self.n_docs + 1) / (freq + 1)) + 1.0
            for tok, freq in self.df.items()
        }

        # Precompute L2-normalized TF-IDF postings for fast dot-product retrieval
        self.doc_norms: list[float] = [0.0] * self.n_docs
        raw_weights: dict[str, list[tuple[int, float]]] = {}
        for tok, plist in self.postings.items():
            idf_val = self.idf[tok]
            w_list: list[tuple[int, float]] = []
            for doc_idx, cnt in plist:
                w = (1.0 + math.log(cnt)) * idf_val
                w_list.append((doc_idx, w))
                self.doc_norms[doc_idx] += w * w
            raw_weights[tok] = w_list

        self.doc_norms = [math.sqrt(v) or 1.0 for v in self.doc_norms]
        self.tfidf_postings: dict[str, list[tuple[int, float]]] = {
            tok: [(doc_idx, w / self.doc_norms[doc_idx]) for doc_idx, w in w_list]
            for tok, w_list in raw_weights.items()
        }

    def search(self, query: str, top_k: int = 5, mode: str = "hybrid", rrf_k: int = 60) -> list[dict]:
        q_tokens = tokenize_multilingual(query)
        q_tf = Counter(q_tokens)

        bm25_scores: dict[int, float] = defaultdict(float)
        vec_scores: dict[int, float] = defaultdict(float)

        # Accumulate BM25 via inverted index
        k1, b = 1.5, 0.75
        for tok, q_cnt in q_tf.items():
            plist = self.postings.get(tok)
            if not plist:
                continue
            df = self.df[tok]
            idf_bm25 = math.log((self.n_docs - df + 0.5) / (df + 0.5) + 1.0)
            for doc_idx, freq in plist:
                dl = self.doc_lens[doc_idx]
                denom = freq + k1 * (1.0 - b + b * dl / max(self.avg_dl, 1.0))
                bm25_scores[doc_idx] += q_cnt * idf_bm25 * (freq * (k1 + 1.0) / denom)

        # Accumulate cosine TF-IDF via normalized postings
        q_vec = {
            tok: (1.0 + math.log(cnt)) * self.idf[tok]
            for tok, cnt in q_tf.items()
            if tok in self.idf
        }
        q_norm = math.sqrt(sum(v * v for v in q_vec.values())) or 1.0
        for tok, qw in q_vec.items():
            qn = qw / q_norm
            for doc_idx, dw in self.tfidf_postings.get(tok, ()):
                vec_scores[doc_idx] += qn * dw

        candidates = set(bm25_scores.keys()) | set(vec_scores.keys())
        if not candidates:
            return []

        if mode == "bm25":
            ranked = sorted(bm25_scores.items(), key=lambda kv: kv[1], reverse=True)[:top_k]
            return [self._format_hit(idx, sc, bm25_scores.get(idx, 0.0), vec_scores.get(idx, 0.0)) for idx, sc in ranked]

        if mode == "dense":
            ranked = sorted(vec_scores.items(), key=lambda kv: kv[1], reverse=True)[:top_k]
            return [self._format_hit(idx, sc, bm25_scores.get(idx, 0.0), vec_scores.get(idx, 0.0)) for idx, sc in ranked]

        bm25_ranked = sorted(candidates, key=lambda i: bm25_scores.get(i, 0.0), reverse=True)
        vec_ranked = sorted(candidates, key=lambda i: vec_scores.get(i, 0.0), reverse=True)
        bm25_rank = {idx: r + 1 for r, idx in enumerate(bm25_ranked)}
        vec_rank = {idx: r + 1 for r, idx in enumerate(vec_ranked)}

        scored = [
            (
                idx,
                1.0 / (rrf_k + bm25_rank[idx]) + 1.0 / (rrf_k + vec_rank[idx]),
                bm25_scores.get(idx, 0.0),
                vec_scores.get(idx, 0.0),
            )
            for idx in candidates
        ]
        scored.sort(key=lambda x: (x[1], x[2]), reverse=True)
        return [self._format_hit(idx, sc, b_sc, v_sc) for idx, sc, b_sc, v_sc in scored[:top_k]]

    def _format_hit(self, idx: int, score: float, bm25: float, vec: float) -> dict:
        ch = self.chunks[idx]
        return {
            "chunk_id": ch["chunk_id"],
            "artifact_id": ch["metadata"]["artifact_id"],
            "chunk_type": ch["chunk_type"],
            "score": round(score, 6),
            "bm25_score": round(bm25, 4),
            "vector_score": round(vec, 4),
        }


def evaluate_index(index: FastScalableIndex, queries: list[dict], modes: list[str], top_k: int = 5) -> dict:
    results: dict[str, dict] = {}
    for mode in modes:
        recall_at_1 = 0
        mrr_sum = 0.0
        aspect_hit_at_3 = 0
        latencies_ms: list[float] = []

        for q in queries:
            t0 = time.perf_counter()
            hits = index.search(q["query"], top_k=top_k, mode=mode)
            latencies_ms.append((time.perf_counter() - t0) * 1000.0)

            exp_aid = q["expected_artifact_id"]
            exp_aspect = q.get("expected_aspect", "")

            if hits and hits[0]["artifact_id"] == exp_aid:
                recall_at_1 += 1

            rr = 0.0
            for rank, h in enumerate(hits, 1):
                if h["artifact_id"] == exp_aid:
                    rr = 1.0 / rank
                    break
            mrr_sum += rr

            if any(
                h["artifact_id"] == exp_aid and h["chunk_type"].startswith(exp_aspect)
                for h in hits[:3]
            ):
                aspect_hit_at_3 += 1

        n_q = max(len(queries), 1)
        results[mode] = {
            "Recall@1": round(recall_at_1 / n_q, 4),
            "MRR@5": round(mrr_sum / n_q, 4),
            "Aspect-Hit@3": round(aspect_hit_at_3 / n_q, 4),
            "AvgLatencyMs": round(sum(latencies_ms) / n_q, 3),
        }
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Run scalable retrieval latency & accuracy benchmark.")
    parser.add_argument(
        "--corpus",
        choices=["core", "extended"],
        default="core",
        help="Use core chunks.jsonl or extended_chunks.jsonl (core + Tier-3)",
    )
    parser.add_argument("--queries", type=str, default=str(EVAL_QUERIES_PATH), help="Evaluation queries JSON path")
    parser.add_argument("--top-k", type=int, default=5)
    args = parser.parse_args()

    chunks_path = EXTENDED_CHUNKS_PATH if args.corpus == "extended" else CHUNKS_PATH
    if not chunks_path.exists():
        raise SystemExit(
            f"未找到索引文件：{chunks_path}。请先运行 `python3 -m src.kb.build_index"
            f"{' --include-extended' if args.corpus == 'extended' else ''}`。"
        )

    chunks = [json.loads(line) for line in chunks_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    queries = json.loads(Path(args.queries).read_text(encoding="utf-8"))
    unique_artifacts = len({c["metadata"]["artifact_id"] for c in chunks})

    t_build = time.perf_counter()
    index = FastScalableIndex(chunks)
    build_ms = round((time.perf_counter() - t_build) * 1000.0, 2)

    modes = ["bm25", "dense", "hybrid"]
    metrics = evaluate_index(index, queries, modes=modes, top_k=args.top_k)

    print(
        f"\n=== HeritageFlow 规模化检索基准 ({args.corpus}) | "
        f"artifacts={unique_artifacts}, chunks={len(chunks)}, queries={len(queries)}, index_build={build_ms}ms ===\n"
    )
    print("| Retrieval Mode | Recall@1 | MRR@5 | Aspect-Hit@3 | Avg Latency (ms) |")
    print("|---|---:|---:|---:|---:|")
    for mode in modes:
        m = metrics[mode]
        print(
            f"| `{mode}` | {m['Recall@1']*100:.2f}% | {m['MRR@5']:.4f} | "
            f"{m['Aspect-Hit@3']*100:.2f}% | {m['AvgLatencyMs']:.3f} ms |"
        )

    KB_REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = KB_REPORTS_DIR / f"scale_benchmark_{args.corpus}.json"
    out_path.write_text(
        json.dumps(
            {
                "corpus": args.corpus,
                "num_artifacts": unique_artifacts,
                "num_chunks": len(chunks),
                "num_queries": len(queries),
                "index_build_ms": build_ms,
                "metrics": metrics,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"\n报告已保存至：{out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
