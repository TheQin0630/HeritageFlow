#!/usr/bin/env python3
"""Run No-RAG vs RAG-Enhanced multi-shot planning ablation with DeepSeek (OpenAI-compatible API)."""

import argparse
import json
import os
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.kb.retriever import ArtifactHybridRetriever
from src.paths import ABLATION_REPORTS_DIR as REPORT_DIR, ENV_PATH


def load_dotenv(env_path: Path = ENV_PATH) -> None:
    """Zero-dependency .env loader (does not overwrite already-exported env vars)."""
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


def call_deepseek(messages: list[dict], model: str, temperature: float = 0.2) -> dict:
    load_dotenv()
    api_key = os.environ.get("DEEPSEEK_API_KEY") or os.environ.get("OPENAI_API_KEY")
    base_url = os.environ.get("OPENAI_BASE_URL", "https://api.deepseek.com/v1").rstrip("/")
    if not api_key or "your-deepseek-api-key" in api_key:
        raise RuntimeError(
            f"未检测到有效 API Key。请在 {ENV_PATH} 中填入 DEEPSEEK_API_KEY，"
            "或在终端执行 export DEEPSEEK_API_KEY=sk-xxx"
        )

    payload = json.dumps(
        {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "response_format": {"type": "json_object"},
        },
        ensure_ascii=False,
    ).encode("utf-8")

    req = urllib.request.Request(
        f"{base_url}/chat/completions",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
    )
    with urllib.request.urlopen(req, timeout=90) as resp:
        body = json.loads(resp.read().decode("utf-8"))
        content = body["choices"][0]["message"]["content"]
        return {
            "parsed": json.loads(content),
            "usage": body.get("usage", {}),
        }


def build_no_rag_messages(user_request: str) -> list[dict]:
    system_prompt = (
        "你是一位文物短视频分镜规划师。请根据用户请求输出一个 3 镜头（shots）的 JSON 视频分镜规划。\n"
        "必须返回严格 JSON，包含字段：\n"
        "{\n"
        '  "artifact_summary": "一句话概述文物外观、材质、年代与典故",\n'
        '  "global_visual_prompt_en": "用于视频生成模型的英文主体外观描述",\n'
        '  "negative_prompt_en": "需要避免的视觉错误（英文）",\n'
        '  "shots": [\n'
        '    {"shot_id": 1, "scene_zh": "...", "prompt_en": "...", "motion_en": "...", "evidence_citation": "如有来源请注明，无则填none"}\n'
        "  ]\n"
        "}"
    )
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_request},
    ]


def build_rag_messages(user_request: str, knowledge_pack: dict) -> list[dict]:
    artifact = knowledge_pack["primary_artifact"]
    evidence_block = "\n\n".join(
        f"[{c['chunk_id']} | {c['fact_level']} | sources={','.join(c['source_ids'])}]\n{c['text']}"
        for c in knowledge_pack["evidence_chunks"]
    )
    system_prompt = (
        "你是一位知识增强的文物叙事视频规划师（Knowledge-Enhanced Narrative Video Planner）。\n"
        "你必须严格依据检索到的权威文物档案与史料证据，输出 3 镜头（shots）的 JSON 视频分镜规划：\n"
        "1. 严格保持 visual_prompt_en 中的材质、器型、纹饰与比例；\n"
        "2. 严格落实所有 negative_constraints（防视觉幻觉）与 anachronism_warnings（防时代穿帮）；\n"
        "3. 每个镜头必须标注对应的 evidence_source_ids，并区分 verified_facts 与 reasonable_dramatization。\n"
        "必须返回严格 JSON，包含字段：\n"
        "{\n"
        '  "artifact_summary": "依据权威档案的一句话概述",\n'
        '  "global_visual_prompt_en": "融合权威视觉锚点的英文主体描述",\n'
        '  "negative_prompt_en": "由知识库禁忌与穿帮警示转化的逗号分隔英文短标签（禁止写完整句子，例如: fully golden ewer, modern kettle, missing silver chain, Qing dynasty costume）",\n'
        '  "fact_vs_inference": {"verified_facts": [], "reasonable_dramatization": []},\n'
        '  "shots": [\n'
        '    {"shot_id": 1, "scene_zh": "...", "prompt_en": "...", "motion_en": "...", "evidence_citation": ["source_id"]}\n'
        "  ]\n"
        "}"
    )
    user_prompt = (
        f"用户请求：{user_request}\n\n"
        f"【检索命中文物】{artifact['name_zh']}（{artifact['name_en']}，{artifact['dynasty']}，{artifact['museum']}）\n"
        f"【权威英文视觉锚点】{artifact['visual_prompt_en']}\n"
        f"【视觉禁忌（必须规避）】{json.dumps(artifact['negative_constraints'], ensure_ascii=False)}\n"
        f"【时代穿帮警示】{json.dumps(artifact['anachronism_warnings'], ensure_ascii=False)}\n\n"
        f"【权威检索证据】\n{evidence_block}"
    )
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]


def render_markdown_report(
    query: str,
    model: str,
    knowledge_pack: dict,
    no_rag_res: dict,
    rag_res: dict,
) -> str:
    art = knowledge_pack["primary_artifact"]
    no_rag = no_rag_res["parsed"]
    rag = rag_res["parsed"]
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    lines = [
        f"# 知识增强分镜规划消融对比报告：{art['name_zh']}",
        "",
        f"- **实验时间**：{ts}",
        f"- **调用模型**：`{model}`",
        f"- **测试指令**：{query}",
        f"- **RAG 检索命中**：`{art['artifact_id']}`（证据块：`{', '.join(c['chunk_id'] for c in knowledge_pack['evidence_chunks'])}`）",
        f"- **Token 消耗**：No-RAG `{no_rag_res['usage']}` vs RAG `{rag_res['usage']}`",
        "",
        "---",
        "",
        "## 一、核心指标对比总览",
        "",
        "| 对比维度 | Baseline（无 RAG） | Ours（知识增强 RAG） |",
        "| :--- | :--- | :--- |",
        f"| **文物概述** | {no_rag.get('artifact_summary', '')} | {rag.get('artifact_summary', '')} |",
        f"| **主体英文视觉锚点** | {no_rag.get('global_visual_prompt_en', '')} | {rag.get('global_visual_prompt_en', '')} |",
        f"| **负向防幻觉约束** | {no_rag.get('negative_prompt_en', '')} | {rag.get('negative_prompt_en', '')} |",
        f"| **事实/演绎边界显式拆分** | 无 | 有（{len(rag.get('fact_vs_inference', {}).get('verified_facts', []))} 条史实 / {len(rag.get('fact_vs_inference', {}).get('reasonable_dramatization', []))} 条演绎） |",
        "",
        "## 二、分镜规划逐镜头对比",
        "",
        "### 1. Baseline（无 RAG）",
        "```json",
        json.dumps(no_rag.get("shots", []), ensure_ascii=False, indent=2),
        "```",
        "",
        "### 2. Ours（知识增强 RAG）",
        "```json",
        json.dumps(rag.get("shots", []), ensure_ascii=False, indent=2),
        "```",
        "",
        "## 三、知识库核验基准（Ground Truth 禁忌与史料）",
        "",
        "- **视觉禁忌**：",
        *[f"  - {x}" for x in art["negative_constraints"]],
        "- **时代穿帮警示**：",
        *[f"  - {x}" for x in art["anachronism_warnings"]],
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Compare No-RAG vs RAG narrative planning with DeepSeek")
    parser.add_argument("query", type=str, help="User narrative request")
    parser.add_argument("--top-k", type=int, default=4)
    parser.add_argument("--model", type=str, default=os.environ.get("LLM_MODEL", "deepseek-chat"))
    args = parser.parse_args()

    retriever = ArtifactHybridRetriever()
    pack = retriever.get_knowledge_pack(args.query, top_k=args.top_k)
    if not pack["primary_artifact"]:
        raise SystemExit("未在知识库中检索到匹配文物。")

    print(f"[1/2] Calling {args.model} (No-RAG Baseline)...")
    no_rag_res = call_deepseek(build_no_rag_messages(args.query), model=args.model)

    print(f"[2/2] Calling {args.model} (RAG-Enhanced)...")
    rag_res = call_deepseek(build_rag_messages(args.query, pack), model=args.model)

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    aid = pack["primary_artifact"]["artifact_id"]
    report_path = REPORT_DIR / f"{aid}_ablation.md"
    json_path = REPORT_DIR / f"{aid}_ablation.json"
    report_md = render_markdown_report(args.query, args.model, pack, no_rag_res, rag_res)
    report_path.write_text(report_md, encoding="utf-8")
    json_path.write_text(
        json.dumps(
            {
                "query": args.query,
                "model": args.model,
                "artifact_id": aid,
                "retrieved_evidence_ids": [c["chunk_id"] for c in pack["evidence_chunks"]],
                "no_rag": no_rag_res,
                "rag": rag_res,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Done! Report saved to: {report_path} (raw JSON: {json_path})")


if __name__ == "__main__":
    main()
