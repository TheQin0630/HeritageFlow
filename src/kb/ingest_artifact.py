#!/usr/bin/env python3
"""Semi-automated KB ingestion CLI: authoritative source text + optional images -> validated artifact JSON & index.

Examples:
  # Preview & validate a new artifact record without modifying data/artifacts/
  python3 -m src.kb.ingest_artifact --name "后母戊鼎" --source-text "中国国家博物馆藏商代晚期青铜方鼎..." --dry-run

  # Ingest from a museum description file + bind reference images + auto-rebuild RAG index
  python3 -m src.kb.ingest_artifact --name "清明上河图" --source-file intro.txt --ref-images img1.jpg img2.jpg
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.kb.build_index import build_index
from src.kb.retriever import ArtifactHybridRetriever
from src.kb.validate_kb import basic_validate
from src.paths import ARTIFACTS_DIR, REFERENCE_IMAGES_DIR, SCHEMA_PATH
from src.planner.planner import (
    call_llm_json,
    export_causvid_bundle,
    generate_grounded_plan_offline,
    load_dotenv,
)


def build_ingestion_messages(
    name_zh: str,
    source_text: str,
    artifact_id_hint: str | None = None,
    source_title: str | None = None,
    source_institution: str | None = None,
    source_url: str | None = None,
) -> list[dict]:
    schema_obj = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    system_prompt = (
        "You are an authoritative Cultural Heritage Knowledge Base Curator for HeritageFlow.\n"
        "Convert the user-provided museum/archaeological source text into a strictly valid JSON record "
        "conforming 100% to the provided JSON Schema.\n"
        "Critical rules:\n"
        "1. NEVER fabricate dimensions, weights, excavation years, or inscriptions not supported by the source text "
        "or established museum consensus; if an optional detail is unknown, omit optional fields or state conservatively.\n"
        "2. `artifact_id` MUST match `^[a-z0-9_]+$` (e.g. `shang_houmuwu_ding`, `northern_song_qingming_scroll`).\n"
        "3. `metadata.sources[].type` MUST be one of: "
        "`museum_official`, `archaeological_report`, `historical_text`, `academic_paper`, `national_database`. "
        "For `metadata.sources[].url`, ONLY provide a genuine artifact-specific detail sub-link (e.g. `https://www.dpm.org.cn/collection/.../228200.html`); "
        "NEVER put a bare museum homepage root URL (like `https://www.dpm.org.cn/` or `https://www.chnmuseum.cn/`) — omit `url` if the exact sub-link is unknown.\n"
        "4. `source_passages[].topic` MUST be one of: "
        "`overview`, `craft_and_appearance`, `historical_record`, `excavation_and_value`, `usage_and_ritual`.\n"
        "5. `source_passages[].fact_level` MUST be one of: "
        "`official_record`, `primary_historical_text`, `academic_consensus`.\n"
        "6. Every `source_id` referenced in `source_passages` and `narrative_cues.suggested_shots` MUST exist in `metadata.sources`.\n"
        "7. `visual_spec.visual_prompt_en` MUST be a rich, purely POSITIVE English visual anchor (pure English, no 'no/without' clauses).\n"
        "8. Write `visual_spec.negative_constraints` and `historical_context.anachronism_warnings` in specific, concrete Chinese "
        "(starting with '禁止...'), matching the rest of the knowledge base.\n"
        "9. Explicitly separate `verified_facts` from `reasonable_dramatization`.\n"
        f"\nTarget JSON Schema:\n{json.dumps(schema_obj, ensure_ascii=False)}"
    )
    meta_hints = []
    if artifact_id_hint:
        meta_hints.append(f"Preferred artifact_id: {artifact_id_hint}")
    if source_title:
        meta_hints.append(f"Primary Source Title: {source_title}")
    if source_institution:
        meta_hints.append(f"Primary Institution/Author: {source_institution}")
    if source_url:
        meta_hints.append(f"Source URL: {source_url}")
    hints_str = "\n".join(meta_hints)

    user_prompt = (
        f"Artifact Name (ZH): {name_zh}\n"
        f"{hints_str}\n\n"
        f"Authoritative Source Material:\n{source_text.strip()}"
    )
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Ingest a new cultural artifact into HeritageFlow KB via LLM + Schema validation")
    parser.add_argument("--name", required=True, help="文物中文标准名称（如：后母戊鼎）")
    parser.add_argument("--artifact-id", default=None, help="可选自定义 artifact_id（默认由模型按朝代+英文名自动生成）")
    parser.add_argument("--source-text", default=None, help="直接粘贴博物馆官网/考古报告权威介绍文本")
    parser.add_argument("--source-file", default=None, help="从本地文本/Markdown文件读取权威资料")
    parser.add_argument("--source-title", default=None, help="权威来源标题（如：中国国家博物馆藏品档案）")
    parser.add_argument("--source-institution", default=None, help="权威机构或作者（如：中国国家博物馆）")
    parser.add_argument("--source-url", default=None, help="权威来源链接（可选）")
    parser.add_argument("--ref-images", nargs="*", default=[], help="可选：1~N 张真品参考图本地路径，自动归档至 data/reference_images/<id>/")
    parser.add_argument("--model", default=os.environ.get("LLM_MODEL", "deepseek-chat"))
    parser.add_argument("--overwrite", action="store_true", help="允许覆盖同 artifact_id 的已有档案")
    parser.add_argument("--dry-run", action="store_true", help="仅调用 LLM 提取并执行 Schema 校验与预览，不写入知识库")
    args = parser.parse_args()

    texts: list[str] = []
    if args.source_text:
        texts.append(args.source_text)
    if args.source_file:
        sf = Path(args.source_file).expanduser().resolve()
        if not sf.exists():
            raise SystemExit(f"未找到来源文件：{sf}")
        texts.append(sf.read_text(encoding="utf-8"))
    if not texts:
        raise SystemExit("请至少提供 --source-text \"...\" 或 --source-file <path> 作为权威资料输入。")

    combined_source = "\n\n".join(texts)
    print(f"[1/4] 调用 {args.model} 提取结构化文物档案：{args.name} ...", flush=True)
    messages = build_ingestion_messages(
        name_zh=args.name,
        source_text=combined_source,
        artifact_id_hint=args.artifact_id,
        source_title=args.source_title,
        source_institution=args.source_institution,
        source_url=args.source_url,
    )
    record = call_llm_json(messages, model=args.model)["parsed"]

    if args.artifact_id:
        record["artifact_id"] = args.artifact_id
    aid = record.get("artifact_id", "")
    if not re.match(r"^[a-z0-9_]+$", aid):
        raise SystemExit(f"生成的 artifact_id 不合法：'{aid}'（需满足 ^[a-z0-9_]+$）")

    record.setdefault("media_assets", {"reference_images": [], "motion_reference_videos": [], "lora_weights": {}})
    staged_rel_paths: list[str] = []
    for img_str in args.ref_images:
        src_img = Path(img_str).expanduser().resolve()
        if not src_img.exists():
            raise SystemExit(f"参考图不存在：{src_img}")
        staged_rel_paths.append(f"data/reference_images/{aid}/{src_img.name}")
    if staged_rel_paths:
        record["media_assets"]["reference_images"] = staged_rel_paths

    print(f"[2/4] 执行 Schema 与引用完整性校验（artifact_id={aid}）...", flush=True)
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    errors = basic_validate(record, schema)
    if errors:
        raise SystemExit("Schema 校验未通过：\n  - " + "\n  - ".join(errors))
    print("      [OK] Schema 校验 100% 通过！", flush=True)

    if args.dry_run:
        print("\n=== [DRY-RUN] 生成并校验通过的文物档案预览 ===")
        print(json.dumps(record, ensure_ascii=False, indent=2))
        return

    out_json_path = ARTIFACTS_DIR / f"{aid}.json"
    if out_json_path.exists() and not args.overwrite:
        raise SystemExit(f"档案 {out_json_path} 已存在；如需覆盖请显式添加 --overwrite。")

    if args.ref_images:
        dest_ref_dir = REFERENCE_IMAGES_DIR / aid
        dest_ref_dir.mkdir(parents=True, exist_ok=True)
        for img_str in args.ref_images:
            src_img = Path(img_str).expanduser().resolve()
            shutil.copy2(src_img, dest_ref_dir / src_img.name)

    out_json_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[3/4] 已写入知识库档案：{out_json_path}", flush=True)

    stats = build_index()
    print(f"[4/4] 已重建混合检索索引：共 {stats['num_artifacts']} 件文物、{stats['num_chunks']} 条分块", flush=True)

    retriever = ArtifactHybridRetriever()
    m = record["metadata"]
    pack = retriever.get_knowledge_pack(f"请为{m['dynasty']}{m['name_zh']}设计多镜头历史叙事视频规划", top_k=4)
    plan = generate_grounded_plan_offline(f"请为{m['dynasty']}{m['name_zh']}设计多镜头历史叙事视频规划", pack)
    exported = export_causvid_bundle(plan)
    print(f"      已同步导出 CausVid 路由清单：{exported['manifest']}", flush=True)


if __name__ == "__main__":
    main()
