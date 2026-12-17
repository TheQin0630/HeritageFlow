#!/usr/bin/env python3
"""Knowledge-Graph Evidence Relation Gate & Per-Shot Multi-View Selector (V6.2).

Enforces strict provenance and object-relation boundaries before any multimodal
asset enters video generation or deterministic camera composition:

  1. Hard Provenance / Relation Gate:
     - `same_artifact_visible`: same artifact & target detail visible
       -> allowed for primary_subject, local_region, verification
     - `same_artifact_other_view`: same artifact, different viewing angle
       -> allowed for primary_subject / local_region only when view matches
     - `same_category_motion_only`: different artifact of same category
       -> allowed ONLY for motion_reference (blocked from subject/verification)
     - `same_site_context_only`: related excavation pit / cave / exhibition
       -> allowed ONLY for labeled context_shot (blocked from subject/verification)
     - `timbre_or_bgm_reference`: modern instrument recording / BGM
       -> allowed ONLY for bgm or labeled timbre_demo (blocked from original_sound)

  2. Lightweight Interpretable Reranker:
     Matches shot narration + evidence facts + LLM focus hint against verified
     region registries (each bound to its own multi-view authentic photograph)
     so a shot discussing e.g. "鞋底针脚" automatically switches to the rear-view
     photograph and shoe-tread region rather than cropping the front view.
"""

from __future__ import annotations

import re
from typing import Any

# Hard gate policy: relation -> allowed usage purposes
EVIDENCE_RELATION_POLICY: dict[str, set[str]] = {
    "same_artifact_visible": {"primary_subject", "local_region", "verification", "context_shot"},
    "same_artifact_other_view": {"primary_subject", "local_region", "context_shot"},
    "same_category_motion_only": {"motion_reference"},
    "same_site_context_only": {"context_shot"},
    "timbre_or_bgm_reference": {"bgm", "timbre_demo"},
}

# Bilingual / Chinese domain synonyms to bridge narration phrases and region metadata
PART_SYNONYM_GROUPS: tuple[tuple[str, ...], ...] = (
    ("鞋底", "针脚", "履底", "足底", "右脚", "shoe", "tread", "sole", "foot"),
    ("铠甲", "甲片", "札甲", "肩甲", "甲带", "彩绘", "armor", "armour", "pigment", "ribbon"),
    ("发髻", "偏髻", "编发", "面部", "面容", "头", "hair", "plait", "bun", "face", "head"),
    ("舞马", "衔杯", "屈膝", "飘带", "壶腹", "horse", "cup", "belly", "dancing"),
    ("提梁", "莲瓣", "壶盖", "银链", "盖钮", "handle", "lid", "lotus", "chain"),
    ("乐队", "乐伎", "驼背", "平台", "演奏", "musician", "band", "platform", "camel"),
    ("琵琶", "听乐", "韩熙载", "pipa", "listening"),
    ("击鼓", "羯鼓", "观舞", "王屋山", "drum", "dance", "dancing"),
    ("吹奏", "清吹", "笛", "箫", "flute", "wind"),
    ("音孔", "骨笛", "孔", "hole", "flute", "bone"),
    ("编钟", "钟体", "双音", "击奏", "bell", "chime"),
    ("背面", "背", "后", "back", "rear"),
    ("正面", "正", "前", "front", "obverse"),
)

BACK_VIEW_KEYWORDS = ("背面", "背后", "后背", "鞋底", "针脚", "脑后", "编发", "shoe", "tread", "back", "rear")
FRONT_VIEW_KEYWORDS = ("正面", "面容", "面部", "双目", "眼神", "偏髻", "front", "face", "obverse")


def gate_asset_for_purpose(relation: str, purpose: str) -> tuple[bool, str]:
    """Check whether an asset with `relation` is permitted for `purpose`."""
    allowed = EVIDENCE_RELATION_POLICY.get(relation)
    if allowed is None:
        return False, f"未知素材关系类型: {relation}"
    if purpose in allowed:
        return True, f"通过门控: {relation} 允许用于 {purpose}"
    return (
        False,
        f"门控拦截: {relation} 仅允许 {sorted(allowed)}，禁止用于 {purpose}",
    )


def _extract_semantic_tokens(text: str) -> set[str]:
    """Extract Chinese bigrams/keywords and English tokens + expanded synonym anchors."""
    raw = (text or "").lower()
    tokens: set[str] = set(re.findall(r"[a-z0-9_]+", raw))
    # Split underscore identifiers into sub-tokens
    for t in list(tokens):
        if "_" in t:
            tokens.update(p for p in t.split("_") if len(p) >= 2)
    # Extract Chinese substrings and 2-char n-grams
    for zh_seg in re.findall(r"[\u4e00-\u9fff]+", raw):
        if len(zh_seg) >= 2:
            tokens.add(zh_seg)
            for i in range(len(zh_seg) - 1):
                tokens.add(zh_seg[i : i + 2])
    # Expand synonym group IDs so Chinese narration matches English region IDs
    for idx, group in enumerate(PART_SYNONYM_GROUPS):
        if any(term in raw for term in group):
            tokens.add(f"__syn_{idx}")
    return tokens


def infer_required_view(text: str) -> str | None:
    """Infer whether narration explicitly requires a rear or front view."""
    lower = (text or "").lower()
    wants_back = any(k in lower for k in BACK_VIEW_KEYWORDS)
    wants_front = any(k in lower for k in FRONT_VIEW_KEYWORDS)
    if wants_back and not wants_front:
        return "back"
    if wants_front and not wants_back:
        return "front"
    return None


def infer_asset_view(asset_info: dict[str, Any], region_info: dict[str, Any] | None = None) -> str:
    """Infer viewing angle ('back', 'front', or 'general') from asset/region metadata."""
    blob = " ".join(
        str(x or "")
        for x in (
            asset_info.get("asset_id"),
            asset_info.get("rel_path"),
            asset_info.get("notes"),
            asset_info.get("title"),
            asset_info.get("visual_verification_note"),
            (region_info or {}).get("region_id"),
            (region_info or {}).get("part_or_motif"),
            (region_info or {}).get("notes"),
        )
    ).lower()
    if any(k in blob for k in ("背面", "back", "rear", "shoe", "鞋底")):
        return "back"
    if any(k in blob for k in ("正面", "front", "obverse", "face", "面部")):
        return "front"
    return "general"


def select_shot_evidence_region(
    *,
    artifact_id: str,
    shot_role: str,
    focus_key: str,
    narration_zh: str,
    evidence_facts: list[str],
    regions: dict[str, dict[str, Any]],
    assets_by_id: dict[str, dict[str, Any]],
    primary_image: dict[str, Any],
    evidence_mode: str = "region_grounded",
) -> dict[str, Any]:
    """Select the optimal authentic image and normalized bbox for a single shot.

    In `single_primary` mode (ablation baseline A), always keeps `primary_image`
    and uses generic/fallback framing without multi-view switching.
    In `region_grounded` mode (B/C), runs:
      Stage 1: Hard artifact_id & view-compatibility gate
      Stage 2: Semantic + visibility + human_verified reranking
    """
    primary_rel = str(primary_image["rel_path"])
    primary_w = int(primary_image["width"])
    primary_h = int(primary_image["height"])
    primary_sha = str(primary_image.get("sha256") or "")

    query_text = " ".join([narration_zh, " ".join(evidence_facts), focus_key])
    required_view = infer_required_view(query_text)

    if evidence_mode == "single_primary" or not regions:
        primary_view = infer_asset_view(primary_image)
        view_mismatch = bool(
            required_view
            and primary_view != "general"
            and primary_view != required_view
        )
        return {
            "resolved_region_id": None,
            "bbox_norm": None,
            "image_rel_path": primary_rel,
            "image_width": primary_w,
            "image_height": primary_h,
            "image_sha256": primary_sha,
            "evidence_relation": (
                "same_artifact_other_view" if view_mismatch else "same_artifact_visible"
            ),
            "grounding_trace": {
                "mode": evidence_mode,
                "required_view": required_view,
                "selected_view": primary_view,
                "view_mismatch": view_mismatch,
                "gate_passed": not view_mismatch,
                "score": 0.0,
                "matched_terms": [],
                "switched_from_primary": False,
            },
        }

    # For full-scale intro/closing shots, only switch away from primary_image if
    # the narration explicitly asks for a different view (e.g., back view).
    is_full_shot = shot_role in {"intro_reveal", "closing_elevation", "reveal"}
    query_tokens = _extract_semantic_tokens(query_text)

    best_score = -1.0
    best_candidate: dict[str, Any] | None = None

    for rid, rinfo in regions.items():
        asset_id = str(rinfo.get("asset_id") or "")
        asset = assets_by_id.get(asset_id) if asset_id else None
        img_rel = str((asset or {}).get("rel_path") or primary_rel)
        img_w = int((asset or {}).get("width") or primary_w)
        img_h = int((asset or {}).get("height") or primary_h)
        img_sha = str((asset or {}).get("sha256") or primary_sha)

        view_type = str(rinfo.get("view_type") or "")
        cand_view = infer_asset_view(asset or primary_image, rinfo)

        # Stage 1: View & scale hard compatibility checks
        if is_full_shot and view_type != "full_artifact":
            continue
        if not is_full_shot and view_type == "full_artifact" and required_view is None:
            # Prefer detail crops for craft_detail / motif_narrative unless no detail exists
            scale_penalty = -0.35
        else:
            scale_penalty = 0.0

        # Build candidate semantic tokens from region metadata & linked asset notes
        cand_blob = " ".join(
            str(x or "")
            for x in (
                rid,
                rinfo.get("part_or_motif"),
                rinfo.get("notes"),
                " ".join(rinfo.get("supported_claim_ids") or []),
                (asset or {}).get("notes"),
            )
        )
        cand_tokens = _extract_semantic_tokens(cand_blob)
        overlap = sorted(query_tokens & cand_tokens)
        syn_hits = [t for t in overlap if t.startswith("__syn_")]
        lex_hits = [t for t in overlap if not t.startswith("__syn_")]

        # Stage 2: Interpretable score (semantic + visibility/view + verification)
        score = 0.0
        if focus_key == rid:
            score += 3.0
        score += 1.6 * len(syn_hits) + 0.45 * min(len(lex_hits), 6)

        if required_view is not None:
            if cand_view == required_view:
                score += 2.5
            elif cand_view != "general":
                score -= 2.5

        if rinfo.get("human_verified"):
            score += 0.4

        if not is_full_shot and view_type in {"motif_detail_closeup", "detail_closeup", "craft_detail"}:
            score += 0.5
        score += scale_penalty

        if score > best_score:
            best_score = score
            view_mismatch = bool(
                required_view and cand_view != "general" and cand_view != required_view
            )
            best_candidate = {
                "resolved_region_id": rid,
                "bbox_norm": list(rinfo.get("bbox_norm") or [0.0, 0.0, 1.0, 1.0]),
                "image_rel_path": img_rel,
                "image_width": img_w,
                "image_height": img_h,
                "image_sha256": img_sha,
                "evidence_relation": (
                    "same_artifact_other_view" if view_mismatch else "same_artifact_visible"
                ),
                "grounding_trace": {
                    "mode": evidence_mode,
                    "artifact_id": artifact_id,
                    "required_view": required_view,
                    "selected_view": cand_view,
                    "view_mismatch": view_mismatch,
                    "gate_passed": not view_mismatch,
                    "score": round(score, 3),
                    "matched_terms": lex_hits[:8],
                    "synonym_hits": len(syn_hits),
                    "human_verified": bool(rinfo.get("human_verified")),
                    "switched_from_primary": img_rel != primary_rel,
                },
            }

    # For full shots without explicit view demand, keep primary full photo
    # (e.g., open with front full view on Shot 1 before turning to back view on Shot 2).
    if is_full_shot and required_view is None:
        primary_view = infer_asset_view(primary_image)
        return {
            "resolved_region_id": None,
            "bbox_norm": [0.0, 0.0, 1.0, 1.0],
            "image_rel_path": primary_rel,
            "image_width": primary_w,
            "image_height": primary_h,
            "image_sha256": primary_sha,
            "evidence_relation": "same_artifact_visible",
            "grounding_trace": {
                "mode": evidence_mode,
                "artifact_id": artifact_id,
                "required_view": None,
                "selected_view": primary_view,
                "view_mismatch": False,
                "gate_passed": True,
                "score": 0.0,
                "matched_terms": [],
                "switched_from_primary": False,
            },
        }

    # For detail shots, require a meaningful semantic/view match (score >= 1.5)
    # before switching to a tight crop, so unrelated narration never falls into
    # an overly zoomed-in face/detail cutout.
    if best_candidate is None or (not is_full_shot and best_score < 1.5) or (is_full_shot and best_score < 2.0):
        primary_view = infer_asset_view(primary_image)
        view_mismatch = bool(
            required_view and primary_view != "general" and primary_view != required_view
        )
        return {
            "resolved_region_id": None,
            "bbox_norm": [0.0, 0.0, 1.0, 1.0] if is_full_shot else None,
            "image_rel_path": primary_rel,
            "image_width": primary_w,
            "image_height": primary_h,
            "image_sha256": primary_sha,
            "evidence_relation": (
                "same_artifact_other_view" if view_mismatch else "same_artifact_visible"
            ),
            "grounding_trace": {
                "mode": evidence_mode,
                "artifact_id": artifact_id,
                "required_view": required_view,
                "selected_view": primary_view,
                "view_mismatch": view_mismatch,
                "gate_passed": not view_mismatch,
                "score": round(max(best_score, 0.0), 3),
                "matched_terms": [],
                "switched_from_primary": False,
            },
        }

    return best_candidate
