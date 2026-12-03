#!/usr/bin/env python3
"""Hybrid retriever (Metadata Filter + BM25 + Pluggable Dense Vector + RRF) with provenance."""

import argparse
import hashlib
import json
import math
import os
import re
import sys
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path
from typing import Optional

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.kb.build_index import EXTENDED_CHUNKS_PATH, EXTENDED_CORPUS_DIR, tokenize_multilingual
from src.paths import ARTIFACTS_DIR, CHUNKS_PATH, INDEX_DIR as CHUNKS_DIR


def _cosine_dense(v1: list[float], v2: list[float]) -> float:
    dot = sum(a * b for a, b in zip(v1, v2))
    n1 = math.sqrt(sum(a * a for a in v1)) or 1.0
    n2 = math.sqrt(sum(b * b for b in v2)) or 1.0
    return dot / (n1 * n2)


class DenseEmbeddingProvider:
    """Pluggable dense embedding backend: tfidf (zero-dep) | bge-m3 (local) | openai (API)."""

    def __init__(self, backend: str = "tfidf", model_name: Optional[str] = None) -> None:
        self.backend = backend
        self.model_name = model_name or (
            "BAAI/bge-m3" if backend == "bge-m3" else os.environ.get("EMBEDDING_MODEL", "BAAI/bge-m3")
        )
        self._st_model = None

    def _ensure_st_model(self):
        if self._st_model is None:
            try:
                from sentence_transformers import SentenceTransformer  # type: ignore
            except ImportError as exc:
                raise RuntimeError(
                    "使用 bge-m3 后端需要安装 sentence-transformers: pip install sentence-transformers"
                ) from exc
            self._st_model = SentenceTransformer(self.model_name)
        return self._st_model

    def encode_texts(self, texts: list[str]) -> list[list[float]]:
        if self.backend == "bge-m3":
            model = self._ensure_st_model()
            vecs = model.encode(texts, normalize_embeddings=True)
            return [v.tolist() for v in vecs]

        if self.backend == "openai":
            api_key = os.environ.get("EMBEDDING_API_KEY") or os.environ.get("OPENAI_API_KEY")
            base_url = os.environ.get("EMBEDDING_BASE_URL") or os.environ.get(
                "OPENAI_BASE_URL", "https://api.openai.com/v1"
            )
            if not api_key:
                raise RuntimeError("使用 openai embedding 后端需要设置 EMBEDDING_API_KEY 或 OPENAI_API_KEY")
            payload = json.dumps({"model": self.model_name, "input": texts}).encode("utf-8")
            req = urllib.request.Request(
                f"{base_url.rstrip('/')}/embeddings",
                data=payload,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {api_key}",
                },
            )
            with urllib.request.urlopen(req, timeout=90) as resp:
                body = json.loads(resp.read().decode("utf-8"))
                return [item["embedding"] for item in sorted(body["data"], key=lambda x: x["index"])]

        raise ValueError(f"Unsupported neural backend for encode_texts: {self.backend}")


class ArtifactHybridRetriever:
    def __init__(
        self,
        chunks_path: Path = CHUNKS_PATH,
        artifacts_dir: Path = ARTIFACTS_DIR,
        embedding_backend: str = "tfidf",
        embedding_model: Optional[str] = None,
        include_extended: bool = False,
    ) -> None:
        self.include_extended = include_extended
        self.chunks_path = EXTENDED_CHUNKS_PATH if (include_extended and chunks_path == CHUNKS_PATH) else chunks_path
        self.artifacts_dir = artifacts_dir
        self.embedding_backend = embedding_backend
        self.embedding_provider = DenseEmbeddingProvider(embedding_backend, embedding_model)
        self.chunks: list[dict] = []
        self.artifacts: dict[str, dict] = {}
        self.dense_doc_vecs: Optional[list[list[float]]] = None

        self._load_data()
        self._build_lexical_and_vector_stats()
        if self.embedding_backend in {"bge-m3", "openai"}:
            self._load_or_build_neural_embeddings()

    def _load_data(self) -> None:
        if not self.chunks_path.exists():
            hint = " --include-extended" if self.include_extended else ""
            raise FileNotFoundError(
                f"Chunks file not found: {self.chunks_path}. Run `python3 -m src.kb.build_index{hint}` first."
            )
        with self.chunks_path.open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    self.chunks.append(json.loads(line))
        for fp in sorted(self.artifacts_dir.glob("*.json")):
            rec = json.loads(fp.read_text(encoding="utf-8"))
            self.artifacts[rec["artifact_id"]] = rec
        if self.include_extended and EXTENDED_CORPUS_DIR.exists():
            for jf in sorted(EXTENDED_CORPUS_DIR.glob("*.jsonl")):
                with jf.open("r", encoding="utf-8") as f:
                    for line in f:
                        if line.strip():
                            rec = json.loads(line)
                            aid = rec.get("artifact_id", "")
                            if aid and aid not in self.artifacts:
                                self.artifacts[aid] = rec

    def _build_lexical_and_vector_stats(self) -> None:
        self.doc_tokens: list[list[str]] = []
        self.doc_tfs: list[Counter] = []
        self.df: Counter = Counter()
        self.postings: dict[str, list[tuple[int, int]]] = defaultdict(list)

        for idx, ch in enumerate(self.chunks):
            toks = tokenize_multilingual(ch["text"])
            self.doc_tokens.append(toks)
            tf = Counter(toks)
            self.doc_tfs.append(tf)
            for t, cnt in tf.items():
                self.df[t] += 1
                self.postings[t].append((idx, cnt))

        self.n_docs = len(self.chunks)
        self.avg_dl = sum(len(t) for t in self.doc_tokens) / max(self.n_docs, 1)

        # Precompute L2-normalized TF-IDF vectors + postings for fast scalable cosine retrieval
        self.idf: dict[str, float] = {
            t: math.log((self.n_docs + 1) / (freq + 1)) + 1.0
            for t, freq in self.df.items()
        }
        self.doc_vecs: list[dict[str, float]] = []
        self.tfidf_postings: dict[str, list[tuple[int, float]]] = defaultdict(list)
        for idx, tf in enumerate(self.doc_tfs):
            vec = {t: (1.0 + math.log(cnt)) * self.idf[t] for t, cnt in tf.items()}
            norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
            norm_vec = {t: v / norm for t, v in vec.items()}
            self.doc_vecs.append(norm_vec)
            for t, w in norm_vec.items():
                self.tfidf_postings[t].append((idx, w))

    def _load_or_build_neural_embeddings(self) -> None:
        corpus_hash = hashlib.sha256(
            "".join(ch["chunk_id"] + ch["text"] for ch in self.chunks).encode("utf-8")
        ).hexdigest()[:12]
        safe_name = f"{self.embedding_backend}_{self.embedding_provider.model_name.replace('/', '_')}"
        cache_path = CHUNKS_DIR / f"emb_cache_{safe_name}_{corpus_hash}.json"
        if cache_path.exists():
            self.dense_doc_vecs = json.loads(cache_path.read_text(encoding="utf-8"))
            return
        texts = [ch["text"] for ch in self.chunks]
        self.dense_doc_vecs = self.embedding_provider.encode_texts(texts)
        cache_path.write_text(json.dumps(self.dense_doc_vecs), encoding="utf-8")

    def _bm25_score(self, q_tokens: list[str], doc_idx: int, k1: float = 1.5, b: float = 0.75) -> float:
        tf = self.doc_tfs[doc_idx]
        dl = len(self.doc_tokens[doc_idx])
        score = 0.0
        for t in q_tokens:
            if t not in tf:
                continue
            df = self.df[t]
            idf = math.log((self.n_docs - df + 0.5) / (df + 0.5) + 1.0)
            freq = tf[t]
            denom = freq + k1 * (1.0 - b + b * dl / max(self.avg_dl, 1.0))
            score += idf * (freq * (k1 + 1.0) / denom)
        return score

    def _tfidf_cosine_score(self, q_tokens: list[str], doc_idx: int) -> float:
        q_tf = Counter(q_tokens)
        q_vec = {
            t: (1.0 + math.log(cnt)) * self.idf.get(t, 1.0)
            for t, cnt in q_tf.items()
            if t in self.idf
        }
        if not q_vec:
            return 0.0
        q_norm = math.sqrt(sum(v * v for v in q_vec.values())) or 1.0
        d_vec = self.doc_vecs[doc_idx]
        return sum((v / q_norm) * d_vec.get(t, 0.0) for t, v in q_vec.items())

    def _match_filters(
        self,
        chunk: dict,
        dynasty: Optional[str] = None,
        museum: Optional[str] = None,
        artifact_id: Optional[str] = None,
        chunk_type: Optional[str] = None,
    ) -> bool:
        m = chunk["metadata"]
        if dynasty and dynasty not in m["dynasty"]:
            return False
        if museum and museum not in m["museum"]:
            return False
        if artifact_id and m["artifact_id"] != artifact_id:
            return False
        if chunk_type and not chunk["chunk_type"].startswith(chunk_type):
            return False
        return True

    def search(
        self,
        query: str,
        top_k: int = 5,
        mode: str = "hybrid",
        dynasty: Optional[str] = None,
        museum: Optional[str] = None,
        artifact_id: Optional[str] = None,
        chunk_type: Optional[str] = None,
        rrf_k: int = 60,
    ) -> list[dict]:
        """Search KB using mode in {'bm25', 'dense', 'hybrid'} with inverted-index acceleration."""
        q_tokens = tokenize_multilingual(query)
        has_filter = any((dynasty, museum, artifact_id, chunk_type))
        allowed_set: Optional[set[int]] = None
        if has_filter:
            allowed_set = {
                i
                for i, ch in enumerate(self.chunks)
                if self._match_filters(ch, dynasty, museum, artifact_id, chunk_type)
            }
            if not allowed_set:
                return []

        q_tf = Counter(q_tokens)
        bm25_scores: dict[int, float] = defaultdict(float)
        k1, b = 1.5, 0.75
        for t, q_cnt in q_tf.items():
            plist = self.postings.get(t)
            if not plist:
                continue
            df = self.df[t]
            idf = math.log((self.n_docs - df + 0.5) / (df + 0.5) + 1.0)
            for doc_idx, freq in plist:
                if allowed_set is not None and doc_idx not in allowed_set:
                    continue
                dl = len(self.doc_tokens[doc_idx])
                denom = freq + k1 * (1.0 - b + b * dl / max(self.avg_dl, 1.0))
                bm25_scores[doc_idx] += q_cnt * idf * (freq * (k1 + 1.0) / denom)

        vec_scores: dict[int, float] = defaultdict(float)
        if self.dense_doc_vecs is not None:
            q_dense = self.embedding_provider.encode_texts([query])[0]
            scan_ids = allowed_set if allowed_set is not None else range(self.n_docs)
            for i in scan_ids:
                vec_scores[i] = _cosine_dense(q_dense, self.dense_doc_vecs[i])
        else:
            q_vec = {
                t: (1.0 + math.log(cnt)) * self.idf[t]
                for t, cnt in q_tf.items()
                if t in self.idf
            }
            if q_vec:
                q_norm = math.sqrt(sum(v * v for v in q_vec.values())) or 1.0
                for t, qw in q_vec.items():
                    qn = qw / q_norm
                    for doc_idx, dw in self.tfidf_postings.get(t, ()):
                        if allowed_set is not None and doc_idx not in allowed_set:
                            continue
                        vec_scores[doc_idx] += qn * dw

        candidates = list(set(bm25_scores.keys()) | set(vec_scores.keys()))
        if not candidates:
            return []

        bm25_ranked = sorted(candidates, key=lambda i: bm25_scores.get(i, 0.0), reverse=True)
        vec_ranked = sorted(candidates, key=lambda i: vec_scores.get(i, 0.0), reverse=True)

        bm25_rank_map = {idx: r + 1 for r, idx in enumerate(bm25_ranked)}
        vec_rank_map = {idx: r + 1 for r, idx in enumerate(vec_ranked)}

        results = []
        for idx in candidates:
            b_sc = bm25_scores.get(idx, 0.0)
            v_sc = vec_scores.get(idx, 0.0)
            if mode == "bm25":
                if b_sc <= 0:
                    continue
                final_score = b_sc
            elif mode == "dense":
                if v_sc <= 0:
                    continue
                final_score = v_sc
            else:
                if b_sc <= 0 and v_sc <= 0:
                    continue
                final_score = 1.0 / (rrf_k + bm25_rank_map[idx]) + 1.0 / (rrf_k + vec_rank_map[idx])

            ch = self.chunks[idx]
            results.append(
                {
                    "chunk_id": ch["chunk_id"],
                    "artifact_id": ch["metadata"]["artifact_id"],
                    "name_zh": ch["metadata"]["name_zh"],
                    "chunk_type": ch["chunk_type"],
                    "fact_level": ch["fact_level"],
                    "source_ids": ch["source_ids"],
                    "score": round(final_score, 6),
                    "rrf_score": round(
                        1.0 / (rrf_k + bm25_rank_map[idx]) + 1.0 / (rrf_k + vec_rank_map[idx]), 6
                    ),
                    "bm25_score": round(b_sc, 4),
                    "vector_score": round(v_sc, 4),
                    "text": ch["text"],
                }
            )

        results.sort(key=lambda x: (x["score"], x["bm25_score"]), reverse=True)
        return results[:top_k]

    _COMPARATIVE_PREFIX_RE = re.compile(
        r"(?:(?:和|与|跟|不同于)[^，。！？；,.!?;]*?(?:同时期|同期|类似|相似|相比|不同|齐名|并称)的"
        r"|(?:类似于?|如同|像)[^，。！？；,.!?;]*?(?:一样|那样|般)?的)"
    )

    def _strip_comparative_clause(self, query: str) -> str:
        """Remove comparative reference clauses like '和越王勾践剑同时期的...' so target entity is evaluated cleanly."""
        stripped = self._COMPARATIVE_PREFIX_RE.sub("", query).strip()
        return stripped if len(stripped) >= 2 else query

    def _is_direct_entity_mention(self, query: str, rec: dict) -> bool:
        """True if query directly names the artifact ID, Chinese/English title, or any known alias."""
        effective_q = self._strip_comparative_clause(query)
        q_low = effective_q.lower()
        m = rec["metadata"]
        terms = [rec["artifact_id"], m["name_zh"], m["name_en"], *m.get("aliases", [])]
        for t in terms:
            t_low = t.strip().lower()
            if len(t_low) >= 2 and t_low in q_low:
                return True
        # Also check 2+ char core nouns after stripping dynasty prefix (e.g. "银壶", "跪射武士俑")
        short_zh = m["name_zh"]
        for prefix in ("鎏金", "东汉", "西汉", "秦始皇陵", "王希孟", "唐三彩", "三星堆", "直裾"):
            short_zh = short_zh.replace(prefix, "")
        short_zh = short_zh.strip("《》")
        return len(short_zh) >= 2 and short_zh in effective_q

    def get_knowledge_pack(
        self,
        query: str,
        top_k: int = 5,
        mode: str = "hybrid",
        dynasty: Optional[str] = None,
        museum: Optional[str] = None,
        min_vector_score: float = 0.15,
        min_bm25_score: float = 26.0,
    ) -> dict:
        """Assemble a video-generation-ready knowledge pack with out-of-KB confidence gating."""
        effective_query = self._strip_comparative_clause(query)
        hits = self.search(query=effective_query, top_k=top_k, mode=mode, dynasty=dynasty, museum=museum)
        if not hits:
            return {
                "query": query,
                "matched": False,
                "unmatched_reason": f"未检索到任何与『{query}』相关的文物记录。",
                "primary_artifact": None,
                "evidence_chunks": [],
            }

        votes: dict[str, float] = {}
        for h in hits:
            votes[h["artifact_id"]] = votes.get(h["artifact_id"], 0.0) + h["score"]
        primary_id = max(votes, key=votes.get)
        rec = self.artifacts[primary_id]

        primary_hits = [h for h in hits if h["artifact_id"] == primary_id]
        max_vec = max((h["vector_score"] for h in primary_hits), default=0.0)
        max_bm25 = max((h["bm25_score"] for h in primary_hits), default=0.0)
        direct_hit = self._is_direct_entity_mention(query, rec)

        # Scale-adaptive BM25 threshold: compensates for O(log N) IDF growth as the KB scales beyond the 12-artifact baseline (61 chunks)
        idf_scale = max(1.0, math.log(self.n_docs + 1) / math.log(62.0))
        effective_min_bm25 = min_bm25_score * idf_scale

        if not direct_hit and (max_vec < min_vector_score or max_bm25 < effective_min_bm25):
            cand_name = rec["metadata"]["name_zh"]
            return {
                "query": query,
                "matched": False,
                "confidence": {
                    "direct_entity_mention": False,
                    "max_vector_score": round(max_vec, 4),
                    "max_bm25_score": round(max_bm25, 2),
                    "effective_min_bm25": round(effective_min_bm25, 2),
                    "closest_candidate": primary_id,
                },
                "unmatched_reason": (
                    f"知识库当前未收录与『{query}』匹配的文物（最相近库内候选为『{cand_name}』，"
                    f"语义匹配度 {max_vec:.3f} < 阈值 {min_vector_score}）。"
                    f"请先运行 `python3 -m src.kb.ingest_artifact` 一键入库该文物。"
                ),
                "primary_artifact": None,
                "evidence_chunks": [],
            }

        return {
            "query": query,
            "matched": True,
            "confidence": {
                "direct_entity_mention": direct_hit,
                "max_vector_score": round(max_vec, 4),
                "max_bm25_score": round(max_bm25, 2),
            },
            "primary_artifact": {
                "artifact_id": primary_id,
                "name_zh": rec["metadata"]["name_zh"],
                "name_en": rec["metadata"]["name_en"],
                "dynasty": rec["metadata"]["dynasty"],
                "category": rec["metadata"].get("category", ""),
                "category_norm": rec["metadata"].get("category_norm", ""),
                "museum": rec["metadata"]["collection_museum"],
                "visual_prompt_en": rec["visual_spec"]["visual_prompt_en"],
                "typical_setting": rec["historical_context"]["typical_setting"],
                "associated_figures_and_attire": rec["historical_context"]["associated_figures_and_attire"],
                "negative_constraints": rec["visual_spec"]["negative_constraints"],
                "anachronism_warnings": rec["historical_context"]["anachronism_warnings"],
                "fact_vs_inference_boundary": rec["narrative_cues"]["fact_vs_inference_boundary"],
                "suggested_shots": rec["narrative_cues"]["suggested_shots"],
                "sources": rec["metadata"]["sources"],
            },
            "evidence_chunks": hits,
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="Query the Cultural Artifact RAG KB")
    parser.add_argument("query", type=str, help="Natural language query in Chinese or English")
    parser.add_argument("--top-k", type=int, default=4)
    parser.add_argument("--mode", type=str, default="hybrid", choices=["bm25", "dense", "hybrid"])
    parser.add_argument("--backend", type=str, default="tfidf", choices=["tfidf", "bge-m3", "openai"])
    parser.add_argument("--dynasty", type=str, default=None)
    parser.add_argument("--museum", type=str, default=None)
    parser.add_argument("--include-extended", action="store_true", help="Include Tier-3 extended corpus in retrieval")
    parser.add_argument("--pack", action="store_true", help="Output full video-ready knowledge pack JSON")
    args = parser.parse_args()

    retriever = ArtifactHybridRetriever(embedding_backend=args.backend, include_extended=args.include_extended)
    if args.pack:
        result = retriever.get_knowledge_pack(
            args.query, top_k=args.top_k, mode=args.mode, dynasty=args.dynasty, museum=args.museum
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        hits = retriever.search(
            args.query, top_k=args.top_k, mode=args.mode, dynasty=args.dynasty, museum=args.museum
        )
        for rank, h in enumerate(hits, 1):
            print(
                f"[{rank}] {h['chunk_id']} ({h['name_zh']} | {h['chunk_type']} | "
                f"score={h['score']}, bm25={h['bm25_score']}, vec={h['vector_score']})"
            )
            preview = h["text"].replace("\n", " ")[:140]
            print(f"    {preview}...")


if __name__ == "__main__":
    main()
