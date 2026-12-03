#!/usr/bin/env python3
"""Knowledge-Enhanced Multi-Shot Narrative Plan Prototype (RAG -> Structured Video Plan)."""

import argparse
import json
import os
import re
import urllib.request
from pathlib import Path

from ablation_compare import load_dotenv
from retriever import ArtifactHybridRetriever

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "data" / "sample_plans"
CAUSVID_EXPORT_DIR = ROOT / "data" / "causvid_exports"
# Video-compile layer (NOT indexed by RAG): per-artifact positive prompts, shot scale, reference images.
CAUSVID_SHOT_SPEC_DIR = ROOT / "data" / "causvid_shot_specs"

# CausVid DMD 4-step inference has no CFG branch, so negations inside the positive prompt
# ("no Qing dynasty costume") ACTIVATE the negated concept. Strip them at compile time.
_NEGATION_CLAUSE = re.compile(
    r"(?:,|;|\.)?\s*\b(?:no|not|without|avoid|never)\b[^,.;]*", flags=re.IGNORECASE
)


def strip_negations(prompt: str) -> tuple[str, list[str]]:
    """Remove 'no X / without X' clauses from a positive prompt. Returns (clean_prompt, removed)."""
    removed = [m.group(0).strip(" ,;.") for m in _NEGATION_CLAUSE.finditer(prompt)]
    clean = _NEGATION_CLAUSE.sub("", prompt)
    clean = re.sub(r"\s{2,}", " ", clean).strip()
    clean = re.sub(r"\s+([,.;])", r"\1", clean)
    if clean and clean[-1] not in ".!?":
        clean += "."
    return clean, removed


def load_shot_spec(artifact_id: str) -> dict | None:
    path = CAUSVID_SHOT_SPEC_DIR / f"{artifact_id}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

# Deterministic English anti-hallucination & anti-anachronism negative prompt baseline
BASE_NEGATIVE_PROMPT_EN = (
    "modern objects, modern glass, anachronistic clothing, Qing dynasty palace, "
    "wrong material texture, distorted proportions, deformed anatomy, blurry details, "
    "flickering artifacts, watermark, text overlay, low quality"
)


def _infer_transition_and_kv_policy(
    idx: int,
    shot: dict,
    prev_shot: dict | None,
    artifact_entities: set[str],
    has_reference: bool = False,
) -> tuple[str, str, bool, str]:
    """Route each shot to a CausVid KV-cache policy.

    Returns (transition_type, kv_cache_policy, reference_anchor_required, routing_reason).
      start              -> init_from_reference (I2V first-frame anchor) / init_fresh
      hard_cut           -> reset_kv_cache (ShotAdapter-style isolation; cross-time jump or cut-in)
      continuous         -> keep_and_decay_kv (same subject, same shot scale)
      return_to_artifact -> reanchor_reference (reset KV and re-anchor on the real artifact image
                            instead of inheriting drifted latents from the dramatized scene)
    """
    motion_lower = shot.get("primary_motion", "").lower()
    role_lower = shot.get("shot_role", "").lower()
    curr_entities = set(shot.get("key_entities", []))

    if idx == 0 or prev_shot is None:
        if has_reference:
            return "start", "init_from_reference", True, "first shot anchored on artifact reference image"
        return "start", "init_from_anchor", True, "first shot (text-only anchor)"

    prev_entities = set(prev_shot.get("key_entities", []))
    shared_entities = curr_entities & prev_entities
    involves_artifact = bool(curr_entities & artifact_entities) or any(
        kw in role_lower for kw in ("artifact", "relief", "craft", "macro", "detail", "sculptural")
    )

    # Returning to the museum artifact after a dramatized scene: re-anchor, never carry drifted latents.
    prev_had_artifact = bool(prev_entities & artifact_entities)
    if (
        "cross-fading" in motion_lower
        or "return" in role_lower
        or (idx >= 2 and involves_artifact and not prev_had_artifact)
    ):
        if has_reference:
            return "return_to_artifact", "reanchor_reference", True, "return to artifact: reset KV + re-anchor on reference image"
        return "return_to_artifact", "reset_kv_cache", True, "return to artifact: reset KV (no reference image)"

    # Same subject: continuous only if the framing stays the same; a scale change is a cut-in (hard cut).
    curr_scale, prev_scale = shot.get("shot_scale"), prev_shot.get("shot_scale")
    if shared_entities:
        if curr_scale and prev_scale and curr_scale != prev_scale:
            return "hard_cut", "reset_kv_cache", involves_artifact, f"cut-in: shot scale {prev_scale} -> {curr_scale}"
        return "continuous", "keep_and_decay_kv", involves_artifact, "same subject, same framing"
    if any(kw in role_lower for kw in ("restoration", "flythrough", "eco_engineering", "climax")):
        return "continuous", "keep_and_decay_kv", involves_artifact, "gradual in-scene evolution"

    # Cross-time / cross-space jump (e.g. museum tabletop -> Tang palace banquet)
    return "hard_cut", "reset_kv_cache", involves_artifact, "cross-time/space jump"


DYNASTY_EN_MAP = {
    "商": "Shang Dynasty",
    "战国": "Warring States period",
    "春秋": "Spring and Autumn period",
    "秦": "Qin Dynasty",
    "西汉": "Western Han Dynasty",
    "东汉": "Eastern Han Dynasty",
    "唐": "Tang Dynasty",
    "北宋": "Northern Song Dynasty",
}

# Positive, era-distinctive visual vocabulary (replaces "no Qing dynasty ..." style negations).
ERA_SCENE_EN = {
    "Tang Dynasty": "grand Tang Dynasty timber palace hall with carved bracket sets and silk lanterns, "
    "court figures in black silk futou caps and vermilion round-collar Tang robes",
    "Qin Dynasty": "Qin Dynasty rammed-earth palace with dark lacquered timber, "
    "figures in black Qin robes and lamellar armor with topknots",
    "Western Han Dynasty": "Western Han palace hall with lacquered red-and-black timber, "
    "figures in layered quju robes with wide sleeves",
    "Eastern Han Dynasty": "Eastern Han hall with lacquered timber, figures in wide-sleeved Han robes",
    "Northern Song Dynasty": "Northern Song timber pavilion with refined ink-wash style interiors, "
    "figures in Song round-collar robes and soft futou caps",
    "Warring States period": "Warring States bronze-age court with lacquered wooden frames, "
    "figures in deep-garment shenyi robes",
    "Spring and Autumn period": "Spring and Autumn bronze-age ritual hall, figures in shenyi robes",
    "Shang Dynasty": "Shang Dynasty rammed-earth ritual hall with bronze vessels and torchlight, "
    "figures in simple woven tunics with bronze ornaments",
}


def _dynasty_to_en(dynasty_zh: str) -> str:
    for key, val in DYNASTY_EN_MAP.items():
        if key in dynasty_zh:
            return val
    return "Ancient China"


def _build_shot_prompt_en(
    artifact: dict,
    shot: dict,
    idx: int,
    transition_type: str,
    reference_anchor_required: bool,
) -> str:
    """Assemble a POSITIVE-ONLY English prompt for Wan2.1/CausVid (no negations: DMD has no CFG branch).

    A KB-authored shot spec prompt (data/causvid_shot_specs) takes precedence over templates.
    """
    if shot.get("prompt_en"):
        return strip_negations(shot["prompt_en"])[0]

    visual_anchor = artifact["visual_prompt_en"].strip().rstrip(".")
    motion = shot["primary_motion"].strip().rstrip(".")
    era = _dynasty_to_en(artifact.get("dynasty", ""))
    era_scene = ERA_SCENE_EN.get(era, f"authentic {era} architecture and period attire")

    if idx == 0 or transition_type == "return_to_artifact":
        prompt = (
            f"Museum documentary shot of {visual_anchor}. "
            f"Camera and motion: {motion}. "
            f"Dark museum background, soft side light, ultra-detailed material texture, the artifact stays still."
        )
    elif reference_anchor_required:
        prompt = (
            f"Historical Chinese {era} scene featuring {visual_anchor}: {motion}. "
            f"{era_scene}, smooth cinematic camera movement, natural physics, filmic color grading."
        )
    else:
        # Pure historical live-action scene (do NOT inject static museum artifact geometry here!)
        prompt = (
            f"Cinematic live-action scene inside a {era_scene}: {motion}. "
            f"Warm candlelight, wide-to-medium cinematic framing, vivid natural motion."
        )
    return strip_negations(prompt)[0]


def _build_negative_prompt_en(artifact: dict) -> str:
    """Map artifact-specific constraints to an English negative prompt.

    NOTE: CausVid DMD 4-step inference does NOT consume negative prompts (no CFG); this field is kept
    for documentation and for CFG-based engines (e.g. CogVideoX/Wan multi-step baselines).
    """
    hints: list[str] = [BASE_NEGATIVE_PROMPT_EN]
    joined_zh = " ".join(
        artifact.get("negative_constraints", []) + artifact.get("anachronism_warnings", [])
    )
    keyword_map = [
        ("全金", "all-gold body, solid brass, overly golden lighting"),
        ("银链", "missing silver chain"),
        ("现代水壶", "modern kettle, blue-and-white porcelain vase"),
        ("战马铠甲", "warhorse armor, medieval European saddle"),
        ("现代玻璃", "modern glass cup"),
        ("塑料", "plastic texture, glossy modern coating"),
        ("霓虹", "neon lights, cyberpunk"),
        ("明清", "Ming or Qing dynasty red wall yellow glazed roof"),
    ]
    for zh_key, en_neg in keyword_map:
        if zh_key in joined_zh:
            hints.append(en_neg)
    return ", ".join(hints)


def export_causvid_bundle(plan: dict, out_dir: Path = CAUSVID_EXPORT_DIR) -> dict[str, Path]:
    """Export CausVid-ready manifest JSON and line-delimited prompt TXT."""
    out_dir.mkdir(parents=True, exist_ok=True)
    aid = plan["target_artifact"]["artifact_id"]

    manifest = {
        "schema_version": "causvid_multishot_v2",
        "engine_target": "CausVid (Wan2.1-T2V-1.3B, 4-step autoregressive)",
        "artifact_id": aid,
        "artifact_name_zh": plan["target_artifact"]["name_zh"],
        "artifact_name_en": plan["target_artifact"]["name_en"],
        "dynasty": plan["target_artifact"]["dynasty"],
        "shot_spec_version": plan.get("shot_spec_version"),
        "prompt_policy": "positive_only (CausVid DMD has no CFG; negations are stripped at compile time)",
        "global_visual_anchor_en": plan["global_constraints"]["visual_anchor_en"],
        "global_negative_prompt_en": plan["global_constraints"]["negative_prompt_en"],
        "negative_prompt_consumed_by_causvid": False,
        "total_chunks": sum(s["chunk_count"] for s in plan["shots"]),
        "estimated_total_duration_sec": round(sum(s["duration_sec"] for s in plan["shots"]), 1),
        "shots": [
            {
                "shot_id": s["shot_id"],
                "shot_role": s["shot_role"],
                "shot_scale": s.get("shot_scale"),
                "transition_type": s["transition_type"],
                "kv_cache_policy": s["kv_cache_policy"],
                "routing_reason": s.get("routing_reason"),
                "chunk_count": s["chunk_count"],
                "duration_sec": s["duration_sec"],
                "reference_anchor_required": s["reference_anchor_required"],
                # Relative to this manifest file's directory.
                "reference_image": s.get("reference_image"),
                "reference_fit": s.get("reference_fit"),
                "shot_prompt_en": s["shot_prompt_en"],
                "negative_prompt_en": s["negative_prompt_en"],
                "scene_summary_zh": s["scene_summary_zh"],
                "evidence_source_ids": s["evidence_source_ids"],
            }
            for s in plan["shots"]
        ],
    }

    manifest_path = out_dir / f"{aid}_causvid_manifest.json"
    prompts_txt_path = out_dir / f"{aid}_causvid_prompts.txt"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    prompts_txt_path.write_text(
        "\n".join(s["shot_prompt_en"] for s in plan["shots"]) + "\n",
        encoding="utf-8",
    )
    return {"manifest": manifest_path, "prompts_txt": prompts_txt_path}


def build_llm_messages(user_request: str, knowledge_pack: dict) -> list[dict]:
    """Build grounded system/user messages for an LLM planner (OpenAI/DeepSeek compatible)."""
    artifact = knowledge_pack["primary_artifact"]
    evidence_block = "\n\n".join(
        f"[{c['chunk_id']} | {c['fact_level']} | sources={','.join(c['source_ids'])}]\n{c['text']}"
        for c in knowledge_pack["evidence_chunks"]
    )
    system_prompt = (
        "You are a Knowledge-Enhanced Cultural Artifact Narrative Video Planner.\n"
        "Strict rules:\n"
        "1. Ground every visual description and historical event strictly in the retrieved evidence.\n"
        "2. Preserve exact artifact material, proportions, and motifs from visual_prompt_en.\n"
        "3. Enforce all negative_constraints and anachronism_warnings.\n"
        "4. Explicitly separate verified_facts from reasonable_dramatization.\n"
        "5. Output valid JSON with global_constraints and shots[].\n"
        "6. For each shot, include downstream CausVid control fields: transition_type "
        "(start/hard_cut/continuous/continuous_return), kv_cache_policy "
        "(init_from_anchor/reset_kv_cache/keep_and_decay_kv), chunk_count (2-3), "
        "shot_prompt_en, and negative_prompt_en."
    )
    user_prompt = (
        f"User Request:\n{user_request}\n\n"
        f"Target Artifact: {artifact['name_zh']} ({artifact['name_en']}, {artifact['dynasty']}, {artifact['museum']})\n"
        f"Visual Anchor (EN): {artifact['visual_prompt_en']}\n"
        f"Negative Constraints: {json.dumps(artifact['negative_constraints'], ensure_ascii=False)}\n"
        f"Anachronism Warnings: {json.dumps(artifact['anachronism_warnings'], ensure_ascii=False)}\n\n"
        f"Retrieved Evidence:\n{evidence_block}"
    )
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]


def generate_grounded_plan_offline(user_request: str, knowledge_pack: dict) -> dict:
    """Deterministic grounded multi-shot plan assembly (zero API cost, reproducible baseline)."""
    artifact = knowledge_pack["primary_artifact"]
    if not artifact:
        raise ValueError("No matching artifact retrieved from KB.")

    negative_prompt_en = _build_negative_prompt_en(artifact)
    spec = load_shot_spec(artifact["artifact_id"])
    source_shots = spec["shots"] if spec else artifact["suggested_shots"]
    first_shot_entities = set(source_shots[0].get("key_entities", [])) if source_shots else set()

    shots = []
    prev_shot = None
    for idx, s in enumerate(source_shots):
        transition_type, kv_cache_policy, ref_anchor, routing_reason = _infer_transition_and_kv_policy(
            idx=idx,
            shot=s,
            prev_shot=prev_shot,
            artifact_entities=first_shot_entities,
            has_reference=bool(s.get("reference_image")),
        )
        chunk_count = 2 if idx == 0 else 3
        duration_sec = round(chunk_count * 1.67, 1)
        shot_prompt_en = _build_shot_prompt_en(
            artifact, s, idx, transition_type, reference_anchor_required=ref_anchor
        )

        shots.append(
            {
                "shot_id": s["shot_id"],
                "shot_role": s["shot_role"],
                "shot_scale": s.get("shot_scale"),
                "scene_summary_zh": s.get("scene_summary_zh") or s["scene_summary"],
                "key_entities": s["key_entities"],
                "primary_motion_en": s["primary_motion"],
                "visual_anchor_en": artifact["visual_prompt_en"],
                "negative_constraints": artifact["negative_constraints"],
                "evidence_source_ids": s["evidence_source_ids"],
                "transition_type": transition_type,
                "kv_cache_policy": kv_cache_policy,
                "routing_reason": routing_reason,
                "chunk_count": chunk_count,
                "duration_sec": duration_sec,
                "reference_anchor_required": ref_anchor,
                "reference_image": s.get("reference_image"),
                "reference_fit": s.get("reference_fit"),
                "shot_prompt_en": shot_prompt_en,
                "negative_prompt_en": negative_prompt_en,
            }
        )
        prev_shot = s

    return {
        "mode": "rag_enhanced_grounded_plan",
        "user_request": user_request,
        "shot_spec_version": spec.get("spec_version") if spec else None,
        "target_artifact": {
            "artifact_id": artifact["artifact_id"],
            "name_zh": artifact["name_zh"],
            "name_en": artifact["name_en"],
            "dynasty": artifact["dynasty"],
            "museum": artifact["museum"],
        },
        "global_constraints": {
            "visual_anchor_en": artifact["visual_prompt_en"],
            "negative_constraints": artifact["negative_constraints"],
            "anachronism_warnings": artifact["anachronism_warnings"],
            "negative_prompt_en": negative_prompt_en,
        },
        "fact_vs_inference_audit": artifact["fact_vs_inference_boundary"],
        "shots": shots,
        "retrieved_evidence_ids": [c["chunk_id"] for c in knowledge_pack["evidence_chunks"]],
        "sources": artifact["sources"],
        "llm_prompt_messages": build_llm_messages(user_request, knowledge_pack),
    }


def call_openai_compatible_llm(messages: list[dict], model: str) -> str:
    load_dotenv()
    api_key = os.environ.get("DEEPSEEK_API_KEY") or os.environ.get("OPENAI_API_KEY")
    base_url = os.environ.get("OPENAI_BASE_URL", "https://api.deepseek.com/v1").rstrip("/")
    if not api_key or "your-deepseek-api-key" in api_key:
        raise RuntimeError(
            "未检测到有效 API Key。请在 HeritageFlow/.env 中配置 DEEPSEEK_API_KEY，"
            "或设置环境变量 DEEPSEEK_API_KEY / OPENAI_API_KEY。"
        )
    payload = json.dumps(
        {
            "model": model,
            "messages": messages,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{base_url}/chat/completions",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        body = json.loads(resp.read().decode("utf-8"))
        return body["choices"][0]["message"]["content"]


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate a Knowledge-Enhanced Narrative Video Plan")
    parser.add_argument("query", nargs="?", type=str, help="User narrative request")
    parser.add_argument("--top-k", type=int, default=4)
    parser.add_argument("--save", action="store_true", help="Save plan JSON to data/sample_plans/")
    parser.add_argument(
        "--export-causvid",
        action="store_true",
        help="Export CausVid-ready manifest JSON & prompts TXT to data/causvid_exports/",
    )
    parser.add_argument(
        "--export-all-causvid",
        action="store_true",
        help="Batch export CausVid manifests & prompts for all artifacts in data/artifacts/",
    )
    parser.add_argument("--use-llm", action="store_true", help="Call OpenAI-compatible LLM API")
    parser.add_argument("--model", type=str, default="deepseek-chat")
    args = parser.parse_args()

    retriever = ArtifactHybridRetriever()

    if args.export_all_causvid:
        artifact_files = sorted((ROOT / "data" / "artifacts").glob("*.json"))
        exported = []
        for path in artifact_files:
            raw = json.loads(path.read_text(encoding="utf-8"))
            name_zh = raw["metadata"]["name_zh"]
            dynasty = raw["metadata"]["dynasty"]
            query = f"请为{dynasty}{name_zh}设计多镜头历史叙事视频规划"
            pack = retriever.get_knowledge_pack(query, top_k=args.top_k)
            plan = generate_grounded_plan_offline(query, pack)
            paths = export_causvid_bundle(plan)
            exported.append(
                {
                    "artifact_id": plan["target_artifact"]["artifact_id"],
                    "num_shots": len(plan["shots"]),
                    "transitions": [s["transition_type"] for s in plan["shots"]],
                    "manifest": str(paths["manifest"]),
                }
            )
        print(json.dumps({"exported_count": len(exported), "items": exported}, ensure_ascii=False, indent=2))
        return

    if not args.query:
        parser.error("query is required unless --export-all-causvid is set.")

    pack = retriever.get_knowledge_pack(args.query, top_k=args.top_k)
    plan = generate_grounded_plan_offline(args.query, pack)

    if args.use_llm:
        raw_llm_output = call_openai_compatible_llm(plan["llm_prompt_messages"], model=args.model)
        plan["llm_generated_plan"] = json.loads(raw_llm_output)

    if args.save:
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        aid = plan["target_artifact"]["artifact_id"]
        out_path = OUT_DIR / f"{aid}_rag_plan.json"
        out_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Saved RAG plan to: {out_path}")

    causvid_paths = None
    if args.export_causvid:
        causvid_paths = export_causvid_bundle(plan)
        print(f"Exported CausVid manifest: {causvid_paths['manifest']}")
        print(f"Exported CausVid prompts:  {causvid_paths['prompts_txt']}")

    print(
        json.dumps(
            {
                "target_artifact": plan["target_artifact"],
                "num_shots": len(plan["shots"]),
                "negative_constraints_count": len(plan["global_constraints"]["negative_constraints"]),
                "anachronism_warnings_count": len(plan["global_constraints"]["anachronism_warnings"]),
                "retrieved_evidence_ids": plan["retrieved_evidence_ids"],
                "shots_preview": [
                    {
                        "shot_id": s["shot_id"],
                        "role": s["shot_role"],
                        "transition": s["transition_type"],
                        "kv_policy": s["kv_cache_policy"],
                        "chunks": s["chunk_count"],
                        "summary": s["scene_summary_zh"],
                    }
                    for s in plan["shots"]
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
