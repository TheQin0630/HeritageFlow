#!/usr/bin/env python3
"""Tier-3 large-scale public corpus importer for HeritageFlow (museum catalogs, CiQi-VQA, ChinaHeritaQA).

Zero external dependencies: uses only Python stdlib (csv, json, hashlib, re, pathlib).
Outputs standardized Bronze-tier records into `data/corpus_extended/*.jsonl` so they scale
RAG retrieval & benchmarking cleanly without modifying hand-curated Tier-1/2 JSON files.

Examples:
  # Import a museum CSV/JSONL catalog (e.g. Palace Museum Digital Archive export)
  python3 -m src.kb.import_public_corpus --input palace_export.csv --format museum_table --source-name "故宫博物院数字文物库" --source-url "https://digicol.dpm.org.cn/"

  # Import HuggingFace CiQi-VQA or ChinaHeritaQA JSON/JSONL file
  python3 -m src.kb.import_public_corpus --input ciqi_vqa.jsonl --format ciqi_vqa --limit 500

  # Rebuild extended index + SQLite FTS5 catalog right after import
  python3 -m src.kb.import_public_corpus --input museum_catalog.jsonl --format museum_table --rebuild-index
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.kb.build_index import EXTENDED_CORPUS_DIR, build_index
from src.kb.taxonomy import (
    check_ook_collision,
    extract_kg_triples,
    normalize_category,
    normalize_dynasty,
)
from src.paths import ARTIFACTS_DIR


def _slugify_id(prefix: str, name: str, extra: str = "") -> str:
    ascii_part = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    h = hashlib.sha1(f"{name}|{extra}".encode("utf-8")).hexdigest()[:8]
    if ascii_part and len(ascii_part) >= 4:
        return f"{prefix}_{ascii_part[:24]}_{h}"
    return f"{prefix}_{h}"


def _clean_text(text: str) -> str:
    if not text:
        return ""
    text = re.sub(r"<[^>]+>", " ", str(text))
    text = re.sub(r"\s+", " ", text).strip()
    # Remove common webpage boilerplate noise
    for noise in ("版权所有", "回到顶部", "分享到", "打印本页", "上一件", "下一件"):
        text = text.replace(noise, "")
    return text.strip()


def _read_rows(path: Path) -> list[dict]:
    suf = path.suffix.lower()
    if suf == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as f:
            return [dict(r) for r in csv.DictReader(f)]
    if suf == ".jsonl":
        rows = []
        with path.open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    rows.append(json.loads(line))
        return rows
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("data", "items", "records", "annotations", "examples"):
            if isinstance(data.get(key), list):
                return data[key]
    raise ValueError(f"无法识别的数据结构：{path}")


def _pick(row: dict, keys: tuple[str, ...], default: str = "") -> str:
    for k in keys:
        v = row.get(k)
        if v is not None and str(v).strip():
            return _clean_text(str(v))
    return default


def convert_museum_row(row: dict, source_name: str, default_url: str) -> dict | None:
    name_zh = _pick(row, ("name_zh", "name", "title", "文物名称", "名称", "藏品名称"))
    if not name_zh:
        return None
    dynasty_raw = _pick(row, ("dynasty", "era", "period", "年代", "朝代", "时代"), "未知")
    dynasty_norm = normalize_dynasty(dynasty_raw)
    cat_raw = _pick(row, ("category", "type", "类别", "分类", "质地", "材质"), "文物")
    cat_norm = normalize_category(f"{cat_raw} {name_zh}")
    museum = _pick(row, ("collection_museum", "museum", "收藏单位", "博物馆", "现藏地"), source_name)
    desc = _pick(row, ("description", "desc", "intro", "简介", "描述", "外观描述", "藏品说明"))
    hist = _pick(row, ("historical_context", "history", "历史背景", "文化背景", "典故"), "")
    dims = _pick(row, ("dimensions", "size", "尺寸", "规格"), "详见馆藏档案")
    site = _pick(row, ("excavation_site", "origin", "出土地点", "来源"), "馆藏传世/详见档案")
    url = _pick(row, ("source_url", "url", "link", "链接"), default_url)
    img_url = _pick(row, ("image_url", "img", "image", "图片链接"), "")

    if not desc and not hist:
        return None

    aid = _pick(row, ("artifact_id", "id"))
    if not aid or not re.match(r"^[a-z0-9_]+$", aid):
        aid = _slugify_id("bronze_mus", name_zh, f"{dynasty_norm}|{museum}")

    sid = f"src_{hashlib.md5(source_name.encode('utf-8')).hexdigest()[:6]}"
    rec = {
        "artifact_id": aid,
        "kb_tier": "bronze",
        "metadata": {
            "name_zh": name_zh,
            "name_en": _pick(row, ("name_en", "title_en"), name_zh),
            "aliases": [],
            "dynasty": dynasty_raw,
            "dynasty_norm": dynasty_norm,
            "date_range": dynasty_raw,
            "excavation_site": site,
            "collection_museum": museum,
            "category": cat_raw,
            "category_norm": cat_norm,
            "sources": [
                {
                    "source_id": sid,
                    "title": f"{source_name}：{name_zh}",
                    "institution_or_author": museum,
                    "type": "museum_official",
                    "url": url,
                }
            ],
        },
        "visual_spec": {
            "dimensions": dims,
            "material_and_craft": cat_raw,
            "shape_structure": desc[:400],
            "key_motifs": [cat_norm, dynasty_norm],
            "color_palette": "详见官方馆藏外观记录",
            "visual_prompt_en": f"{dynasty_norm} Chinese cultural artifact {name_zh}, authentic museum photography",
            "negative_constraints": [f"禁止偏离{dynasty_norm}{cat_norm}的真实器型与官方外观描述"],
        },
        "historical_context": {
            "era_background": hist or f"{dynasty_norm}代表性{cat_norm}藏品，现藏{museum}。",
            "typical_setting": f"{dynasty_norm}历史语境或博物馆展陈空间",
            "associated_figures_and_attire": f"{dynasty_norm}历史人物与服饰",
            "anachronism_warnings": [f"禁止混入非{dynasty_norm}时期的时代错位元素"],
        },
        "narrative_cues": {
            "historical_events_or_usage": hist or desc[:300],
            "visualizable_action_chain": [f"特写展示{name_zh}器型与细节", f"过渡至{dynasty_norm}历史语境"],
            "fact_vs_inference_boundary": {
                "verified_facts": [f"{name_zh}，{dynasty_raw}，现藏{museum}"],
                "reasonable_dramatization": ["展陈光影与历史氛围镜头"],
            },
            "suggested_shots": [],
        },
        "source_passages": [
            {
                "passage_id": "p1",
                "source_id": sid,
                "topic": "overview",
                "content": (desc + (" " + hist if hist else "")).strip(),
                "fact_level": "official_record",
            }
        ],
        "media_assets": {
            "reference_images": [img_url] if img_url else [],
            "motion_reference_videos": [],
            "lora_weights": {},
        },
    }
    rec["kg_triples"] = extract_kg_triples(rec)
    return rec


def convert_academic_qa_row(row: dict, dataset_format: str) -> dict | None:
    """Convert CiQi-VQA or ChinaHeritaQA rows into Bronze-tier retrieval records."""
    question = _pick(row, ("question", "query", "prompt", "问题"))
    answer = _pick(row, ("answer", "response", "label", "ground_truth", "答案"))
    context = _pick(row, ("context", "description", "caption", "knowledge", "背景", "描述"))
    title = _pick(row, ("artifact_name", "name", "title", "object", "entity", "文物名称"))

    combined = " ".join(x for x in (title, context, question, answer) if x).strip()
    if len(combined) < 8:
        return None

    is_ciqi = dataset_format == "ciqi_vqa"
    dataset_label = "CiQi-VQA" if is_ciqi else "ChinaHeritaQA"
    default_cat = "陶瓷器" if is_ciqi else normalize_category(combined)
    dynasty_norm = normalize_dynasty(combined)

    if not title:
        # Derive a compact Chinese/English title from context or question
        m_title = re.search(r"《([^》]{2,20})》", combined)
        title = m_title.group(1) if m_title else combined[:18]

    aid = _slugify_id(f"bronze_{dataset_format}", title, question[:40])
    sid = f"src_{dataset_format}"
    rec = {
        "artifact_id": aid,
        "kb_tier": "bronze",
        "metadata": {
            "name_zh": title,
            "name_en": title,
            "aliases": [],
            "dynasty": dynasty_norm,
            "dynasty_norm": dynasty_norm,
            "date_range": dynasty_norm,
            "excavation_site": "学术公开数据集收录",
            "collection_museum": f"{dataset_label} 学术基准库",
            "category": default_cat,
            "category_norm": default_cat,
            "sources": [
                {
                    "source_id": sid,
                    "title": f"{dataset_label} 开源学术数据集条目",
                    "institution_or_author": dataset_label,
                    "type": "academic_paper",
                    "url": "https://huggingface.co/",
                }
            ],
        },
        "visual_spec": {
            "dimensions": "详见原数据集",
            "material_and_craft": default_cat,
            "shape_structure": (context or answer)[:360],
            "key_motifs": [default_cat, dynasty_norm],
            "color_palette": "详见原视觉标注",
            "visual_prompt_en": f"{dynasty_norm} Chinese cultural heritage artifact ({default_cat})",
            "negative_constraints": [f"禁止违背{dataset_label}标注事实"],
        },
        "historical_context": {
            "era_background": context or f"{dataset_label} 知识问答条目：{question}",
            "typical_setting": f"{dynasty_norm}历史文化语境",
            "associated_figures_and_attire": "",
            "anachronism_warnings": [f"禁止偏离{dynasty_norm}历史常识"],
        },
        "narrative_cues": {
            "historical_events_or_usage": f"问答知识：{question} -> {answer}".strip(),
            "visualizable_action_chain": [],
            "fact_vs_inference_boundary": {
                "verified_facts": [f"{question}：{answer}" if question and answer else combined[:160]],
                "reasonable_dramatization": [],
            },
            "suggested_shots": [],
        },
        "source_passages": [
            {
                "passage_id": "p1",
                "source_id": sid,
                "topic": "overview",
                "content": f"问题：{question}\n答案：{answer}\n背景：{context}".strip(),
                "fact_level": "academic_consensus",
            }
        ],
        "media_assets": {
            "reference_images": [_pick(row, ("image", "image_path", "img_path"))] if _pick(row, ("image", "image_path", "img_path")) else [],
            "motion_reference_videos": [],
            "lora_weights": {},
        },
    }
    rec["kg_triples"] = extract_kg_triples(rec)
    return rec


def main() -> int:
    parser = argparse.ArgumentParser(description="Import Tier-3 public heritage corpora into data/corpus_extended/.")
    parser.add_argument("--input", required=True, type=str, help="Input CSV / JSON / JSONL file path")
    parser.add_argument(
        "--format",
        required=True,
        choices=["museum_table", "ciqi_vqa", "chinaheritaqa"],
        help="Input schema preset",
    )
    parser.add_argument("--source-name", type=str, default="博物馆公开数字藏品库", help="Authority name for museum_table")
    parser.add_argument("--source-url", type=str, default="https://digicol.dpm.org.cn/", help="Default official URL")
    parser.add_argument(
        "--output",
        type=str,
        default=None,
        help="Output JSONL path (default: data/corpus_extended/bronze_<format>.jsonl)",
    )
    parser.add_argument("--limit", type=int, default=0, help="Max records to import (0 = all)")
    parser.add_argument("--allow-ook", action="store_true", help="Do not filter out OOK holdout artifacts")
    parser.add_argument(
        "--rebuild-index",
        action="store_true",
        help="Automatically rebuild extended chunks + SQLite FTS5 catalog after import",
    )
    args = parser.parse_args()

    in_path = Path(args.input).expanduser().resolve()
    if not in_path.exists():
        raise SystemExit(f"输入文件不存在：{in_path}")

    out_path = (
        Path(args.output).expanduser().resolve()
        if args.output
        else (EXTENDED_CORPUS_DIR / f"bronze_{args.format}.jsonl")
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # Collect existing core artifact names/IDs so we never duplicate Tier-1/2 records
    core_ids: set[str] = set()
    core_names: set[str] = set()
    for fp in ARTIFACTS_DIR.glob("*.json"):
        rec = json.loads(fp.read_text(encoding="utf-8"))
        core_ids.add(rec["artifact_id"])
        core_names.add(rec["metadata"]["name_zh"].strip())

    rows = _read_rows(in_path)
    if args.limit and args.limit > 0:
        rows = rows[: args.limit]

    imported: list[dict] = []
    seen_ids: set[str] = set(core_ids)
    seen_names: set[str] = set(core_names)
    skipped_counter: Counter[str] = Counter()

    for row in rows:
        rec = (
            convert_museum_row(row, args.source_name, args.source_url)
            if args.format == "museum_table"
            else convert_academic_qa_row(row, args.format)
        )
        if rec is None:
            skipped_counter["empty_or_invalid"] += 1
            continue
        aid = rec["artifact_id"]
        name_zh = rec["metadata"]["name_zh"].strip()
        if aid in seen_ids or name_zh in seen_names:
            skipped_counter["duplicate"] += 1
            continue
        if not args.allow_ook and check_ook_collision(name_zh):
            skipped_counter["blocked_ook_holdout"] += 1
            continue
        seen_ids.add(aid)
        seen_names.add(name_zh)
        imported.append(rec)

    with out_path.open("w", encoding="utf-8") as f:
        for rec in imported:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    print(f"[OK] 导入完成：{len(imported)} 条 Tier-3 Bronze 记录 -> {out_path}")
    print(f"     跳过统计：{dict(skipped_counter)}")

    if args.rebuild_index:
        print("[POST] 正在重建扩展索引与 SQLite FTS5 目录...")
        stats = build_index(include_extended=True, build_sqlite=True)
        print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
