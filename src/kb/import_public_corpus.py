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


def _safe_json(raw: str, default):
    if not raw:
        return default
    try:
        return json.loads(raw)
    except Exception:
        return default


def convert_npm_opendata_row(row: dict) -> dict | None:
    """Parse National Palace Museum Open Data (danqing-ai/NPM-Artifacts-zh) structured CSV rows."""
    name_raw = _clean_text(row.get("文物名称", ""))
    uid = _clean_text(row.get("UniqueID", ""))
    url = _clean_text(row.get("URL", "")) or "https://digitalarchive.npm.gov.tw/"
    basic = _safe_json(row.get("基本資料", ""), {})
    dims_list = _safe_json(row.get("典藏尺寸", ""), [])
    mat_list = _safe_json(row.get("質地", ""), [])
    themes_list = _safe_json(row.get("主題", ""), [])
    tech_list = _safe_json(row.get("技法", ""), [])
    refs = _safe_json(row.get("參考資料", ""), {})

    pinming = str(basic.get("品名") or name_raw)
    lines = [x.strip() for x in pinming.splitlines() if x.strip()]
    name_zh = _clean_text(lines[0] if lines else name_raw).replace("\u3000", " ").strip()
    name_en = _clean_text(lines[1]) if len(lines) > 1 else name_zh
    if not name_zh:
        return None

    author = _clean_text(str(basic.get("作者") or ""))
    cat_raw = _clean_text(str(basic.get("分類") or "繪畫"))
    dynasty_norm = normalize_dynasty(name_zh)
    cat_norm = normalize_category(f"{cat_raw} {name_zh}")

    dims_str = "；".join(
        f"{d.get('位置', '')}:{d.get('尺寸(公分)', '')}cm"
        for d in (dims_list if isinstance(dims_list, list) else [])[:3]
        if isinstance(d, dict) and d.get("尺寸(公分)")
    ) or "详见故宫公开档案"

    mats = sorted(
        {
            _clean_text(str(m.get("質地", "")))
            for m in (mat_list if isinstance(mat_list, list) else [])
            if isinstance(m, dict) and m.get("質地")
        }
    )
    techs = sorted(
        {
            _clean_text(str(t.get("技法", "")))
            for t in (tech_list if isinstance(tech_list, list) else [])
            if isinstance(t, dict) and t.get("技法")
        }
    )
    motifs = sorted(
        {
            _clean_text(str(t.get("主題(第二層)") or t.get("主題(第一層)") or ""))
            for t in (themes_list if isinstance(themes_list, list) else [])
            if isinstance(t, dict) and (t.get("主題(第二層)") or t.get("主題(第一層)"))
        }
    )[:6]

    intro = ""
    if isinstance(refs, dict):
        intro = _clean_text(str(refs.get("內容簡介") or ""))
        if not intro and isinstance(refs.get("收藏著錄"), list):
            intro = "收藏著錄：" + "；".join(str(x) for x in refs["收藏著錄"][:3])

    material_and_craft = "、".join(mats + techs) if (mats or techs) else cat_raw
    shape_desc = (
        f"品名：{name_zh}。作者：{author or '佚名'}。分類：{cat_raw}。"
        f"質地與技法：{material_and_craft}。主題元素：{'、'.join(motifs) if motifs else '傳統題材'}。"
    )
    full_passage = (shape_desc + (" " + intro if intro else "")).strip()

    aid = f"bronze_npm_{uid}" if uid.isdigit() else _slugify_id("bronze_npm", name_zh, uid)
    sid = "src_npm_opendata"
    rec = {
        "artifact_id": aid,
        "kb_tier": "bronze",
        "metadata": {
            "name_zh": name_zh,
            "name_en": name_en,
            "aliases": [basic.get("文物統一編號", "")] if basic.get("文物統一編號") else [],
            "dynasty": dynasty_norm,
            "dynasty_norm": dynasty_norm,
            "date_range": dynasty_norm,
            "excavation_site": "故宮傳世典藏",
            "collection_museum": "故宫博物院开放数据（NPM Open Data）",
            "category": cat_raw,
            "category_norm": cat_norm,
            "sources": [
                {
                    "source_id": sid,
                    "title": f"NPM Open Data：{name_zh}",
                    "institution_or_author": "National Palace Museum Open Data (danqing-ai/NPM-Artifacts-zh)",
                    "type": "museum_official",
                    "url": url,
                }
            ],
        },
        "visual_spec": {
            "dimensions": dims_str,
            "material_and_craft": material_and_craft,
            "shape_structure": shape_desc[:360],
            "key_motifs": motifs or [cat_norm, dynasty_norm],
            "color_palette": "详见传统书画设色与馆藏原图",
            "visual_prompt_en": f"{dynasty_norm} Chinese traditional painting/artifact {name_en}, museum archival photography",
            "negative_constraints": [f"禁止偏离{dynasty_norm}{cat_norm}的真实题材与材质特征"],
        },
        "historical_context": {
            "era_background": (intro or f"{dynasty_norm}{author or ''}传世{cat_raw}典藏作品。")[:400],
            "typical_setting": f"{dynasty_norm}历史文化与宫廷收藏语境",
            "associated_figures_and_attire": author or f"{dynasty_norm}历史人物",
            "anachronism_warnings": [f"禁止混入非{dynasty_norm}时期的时代错位元素"],
        },
        "narrative_cues": {
            "historical_events_or_usage": (intro or shape_desc)[:360],
            "visualizable_action_chain": [],
            "fact_vs_inference_boundary": {
                "verified_facts": [f"{name_zh}（{dynasty_norm}，{material_and_craft}）"],
                "reasonable_dramatization": [],
            },
            "suggested_shots": [],
        },
        "source_passages": [
            {
                "passage_id": "p1",
                "source_id": sid,
                "topic": "overview",
                "content": full_passage[:700],
                "fact_level": "official_record",
            }
        ],
        "media_assets": {"reference_images": [], "motion_reference_videos": [], "lora_weights": {}},
    }
    rec["kg_triples"] = extract_kg_triples(rec)
    return rec


def convert_ciqi_grouped_records(rows: list[dict]) -> list[dict]:
    """Group CiQi-VQA test/train rows by image or conversation into rich unique porcelain Bronze records."""
    grouped: dict[str, dict] = {}
    train_records: list[dict] = []

    for r in rows:
        imgs = r.get("images") or []
        img_key = imgs[0] if isinstance(imgs, list) and imgs else str(r.get("id", ""))

        # Case 1: CiQi-VQA train conversational format (`messages`)
        if "messages" in r:
            user_txt = ""
            asst_txt = ""
            for msg in r.get("messages", []):
                parts = msg.get("content", [])
                joined = " ".join(
                    p.get("text", "") for p in parts if isinstance(p, dict) and p.get("type") == "text"
                ).strip()
                if msg.get("role") == "user" and not user_txt:
                    user_txt = joined
                elif msg.get("role") == "assistant" and not asst_txt:
                    asst_txt = joined
            if len(asst_txt) < 30:
                continue

            # Extract canonical porcelain name from bold or last summary line
            name_zh = ""
            m_name = re.search(r"(?:名称|命名为|称为|标准名称)[：:为是\s]*[《「\*]*([^\n。，,\*《》]{4,28})", asst_txt)
            if m_name:
                name_zh = _clean_text(m_name.group(1)).strip("“”\"'：:* ")
            if not name_zh:
                m_bold = re.findall(r"\*\*([^*]{4,24})\*\*", asst_txt)
                for b in reversed(m_bold):
                    if any(k in b for k in ("碗", "瓶", "盘", "杯", "壶", "罐", "尊", "洗", "炉", "枕", "盒", "瓷", "窑")):
                        name_zh = _clean_text(b)
                        break
            if not name_zh:
                dyn_guess = normalize_dynasty(asst_txt[:120])
                name_zh = f"{dyn_guess}古瓷器标本_{hashlib.md5(img_key.encode('utf-8')).hexdigest()[:6]}"

            dynasty_norm = normalize_dynasty(f"{name_zh} {asst_txt[:120]}")
            aid = _slugify_id("bronze_ciqi_tr", name_zh, img_key)
            sid = "src_ciqi_vqa"
            rec = {
                "artifact_id": aid,
                "kb_tier": "bronze",
                "metadata": {
                    "name_zh": name_zh,
                    "name_en": f"{dynasty_norm} Chinese Porcelain {name_zh}",
                    "aliases": [],
                    "dynasty": dynasty_norm,
                    "dynasty_norm": dynasty_norm,
                    "date_range": dynasty_norm,
                    "excavation_site": "CiQi-VQA 开源瓷器鉴赏数据集",
                    "collection_museum": "CiQi-VQA 学术基准库（SII-Monument-Valley）",
                    "category": "陶瓷器",
                    "category_norm": "陶瓷器",
                    "sources": [
                        {
                            "source_id": sid,
                            "title": f"CiQi-VQA 瓷器专家鉴赏档案：{name_zh}",
                            "institution_or_author": "SII-Monument-Valley/CiQi-VQA",
                            "type": "academic_paper",
                            "url": "https://huggingface.co/datasets/SII-Monument-Valley/CiQi-VQA",
                        }
                    ],
                },
                "visual_spec": {
                    "dimensions": "详见原瓷器图谱",
                    "material_and_craft": f"{dynasty_norm}古代陶瓷工艺",
                    "shape_structure": _clean_text(asst_txt)[:420],
                    "key_motifs": ["陶瓷器", dynasty_norm],
                    "color_palette": "详见釉色鉴赏描述",
                    "visual_prompt_en": f"{dynasty_norm} Chinese antique porcelain {name_zh}, authentic museum ceramic photography",
                    "negative_constraints": [f"禁止偏离{dynasty_norm}瓷器真实器型、釉色与纹饰特征"],
                },
                "historical_context": {
                    "era_background": f"{dynasty_norm}制瓷工艺代表器物（CiQi-VQA 专家标注）。",
                    "typical_setting": f"{dynasty_norm}窑口烧造或宫廷/文人陈设语境",
                    "associated_figures_and_attire": f"{dynasty_norm}制瓷工匠与使用人群",
                    "anachronism_warnings": [f"禁止混入非{dynasty_norm}时期的器型或釉彩"],
                },
                "narrative_cues": {
                    "historical_events_or_usage": _clean_text(asst_txt)[:360],
                    "visualizable_action_chain": [],
                    "fact_vs_inference_boundary": {
                        "verified_facts": [f"{name_zh}（{dynasty_norm}，陶瓷器）"],
                        "reasonable_dramatization": [],
                    },
                    "suggested_shots": [],
                },
                "source_passages": [
                    {
                        "passage_id": "p1",
                        "source_id": sid,
                        "topic": "craft_and_appearance",
                        "content": _clean_text(asst_txt)[:700],
                        "fact_level": "academic_consensus",
                    }
                ],
                "media_assets": {"reference_images": [], "motion_reference_videos": [], "lora_weights": {}},
            }
            rec["kg_triples"] = extract_kg_triples(rec)
            train_records.append(rec)
            continue

        # Case 2: CiQi-VQA test structured attribute QA rows (`type` in overall/dynasty/kiln/color/pattern/shape)
        entry = grouped.setdefault(img_key, {"attrs": {}, "img": img_key})
        t = str(r.get("type") or "other")
        gt = _clean_text(str(r.get("ground_truth") or ""))
        if gt:
            entry["attrs"][t] = gt

    out_records: list[dict] = []
    for img_key, entry in grouped.items():
        attrs = entry["attrs"]
        name_zh = attrs.get("overall") or " ".join(
            attrs.get(k, "") for k in ("dynasty", "emperor", "kiln", "color", "pattern", "shape") if attrs.get(k)
        ).strip()
        if not name_zh or len(name_zh) < 3:
            continue
        dynasty_raw = attrs.get("dynasty") or attrs.get("emperor") or name_zh
        dynasty_norm = normalize_dynasty(dynasty_raw)
        kiln = attrs.get("kiln", "")
        color = attrs.get("color", "")
        pattern = attrs.get("pattern", "")
        shape = attrs.get("shape", "")
        emperor = attrs.get("emperor", "")

        craft_parts = [x for x in (kiln, color, shape) if x]
        motifs = [x for x in (pattern, color, shape, kiln) if x] or ["陶瓷器", dynasty_norm]
        summary = (
            f"标准命名：{name_zh}。朝代：{dynasty_raw}"
            + (f"（{emperor}）" if emperor else "")
            + (f"，窑口：{kiln}" if kiln else "")
            + (f"，釉色：{color}" if color else "")
            + (f"，纹饰：{pattern}" if pattern else "")
            + (f"，器型：{shape}" if shape else "")
            + "。"
        )
        aid = _slugify_id("bronze_ciqi", name_zh, img_key)
        sid = "src_ciqi_vqa"
        rec = {
            "artifact_id": aid,
            "kb_tier": "bronze",
            "metadata": {
                "name_zh": name_zh,
                "name_en": f"{dynasty_norm} Chinese Porcelain {name_zh}",
                "aliases": [],
                "dynasty": dynasty_raw,
                "dynasty_norm": dynasty_norm,
                "date_range": f"{dynasty_norm}{('·' + emperor) if emperor else ''}",
                "excavation_site": kiln or "CiQi-VQA 瓷器学术标准库",
                "collection_museum": "CiQi-VQA 学术基准库（SII-Monument-Valley）",
                "category": "陶瓷器",
                "category_norm": "陶瓷器",
                "sources": [
                    {
                        "source_id": sid,
                        "title": f"CiQi-VQA 瓷器结构化标注：{name_zh}",
                        "institution_or_author": "SII-Monument-Valley/CiQi-VQA",
                        "type": "academic_paper",
                        "url": "https://huggingface.co/datasets/SII-Monument-Valley/CiQi-VQA",
                    }
                ],
            },
            "visual_spec": {
                "dimensions": "详见原瓷器标本",
                "material_and_craft": "、".join(craft_parts) or "古代陶瓷工艺",
                "shape_structure": summary,
                "key_motifs": motifs[:5],
                "color_palette": color or "详见釉色标注",
                "visual_prompt_en": f"{dynasty_norm} Chinese antique porcelain {name_zh}, glaze {color or 'traditional'}, authentic museum ceramic",
                "negative_constraints": [
                    f"禁止偏离{name_zh}的真实釉色（{color or '原釉色'}）与器型（{shape or '原器型'}）"
                ],
            },
            "historical_context": {
                "era_background": f"{dynasty_norm}{kiln}代表性陶瓷器物，收录于 CiQi-VQA 专家鉴赏集。",
                "typical_setting": f"{dynasty_norm}制瓷窑场或宫廷日常陈设",
                "associated_figures_and_attire": f"{dynasty_norm}制瓷工匠与文人雅士",
                "anachronism_warnings": [f"禁止混入非{dynasty_norm}朝代特征"],
            },
            "narrative_cues": {
                "historical_events_or_usage": summary,
                "visualizable_action_chain": [],
                "fact_vs_inference_boundary": {
                    "verified_facts": [summary],
                    "reasonable_dramatization": [],
                },
                "suggested_shots": [],
            },
            "source_passages": [
                {
                    "passage_id": "p1",
                    "source_id": sid,
                    "topic": "craft_and_appearance",
                    "content": summary,
                    "fact_level": "academic_consensus",
                }
            ],
            "media_assets": {"reference_images": [], "motion_reference_videos": [], "lora_weights": {}},
        }
        rec["kg_triples"] = extract_kg_triples(rec)
        out_records.append(rec)

    return out_records + train_records


def main() -> int:
    parser = argparse.ArgumentParser(description="Import Tier-3 public heritage corpora into data/corpus_extended/.")
    parser.add_argument("--input", required=True, type=str, help="Input CSV / JSON / JSONL file path")
    parser.add_argument(
        "--format",
        required=True,
        choices=["museum_table", "npm_opendata", "ciqi_vqa", "ciqi_vqa_grouped", "chinaheritaqa"],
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
    parser.add_argument("--limit", type=int, default=0, help="Max imported records to keep (0 = all)")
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

    imported: list[dict] = []
    seen_ids: set[str] = set(core_ids)
    seen_names: set[str] = set(core_names)
    skipped_counter: Counter[str] = Counter()

    if args.format == "ciqi_vqa_grouped":
        candidates = convert_ciqi_grouped_records(rows)
    else:
        candidates = []
        for row in rows:
            if args.format == "museum_table":
                rec = convert_museum_row(row, args.source_name, args.source_url)
            elif args.format == "npm_opendata":
                rec = convert_npm_opendata_row(row)
            else:
                rec = convert_academic_qa_row(row, args.format)
            if rec is None:
                skipped_counter["empty_or_invalid"] += 1
                continue
            candidates.append(rec)

    for rec in candidates:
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
        if args.limit and len(imported) >= args.limit:
            break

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
