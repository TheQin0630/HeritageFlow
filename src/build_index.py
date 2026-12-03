#!/usr/bin/env python3
"""Aspect-aware chunking and local index builder for the Cultural Artifact RAG KB."""

import json
import math
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ARTIFACTS_DIR = ROOT / "data" / "artifacts"
CHUNKS_DIR = ROOT / "data" / "chunks"
CHUNKS_PATH = CHUNKS_DIR / "chunks.jsonl"
STATS_PATH = CHUNKS_DIR / "index_stats.json"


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
    vs = record["visual_spec"]
    hc = record["historical_context"]
    nc = record["narrative_cues"]
    sources_map = {s["source_id"]: s for s in m["sources"]}

    base_meta = {
        "artifact_id": aid,
        "name_zh": m["name_zh"],
        "name_en": m["name_en"],
        "aliases": m.get("aliases", []),
        "dynasty": m["dynasty"],
        "museum": m["collection_museum"],
        "category": m["category"],
    }

    chunks: list[dict] = []

    # 1. Visual specification chunk (critical for subject consistency & negative constraints)
    visual_text = (
        f"文物：{m['name_zh']}（{m['name_en']}，别名：{'、'.join(m.get('aliases', []))}）。"
        f"朝代：{m['dynasty']}（{m['date_range']}），现藏{m['collection_museum']}，出土于{m['excavation_site']}。\n"
        f"尺寸：{vs['dimensions']}。\n"
        f"材质与工艺：{vs['material_and_craft']}。\n"
        f"器型结构：{vs['shape_structure']}。\n"
        f"核心纹饰：{'；'.join(vs['key_motifs'])}。\n"
        f"色彩特征：{vs['color_palette']}。\n"
        f"视觉禁忌：{'；'.join(vs['negative_constraints'])}。\n"
        f"English Visual Anchor: {vs['visual_prompt_en']}"
    )
    chunks.append(
        {
            "chunk_id": f"{aid}__visual_spec",
            "chunk_type": "visual_spec",
            "fact_level": "official_record",
            "source_ids": [s["source_id"] for s in m["sources"]],
            "text": visual_text,
            "metadata": base_meta,
        }
    )

    # 2. Historical context & anachronism guard chunk
    context_text = (
        f"文物：{m['name_zh']}（{m['dynasty']}）。\n"
        f"历史背景：{hc['era_background']}\n"
        f"典型历史场景：{hc['typical_setting']}\n"
        f"关联人物与服饰：{hc['associated_figures_and_attire']}\n"
        f"时代穿帮警示：{'；'.join(hc['anachronism_warnings'])}"
    )
    chunks.append(
        {
            "chunk_id": f"{aid}__historical_context",
            "chunk_type": "historical_context",
            "fact_level": "academic_consensus",
            "source_ids": [s["source_id"] for s in m["sources"]],
            "text": context_text,
            "metadata": base_meta,
        }
    )

    # 3. Narrative cues & action chain chunk
    shots_desc = "；".join(
        f"镜头{s['shot_id']}({s['shot_role']}): {s['scene_summary']} [动作: {s['primary_motion']}]"
        for s in nc["suggested_shots"]
    )
    narrative_text = (
        f"文物：{m['name_zh']}（{m['dynasty']}）叙事与动作线索。\n"
        f"历史典故与用途：{nc['historical_events_or_usage']}\n"
        f"可视觉化动作链：{' -> '.join(nc['visualizable_action_chain'])}\n"
        f"已核验事实：{'；'.join(nc['fact_vs_inference_boundary']['verified_facts'])}\n"
        f"合理演绎边界：{'；'.join(nc['fact_vs_inference_boundary']['reasonable_dramatization'])}\n"
        f"推荐分镜参考：{shots_desc}"
    )
    chunks.append(
        {
            "chunk_id": f"{aid}__narrative_cues",
            "chunk_type": "narrative_cues",
            "fact_level": "academic_consensus",
            "source_ids": [s["source_id"] for s in m["sources"]],
            "text": narrative_text,
            "metadata": base_meta,
        }
    )

    # 4. Authoritative source passages (fine-grained provenance chunks)
    for p in record["source_passages"]:
        src = sources_map.get(p["source_id"], {})
        src_label = f"{src.get('institution_or_author', '')}《{src.get('title', p['source_id'])}》"
        passage_text = (
            f"文物：{m['name_zh']}（{m['dynasty']}）权威原文证据 [{p['topic']}]。\n"
            f"出处：{src_label}。\n"
            f"内容：{p['content']}"
        )
        chunks.append(
            {
                "chunk_id": f"{aid}__{p['passage_id']}",
                "chunk_type": f"source_passage:{p['topic']}",
                "fact_level": p["fact_level"],
                "source_ids": [p["source_id"]],
                "source_label": src_label,
                "text": passage_text,
                "metadata": base_meta,
            }
        )

    return chunks


def build_index() -> dict:
    CHUNKS_DIR.mkdir(parents=True, exist_ok=True)
    files = sorted(ARTIFACTS_DIR.glob("*.json"))
    all_chunks: list[dict] = []

    for fp in files:
        record = json.loads(fp.read_text(encoding="utf-8"))
        all_chunks.extend(chunk_artifact(record))

    # Pre-compute lightweight TF-IDF stats for zero-dependency offline inspection
    df = Counter()
    for ch in all_chunks:
        toks = set(tokenize_multilingual(ch["text"]))
        for t in toks:
            df[t] += 1

    with CHUNKS_PATH.open("w", encoding="utf-8") as f:
        for ch in all_chunks:
            f.write(json.dumps(ch, ensure_ascii=False) + "\n")

    stats = {
        "num_artifacts": len(files),
        "num_chunks": len(all_chunks),
        "vocab_size": len(df),
        "chunk_types": dict(Counter(ch["chunk_type"].split(":")[0] for ch in all_chunks)),
        "artifacts": [fp.stem for fp in files],
    }
    STATS_PATH.write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    return stats


if __name__ == "__main__":
    stats = build_index()
    print(json.dumps(stats, ensure_ascii=False, indent=2))
