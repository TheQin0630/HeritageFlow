#!/usr/bin/env python3
"""Knowledge-Enhanced Documentary Film Narrative Planner (V6).

Generates a 4-shot (~20s) artifact-centered documentary plan following the
70% artifact introduction / 20% historical narrative / 10% aesthetic elevation
balance, grounded in HeritageFlow's verified knowledge base, Neo4j graph facts
(when available), and authentic reference image geometry.

No hardcoded copywriting for any single artifact is required in LLM mode:
the planner extracts verified museum facts and visual regions, calls the
configured LLM (DeepSeek via `call_llm_json`), validates evidence boundaries,
and automatically solves 16:9 camera start/end windows from normalized bboxes.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from src.kb.evidence_gate import select_shot_evidence_region
from src.kb.neo4j_store import Neo4jEvidenceStore
from src.kb.region_evidence import load_region_registry, sha256_file
from src.kb.retriever import ArtifactHybridRetriever
from src.kb.taxonomy import read_image_dimensions
from src.paths import (
    ARTIFACTS_DIR,
    AUDIO_DIR,
    AUDIO_REGISTRY_PATH,
    CONFIGS_DIR,
    REFERENCE_IMAGES_DIR,
    ROOT,
)
from src.planner.planner import call_llm_json, has_valid_llm_key

DEFAULT_CONTENT_RATIO = {
    "artifact_intro": 0.70,
    "historical_narrative": 0.20,
    "aesthetic_emotion": 0.10,
}

# Standard 4-shot ~20s documentary arc (70% intro + 20% history + 10% elevation)
DEFAULT_SHOT_ARC: list[dict[str, Any]] = [
    {
        "shot_id": 1,
        "role": "intro_reveal",
        "narrative_phase": "文物全貌入画（本体介绍）",
        "scale": "full",
        "default_motion": "push_in",
        "lighting_mood": "spotlight_fade_in",
        "target_seconds": 5.0,
        "evidence_boundary": "direct_artifact_fact",
        "render_mode": "parametric_authentic",
    },
    {
        "shot_id": 2,
        "role": "craft_detail",
        "narrative_phase": "结构与工艺微距（本体介绍）",
        "scale": "close_up",
        "default_motion": "pan_right",
        "lighting_mood": "specular_sweep",
        "target_seconds": 4.0,
        "evidence_boundary": "direct_artifact_fact",
        "render_mode": "parametric_authentic",
    },
    {
        "shot_id": 3,
        "role": "motif_narrative",
        "narrative_phase": "核心纹饰与历史文化叙事（本体+历史）",
        "scale": "macro",
        "default_motion": "track_motif",
        "lighting_mood": "dramatic_macro",
        "target_seconds": 6.0,
        "evidence_boundary": "direct_artifact_fact_with_historical_context",
        "render_mode": "parametric_authentic",
    },
    {
        "shot_id": 4,
        "role": "closing_elevation",
        "narrative_phase": "回归全貌与审美收束（馆藏+情感升华）",
        "scale": "full",
        "default_motion": "pull_back",
        "lighting_mood": "gallery_pullback",
        "target_seconds": 5.0,
        "evidence_boundary": "direct_artifact_fact",
        "render_mode": "parametric_authentic",
    },
]

# Heuristic normalized focus boxes [x1, y1, x2, y2] when an artifact has no
# explicit fine-grained sub-region entry for a specific part.
GENERIC_FOCUS_ZONES: dict[str, list[float]] = {
    "full_artifact": [0.0, 0.0, 1.0, 1.0],
    "upper_detail": [0.18, 0.08, 0.82, 0.48],
    "center_motif": [0.14, 0.34, 0.86, 0.72],
    "lower_detail": [0.16, 0.56, 0.84, 0.90],
    "left_detail": [0.06, 0.22, 0.58, 0.78],
    "right_detail": [0.42, 0.22, 0.94, 0.78],
}


def resolve_artifact_id(
    artifact_or_query: str, retriever: ArtifactHybridRetriever | None = None,
) -> str:
    """Use the same out-of-KB gate for studio and CLI requests."""
    candidate = artifact_or_query.strip()
    retriever = retriever or ArtifactHybridRetriever()
    if candidate in retriever.artifacts:
        return candidate
    pack = retriever.get_knowledge_pack(candidate)
    if not pack["matched"]:
        scores = pack.get("confidence")
        if not scores:
            raise ValueError(pack["unmatched_reason"])
        raise ValueError(
            f"检索相似度不足，无法确定「{candidate}」对应的文物。"
            f"语义得分 {scores['max_vector_score']:.3f}，关键词得分 {scores['max_bm25_score']:.2f}。"
            "请补充文物全名，或先在文物档案与入库中添加资料。"
        )
    return pack["primary_artifact"]["artifact_id"]


def _select_primary_authentic_image(artifact_id: str) -> dict[str, Any]:
    """Select the highest-resolution verified authentic photograph for an artifact."""
    ref_dir = REFERENCE_IMAGES_DIR / artifact_id
    prov_path = ref_dir / "provenance.json"
    if not prov_path.is_file():
        raise FileNotFoundError(f"缺少文物真品图溯源清单: {prov_path}")
    prov = json.loads(prov_path.read_text(encoding="utf-8"))
    images = prov.get("images") or []
    best: dict[str, Any] | None = None
    best_area = -1
    for item in images:
        filename = item.get("filename")
        if not filename:
            continue
        img_path = ref_dir / filename
        if not img_path.is_file():
            continue
        # Prefer dark/full high-res photographs over tiny transparent cutouts for 1080p panning
        w, h = read_image_dimensions(img_path.read_bytes())
        area = w * h
        bonus = 1.25 if img_path.suffix.lower() in {".jpg", ".jpeg"} else 1.0
        score = int(area * bonus)
        if score > best_area:
            best_area = score
            rel = str(img_path.relative_to(ROOT))
            best = {
                **item,
                "rel_path": rel,
                "width": w,
                "height": h,
                "sha256": item.get("sha256") or sha256_file(img_path),
            }
    if best is None:
        raise FileNotFoundError(f"未找到可用真品参考图: {ref_dir}")
    # Verify checksum if provenance recorded one
    recorded_sha = best.get("sha256")
    actual_sha = sha256_file(ROOT / best["rel_path"])
    if recorded_sha and actual_sha != recorded_sha:
        raise ValueError(f"Source checksum mismatch: {ROOT / best['rel_path']}")
    best["sha256"] = actual_sha
    return best


def _select_default_bgm(
    artifact_id: str,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Select a verified BGM track dynamically matched to artifact category/era."""
    registry = json.loads(AUDIO_REGISTRY_PATH.read_text(encoding="utf-8"))
    assets = registry.get("assets") or []

    # Painting scrolls and Tang music/dance figurines pair better with Guqin Yangguan Sandie (music_01)
    cat_blob = " ".join(
        str(x or "")
        for x in (
            artifact_id,
            (meta or {}).get("category"),
            (meta or {}).get("name_zh"),
        )
    ).lower()
    prefer_key = (
        "music_01"
        if any(
            k in cat_blob
            for k in (
                "han_xizai",
                "camel_musicians",
                "scroll",
                "painting",
                "书画",
                "卷",
                "图",
                "乐",
                "琴",
                "笛",
                "编钟",
            )
        )
        else "music_02"
    )

    chosen = None
    for key in (prefer_key, "music_02", "music_01"):
        for item in assets:
            if key in str(item.get("rel_path", "")):
                chosen = item
                break
        if chosen is not None:
            break
    if chosen is None:
        for item in assets:
            if "bgm/" in str(item.get("rel_path", "")):
                chosen = item
                break
    if chosen is None:
        raise FileNotFoundError("未在 audio_registry.json 中找到可用配乐")
    audio_path = ROOT / chosen["rel_path"]
    if sha256_file(audio_path) != chosen["sha256"]:
        raise ValueError(f"Source checksum mismatch: {audio_path}")
    return chosen


def _collect_evidence_packet(artifact_id: str) -> dict[str, Any]:
    """Gather KB facts, optional Neo4j graph context, and registered regions."""
    doc = json.loads((ARTIFACTS_DIR / f"{artifact_id}.json").read_text(encoding="utf-8"))
    meta = doc.get("metadata") or {}
    vspec = doc.get("visual_spec") or {}
    hctx = doc.get("historical_context") or {}
    ncues = doc.get("narrative_cues") or {}

    # Optional Neo4j enrichment (gracefully degraded if Neo4j is not running)
    graph_context: dict[str, Any] = {"neo4j_available": False, "claims": [], "relations": []}
    try:
        store = Neo4jEvidenceStore()
        if store.health_check():
            ev = store.query_artifact_evidence(artifact_id)
            graph_context = {
                "neo4j_available": True,
                "claims": ev.get("claims") or [],
                "relations": ev.get("relations") or [],
            }
    except Exception:
        pass

    # Registered regions & multi-view assets for camera grounding
    regions_map: dict[str, dict[str, Any]] = {}
    assets_by_id: dict[str, dict[str, Any]] = {}
    try:
        reg_doc = load_region_registry(artifact_id)
        for a in reg_doc.get("assets") or []:
            aid = str(a.get("asset_id") or "")
            rel = str(a.get("rel_path") or "")
            if not aid or not rel:
                continue
            img_path = ROOT / rel
            if not img_path.is_file():
                continue
            w = int(a.get("width") or 0)
            h = int(a.get("height") or 0)
            if w <= 0 or h <= 0:
                w, h = read_image_dimensions(img_path.read_bytes())
            assets_by_id[aid] = {
                **a,
                "asset_id": aid,
                "rel_path": rel,
                "width": w,
                "height": h,
                "sha256": a.get("sha256") or sha256_file(img_path),
            }
        for r in reg_doc.get("regions") or []:
            regions_map[str(r["region_id"])] = {
                "region_id": r["region_id"],
                "asset_id": r.get("asset_id", ""),
                "part_or_motif": r.get("part_or_motif", ""),
                "view_type": r.get("view_type", ""),
                "bbox_norm": r.get("bbox_norm", [0.0, 0.0, 1.0, 1.0]),
                "supported_claim_ids": r.get("supported_claim_ids", []),
                "human_verified": bool(r.get("human_verified", False)),
                "notes": r.get("notes", ""),
            }
    except Exception:
        pass

    # Check if an existing film config provides fine-tuned focus presets for this artifact
    film_preset: dict[str, Any] = {}
    preset_path = CONFIGS_DIR / "films" / "ewer.json"
    if artifact_id == "tang_gilt_silver_ewer" and preset_path.is_file():
        film_preset = json.loads(preset_path.read_text(encoding="utf-8"))

    return {
        "artifact_id": artifact_id,
        "metadata": meta,
        "visual_spec": vspec,
        "historical_context": hctx,
        "narrative_cues": ncues,
        "graph_context": graph_context,
        "regions": regions_map,
        "assets_by_id": assets_by_id,
        "film_preset": film_preset,
    }


def solve_camera_trajectory(
    img_w: int,
    img_h: int,
    bbox_norm: list[float],
    *,
    scale: str,
    motion: str,
    aspect: float = 16.0 / 9.0,
) -> tuple[list[float], list[float]]:
    """Compute clamped 16:9 [cx, cy, crop_w] start and end windows in pixel coords.

    Guarantees:
      - Zero out-of-bounds crops for close-up / macro shots
      - Full-artifact shots allow dark gallery framing (`render_mode == full_gallery`)
      - Smooth cinematic push-in / pull-back / pan / track trajectories
    """
    x1, y1, x2, y2 = [float(v) for v in bbox_norm]
    bx1, by1 = max(0.0, min(1.0, x1)) * img_w, max(0.0, min(1.0, y1)) * img_h
    bx2, by2 = max(0.0, min(1.0, x2)) * img_w, max(0.0, min(1.0, y2)) * img_h
    bw = max(64.0, bx2 - bx1)
    bh = max(64.0, by2 - by1)
    cx = (bx1 + bx2) / 2.0
    cy = (by1 + by2) / 2.0

    # Full-artifact gallery view uses full height + slight breathing room
    if scale == "full":
        # Ultra-wide handscrolls (e.g. Han Xizai Night Banquet 13898x1200) must pan
        # across a 16:9 viewport instead of squashing the entire scroll width.
        if img_w / max(1.0, float(img_h)) > 2.2:
            view_w = min(img_w * 0.96, img_h * aspect * 0.98)
            half_w = view_w / 2.0
            cy_mid = img_h * 0.5
            if motion in {"push_in", "pan_left"}:
                # Traditional Chinese handscroll reading direction: right -> left
                start_cx = max(half_w, img_w * 0.82 - half_w * 0.25)
                end_cx = max(half_w, min(img_w - half_w, img_w * 0.52))
            else:
                start_cx = max(half_w, min(img_w - half_w, img_w * 0.42))
                end_cx = max(half_w, min(img_w - half_w, img_w * 0.24))
            return (
                [round(start_cx, 2), round(cy_mid, 2), round(view_w, 2)],
                [round(end_cx, 2), round(cy_mid, 2), round(view_w, 2)],
            )

        # Crop width so that full artifact height fits cleanly inside 16:9 canvas
        base_h = img_h * 0.96
        base_w = base_h * aspect
        if motion == "push_in":
            start_w = base_w * 1.08
            end_w = base_w * 0.96
        else:  # pull_back
            start_w = base_w * 0.95
            end_w = base_w * 1.08
        return (
            [round(img_w * 0.5, 2), round(img_h * 0.48, 2), round(start_w, 2)],
            [round(img_w * 0.5, 2), round(img_h * 0.48, 2), round(end_w, 2)],
        )

    # Close-up / macro: preserve full target feature with comfortable breathing room
    # (never over-zoom into an unreadable fragment of an already tight crop).
    needed_w = max(bw * 1.18, bh * aspect * 1.12)
    min_w = img_w * (0.52 if scale == "macro" else 0.60)
    max_w = img_w * 0.96
    base_w = max(min_w, min(max_w, needed_w))

    def clamp_window(tcx: float, tcy: float, tw: float) -> list[float]:
        tw = max(img_w * 0.45, min(img_w * 0.98, tw))
        th = tw / aspect
        if th > img_h:
            th = img_h * 0.98
            tw = th * aspect
        tcx = max(tw / 2.0, min(img_w - tw / 2.0, tcx))
        tcy = max(th / 2.0, min(img_h - th / 2.0, tcy))
        return [round(tcx, 2), round(tcy, 2), round(tw, 2)]

    dx = bw * 0.08
    if motion in {"pan_right", "push_right", "track_motif"}:
        start = clamp_window(cx - dx, cy, base_w * 1.04)
        end = clamp_window(cx + dx, cy, base_w * 0.94)
    elif motion == "push_in":
        start = clamp_window(cx, cy, base_w * 1.08)
        end = clamp_window(cx, cy, base_w * 0.92)
    elif motion == "pull_back":
        start = clamp_window(cx, cy, base_w * 0.92)
        end = clamp_window(cx, cy, base_w * 1.06)
    else:
        start = clamp_window(cx - dx * 0.5, cy, base_w * 1.02)
        end = clamp_window(cx + dx * 0.5, cy, base_w * 0.94)
    return start, end


def _resolve_focus_bbox(
    focus_key: str,
    packet: dict[str, Any],
    shot_role: str,
) -> tuple[list[float], str | None]:
    """Resolve a focus_region string to a normalized bbox [x1, y1, x2, y2]."""
    regions = packet.get("regions") or {}
    if focus_key in regions:
        return list(regions[focus_key]["bbox_norm"]), focus_key

    # For silver ewer, honor verified photographic zones on authentic_01_sxhm_official.jpg
    if packet["artifact_id"] == "tang_gilt_silver_ewer":
        if shot_role == "craft_detail" or focus_key in {"upper_detail", "handle_lid"}:
            return [0.22, 0.14, 0.84, 0.44], None
        if shot_role == "motif_narrative" or "horse" in focus_key or "cup" in focus_key:
            if "ewer_belly_dancing_horse_crop" in regions:
                return list(regions["ewer_belly_dancing_horse_crop"]["bbox_norm"]), "ewer_belly_dancing_horse_crop"
            return [0.16, 0.45, 0.82, 0.70], None

    if focus_key in GENERIC_FOCUS_ZONES:
        return list(GENERIC_FOCUS_ZONES[focus_key]), None
    if shot_role == "craft_detail":
        return list(GENERIC_FOCUS_ZONES["upper_detail"]), None
    if shot_role == "motif_narrative":
        # Prefer first non-full registered region if one exists
        for rid, rinfo in regions.items():
            if rinfo.get("view_type") != "full_artifact":
                return list(rinfo["bbox_norm"]), rid
        return list(GENERIC_FOCUS_ZONES["center_motif"]), None
    return [0.0, 0.0, 1.0, 1.0], None


def _build_llm_messages(
    packet: dict[str, Any],
    target_duration_sec: float,
    content_ratio: dict[str, float],
    user_prompt: str = "",
) -> list[dict[str, str]]:
    meta = packet["metadata"]
    vspec = packet["visual_spec"]
    ncues = packet["narrative_cues"]
    hctx = packet["historical_context"]
    regions = packet.get("regions") or {}

    facts_block = {
        "name_zh": meta.get("name_zh"),
        "dynasty": meta.get("dynasty"),
        "date_range": meta.get("date_range"),
        "excavation_site": meta.get("excavation_site"),
        "collection_museum": meta.get("collection_museum"),
        "dimensions": vspec.get("dimensions"),
        "material_and_craft": vspec.get("material_and_craft"),
        "shape_structure": vspec.get("shape_structure"),
        "key_motifs": vspec.get("key_motifs"),
        "historical_events_or_usage": ncues.get("historical_events_or_usage"),
        "era_background": hctx.get("era_background"),
        "verified_facts": (ncues.get("fact_vs_inference_boundary") or {}).get("verified_facts", []),
        "available_regions": list(regions.keys()) + list(GENERIC_FOCUS_ZONES.keys()),
    }

    system_prompt = (
        "你是博物馆精品文物微纪录片导演与知识增强叙事规划器（HeritageFlow V6）。\n"
        "严格遵循以下规则，且只输出合法 JSON：\n"
        f"1. 总时长约 {int(round(target_duration_sec))} 秒，固定输出 4 个镜头，所有画面均围绕文物真品本体展开，不虚构宫廷人物或额外场景。\n"
        f"2. 内容比例严格控制在：{int(content_ratio['artifact_intro']*100)}% 文物本体介绍 + "
        f"{int(content_ratio['historical_narrative']*100)}% 历史文化叙事 + "
        f"{int(content_ratio['aesthetic_emotion']*100)}% 情感与审美表达。\n"
        "3. 四镜结构必须为：\n"
        "   - 镜1 (intro_reveal, ~5s, scale=full, motion=push_in)：先呈现文物正面全貌，用自然白话点明这是什么文物、属于哪个朝代、整体造型特点。\n"
        "   - 镜2 (craft_detail, ~5s, scale=close_up, motion=pan_right)：引导观众把视线移到具体工艺部位（如“转到背面看…/凑近看…”），讲清肉眼可见的结构或工艺细节。\n"
        "   - 镜3 (motif_narrative, ~6s, scale=macro, motion=track_motif)：聚焦最具代表性的纹饰或标志细节（如“再往下看…/仔细观察…”），自然带出背后的历史故事或用途。\n"
        "   - 镜4 (closing_elevation, ~5s, scale=full, motion=pull_back)：镜头缓缓拉远回到完整器物，用一句平实有温度的话总结它的历史价值。\n"
        "4. 每镜解说词 `narration_zh` 必须采用**自然通顺的博物馆白话导览口吻**（就像资深讲解员站在展柜前带你一步步看细节，例如“转到背面，可以看到肩甲之间用红绳连缀；再往下看，右脚鞋底还刻出了细密的针脚”）：\n"
        "   - 禁止堆砌生硬的四字骈文或文言腔；\n"
        "   - 单镜控制在 14–26 个汉字，口语流畅、有清晰的视线引导词；\n"
        "   - 不得编造知识库之外的史实，不得出现英文或括号注释。\n"
        "5. 输出 JSON Schema：\n"
        "{\n"
        '  "title_zh": "4字以内精炼片名",\n'
        '  "dynasty_badge": "如 唐 · 八世纪",\n'
        '  "narrative_strategy": "介绍为主+历史微叙事",\n'
        '  "shots": [\n'
        "    {\n"
        '      "shot_id": 1,\n'
        '      "role": "intro_reveal | craft_detail | motif_narrative | closing_elevation",\n'
        '      "label_zh": "简短章节标（如 壹 / 器形）",\n'
        '      "focus_region": "从 available_regions 选择",\n'
        '      "motion": "push_in | pan_right | track_motif | pull_back",\n'
        '      "narration_zh": "旁白文本",\n'
        '      "evidence_facts": ["引用的1-2条知识库核心事实"],\n'
        '      "seconds": 5.0\n'
        "    }\n"
        "  ]\n"
        "}"
    )

    prompt_focus = (user_prompt or "").strip()
    focus_instruction = (
        f"\n\n【本次用户特别指定的叙事重点与提示词】：{prompt_focus}\n"
        "请务必紧扣用户的这一侧重点来选择 4 个镜头的观察顺序、focus_region 与白话解说词，"
        "让不同提示词产出明显不同的叙事切入点与细节侧重（同时严格以知识库事实为边界，禁止编造史实）。"
        if prompt_focus
        else ""
    )

    user_message = (
        "请基于以下经过核验的博物馆文物知识档案，生成 4 镜约 20 秒的微纪录片叙事分镜 JSON：\n"
        + json.dumps(facts_block, ensure_ascii=False, indent=2)
        + focus_instruction
    )
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_message},
    ]


def _build_offline_plan_payload(packet: dict[str, Any]) -> dict[str, Any]:
    """Deterministic KB-driven fallback when offline or in unit tests."""
    meta = packet["metadata"]
    vspec = packet["visual_spec"]
    name_zh = meta.get("name_zh", packet["artifact_id"])
    dynasty = str(meta.get("dynasty", "古代")).split("（")[0]
    motifs = vspec.get("key_motifs") or []
    motif_hint = motifs[0][:22] if motifs else "器身核心纹饰"
    craft_hint = str(vspec.get("material_and_craft", "工艺精湛"))[:20]

    return {
        "title_zh": name_zh[:4],
        "dynasty_badge": f"{dynasty} · 馆藏珍品",
        "narrative_strategy": "介绍为主+历史微叙事（KB离线回退）",
        "shots": [
            {
                "shot_id": 1,
                "role": "intro_reveal",
                "label_zh": f"{dynasty}  /  全貌",
                "focus_region": "full_artifact",
                "motion": "push_in",
                "narration_zh": f"这是{dynasty}的{name_zh}。",
                "evidence_facts": [f"{dynasty}{name_zh}"],
                "seconds": 5.0,
            },
            {
                "shot_id": 2,
                "role": "craft_detail",
                "label_zh": "工艺  /  细部",
                "focus_region": "upper_detail",
                "motion": "pan_right",
                "narration_zh": f"细观器身，{craft_hint}。",
                "evidence_facts": [craft_hint],
                "seconds": 4.0,
            },
            {
                "shot_id": 3,
                "role": "motif_narrative",
                "label_zh": "纹饰  /  叙事",
                "focus_region": "center_motif",
                "motion": "track_motif",
                "narration_zh": f"目光聚焦之处，{motif_hint}，定格了千年前的历史瞬间。",
                "evidence_facts": [motif_hint],
                "seconds": 6.0,
            },
            {
                "shot_id": 4,
                "role": "closing_elevation",
                "label_zh": f"{dynasty}  /  余韵",
                "focus_region": "full_artifact",
                "motion": "pull_back",
                "narration_zh": f"方寸器物之间，留住了{dynasty}的时代气象。",
                "evidence_facts": [meta.get("collection_museum", "")],
                "seconds": 5.0,
            },
        ],
    }


def plan_documentary_film(
    artifact_or_query: str,
    *,
    planner_mode: str = "auto",
    target_duration_sec: float = 20.0,
    content_ratio: dict[str, float] | None = None,
    evidence_mode: str = "region_grounded",
    user_prompt: str | None = None,
) -> dict[str, Any]:
    """Build a complete, evidence-grounded documentary film plan for any KB artifact.

    `evidence_mode`:
      - `region_grounded` (default): Knowledge-graph evidence gate + per-shot
        multi-view authentic image & local region selection.
      - `single_primary`: Ablation baseline A that locks all shots to the single
        primary authentic photograph without multi-view switching.

    Returns a dictionary directly consumable by `src.engine.run_film`.
    """
    if evidence_mode not in {"region_grounded", "single_primary"}:
        raise ValueError(f"Unsupported evidence_mode: {evidence_mode}")

    artifact_id = resolve_artifact_id(artifact_or_query)
    effective_prompt = (user_prompt or "").strip()
    if not effective_prompt and artifact_or_query.strip() != artifact_id:
        effective_prompt = artifact_or_query.strip()
    ratio = dict(content_ratio or DEFAULT_CONTENT_RATIO)
    packet = _collect_evidence_packet(artifact_id)
    source_img = _select_primary_authentic_image(artifact_id)
    meta = packet["metadata"]
    bgm = _select_default_bgm(artifact_id, meta)

    use_llm = planner_mode == "llm" or (planner_mode == "auto" and has_valid_llm_key())
    planner_provider = "offline_kb"
    raw_llm: dict[str, Any]
    llm_model_name: str | None = None
    if use_llm:
        messages = _build_llm_messages(
            packet, target_duration_sec, ratio, user_prompt=effective_prompt
        )
        resp = call_llm_json(messages, temperature=0.35)
        raw_llm = resp.get("parsed") if isinstance(resp.get("parsed"), dict) else resp
        llm_model_name = resp.get("model")
        planner_provider = f"deepseek_llm ({llm_model_name})" if llm_model_name else "deepseek_llm"
    else:
        raw_llm = _build_offline_plan_payload(packet)

    llm_shots = raw_llm.get("shots") or []
    if len(llm_shots) != 4:
        raise ValueError(f"叙事规划器必须输出 4 个镜头，实际返回 {len(llm_shots)} 个")

    img_w = int(source_img["width"])
    img_h = int(source_img["height"])
    primary_source_id = (
        (meta.get("sources") or [{}])[0].get("source_id") or f"{artifact_id}_museum"
    )

    shots: list[dict[str, Any]] = []
    for idx, (arc, item) in enumerate(zip(DEFAULT_SHOT_ARC, llm_shots), 1):
        role = str(item.get("role") or arc["role"])
        scale = arc["scale"]
        motion = str(item.get("motion") or arc["default_motion"])
        focus_key = str(item.get("focus_region") or "full_artifact")
        narration_zh = str(item.get("narration_zh") or "").strip()
        if not narration_zh:
            raise ValueError(f"第 {idx} 镜缺少 narration_zh")
        seconds = float(item.get("seconds") or arc["target_seconds"])
        seconds = max(3.0, min(8.0, seconds))
        evidence_facts = [str(f) for f in (item.get("evidence_facts") or []) if str(f).strip()]
        if not evidence_facts:
            evidence_facts = [meta.get("name_zh", artifact_id)]

        grounded = select_shot_evidence_region(
            artifact_id=artifact_id,
            shot_role=role,
            focus_key=focus_key,
            narration_zh=narration_zh,
            evidence_facts=evidence_facts,
            regions=packet.get("regions") or {},
            assets_by_id=packet.get("assets_by_id") or {},
            primary_image=source_img,
            evidence_mode=evidence_mode,
        )
        shot_img_rel = grounded["image_rel_path"]
        shot_img_w = int(grounded["image_width"])
        shot_img_h = int(grounded["image_height"])
        shot_img_sha = grounded["image_sha256"]
        resolved_region_id = grounded["resolved_region_id"]
        bbox_norm = grounded["bbox_norm"]
        if bbox_norm is None:
            bbox_norm, fallback_rid = _resolve_focus_bbox(focus_key, packet, role)
            if resolved_region_id is None and evidence_mode == "region_grounded":
                resolved_region_id = fallback_rid

        is_ultrawide_scroll = (shot_img_w / max(1.0, float(shot_img_h))) > 2.2
        if is_ultrawide_scroll and scale == "full" and motion == "push_in":
            motion = "pan_left"

        start_win, end_win = solve_camera_trajectory(
            shot_img_w, shot_img_h, bbox_norm, scale=scale, motion=motion
        )

        shots.append(
            {
                "shot_id": idx,
                "role": role,
                "scale": scale,
                "motion": motion,
                "lighting_mood": arc["lighting_mood"],
                "render_mode": arc["render_mode"],
                "evidence_boundary": arc["evidence_boundary"],
                "evidence_relation": grounded["evidence_relation"],
                "grounding_trace": grounded["grounding_trace"],
                "image_rel_path": shot_img_rel,
                "image_width": shot_img_w,
                "image_height": shot_img_h,
                "image_sha256": shot_img_sha,
                "is_ultrawide_scroll": is_ultrawide_scroll,
                "label": str(item.get("label_zh") or arc["narrative_phase"]),
                "focus_region": focus_key,
                "resolved_region_id": resolved_region_id,
                "bbox_norm": bbox_norm,
                "start": start_win,
                "end": end_win,
                "seconds": seconds,
                "line": narration_zh,
                "evidence_facts": evidence_facts,
                "semantic": {
                    "shot_id": idx,
                    "shot_role": role,
                    "narrative_goal_zh": arc["narrative_phase"],
                    "target_part_or_motif": focus_key,
                    "target_claim_ids": [f"{artifact_id}_fact_{idx}"],
                    "evidence_bundles": [
                        {
                            "claim_id": f"{artifact_id}_fact_{idx}",
                            "source_id": primary_source_id,
                            "fact_text": fact,
                        }
                        for fact in evidence_facts
                    ],
                    "shot_scale": scale,
                    "camera_motion_en": motion,
                    "narration_zh": narration_zh,
                    "duration_sec": seconds,
                    "evidence_boundary": arc["evidence_boundary"],
                    "evidence_relation": grounded["evidence_relation"],
                    "render_mode": arc["render_mode"],
                    "target_region_id": resolved_region_id,
                    "target_image_rel_path": shot_img_rel,
                    "verification_checks": [narration_zh],
                },
            }
        )

    music_rel = str(bgm["rel_path"]).replace("data/audio/", "", 1)
    title_zh = str(raw_llm.get("title_zh") or meta.get("name_zh", artifact_id)[:4]).strip()
    dynasty_badge = str(
        raw_llm.get("dynasty_badge") or str(meta.get("dynasty", "")).split("（")[0]
    ).strip()

    return {
        "schema_version": "heritageflow_film_v6.2",
        "artifact_id": artifact_id,
        "user_prompt": effective_prompt or None,
        "evidence_mode": evidence_mode,
        "name": meta.get("name_zh", artifact_id),
        "dynasty": meta.get("dynasty", ""),
        "dynasty_badge": dynasty_badge,
        "museum": meta.get("collection_museum", ""),
        "title": title_zh,
        "narrative_strategy": raw_llm.get("narrative_strategy", "70/20/10 文物本体+历史微叙事"),
        "content_ratio": ratio,
        "planner_provider": planner_provider,
        "neo4j_used": bool(packet["graph_context"].get("neo4j_available")),
        "image": Path(source_img["rel_path"]).name,
        "canvas_width": img_w,
        "source": source_img,
        "music": music_rel,
        "music_offset": 4.0,
        "music_credit": f"{bgm.get('title', '古琴配乐')}  ·  {bgm.get('license', 'CC')}",
        "bgm": bgm,
        "shots": shots,
    }
