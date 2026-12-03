#!/usr/bin/env python3
"""Aspect-aware chunking, lightweight KG export, and scalable local index builder for HeritageFlow."""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.kb.taxonomy import (
    extract_kg_triples,
    infer_kb_tier,
    normalize_category,
    normalize_dynasty,
)
from src.paths import ARTIFACTS_DIR, CHUNKS_PATH, DATA_DIR, INDEX_DIR as CHUNKS_DIR, INDEX_STATS_PATH as STATS_PATH

EXTENDED_CORPUS_DIR = DATA_DIR / "corpus_extended"
KG_TRIPLES_PATH = CHUNKS_DIR / "kg_triples.jsonl"
KB_OVERVIEW_PATH = CHUNKS_DIR / "kb_overview.json"
EXTENDED_CHUNKS_PATH = CHUNKS_DIR / "extended_chunks.jsonl"
SQLITE_CATALOG_PATH = CHUNKS_DIR / "kb_catalog.sqlite"


def tokenize_multilingual(text: str) -> list[str]:
    """Zero-dependency tokenizer supporting CJK (unigrams + bigrams) and alphanumeric words."""
    text = text.lower()
    tokens: list[str] = []
    # English / numeric tokens
    tokens.extend(re.findall(r"[a-z0-9_]+", text))
    # CJK contiguous spans -> unigrams + bigrams for strong Chinese recall/precision
    for span in re.findall(r"[\u4e00-\u9fff]+", text):
        for ch in span:
            tokens.append(ch)
        for i in range(len(span) - 1):
            tokens.append(span[i : i + 2])
    return tokens


def chunk_artifact(record: dict) -> list[dict]:
    """Convert one structured artifact record into aspect-aware retrievable chunks."""
    aid = record["artifact_id"]
    m = record["metadata"]
    vs = record.get("visual_spec", {})
    hc = record.get("historical_context", {})
    nc = record.get("narrative_cues", {})
    sources = m.get("sources", [])
    sources_map = {s["source_id"]: s for s in sources}

    dyn_norm = m.get("dynasty_norm") or normalize_dynasty(m.get("dynasty", ""))
    cat_norm = m.get("category_norm") or normalize_category(m.get("category", ""))
    tier = infer_kb_tier(record)

    base_meta = {
        "artifact_id": aid,
        "name_zh": m.get("name_zh", aid),
        "name_en": m.get("name_en", ""),
        "aliases": m.get("aliases", []),
        "dynasty": m.get("dynasty", dyn_norm),
        "dynasty_norm": dyn_norm,
        "museum": m.get("collection_museum", ""),
        "category": m.get("category", cat_norm),
        "category_norm": cat_norm,
        "kb_tier": tier,
    }

    chunks: list[dict] = []

    # 1. Visual specification chunk (critical for subject consistency & negative constraints)
    if vs:
        visual_text = (
            f"文物：{base_meta['name_zh']}（{base_meta['name_en']}，别名：{'、'.join(base_meta['aliases'])}）。"
            f"朝代：{base_meta['dynasty']}（{m.get('date_range', '')}），现藏{base_meta['museum']}，"
            f"出土于{m.get('excavation_site', '传世/不详')}。\n"
            f"尺寸：{vs.get('dimensions', '待补充')}。\n"
            f"材质与工艺：{vs.get('material_and_craft', '')}。\n"
            f"器型结构：{vs.get('shape_structure', '')}。\n"
            f"核心纹饰：{'；'.join(vs.get('key_motifs', []))}。\n"
            f"色彩特征：{vs.get('color_palette', '')}。\n"
            f"视觉禁忌：{'；'.join(vs.get('negative_constraints', []))}。\n"
            f"English Visual Anchor: {vs.get('visual_prompt_en', '')}"
        )
        chunks.append(
            {
                "chunk_id": f"{aid}__visual_spec",
                "chunk_type": "visual_spec",
                "fact_level": "official_record",
                "source_ids": [s["source_id"] for s in sources],
                "text": visual_text,
                "metadata": base_meta,
            }
        )

    # 2. Historical context & anachronism guard chunk
    if hc and (hc.get("era_background") or hc.get("typical_setting")):
        context_text = (
            f"文物：{base_meta['name_zh']}（{base_meta['dynasty']}）。\n"
            f"历史背景：{hc.get('era_background', '')}\n"
            f"典型历史场景：{hc.get('typical_setting', '')}\n"
            f"关联人物与服饰：{hc.get('associated_figures_and_attire', '')}\n"
            f"时代穿帮警示：{'；'.join(hc.get('anachronism_warnings', []))}"
        )
        chunks.append(
            {
                "chunk_id": f"{aid}__historical_context",
                "chunk_type": "historical_context",
                "fact_level": "academic_consensus",
                "source_ids": [s["source_id"] for s in sources],
                "text": context_text,
                "metadata": base_meta,
            }
        )

    # 3. Narrative cues & action chain chunk
    if nc and (nc.get("historical_events_or_usage") or nc.get("suggested_shots")):
        shots_desc = "；".join(
            f"镜头{s['shot_id']}({s['shot_role']}): {s['scene_summary']} [动作: {s['primary_motion']}]"
            for s in nc.get("suggested_shots", [])
        )
        boundary = nc.get("fact_vs_inference_boundary", {})
        narrative_text = (
            f"文物：{base_meta['name_zh']}（{base_meta['dynasty']}）叙事与动作线索。\n"
            f"历史典故与用途：{nc.get('historical_events_or_usage', '')}\n"
            f"可视觉化动作链：{' -> '.join(nc.get('visualizable_action_chain', []))}\n"
            f"已核验事实：{'；'.join(boundary.get('verified_facts', []))}\n"
            f"合理演绎边界：{'；'.join(boundary.get('reasonable_dramatization', []))}\n"
            f"推荐分镜参考：{shots_desc}"
        )
        chunks.append(
            {
                "chunk_id": f"{aid}__narrative_cues",
                "chunk_type": "narrative_cues",
                "fact_level": "academic_consensus",
                "source_ids": [s["source_id"] for s in sources],
                "text": narrative_text,
                "metadata": base_meta,
            }
        )

    # 4. Authoritative source passages (fine-grained provenance chunks)
    for p in record.get("source_passages", []):
        src = sources_map.get(p["source_id"], {})
        src_label = f"{src.get('institution_or_author', '')}《{src.get('title', p['source_id'])}》"
        passage_text = (
            f"文物：{base_meta['name_zh']}（{base_meta['dynasty']}）权威原文证据 [{p['topic']}]。\n"
            f"出处：{src_label}。\n"
            f"内容：{p['content']}"
        )
        chunks.append(
            {
                "chunk_id": f"{aid}__{p['passage_id']}",
                "chunk_type": f"source_passage:{p['topic']}",
                "fact_level": p.get("fact_level", "official_record"),
                "source_ids": [p["source_id"]],
                "source_label": src_label,
                "text": passage_text,
                "metadata": base_meta,
            }
        )

    return chunks


def _load_extended_records(existing_ids: set[str]) -> list[dict]:
    """Load optional Tier-3 JSONL records from data/corpus_extended/ without colliding with core IDs."""
    if not EXTENDED_CORPUS_DIR.exists():
        return []
    records: list[dict] = []
    seen = set(existing_ids)
    for jf in sorted(EXTENDED_CORPUS_DIR.glob("*.jsonl")):
        with jf.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                rec = json.loads(line)
                aid = rec.get("artifact_id", "")
                if not aid or aid in seen:
                    continue
                rec.setdefault("kb_tier", "bronze")
                seen.add(aid)
                records.append(rec)
    return records


def build_sqlite_catalog(
    core_records: list[dict],
    extended_records: list[dict],
    all_chunks: list[dict],
    all_triples: list[dict],
    db_path: Path = SQLITE_CATALOG_PATH,
) -> dict:
    """Build a zero-dependency SQLite catalog (metadata + FTS5 chunks + lightweight KG triples)."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()

    conn = sqlite3.connect(str(db_path))
    try:
        cur = conn.cursor()
        cur.executescript(
            """
            CREATE TABLE artifacts (
                artifact_id TEXT PRIMARY KEY,
                name_zh TEXT NOT NULL,
                name_en TEXT,
                dynasty TEXT,
                dynasty_norm TEXT,
                category TEXT,
                category_norm TEXT,
                museum TEXT,
                kb_tier TEXT,
                source_url TEXT,
                record_json TEXT NOT NULL
            );
            CREATE INDEX idx_artifacts_dynasty ON artifacts(dynasty_norm);
            CREATE INDEX idx_artifacts_category ON artifacts(category_norm);
            CREATE INDEX idx_artifacts_tier ON artifacts(kb_tier);

            CREATE TABLE kg_triples (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                artifact_id TEXT NOT NULL,
                subject TEXT NOT NULL,
                relation TEXT NOT NULL,
                object TEXT NOT NULL,
                evidence_source_id TEXT
            );
            CREATE INDEX idx_kg_artifact ON kg_triples(artifact_id);
            CREATE INDEX idx_kg_relation ON kg_triples(relation);

            CREATE TABLE chunks (
                chunk_id TEXT PRIMARY KEY,
                artifact_id TEXT NOT NULL,
                chunk_type TEXT NOT NULL,
                kb_tier TEXT NOT NULL,
                text TEXT NOT NULL
            );
            CREATE INDEX idx_chunks_artifact ON chunks(artifact_id);
            """
        )

        fts_enabled = False
        try:
            cur.execute(
                "CREATE VIRTUAL TABLE chunks_fts USING fts5(chunk_id UNINDEXED, artifact_id UNINDEXED, name_zh, text)"
            )
            fts_enabled = True
        except sqlite3.OperationalError:
            fts_enabled = False

        for rec in core_records + extended_records:
            m = rec.get("metadata", {})
            sources = m.get("sources", [])
            primary_url = next((s.get("url", "") for s in sources if s.get("url")), "")
            cur.execute(
                """
                INSERT OR REPLACE INTO artifacts
                (artifact_id, name_zh, name_en, dynasty, dynasty_norm, category, category_norm, museum, kb_tier, source_url, record_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rec["artifact_id"],
                    m.get("name_zh", rec["artifact_id"]),
                    m.get("name_en", ""),
                    m.get("dynasty", ""),
                    m.get("dynasty_norm") or normalize_dynasty(m.get("dynasty", "")),
                    m.get("category", ""),
                    m.get("category_norm") or normalize_category(m.get("category", "")),
                    m.get("collection_museum", ""),
                    infer_kb_tier(rec),
                    primary_url,
                    json.dumps(rec, ensure_ascii=False),
                ),
            )

        for t in all_triples:
            cur.execute(
                """
                INSERT INTO kg_triples (artifact_id, subject, relation, object, evidence_source_id)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    t["artifact_id"],
                    t["subject"],
                    t["relation"],
                    t["object"],
                    t.get("evidence_source_id", ""),
                ),
            )

        for ch in all_chunks:
            meta = ch["metadata"]
            cur.execute(
                "INSERT OR REPLACE INTO chunks (chunk_id, artifact_id, chunk_type, kb_tier, text) VALUES (?, ?, ?, ?, ?)",
                (ch["chunk_id"], meta["artifact_id"], ch["chunk_type"], meta.get("kb_tier", "silver"), ch["text"]),
            )
            if fts_enabled:
                cur.execute(
                    "INSERT INTO chunks_fts (chunk_id, artifact_id, name_zh, text) VALUES (?, ?, ?, ?)",
                    (ch["chunk_id"], meta["artifact_id"], meta["name_zh"], ch["text"]),
                )

        conn.commit()
    finally:
        conn.close()

    return {
        "sqlite_path": str(db_path),
        "fts5_enabled": fts_enabled,
        "total_artifacts": len(core_records) + len(extended_records),
        "total_chunks": len(all_chunks),
        "total_triples": len(all_triples),
    }


def build_index(include_extended: bool = False, build_sqlite: bool = True) -> dict:
    CHUNKS_DIR.mkdir(parents=True, exist_ok=True)
    files = sorted(ARTIFACTS_DIR.glob("*.json"))
    core_records: list[dict] = []
    core_chunks: list[dict] = []
    all_triples: list[dict] = []

    dynasty_dist: Counter[str] = Counter()
    category_dist: Counter[str] = Counter()
    tier_dist: Counter[str] = Counter()
    museum_dist: Counter[str] = Counter()

    for fp in files:
        record = json.loads(fp.read_text(encoding="utf-8"))
        core_records.append(record)
        core_chunks.extend(chunk_artifact(record))

        m = record.get("metadata", {})
        dynasty_dist[m.get("dynasty_norm") or normalize_dynasty(m.get("dynasty", ""))] += 1
        category_dist[m.get("category_norm") or normalize_category(m.get("category", ""))] += 1
        tier_dist[infer_kb_tier(record)] += 1
        if m.get("collection_museum"):
            museum_dist[m["collection_museum"]] += 1

        for triple in extract_kg_triples(record):
            all_triples.append({"artifact_id": record["artifact_id"], **triple})

    # Pre-compute lightweight TF-IDF stats for zero-dependency offline inspection
    df: Counter[str] = Counter()
    for ch in core_chunks:
        toks = set(tokenize_multilingual(ch["text"]))
        for t in toks:
            df[t] += 1

    # Core chunks.jsonl stays strictly aligned with data/artifacts/*.json for full compatibility
    with CHUNKS_PATH.open("w", encoding="utf-8") as f:
        for ch in core_chunks:
            f.write(json.dumps(ch, ensure_ascii=False) + "\n")

    extended_records: list[dict] = []
    extended_chunks: list[dict] = []
    if include_extended:
        core_ids = {r["artifact_id"] for r in core_records}
        extended_records = _load_extended_records(core_ids)
        for rec in extended_records:
            extended_chunks.extend(chunk_artifact(rec))
            m = rec.get("metadata", {})
            dynasty_dist[m.get("dynasty_norm") or normalize_dynasty(m.get("dynasty", ""))] += 1
            category_dist[m.get("category_norm") or normalize_category(m.get("category", ""))] += 1
            tier_dist[infer_kb_tier(rec)] += 1
            if m.get("collection_museum"):
                museum_dist[m["collection_museum"]] += 1
            for triple in extract_kg_triples(rec):
                all_triples.append({"artifact_id": rec["artifact_id"], **triple})

        with EXTENDED_CHUNKS_PATH.open("w", encoding="utf-8") as f:
            for ch in core_chunks + extended_chunks:
                f.write(json.dumps(ch, ensure_ascii=False) + "\n")

    with KG_TRIPLES_PATH.open("w", encoding="utf-8") as f:
        for t in all_triples:
            f.write(json.dumps(t, ensure_ascii=False) + "\n")

    sqlite_info = None
    if build_sqlite:
        sqlite_info = build_sqlite_catalog(
            core_records=core_records,
            extended_records=extended_records,
            all_chunks=core_chunks + extended_chunks,
            all_triples=all_triples,
        )

    stats = {
        "num_artifacts": len(core_records),
        "num_chunks": len(core_chunks),
        "vocab_size": len(df),
        "chunk_types": dict(Counter(ch["chunk_type"].split(":")[0] for ch in core_chunks)),
        "artifacts": [fp.stem for fp in files],
        "num_extended_artifacts": len(extended_records),
        "num_extended_chunks": len(extended_chunks),
        "num_kg_triples": len(all_triples),
    }
    STATS_PATH.write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")

    overview = {
        "core_artifacts": len(core_records),
        "extended_artifacts": len(extended_records),
        "total_artifacts": len(core_records) + len(extended_records),
        "core_chunks": len(core_chunks),
        "extended_chunks": len(extended_chunks),
        "kg_triples": len(all_triples),
        "tiers": dict(tier_dist),
        "dynasties": dict(dynasty_dist),
        "categories": dict(category_dist),
        "top_museums": dict(museum_dist.most_common(15)),
        "sqlite": sqlite_info,
    }
    KB_OVERVIEW_PATH.write_text(json.dumps(overview, ensure_ascii=False, indent=2), encoding="utf-8")
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Build aspect-aware chunks, KG triples, and SQLite catalog.")
    parser.add_argument(
        "--include-extended",
        action="store_true",
        help="Also compile Tier-3 data/corpus_extended/*.jsonl into extended_chunks.jsonl and kb_catalog.sqlite",
    )
    parser.add_argument("--no-sqlite", action="store_true", help="Skip SQLite catalog generation")
    args = parser.parse_args()

    stats = build_index(include_extended=args.include_extended, build_sqlite=not args.no_sqlite)
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
