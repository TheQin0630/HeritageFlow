#!/usr/bin/env python3
"""Batch automated KB expansion CLI for HeritageFlow (Tier-1/2 structured JSON ingestion).

Features:
- Generates a curated 48-artifact Tier-2 starter manifest (`--init-manifest`) covering Neolithic -> Qing
  and all 8 museum categories while strictly avoiding the 8 holdout Out-of-KB evaluation artifacts.
- Batch ingests JSONL or CSV manifests with DeepSeek/OpenAI-compatible LLM extraction.
- Enforces Out-of-KB holdout protection, JSON Schema validation with automatic 1-shot LLM self-repair,
  resumable skipping of existing IDs, concurrent workers, reference image staging, and index rebuilding.

Examples:
  # 1) Generate the curated 48-artifact Tier-2 starter manifest
  python3 -m src.kb.batch_ingest --init-manifest

  # 2) Dry-run 2 artifacts to verify LLM extraction + schema compliance without writing files
  python3 -m src.kb.batch_ingest --manifest data/ingest/manifests/tier2_candidates_48.jsonl --limit 2 --dry-run

  # 3) Batch ingest the first 10 artifacts with 3 concurrent workers and rebuild index
  python3 -m src.kb.batch_ingest --manifest data/ingest/manifests/tier2_candidates_48.jsonl --limit 10 --workers 3

  # 4) Resume and finish all remaining artifacts in the manifest
  python3 -m src.kb.batch_ingest --manifest data/ingest/manifests/tier2_candidates_48.jsonl --workers 4
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.kb.build_index import build_index
from src.kb.ingest_artifact import build_ingestion_messages
from src.kb.taxonomy import (
    CANONICAL_CATEGORIES,
    CANONICAL_DYNASTIES,
    check_ook_collision,
    extract_kg_triples,
    normalize_category,
    normalize_dynasty,
)
from src.kb.tier2_catalog_seed import TIER2_CANDIDATES_48
from src.kb.validate_kb import basic_validate
from src.paths import ARTIFACTS_DIR, DATA_DIR, OUTPUTS_DIR, REFERENCE_IMAGES_DIR, SCHEMA_PATH
from src.planner.planner import call_llm_json, load_dotenv

INGEST_DIR = DATA_DIR / "ingest"
DEFAULT_MANIFEST_PATH = INGEST_DIR / "manifests" / "tier2_candidates_48.jsonl"
KB_REPORTS_DIR = OUTPUTS_DIR / "kb_reports"


def init_manifest(out_path: Path = DEFAULT_MANIFEST_PATH, overwrite: bool = False) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists() and not overwrite:
        print(f"[INFO] 候选清单已存在：{out_path}（如需重置请加 --overwrite）")
        return out_path

    # Double-check zero OOK collision before writing starter manifest
    for item in TIER2_CANDIDATES_48:
        hits = check_ook_collision(item["name_zh"])
        if hits:
            raise RuntimeError(f"Starter manifest item {item['artifact_id']} collided with OOK set: {hits}")

    with out_path.open("w", encoding="utf-8") as f:
        for item in TIER2_CANDIDATES_48:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
    print(f"[OK] 已生成 48 件 Tier-2 扩建候选清单：{out_path}")
    return out_path


def load_manifest(path: Path) -> list[dict]:
    if not path.exists():
        raise FileNotFoundError(f"未找到批量清单文件：{path}")
    items: list[dict] = []
    if path.suffix.lower() == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                row = {k.strip(): (v.strip() if isinstance(v, str) else v) for k, v in row.items() if k}
                if row.get("ref_images") and isinstance(row["ref_images"], str):
                    row["ref_images"] = [x.strip() for x in row["ref_images"].split(";") if x.strip()]
                items.append(row)
    else:
        with path.open("r", encoding="utf-8") as f:
            for lineno, line in enumerate(f, 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    items.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise ValueError(f"{path}:{lineno} JSON 解析失败：{exc}") from exc
    return items


def _enrich_prompt_for_tiered_kg(messages: list[dict], item: dict) -> list[dict]:
    extra = (
        "\nAdditional Tiered KB & Lightweight KG requirements:\n"
        f"- Set `kb_tier` to \"{item.get('kb_tier', 'silver')}\".\n"
        f"- Set `metadata.dynasty_norm` strictly to one of: {', '.join(CANONICAL_DYNASTIES)}.\n"
        f"- Set `metadata.category_norm` strictly to one of: {', '.join(CANONICAL_CATEGORIES)}.\n"
        "- Populate `kg_triples` with 4 to 7 concise entity-relation triples using ONLY allowed relations "
        "(belongs_to_dynasty, excavated_at, housed_in, crafted_with, depicts_motif, associated_with_person, "
        "associated_with_event, set_in_scene, similar_to), each citing an existing `evidence_source_id`.\n"
        "- Provide at least 2 `source_passages` and 2-3 `narrative_cues.suggested_shots`.\n"
    )
    return [
        {"role": "system", "content": messages[0]["content"] + extra},
        messages[1],
    ]


def _postprocess_record(record: dict, item: dict) -> dict:
    if item.get("artifact_id"):
        record["artifact_id"] = item["artifact_id"]
    record["kb_tier"] = item.get("kb_tier") or record.get("kb_tier") or "silver"

    m = record.setdefault("metadata", {})
    m["dynasty_norm"] = normalize_dynasty(m.get("dynasty_norm") or m.get("dynasty") or item.get("dynasty", ""))
    m["category_norm"] = normalize_category(m.get("category_norm") or m.get("category") or item.get("category", ""))

    # Ensure primary source URL is preserved if provided in manifest
    src_url = (item.get("source_url") or "").strip()
    sources = m.get("sources") or []
    if src_url and sources and not sources[0].get("url"):
        sources[0]["url"] = src_url

    record.setdefault("media_assets", {"reference_images": [], "motion_reference_videos": [], "lora_weights": {}})
    if not record.get("kg_triples"):
        record["kg_triples"] = extract_kg_triples(record)
    return record


def ingest_single_item(
    item: dict,
    schema: dict,
    model: str,
    overwrite: bool,
    dry_run: bool,
    allow_ook: bool,
    max_retries: int = 1,
) -> dict:
    t0 = time.time()
    name_zh = (item.get("name_zh") or "").strip()
    aid_hint = (item.get("artifact_id") or "").strip() or None
    source_text = (item.get("source_text") or "").strip()
    source_file = (item.get("source_file") or "").strip()
    if not source_text and source_file:
        sf = Path(source_file).expanduser()
        if not sf.is_absolute():
            sf = (DATA_DIR.parent / sf).resolve()
        source_text = sf.read_text(encoding="utf-8").strip()

    if not name_zh or not source_text:
        return {
            "artifact_id": aid_hint or name_zh,
            "name_zh": name_zh,
            "status": "failed",
            "reason": "缺少 name_zh 或 source_text/source_file",
            "elapsed_sec": round(time.time() - t0, 2),
        }

    # 1. Holdout OOK anti-contamination check
    ook_hits = check_ook_collision(name_zh, item.get("aliases") or [])
    if ook_hits and not allow_ook:
        return {
            "artifact_id": aid_hint or name_zh,
            "name_zh": name_zh,
            "status": "blocked_ook",
            "reason": "; ".join(ook_hits),
            "elapsed_sec": round(time.time() - t0, 2),
        }

    # 2. Resumable skip if already exists
    if aid_hint and (ARTIFACTS_DIR / f"{aid_hint}.json").exists() and not overwrite and not dry_run:
        return {
            "artifact_id": aid_hint,
            "name_zh": name_zh,
            "status": "skipped_existing",
            "reason": "已存在（断点续传跳过）",
            "elapsed_sec": round(time.time() - t0, 2),
        }

    base_messages = build_ingestion_messages(
        name_zh=name_zh,
        source_text=source_text,
        artifact_id_hint=aid_hint,
        source_title=item.get("source_title"),
        source_institution=item.get("source_institution") or item.get("collection_museum"),
        source_url=item.get("source_url"),
    )
    messages = _enrich_prompt_for_tiered_kg(base_messages, item)

    last_errors: list[str] = []
    record: dict | None = None
    for attempt in range(max_retries + 1):
        try:
            resp = call_llm_json(messages, model=model)
            candidate = _postprocess_record(resp["parsed"], item)
            aid = candidate.get("artifact_id", "")
            errs = []
            if not re.match(r"^[a-z0-9_]+$", aid):
                errs.append(f"Invalid artifact_id: '{aid}'")
            errs.extend(basic_validate(candidate, schema))
            if not errs:
                record = candidate
                break
            last_errors = errs
            if attempt < max_retries:
                messages = messages + [
                    {"role": "assistant", "content": json.dumps(candidate, ensure_ascii=False)},
                    {
                        "role": "user",
                        "content": (
                            "Your JSON failed validation with the following errors:\n- "
                            + "\n- ".join(errs)
                            + "\nReturn the corrected full JSON object ONLY."
                        ),
                    },
                ]
        except Exception as exc:
            last_errors = [f"LLM/parse exception: {exc}"]
            if attempt < max_retries:
                time.sleep(1.5)

    if record is None:
        return {
            "artifact_id": aid_hint or name_zh,
            "name_zh": name_zh,
            "status": "failed",
            "reason": "; ".join(last_errors),
            "elapsed_sec": round(time.time() - t0, 2),
        }

    aid = record["artifact_id"]
    out_json_path = ARTIFACTS_DIR / f"{aid}.json"
    if out_json_path.exists() and not overwrite and not dry_run:
        return {
            "artifact_id": aid,
            "name_zh": name_zh,
            "status": "skipped_existing",
            "reason": "已存在（断点续传跳过）",
            "elapsed_sec": round(time.time() - t0, 2),
        }

    # Optional reference images staging
    ref_images = item.get("ref_images") or []
    staged_rel_paths: list[str] = []
    for img_str in ref_images:
        src_img = Path(img_str).expanduser()
        if not src_img.is_absolute():
            src_img = (DATA_DIR.parent / src_img).resolve()
        if src_img.exists():
            staged_rel_paths.append(f"data/reference_images/{aid}/{src_img.name}")
            if not dry_run:
                dest_dir = REFERENCE_IMAGES_DIR / aid
                dest_dir.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_img, dest_dir / src_img.name)
    if staged_rel_paths:
        record["media_assets"]["reference_images"] = staged_rel_paths

    if not dry_run:
        out_json_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return {
        "artifact_id": aid,
        "name_zh": record["metadata"]["name_zh"],
        "dynasty_norm": record["metadata"]["dynasty_norm"],
        "category_norm": record["metadata"]["category_norm"],
        "kb_tier": record["kb_tier"],
        "kg_triples": len(record.get("kg_triples", [])),
        "status": "dry_run_ok" if dry_run else "ingested",
        "elapsed_sec": round(time.time() - t0, 2),
    }


def main() -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Batch automated KB expansion CLI for HeritageFlow.")
    parser.add_argument(
        "--init-manifest",
        action="store_true",
        help=f"Generate curated 48-artifact Tier-2 starter manifest at {DEFAULT_MANIFEST_PATH}",
    )
    parser.add_argument(
        "--manifest",
        type=str,
        default=str(DEFAULT_MANIFEST_PATH),
        help="Path to input JSONL or CSV manifest",
    )
    parser.add_argument("--model", type=str, default=os.environ.get("LLM_MODEL", "deepseek-chat"))
    parser.add_argument("--workers", type=int, default=3, help="Concurrent LLM extraction workers (default: 3)")
    parser.add_argument("--limit", type=int, default=0, help="Process at most N items (0 = all)")
    parser.add_argument("--only-ids", nargs="*", default=[], help="Process only specified artifact_id(s)")
    parser.add_argument("--overwrite", action="store_true", help="Overwrite existing artifact JSON / manifest")
    parser.add_argument("--dry-run", action="store_true", help="Validate LLM output without writing artifact JSONs")
    parser.add_argument("--allow-ook", action="store_true", help="Allow artifacts overlapping out_of_kb_queries.json")
    parser.add_argument("--no-rebuild-index", action="store_true", help="Skip index rebuild after ingestion")
    args = parser.parse_args()

    manifest_path = Path(args.manifest).expanduser()
    if not manifest_path.is_absolute():
        manifest_path = (DATA_DIR.parent / manifest_path).resolve()

    if args.init_manifest:
        init_manifest(out_path=manifest_path, overwrite=args.overwrite)
        if not args.limit and not args.only_ids and not args.dry_run:
            return 0

    items = load_manifest(manifest_path)
    if args.only_ids:
        wanted = set(args.only_ids)
        items = [it for it in items if it.get("artifact_id") in wanted or it.get("name_zh") in wanted]
    if args.limit and args.limit > 0:
        items = items[: args.limit]

    if not items:
        print("没有待处理的文物条目。")
        return 0

    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    print(
        f"=== HeritageFlow 批量入库启动 | total={len(items)} | model={args.model} "
        f"| workers={args.workers} | dry_run={args.dry_run} ===",
        flush=True,
    )

    results: list[dict] = []
    max_workers = max(1, min(args.workers, len(items)))
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futs = {
            pool.submit(
                ingest_single_item,
                item,
                schema,
                args.model,
                args.overwrite,
                args.dry_run,
                args.allow_ook,
            ): item
            for item in items
        }
        for idx, fut in enumerate(as_completed(futs), 1):
            res = fut.result()
            results.append(res)
            tag = res["status"].upper()
            extra = res.get("reason") or f"{res.get('dynasty_norm', '')}/{res.get('category_norm', '')}, triples={res.get('kg_triples', 0)}"
            print(f"[{idx:02d}/{len(items):02d}] [{tag:16s}] {res['artifact_id']:36s} | {res['name_zh']} ({extra}) [{res['elapsed_sec']}s]", flush=True)

    counts: dict[str, int] = {}
    for r in results:
        counts[r["status"]] = counts.get(r["status"], 0) + 1

    index_stats = None
    if not args.dry_run and not args.no_rebuild_index and counts.get("ingested", 0) > 0:
        print("\n[POST] 正在重建混合检索索引、轻量知识图谱与 SQLite 目录...", flush=True)
        index_stats = build_index()
        print(
            f"       [OK] 当前核心库：{index_stats['num_artifacts']} 件文物，"
            f"{index_stats['num_chunks']} 条分块，{index_stats['num_kg_triples']} 条 KG 三元组。",
            flush=True,
        )

    KB_REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    report_path = KB_REPORTS_DIR / "batch_ingest_report.json"
    report = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "manifest": str(manifest_path),
        "model": args.model,
        "dry_run": args.dry_run,
        "summary": counts,
        "index_stats": index_stats,
        "results": sorted(results, key=lambda x: x["artifact_id"]),
    }
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n=== 批量入库完成 | 统计: {counts} | 报告: {report_path} ===")
    return 1 if counts.get("failed", 0) > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
