#!/usr/bin/env python3
"""Unified Narrative Planner & CausVid Protocol Compiler (`HeritageFlow`).

Replaces legacy `plan_generator.py`, `ablation_compare.py`, and `sanitizer.py` with ONE clean module:
  1. `generate_plan()`             : Grounded RAG multi-shot planning (`llm` dynamic or `offline` spec/KB)
                                     -> deterministic positive-only sanitization, KV routing & I2V reference binding.
  2. `generate_no_rag_baseline()`  : Zero-KB LLM baseline planning under the exact same CausVid output contract
                                     (isolating RAG knowledge injection as the sole experimental variable).
  3. `run_plan_comparison()`       : Paired No-RAG vs RAG comparison -> `outputs/plan_comparisons/<id>_plan_comparison.{json,md}`.
  4. `export_causvid_bundle()`     : Exports downstream GPU execution bundle (`outputs/manifests/<id>_causvid_manifest.json`).

CLI usage:
  # Dynamic RAG planning for any user query (uses DeepSeek when API key is configured)
  python3 -m src.planner.planner "请为西汉长信宫灯设计展示右袖导烟环保结构的多镜头视频"

  # Paired No-RAG vs RAG planning comparison (saves JSON + Markdown to outputs/plan_comparisons/)
  python3 -m src.planner.planner "请为陕西历史博物馆的鎏金舞马衔杯纹银壶设计多镜头历史叙事视频" --compare-no-rag

  # Batch-compile deterministic CausVid manifests for all 12 KB artifacts
  python3 -m src.planner.planner --export-all
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.kb.retriever import ArtifactHybridRetriever
from src.kb.taxonomy import normalize_category, read_image_dimensions
from src.paths import (
    ARTIFACTS_DIR,
    ENV_PATH,
    MANIFESTS_DIR,
    PLAN_COMPARISONS_DIR,
    REFERENCE_IMAGES_DIR,
    SHOT_SPECS_DIR,
)

# ---------------------------------------------------------------------------
# 1. Environment & LLM Client (single implementation across the repository)
# ---------------------------------------------------------------------------


def load_dotenv(env_path: Path = ENV_PATH) -> None:
    """Zero-dependency .env loader (does not overwrite already-exported environment variables)."""
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


def has_valid_llm_key() -> bool:
    load_dotenv()
    key = os.environ.get("DEEPSEEK_API_KEY") or os.environ.get("OPENAI_API_KEY") or ""
    return bool(key.strip()) and "your-deepseek-api-key" not in key


def _parse_llm_json_content(content: str) -> dict[str, Any]:
    """Parse JSON from LLM output, tolerating optional markdown ```json ... ``` fences."""
    text = (content or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*\n?", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\n?```\s*$", "", text).strip()
    return json.loads(text)


def call_llm_json(
    messages: list[dict[str, str]],
    model: str | None = None,
    temperature: float = 0.2,
    max_retries: int = 3,
    retry_backoff_sec: float = 1.5,
) -> dict[str, Any]:
    """Call OpenAI/DeepSeek-compatible chat completions endpoint in strict JSON mode with retry."""
    load_dotenv()
    api_key = os.environ.get("DEEPSEEK_API_KEY") or os.environ.get("OPENAI_API_KEY")
    base_url = os.environ.get("OPENAI_BASE_URL", "https://api.deepseek.com/v1").rstrip("/")
    llm_model = model or os.environ.get("LLM_MODEL", "deepseek-chat")
    if not api_key or "your-deepseek-api-key" in api_key:
        raise RuntimeError(
            f"未检测到有效 API Key。请在 {ENV_PATH} 中配置 DEEPSEEK_API_KEY，"
            "或设置环境变量 DEEPSEEK_API_KEY / OPENAI_API_KEY。"
        )

    payload = json.dumps(
        {
            "model": llm_model,
            "messages": messages,
            "temperature": temperature,
            "response_format": {"type": "json_object"},
        },
        ensure_ascii=False,
    ).encode("utf-8")

    retryable_http_codes = {408, 429, 500, 502, 503, 504}
    last_err: Exception | None = None
    for attempt in range(1, max(1, max_retries) + 1):
        req = urllib.request.Request(
            f"{base_url}/chat/completions",
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                body = json.loads(resp.read().decode("utf-8"))
                content = body["choices"][0]["message"]["content"]
                return {
                    "model": llm_model,
                    "parsed": _parse_llm_json_content(content),
                    "usage": body.get("usage", {}),
                }
        except urllib.error.HTTPError as exc:
            last_err = exc
            if exc.code not in retryable_http_codes or attempt == max_retries:
                raise
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, KeyError, IndexError) as exc:
            last_err = exc
            if attempt == max_retries:
                raise
        sleep_sec = retry_backoff_sec * (2 ** (attempt - 1))
        print(f"  [LLM Retry {attempt}/{max_retries}] {type(last_err).__name__}: retrying in {sleep_sec:.1f}s...", flush=True)
        time.sleep(sleep_sec)
    raise RuntimeError(f"LLM 请求失败：{last_err}")


# ---------------------------------------------------------------------------
# 2. CausVid Prompt Sanitization (positive-only, single-shot, pure English)
# ---------------------------------------------------------------------------

_NEGATION_CLAUSE = re.compile(
    r"(?:,|;|\.)?\s*\b(?:no|not(?!\s+only\b)|without|avoid|never)\b[^,.;]*", flags=re.IGNORECASE
)
_CJK_SPAN = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]+")
_CROSSFADE_CLAUSE = re.compile(
    r"(?:,|;|\.)?\s*(?:then\s+|smoothly\s+|gradually\s+)?(?:cross-?fad(?:e|es|ing)|cross-?dissolv(?:e|es|ing)|dissolv(?:e|es|ing)\s+into)[^.;]*",
    flags=re.IGNORECASE,
)

BASE_NEGATIVE_PROMPT_EN = (
    "modern objects, modern glass, anachronistic clothing, Qing dynasty palace, "
    "wrong material texture, distorted proportions, deformed anatomy, blurry details, "
    "flickering artifacts, watermark, text overlay, low quality"
)


def strip_negations(prompt: str) -> tuple[str, list[str]]:
    """Strip negation clauses, mid-shot cross-fades, and stray CJK from an English T2V/I2V prompt."""
    removed = [m.group(0).strip(" ,;.") for m in _NEGATION_CLAUSE.finditer(prompt)]
    removed.extend(m.group(0).strip(" ,;.") for m in _CROSSFADE_CLAUSE.finditer(prompt))
    clean = _NEGATION_CLAUSE.sub("", prompt)
    clean = _CROSSFADE_CLAUSE.sub("", clean)
    clean = _CJK_SPAN.sub(" ", clean)
    clean = re.sub(r"\s{2,}", " ", clean).strip()
    clean = re.sub(r"\s+([,.;])", r"\1", clean)
    clean = re.sub(r"([,.;])\s*[,;]+", r"\1", clean)
    clean = re.sub(r"^[,;.\s]+", "", clean)
    if clean and clean[-1] not in ".!?":
        clean += "."
    return clean, removed


def build_audit_negative_tags(artifact: dict) -> str:
    """Comma-separated negative diffusion tags derived from KB constraints (for audit & CFG engines)."""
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


# ---------------------------------------------------------------------------
# 3. Context-Aware Scene Synthesis & Transition-Aware KV Router
# ---------------------------------------------------------------------------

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

ERA_DEFAULT_SCENE_EN = {
    "Tang Dynasty": (
        "in a grand Tang Dynasty timber palace hall with carved bracket sets and hanging silk lanterns, "
        "court figures in black silk futou caps and vermilion round-collar Tang robes",
        "Warm candlelight, rich timber reflections",
    ),
    "Qin Dynasty": (
        "in a monumental Qin Dynasty rammed-earth military court with dark lacquered timber, "
        "warriors in black Qin robes and square lamellar armor with hair topknots",
        "Crisp directional daylight, solemn historical atmosphere",
    ),
    "Western Han Dynasty": (
        "in a Western Han lacquered red-and-black timber hall, "
        "figures in layered Han quju robes with wide flowing sleeves",
        "Warm oil-lamp glow, serene atmospheric lighting",
    ),
    "Eastern Han Dynasty": (
        "along an Eastern Han frontier post with lacquered banners and figures in wide-sleeved Han robes",
        "Golden natural sunlight, crisp depth",
    ),
    "Northern Song Dynasty": (
        "in a refined Northern Song timber scholar pavilion with lattice windows, "
        "figures in Song round-collar robes and soft futou caps",
        "Soft natural window daylight, subtle ink-wash mood",
    ),
    "Warring States period": (
        "in a Warring States bronze-age ritual music hall with lacquered wooden frames, "
        "musicians in deep-garment shenyi robes",
        "Flickering bronze-lamp torchlight, solemn ceremonial mood",
    ),
    "Spring and Autumn period": (
        "in a Spring and Autumn bronze-age ritual hall with bronze vessels, figures in shenyi robes",
        "Warm ceremonial torchlight, rich bronze highlights",
    ),
    "Shang Dynasty": (
        "in a Shang Dynasty rammed-earth ancestral temple hall with ritual bronzes, "
        "figures in woven tunics and bronze ornaments",
        "Dramatic flickering torchlight, solemn ritual atmosphere",
    ),
}


DEFAULT_SHOT_LATENT_FRAMES = 21  # Wan2.1 causal VAE: 21 latents -> 81 pixel frames (~5.06s @ 16fps)
DEFAULT_LATENTS_PER_BLOCK = 3
DEFAULT_VIDEO_FPS = 16

_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
_SHOT_INDEX_RE = re.compile(r"^shot[_-]?(\d+)(?:[^0-9]|$)", flags=re.IGNORECASE)
_OVERVIEW_HINTS = ("full", "front", "whole", "overview", "intro", "wide", "main", "01")
_DETAIL_HINTS = ("detail", "macro", "close", "closeup", "relief", "part", "return", "craft", "pattern", "motif")


SHOT_ARCHETYPES_PATH: Path = SHOT_SPECS_DIR / "_archetypes" / "category_archetypes.json"
_ARCHETYPES_CACHE: dict[str, Any] | None = None


def load_category_archetype(category_raw: str) -> dict[str, Any] | None:
    """Load the V4 category-level shot archetype (two-layer inheritance base)."""
    global _ARCHETYPES_CACHE
    if _ARCHETYPES_CACHE is None:
        if SHOT_ARCHETYPES_PATH.exists():
            _ARCHETYPES_CACHE = json.loads(SHOT_ARCHETYPES_PATH.read_text(encoding="utf-8")).get("archetypes", {})
        else:
            _ARCHETYPES_CACHE = {}
    cat_norm = normalize_category(category_raw)
    return _ARCHETYPES_CACHE.get(cat_norm)


def _match_archetype_role_profile(
    archetype: dict[str, Any] | None, role_low: str, idx: int, total: int
) -> dict[str, Any]:
    """Map a shot's role/index to its category archetype profile."""
    if not archetype:
        return {}
    profiles = archetype.get("role_profiles") or {}
    if idx == 0:
        return profiles.get("artifact_introduction", {})
    if "return" in role_low or (total >= 3 and idx == total - 1 and any(k in role_low for k in ("artifact", "macro", "detail"))):
        return profiles.get("artifact_return", {})
    if any(k in role_low for k in ("climax", "action", "ritual_action", "restoration")):
        return profiles.get("climax_action", {})
    return profiles.get("historical_context", {})


def infer_reference_fit(
    rel_ref: str | None,
    shot: dict[str, Any],
    archetype: dict[str, Any] | None,
    idx: int,
    total: int,
) -> str:
    """Choose pad vs crop using explicit spec, image aspect ratio (>=2.0 wide scrolls -> crop), and category archetype."""
    if shot.get("reference_fit") in {"pad", "crop"}:
        return str(shot["reference_fit"])
    if rel_ref:
        img_path = REFERENCE_IMAGES_DIR / rel_ref
        if img_path.exists() and img_path.is_file():
            w, h = read_image_dimensions(img_path.read_bytes())
            if w > 0 and h > 0 and (w / float(h)) >= 2.0:
                return "crop"
    if archetype and archetype.get("default_reference_fit") in {"pad", "crop"}:
        return str(archetype["default_reference_fit"])
    return _default_fit_for_shot(shot, idx, total)


def load_shot_spec(artifact_id: str) -> dict | None:
    path = SHOT_SPECS_DIR / f"{artifact_id}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def discover_reference_images(artifact_id: str, spec: dict | None = None) -> list[str]:
    """Discover all available reference images relative to data/reference_images/ (ordered, deduplicated)."""
    refs: list[str] = []
    seen: set[str] = set()

    def add_ref(rel: str | None) -> None:
        if not rel or rel.lower() in {"none", "null"}:
            return
        if rel not in seen:
            refs.append(rel)
            seen.add(rel)

    if spec and spec.get("shots"):
        for s in spec["shots"]:
            add_ref(s.get("reference_image"))

    ref_dir = REFERENCE_IMAGES_DIR / artifact_id
    if ref_dir.exists():
        imgs = sorted(
            p for p in ref_dir.iterdir() if p.is_file() and p.suffix.lower() in _IMAGE_EXTS
        )
        for p in imgs:
            add_ref(f"{artifact_id}/{p.name}")
    return refs


def discover_default_reference_images(artifact_id: str, spec: dict | None = None) -> tuple[str | None, str | None]:
    """Backward-compatible helper returning (intro_ref, return_ref) relative to data/reference_images/."""
    if spec and spec.get("shots"):
        intro = spec["shots"][0].get("reference_image")
        ret = spec["shots"][-1].get("reference_image") if len(spec["shots"]) >= 2 else intro
        if intro or ret:
            return intro, ret or intro

    refs = discover_reference_images(artifact_id, spec=spec)
    if not refs:
        return None, None
    return refs[0], refs[min(1, len(refs) - 1)]


def _index_shot_named_refs(refs: list[str]) -> dict[int, str]:
    """Map filenames like `shot3_macro.jpg` or `shot_5.png` directly to 1-based shot_id."""
    by_shot: dict[int, str] = {}
    for rel in refs:
        stem = Path(rel).stem
        m = _SHOT_INDEX_RE.match(stem)
        if m:
            sid = int(m.group(1))
            if sid >= 1 and sid not in by_shot:
                by_shot[sid] = rel
    return by_shot


def _default_fit_for_shot(shot: dict[str, Any], idx: int, total: int) -> str:
    """Choose 'crop' for macro/close-up detail shots and 'pad' for wider full-artifact shots."""
    scale = str(shot.get("shot_scale") or "").lower()
    role = str(shot.get("shot_role") or "").lower()
    if scale in {"macro", "close", "close_up", "closeup"}:
        return "crop"
    if scale in {"wide", "medium", "full"}:
        return "pad"
    if any(k in role for k in ("macro", "detail", "relief", "craft")) or (idx == total - 1 and idx >= 2):
        return "crop"
    return "pad"


def _pick_auto_reference_image(
    idx: int,
    total: int,
    shot: dict[str, Any],
    ref_pool: list[str],
    shot_named_refs: dict[int, str],
    spec: dict | None,
    last_used_ref: str | None,
    auto_pick_count: int,
) -> tuple[str | None, str | None]:
    """Pick the best reference image and fit mode for any museum/artifact shot across arbitrary shot counts."""
    shot_id = idx + 1
    default_fit = _default_fit_for_shot(shot, idx, total)

    # 1. Exact filename match `shot{N}_*.jpg` in data/reference_images/<artifact_id>/
    if shot_id in shot_named_refs:
        return shot_named_refs[shot_id], default_fit

    if not ref_pool:
        return None, None

    # 2. Honor spec intro/return preferences when available (keeps V3 baselines bit-identical)
    if spec and spec.get("shots"):
        if idx == 0 and spec["shots"][0].get("reference_image"):
            return spec["shots"][0]["reference_image"], spec["shots"][0].get("reference_fit") or "pad"
        if idx == total - 1 and idx >= 2 and spec["shots"][-1].get("reference_image"):
            return spec["shots"][-1]["reference_image"], spec["shots"][-1].get("reference_fit") or "crop"

    # 3. Semantic preference (overview vs detail) + round-robin diversity across all pool images
    is_detail = default_fit == "crop"
    preferred_hints = _DETAIL_HINTS if is_detail else _OVERVIEW_HINTS
    preferred = [r for r in ref_pool if any(h in Path(r).stem.lower() for h in preferred_hints)]
    candidates = preferred or ref_pool

    # Prefer a different angle from the immediately preceding anchored shot when multiple images exist
    non_repeating = [r for r in candidates if r != last_used_ref]
    pool_to_use = non_repeating or [r for r in ref_pool if r != last_used_ref] or candidates
    chosen = pool_to_use[auto_pick_count % len(pool_to_use)]
    return chosen, default_fit


def _normalize_num_latent_frames(raw_value: Any, default: int = DEFAULT_SHOT_LATENT_FRAMES) -> int:
    """Validate per-shot latent frames as a positive multiple of Wan causal block size (3)."""
    if raw_value is None:
        return default
    val = int(raw_value)
    if val < DEFAULT_LATENTS_PER_BLOCK:
        val = DEFAULT_LATENTS_PER_BLOCK
    rem = val % DEFAULT_LATENTS_PER_BLOCK
    if rem:
        val = val + (DEFAULT_LATENTS_PER_BLOCK - rem)
    return val


def estimate_shot_duration_sec(num_latent_frames: int, fps: int = DEFAULT_VIDEO_FPS) -> float:
    """Compute exact Wan 3D VAE pixel duration: pixel_frames = 4 * (num_latent_frames - 1) + 1."""
    pixel_frames = 4 * (num_latent_frames - 1) + 1
    return round(pixel_frames / float(fps), 2)


def _dynasty_to_en(dynasty_zh: str) -> str:
    for key, val in DYNASTY_EN_MAP.items():
        if key in dynasty_zh:
            return val
    return "Ancient China"


def _infer_scene_backdrop_en(artifact: dict, shot: dict, era: str) -> tuple[str, str]:
    """Match indoor/outdoor historical backdrop to shot cues instead of forcing indoor palace templates."""
    cues = " ".join([
        shot.get("scene_summary_zh", ""),
        shot.get("scene_summary", ""),
        shot.get("primary_motion", ""),
        shot.get("shot_role", ""),
        artifact.get("typical_setting", ""),
    ]).lower()

    if any(k in cues for k in ("西市", "东市", "街市", "大道", "丝路", "market", "street", "parade", "camel")):
        return (
            "along a bustling open-air Tang Dynasty Chang'an Western Market boulevard lined with timber shopfronts, "
            "hanging silk banners, and townspeople in round-collar Tang robes",
            "Warm golden afternoon sunlight, natural outdoor shadows",
        )
    if any(k in cues for k in ("河西走廊", "戈壁", "大漠", "烽燧", "gobi", "desert", "hexi")):
        return (
            "across the vast sunlit Gobi desert of the Hexi Corridor with distant snow-capped Qilian mountains "
            "and earthen Han Dynasty frontier beacon towers",
            "Golden desert sunlight, sweeping dust motes",
        )
    if any(k in cues for k in ("铸剑", "炉火", "陶范", "熔液", "molten", "forge", "molds")):
        return (
            "inside an ancient Spring and Autumn bronze sword-casting workshop with glowing charcoal furnaces, "
            "terracotta casting molds, and craftsmen in coarse hemp tunics",
            "Fiery molten-bronze glow and rising embers",
        )
    if any(k in cues for k in ("青绿山河", "峰峦", "江面", "孤舟", "scroll", "fly-through", "malachite")):
        return (
            "through a living Northern Song blue-and-green mineral-pigment landscape painting world with layered "
            "azurite and malachite mountain peaks, wooden bridge, and misty river",
            "Luminous diffused morning mist over mineral-green peaks",
        )
    if any(k in cues for k in ("画院", "画案", "研钵", "矿彩", "执笔", "brush", "pigments")):
        return (
            "at a serene Northern Song imperial painting studio desk beside a wooden lattice window with porcelain "
            "mineral-pigment dishes and fine silk scroll",
            "Soft natural window daylight, warm studio tones",
        )
    if any(k in cues for k in ("露天高台祭坛", "神树", "岷山", "ancient_shu", "incense smoke", "sunbeams")):
        return (
            "atop an open-air Ancient Shu stepped rammed-earth ritual altar surrounded by mountain mist, "
            "towering bronze sacred tree silhouette, and ceremonial offerings",
            "Golden sunbeams piercing drifting mountain mist and ceremonial smoke",
        )
    if any(k in cues for k in ("庭院回廊", "微风", "corridor", "breeze")):
        return (
            "along a tranquil Western Han red-and-black lacquered wooden courtyard corridor overlooking spring greenery",
            "Soft backlit morning sunlight and gentle breeze",
        )
    if any(k in cues for k in ("飞向长空", "苍茫云天", "soaring", "morning sky", "芦苇")):
        return (
            "from an ancient Spring and Autumn bronze-age ritual hall opening out into misty reed marshes "
            "beneath a vast morning sky",
            "Slanting golden dawn rays breaking through morning mist",
        )
    if any(k in cues for k in ("弓弩兵阵", "齐射", "军阵", "crossbowmen", "volley", "formation")):
        return (
            "across a vast Qin Dynasty military formation with disciplined ranks of standing and kneeling "
            "crossbowmen in dark lamellar armor holding bronze-triggered wooden crossbows",
            "Dramatic overcast battlefield daylight, crisp depth of field",
        )
    if any(k in cues for k in ("暖阁", "漆案", "右袖", "导烟", "hollow bronze sleeve", "oil flame")):
        return (
            "inside a quiet Western Han lacquered chamber at night with bamboo slips on a low lacquered wood table",
            "Warm flickering oil-lamp glow in clean smoke-free air",
        )
    return ERA_DEFAULT_SCENE_EN.get(
        era, (f"in an authentic {era} historical setting with period attire", "Warm cinematic lighting")
    )


_MUSEUM_STATIC_ROLES = (
    "artifact",
    "showcase",
    "detail",
    "macro",
    "overview",
    "reveal",
    "establishing",
    "ascent",
    "introduction",
)
_HISTORICAL_SCENE_ROLES = (
    "historical",
    "ritual",
    "forging",
    "formation",
    "performance",
    "parade",
    "gallop",
    "oath",
    "wear",
    "flight",
    "banquet",
    "market",
    "battle",
    "court",
    "scene",
)
_IN_SCENE_EVOLUTION_ROLES = ("restoration", "flythrough", "eco_engineering", "climax")


def _is_historical_scene_role(role_lower: str) -> bool:
    return any(kw in role_lower for kw in _HISTORICAL_SCENE_ROLES) and not any(
        kw in role_lower for kw in _IN_SCENE_EVOLUTION_ROLES
    )


def _compact_visual_anchor(visual_anchor: str, max_words: int = 34) -> str:
    """Keep the core visual clauses within a concise word budget for non-intro historical shots."""
    words = visual_anchor.split()
    if len(words) <= max_words:
        return visual_anchor
    kept: list[str] = []
    count = 0
    for clause in [c.strip() for c in visual_anchor.split(",") if c.strip()]:
        c_words = clause.split()
        if kept and count + len(c_words) > max_words:
            break
        kept.append(clause)
        count += len(c_words)
    return ", ".join(kept) if kept else " ".join(words[:max_words])


def _is_museum_artifact_shot(
    idx: int,
    shot: dict[str, Any],
    role_lower: str,
    involves_artifact: bool,
) -> bool:
    """Return True if the shot is a museum/object showcase or macro detail shot suitable for static I2V anchoring."""
    if _is_historical_scene_role(role_lower):
        return False
    if any(kw in role_lower for kw in _IN_SCENE_EVOLUTION_ROLES) and not any(
        kw in role_lower for kw in ("artifact", "return", "macro", "detail", "museum")
    ):
        return False
    if idx == 0:
        return True
    if not involves_artifact:
        return False
    return any(
        kw in role_lower
        for kw in (
            "artifact",
            "return",
            "macro",
            "detail",
            "relief",
            "craft",
            "showcase",
            "sculptural",
            "overview",
            "reveal",
            "establishing",
            "introduction",
            "museum",
        )
    )


def _infer_transition_and_kv_policy(
    idx: int,
    shot: dict,
    prev_shot: dict | None,
    artifact_entities: set[str],
    has_reference: bool = False,
    explicit_reference: bool = False,
) -> tuple[str, str, bool, str]:
    """Route each shot to a CausVid KV-cache & start_latents policy (supports anchoring on ANY shot index)."""
    motion_lower = shot.get("primary_motion", "").lower()
    role_lower = shot.get("shot_role", "").lower()
    curr_entities = set(shot.get("key_entities", []))

    explicit_involves = shot.get("involves_artifact")
    if explicit_involves is not None:
        involves_artifact = bool(explicit_involves)
    else:
        involves_artifact = bool(curr_entities & artifact_entities) or any(
            kw in role_lower for kw in ("artifact", "relief", "craft", "macro", "detail", "sculptural", "return")
        )

    if idx == 0 or prev_shot is None:
        if has_reference:
            return "start", "init_from_reference", True, "first shot anchored on artifact reference image"
        return "start", "init_from_anchor", involves_artifact, "first shot (text-only anchor)"

    prev_role_lower = prev_shot.get("shot_role", "").lower()
    prev_entities = set(prev_shot.get("key_entities", []))
    shared_entities = curr_entities & prev_entities
    prev_explicit = prev_shot.get("involves_artifact")
    prev_had_artifact = bool(prev_explicit) if prev_explicit is not None else bool(prev_entities & artifact_entities)
    curr_is_historical = _is_historical_scene_role(role_lower)

    if (
        "cross-fading" in motion_lower
        or "return" in role_lower
        or (idx >= 2 and involves_artifact and not prev_had_artifact and not curr_is_historical)
    ):
        if has_reference:
            return "return_to_artifact", "reanchor_reference", True, "return to artifact: reset KV + re-anchor on reference image"
        return "return_to_artifact", "reset_kv_cache", True, "return to artifact: reset KV (no reference image)"

    curr_scale, prev_scale = shot.get("shot_scale"), prev_shot.get("shot_scale")
    prev_is_static = any(kw in prev_role_lower for kw in _MUSEUM_STATIC_ROLES) and not _is_historical_scene_role(prev_role_lower)
    curr_is_static = _is_museum_artifact_shot(idx, shot, role_lower, involves_artifact)

    base_transition = "hard_cut"
    base_policy = "reset_kv_cache"
    base_reason = "cross-time/space jump"

    if prev_is_static and (curr_is_historical or (not curr_is_static and not shared_entities)):
        base_transition, base_policy, base_reason = "hard_cut", "reset_kv_cache", "museum-to-historical scene jump"
    elif "formation" in role_lower and "formation" not in prev_role_lower:
        base_transition, base_policy, base_reason = "hard_cut", "reset_kv_cache", "single-subject to wide formation jump"
    elif shared_entities:
        if curr_scale and prev_scale and curr_scale != prev_scale:
            base_transition, base_policy, base_reason = (
                "hard_cut",
                "reset_kv_cache",
                f"cut-in: shot scale {prev_scale} -> {curr_scale}",
            )
        else:
            base_transition, base_policy, base_reason = "continuous", "keep_and_decay_kv", "same subject, same framing"
    elif any(kw in role_lower for kw in _IN_SCENE_EVOLUTION_ROLES) and not prev_is_static:
        if curr_scale and prev_scale and curr_scale != prev_scale:
            base_transition, base_policy, base_reason = (
                "hard_cut",
                "reset_kv_cache",
                f"cut-in: shot scale {prev_scale} -> {curr_scale}",
            )
        else:
            base_transition, base_policy, base_reason = "continuous", "keep_and_decay_kv", "gradual in-scene evolution"

    if has_reference:
        if base_policy == "reset_kv_cache":
            return (
                base_transition,
                "reanchor_reference",
                True,
                f"{base_reason}; re-anchor on reference image",
            )
        if explicit_reference:
            return (
                "hard_cut",
                "reanchor_reference",
                True,
                "explicit reference image on shot: reset KV + re-anchor",
            )

    return base_transition, base_policy, involves_artifact, base_reason


def _build_shot_prompt_en(
    artifact: dict,
    shot: dict,
    idx: int,
    transition_type: str,
    reference_anchor_required: bool,
) -> str:
    """Assemble a concise positive-only English T2V/I2V prompt for Wan2.1/CausVid."""
    if shot.get("prompt_en"):
        return strip_negations(shot["prompt_en"])[0]

    visual_anchor = artifact["visual_prompt_en"].strip().rstrip(".")
    motion = shot["primary_motion"].strip().rstrip(".")
    era = _dynasty_to_en(artifact.get("dynasty", ""))
    backdrop_en, lighting_en = _infer_scene_backdrop_en(artifact, shot, era)

    if idx == 0 or transition_type == "return_to_artifact":
        prompt = (
            f"Museum shot of {visual_anchor}. "
            f"{motion}. "
            f"Dark gallery backdrop, soft side lighting, fine surface texture, artifact stays still."
        )
    elif reference_anchor_required:
        compact_anchor = _compact_visual_anchor(visual_anchor, max_words=28)
        prompt = (
            f"{era} scene {backdrop_en}, featuring {compact_anchor}: {motion}. "
            f"{lighting_en}, natural motion, filmic color."
        )
    else:
        prompt = (
            f"Cinematic {era} scene {backdrop_en}: {motion}. "
            f"{lighting_en}, vivid natural motion."
        )
    return strip_negations(prompt)[0]


def compile_raw_shots(
    artifact: dict,
    raw_shots: list[dict[str, Any]],
    spec: dict | None = None,
    default_latent_frames: int = DEFAULT_SHOT_LATENT_FRAMES,
) -> list[dict[str, Any]]:
    """Compile raw shot dicts (from LLM or offline spec/KB) into routed CausVid-ready shot records."""
    negative_prompt_en = build_audit_negative_tags(artifact)
    valid_source_ids = {s["source_id"] for s in artifact.get("sources", []) if s.get("source_id")}
    ref_pool = discover_reference_images(artifact["artifact_id"], spec=spec)
    shot_named_refs = _index_shot_named_refs(ref_pool)
    archetype = load_category_archetype(
        (spec or {}).get("archetype") or artifact.get("category_norm") or artifact.get("category", "")
    )
    archetype_id = archetype.get("archetype_id") if archetype else None

    first_shot_entities = set(raw_shots[0].get("key_entities", [])) if raw_shots else set()
    compiled: list[dict[str, Any]] = []
    prev_shot: dict[str, Any] | None = None
    last_used_ref: str | None = None
    auto_pick_count = 0
    total = len(raw_shots)

    for idx, s in enumerate(raw_shots):
        shot_copy = dict(s)
        role_low = str(shot_copy.get("shot_role", "")).lower()
        explicit_inv = shot_copy.get("involves_artifact")
        involves_artifact = (
            bool(explicit_inv)
            if explicit_inv is not None
            else (
                idx == 0
                or bool(set(shot_copy.get("key_entities", [])) & first_shot_entities)
                or any(k in role_low for k in ("artifact", "return", "macro", "detail", "relief", "craft", "sculptural"))
            )
        )

        raw_ref = shot_copy.get("reference_image")
        ref_disabled = (
            shot_copy.get("auto_reference") is False
            or (isinstance(raw_ref, str) and raw_ref.strip().lower() in {"none", "null", "off", "false"})
        )
        explicit_reference = False

        if ref_disabled:
            shot_copy["reference_image"] = None
            shot_copy["reference_fit"] = None
        elif raw_ref:
            explicit_reference = True
            shot_copy.setdefault("reference_fit", _default_fit_for_shot(shot_copy, idx, total))
        else:
            # First probe whether this shot would naturally be a continuous carry without a reference image.
            _, probe_policy, _, _ = _infer_transition_and_kv_policy(
                idx=idx,
                shot=shot_copy,
                prev_shot=prev_shot,
                artifact_entities=first_shot_entities,
                has_reference=False,
                explicit_reference=False,
            )
            shot_id = idx + 1
            if shot_id in shot_named_refs:
                shot_copy["reference_image"] = shot_named_refs[shot_id]
                shot_copy.setdefault("reference_fit", _default_fit_for_shot(shot_copy, idx, total))
                explicit_reference = True
            elif (
                ref_pool
                and probe_policy != "keep_and_decay_kv"
                and _is_museum_artifact_shot(idx, shot_copy, role_low, involves_artifact)
            ):
                picked_ref, picked_fit = _pick_auto_reference_image(
                    idx=idx,
                    total=total,
                    shot=shot_copy,
                    ref_pool=ref_pool,
                    shot_named_refs=shot_named_refs,
                    spec=spec,
                    last_used_ref=last_used_ref,
                    auto_pick_count=auto_pick_count,
                )
                if picked_ref:
                    shot_copy["reference_image"] = picked_ref
                    auto_pick_count += 1

        role_profile = _match_archetype_role_profile(archetype, role_low, idx, total)
        if not shot_copy.get("shot_scale") and role_profile.get("shot_scale"):
            shot_copy["shot_scale"] = role_profile["shot_scale"]
        if not shot_copy.get("camera_motion_budget") and role_profile.get("camera_motion_budget"):
            shot_copy["camera_motion_budget"] = role_profile["camera_motion_budget"]

        if shot_copy.get("reference_image"):
            shot_copy["reference_fit"] = infer_reference_fit(
                shot_copy["reference_image"], shot_copy, archetype, idx, total
            )
            last_used_ref = shot_copy["reference_image"]

        transition_type, kv_cache_policy, ref_anchor, routing_reason = _infer_transition_and_kv_policy(
            idx=idx,
            shot=shot_copy,
            prev_shot=prev_shot,
            artifact_entities=first_shot_entities,
            has_reference=bool(shot_copy.get("reference_image")),
            explicit_reference=explicit_reference,
        )
        kv_override = shot_copy.get("kv_carry_policy_override")
        if kv_override in {"continuous", "hard_cut", "reanchor_reference"} and idx > 0:
            if kv_override == "continuous":
                transition_type, kv_cache_policy, routing_reason = "continuous", "keep_and_decay_kv", "explicit V4 spec override: continuous"
            elif kv_override == "hard_cut":
                transition_type, kv_cache_policy, routing_reason = "hard_cut", "reset_kv_cache", "explicit V4 spec override: hard_cut"
            elif kv_override == "reanchor_reference" and shot_copy.get("reference_image"):
                transition_type, kv_cache_policy, ref_anchor, routing_reason = (
                    "return_to_artifact",
                    "reanchor_reference",
                    True,
                    "explicit V4 spec override: reanchor_reference",
                )

        eff_default_latents = (
            int(role_profile["num_latent_frames"])
            if (default_latent_frames == DEFAULT_SHOT_LATENT_FRAMES and role_profile.get("num_latent_frames"))
            else default_latent_frames
        )
        num_latent_frames = _normalize_num_latent_frames(
            shot_copy.get("num_latent_frames"), default=eff_default_latents
        )
        chunk_count = num_latent_frames // DEFAULT_LATENTS_PER_BLOCK
        duration_sec = estimate_shot_duration_sec(num_latent_frames)
        shot_prompt_en = _build_shot_prompt_en(
            artifact, shot_copy, idx, transition_type, reference_anchor_required=ref_anchor
        )

        raw_cites_input = shot_copy.get("evidence_source_ids")
        if raw_cites_input is None:
            raw_cites_input = shot_copy.get("evidence_citation")
        if isinstance(raw_cites_input, str):
            raw_cites = [raw_cites_input.strip()] if raw_cites_input.strip() else []
        elif isinstance(raw_cites_input, list):
            raw_cites = [str(cid).strip() for cid in raw_cites_input if str(cid).strip()]
        else:
            raw_cites = []

        # Deduplicate while preserving order; NEVER backfill missing/invalid citations with a default source.
        seen_raw: set[str] = set()
        dedup_raw_cites: list[str] = []
        for cid in raw_cites:
            if cid not in seen_raw:
                seen_raw.add(cid)
                dedup_raw_cites.append(cid)

        resolved_cites = [cid for cid in dedup_raw_cites if cid in valid_source_ids]
        invalid_cites = [cid for cid in dedup_raw_cites if cid not in valid_source_ids]
        if not dedup_raw_cites:
            citation_status = "missing"
            citation_issue: str | None = "No evidence_source_ids provided for this shot."
        elif resolved_cites and not invalid_cites:
            citation_status = "resolved"
            citation_issue = None
        elif resolved_cites and invalid_cites:
            citation_status = "partial"
            citation_issue = f"Unresolved source IDs: {', '.join(invalid_cites)}"
        else:
            citation_status = "invalid"
            citation_issue = f"All provided source IDs are invalid: {', '.join(invalid_cites)}"

        compiled.append(
            {
                "shot_id": idx + 1,
                "shot_role": shot_copy.get("shot_role", f"shot_{idx + 1}"),
                "shot_scale": shot_copy.get("shot_scale"),
                "camera_motion_budget": shot_copy.get("camera_motion_budget") or "medium",
                "archetype_id": archetype_id,
                "scene_summary_zh": shot_copy.get("scene_summary_zh") or shot_copy.get("scene_summary") or shot_copy.get("scene_zh", ""),
                "key_entities": shot_copy.get("key_entities", []),
                "primary_motion_en": shot_copy.get("primary_motion") or shot_copy.get("motion_en", ""),
                "visual_anchor_en": artifact["visual_prompt_en"],
                "negative_constraints": artifact["negative_constraints"],
                "evidence_source_ids": resolved_cites,
                "raw_evidence_source_ids": dedup_raw_cites,
                "invalid_evidence_source_ids": invalid_cites,
                "citation_status": citation_status,
                "citation_issue": citation_issue,
                "transition_type": transition_type,
                "kv_cache_policy": kv_cache_policy,
                "routing_reason": routing_reason,
                "num_latent_frames": num_latent_frames,
                "chunk_count": chunk_count,
                "duration_sec": duration_sec,
                "reference_anchor_required": ref_anchor,
                "reference_image": shot_copy.get("reference_image"),
                "reference_fit": shot_copy.get("reference_fit"),
                "shot_prompt_en": shot_prompt_en,
                "negative_prompt_en": negative_prompt_en,
            }
        )
        prev_shot = shot_copy

    return compiled


# ---------------------------------------------------------------------------
# 4. Grounded Planners (RAG LLM / RAG Offline / No-RAG Baseline) & Comparison
# ---------------------------------------------------------------------------


def build_rag_llm_messages(
    user_request: str,
    knowledge_pack: dict,
    target_shots: str | int = "3 or 4",
) -> list[dict[str, str]]:
    artifact = knowledge_pack["primary_artifact"]
    valid_sids = [s["source_id"] for s in artifact.get("sources", [])]
    evidence_block = "\n\n".join(
        f"[{c['chunk_id']} | {c['fact_level']} | sources={','.join(c['source_ids'])}]\n{c['text']}"
        for c in knowledge_pack["evidence_chunks"]
    )
    target_shots_str = str(target_shots)
    is_long_form = isinstance(target_shots, int) and target_shots >= 5
    long_form_rule = (
        "   For long multi-shot sequences (5+ shots), pace the documentary across distinct narrative beats "
        "(e.g., museum establishing shot -> craft/detail macro -> historical living-scene acts -> optional mid-story "
        "artifact craft cut-back -> climax -> closing artifact return). Use `artifact_introduction`, `craft_macro`, "
        "`artifact_detail`, or `artifact_return` ONLY for real museum artifact shots (which may receive I2V reference "
        "anchoring), and `historical_scene` / `climax_action` for animated historical live-action scenes.\n"
        if is_long_form
        else ""
    )
    system_prompt = (
        "You are the Knowledge-Enhanced Multi-Shot Narrative Video Planner for HeritageFlow "
        "(targeting CausVid Wan2.1-1.3B 4-step DMD autoregressive generation).\n"
        "Strict rules:\n"
        f"1. Design EXACTLY {target_shots_str} shots tailored DIRECTLY to the user's narrative request.\n"
        f"{long_form_rule}"
        "2. Ground all artifact proportions, materials, motifs, historical settings, and attire strictly in the retrieved evidence.\n"
        "3. POSITIVE-ONLY English `prompt_en` (45–80 words per shot, pure English ASCII): CausVid 4-step DMD has NO CFG negative prompt branch. "
        "NEVER write 'no ...', 'not ...', 'without ...', 'avoid ...', or 'never ...' in `prompt_en` — translate every constraint into "
        "concrete positive visual descriptions (e.g. 'pure matte brushed silver body with selective warm gold gilding strictly on the horse relief'; "
        "'lone unmounted white horse with embroidered silk cloth'; 'black silk futou caps and vermilion round-collar Tang robes').\n"
        "4. ONE single continuous camera action per shot: NEVER write 'cross-fade', 'cross-dissolve', or 'transition into' inside `prompt_en` "
        "(inter-shot transitions are handled by the KV router).\n"
        "5. Match indoor/outdoor setting faithfully to the historical event (e.g. outdoor bustling Chang'an market for Silk Road camel parade, "
        "open Gobi desert for Hexi Corridor horse, forge workshop for sword casting, palace hall for court banquet).\n"
        "6. Output `audit_negative_tags_en` ONLY as comma-separated short tags (no periods, no full sentences) for offline audit.\n"
        "7. Output strictly valid JSON matching this schema:\n"
        "{\n"
        '  "artifact_summary_zh": "依据权威档案的一句话概述",\n'
        '  "global_visual_anchor_en": "融合权威视觉锚点的纯正向英文主体描述",\n'
        '  "audit_negative_tags_en": "comma, separated, short, anti-hallucination, tags",\n'
        '  "fact_vs_inference": {"verified_facts": ["..."], "reasonable_dramatization": ["..."]},\n'
        '  "shots": [\n'
        "    {\n"
        '      "shot_id": 1,\n'
        '      "shot_role": "artifact_introduction | craft_macro | artifact_detail | historical_scene | climax_action | artifact_return",\n'
        '      "shot_scale": "macro | close | medium | wide",\n'
        '      "involves_artifact": true,\n'
        '      "scene_summary_zh": "中文单镜画面与叙事说明",\n'
        '      "key_entities": ["entity_tag"],\n'
        '      "primary_motion": "concise English camera and subject motion",\n'
        '      "prompt_en": "45-80 words strictly positive English T2V/I2V prompt",\n'
        '      "evidence_source_ids": ["valid_source_id"]\n'
        "    }\n"
        "  ]\n"
        "}"
    )
    user_prompt = (
        f"User Request:\n{user_request}\n\n"
        f"Target Artifact: {artifact['name_zh']} ({artifact['name_en']}, {artifact['dynasty']}, {artifact['museum']})\n"
        f"Visual Anchor (EN): {artifact['visual_prompt_en']}\n"
        f"Typical Historical Setting (ZH): {artifact.get('typical_setting', '')}\n"
        f"Associated Figures & Attire (ZH): {artifact.get('associated_figures_and_attire', '')}\n"
        f"Constraints to Enforce Positively: {json.dumps(artifact['negative_constraints'], ensure_ascii=False)}\n"
        f"Anachronisms to Prevent Positively: {json.dumps(artifact['anachronism_warnings'], ensure_ascii=False)}\n"
        f"Valid source_ids: {json.dumps(valid_sids, ensure_ascii=False)}\n\n"
        f"Retrieved Evidence:\n{evidence_block}"
    )
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]


def build_no_rag_llm_messages(user_request: str, num_shots: int = 4) -> list[dict[str, str]]:
    """Zero-KB baseline prompt using the exact same shot count & positive-only format (fair control)."""
    system_prompt = (
        "You are a cultural video storyboard planner. Based ONLY on the user's request (with no external museum database), "
        f"design a {num_shots}-shot narrative video plan.\n"
        "Formatting rules (for fair comparison on a 4-step non-CFG video model):\n"
        "1. Write `prompt_en` in pure positive English (45–80 words per shot, zero 'no/without' clauses, one continuous shot per clip).\n"
        "2. If you know an authoritative archaeological or historical citation ID, list it in `evidence_source_ids`; otherwise output `[]`.\n"
        "3. Output strictly valid JSON:\n"
        "{\n"
        '  "artifact_summary_zh": "一句话概述文物外观、材质、年代与典故",\n'
        '  "global_visual_anchor_en": "English visual description of the artifact",\n'
        '  "audit_negative_tags_en": "comma, separated, negative, tags",\n'
        '  "shots": [\n'
        "    {\n"
        '      "shot_id": 1,\n'
        '      "shot_role": "shot_role",\n'
        '      "shot_scale": "macro | close | medium | wide",\n'
        '      "scene_summary_zh": "中文分镜描述",\n'
        '      "primary_motion": "English camera and subject motion",\n'
        '      "prompt_en": "45-80 words positive English video generation prompt",\n'
        '      "evidence_source_ids": []\n'
        "    }\n"
        "  ]\n"
        "}"
    )
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_request},
    ]


def generate_grounded_plan_offline(
    user_request: str,
    knowledge_pack: dict,
    use_shot_spec: bool = True,
    default_latent_frames: int = DEFAULT_SHOT_LATENT_FRAMES,
) -> dict[str, Any]:
    """Deterministic zero-API grounded plan compilation."""
    artifact = knowledge_pack["primary_artifact"]
    if not artifact:
        raise ValueError(knowledge_pack.get("unmatched_reason") or "No matching artifact retrieved from KB.")

    spec = load_shot_spec(artifact["artifact_id"]) if use_shot_spec else None
    source_shots = spec["shots"] if spec else artifact["suggested_shots"]
    shots = compile_raw_shots(
        artifact, source_shots, spec=spec, default_latent_frames=default_latent_frames
    )
    neg_tags = build_audit_negative_tags(artifact)

    return {
        "mode": "rag_offline_spec_plan" if spec else "rag_offline_kb_plan",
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
            "negative_prompt_en": neg_tags,
        },
        "fact_vs_inference_audit": artifact["fact_vs_inference_boundary"],
        "shots": shots,
        "retrieved_evidence_ids": [c["chunk_id"] for c in knowledge_pack["evidence_chunks"]],
        "sources": artifact["sources"],
    }


def generate_grounded_plan_llm(
    user_request: str,
    knowledge_pack: dict,
    model: str | None = None,
    target_shots: str | int = "3 or 4",
    default_latent_frames: int = DEFAULT_SHOT_LATENT_FRAMES,
) -> dict[str, Any]:
    """Dynamic LLM-driven fine-grained planner wired directly into V3 compiler & KV router."""
    artifact = knowledge_pack["primary_artifact"]
    if not artifact:
        raise ValueError(knowledge_pack.get("unmatched_reason") or "No matching artifact retrieved from KB.")

    res = call_llm_json(build_rag_llm_messages(user_request, knowledge_pack, target_shots=target_shots), model=model)
    parsed = res["parsed"]
    llm_shots = parsed.get("shots") or []
    if not llm_shots:
        raise RuntimeError("LLM 返回的分镜列表为空。")

    spec = load_shot_spec(artifact["artifact_id"])
    compiled_shots = compile_raw_shots(
        artifact, llm_shots, spec=spec, default_latent_frames=default_latent_frames
    )
    raw_neg = parsed.get("audit_negative_tags_en", "")
    neg_tags = raw_neg if ("," in raw_neg and "." not in raw_neg) else build_audit_negative_tags(artifact)

    return {
        "mode": f"rag_llm_dynamic_plan ({res['model']})",
        "user_request": user_request,
        "shot_spec_version": "dynamic_llm_v3",
        "llm_usage": res["usage"],
        "artifact_summary_zh": parsed.get("artifact_summary_zh", ""),
        "target_artifact": {
            "artifact_id": artifact["artifact_id"],
            "name_zh": artifact["name_zh"],
            "name_en": artifact["name_en"],
            "dynasty": artifact["dynasty"],
            "museum": artifact["museum"],
        },
        "global_constraints": {
            "visual_anchor_en": strip_negations(parsed.get("global_visual_anchor_en") or artifact["visual_prompt_en"])[0],
            "negative_constraints": artifact["negative_constraints"],
            "anachronism_warnings": artifact["anachronism_warnings"],
            "negative_prompt_en": neg_tags,
        },
        "fact_vs_inference_audit": parsed.get("fact_vs_inference") or artifact["fact_vs_inference_boundary"],
        "shots": compiled_shots,
        "retrieved_evidence_ids": [c["chunk_id"] for c in knowledge_pack["evidence_chunks"]],
        "sources": artifact["sources"],
    }


def generate_plan(
    user_request: str,
    knowledge_pack: dict,
    planner_mode: str = "auto",
    prefer_dynamic: bool = False,
    model: str | None = None,
    num_shots: int | None = None,
    default_latent_frames: int = DEFAULT_SHOT_LATENT_FRAMES,
) -> dict[str, Any]:
    """Unified planner dispatcher: 'llm' | 'offline' | 'auto'."""
    target_shots: str | int = num_shots if (num_shots is not None and num_shots > 0) else "3 or 4"
    if planner_mode == "llm":
        return generate_grounded_plan_llm(
            user_request,
            knowledge_pack,
            model=model,
            target_shots=target_shots,
            default_latent_frames=default_latent_frames,
        )
    if planner_mode == "offline":
        return generate_grounded_plan_offline(
            user_request, knowledge_pack, default_latent_frames=default_latent_frames
        )
    if (prefer_dynamic or num_shots is not None) and has_valid_llm_key():
        return generate_grounded_plan_llm(
            user_request,
            knowledge_pack,
            model=model,
            target_shots=target_shots,
            default_latent_frames=default_latent_frames,
        )
    return generate_grounded_plan_offline(
        user_request, knowledge_pack, default_latent_frames=default_latent_frames
    )


def export_causvid_bundle(plan: dict[str, Any], out_dir: Path = MANIFESTS_DIR) -> dict[str, Path]:
    """Export CausVid-ready manifest JSON and line-delimited prompt TXT."""
    out_dir.mkdir(parents=True, exist_ok=True)
    aid = plan["target_artifact"]["artifact_id"]

    manifest = {
        "schema_version": "causvid_multishot_v2",
        "engine_target": "CausVid (Wan2.1-T2V-1.3B, 4-step autoregressive)",
        "planner_mode": plan.get("mode"),
        "user_request": plan.get("user_request"),
        "artifact_id": aid,
        "artifact_name_zh": plan["target_artifact"]["name_zh"],
        "artifact_name_en": plan["target_artifact"]["name_en"],
        "dynasty": plan["target_artifact"]["dynasty"],
        "shot_spec_version": plan.get("shot_spec_version"),
        "prompt_policy": "positive_only (CausVid DMD has no CFG; negations are stripped at compile time)",
        "global_visual_anchor_en": plan["global_constraints"]["visual_anchor_en"],
        "global_negative_prompt_en": plan["global_constraints"]["negative_prompt_en"],
        "negative_prompt_consumed_by_causvid": False,
        "num_shots": len(plan["shots"]),
        "total_chunks": sum(s["chunk_count"] for s in plan["shots"]),
        "estimated_total_duration_sec": round(sum(s["duration_sec"] for s in plan["shots"]), 2),
        "shots": [
            {
                "shot_id": s["shot_id"],
                "shot_role": s["shot_role"],
                "shot_scale": s.get("shot_scale"),
                "camera_motion_budget": s.get("camera_motion_budget", "medium"),
                "archetype_id": s.get("archetype_id"),
                "transition_type": s["transition_type"],
                "kv_cache_policy": s["kv_cache_policy"],
                "routing_reason": s.get("routing_reason"),
                "num_latent_frames": s.get("num_latent_frames", DEFAULT_SHOT_LATENT_FRAMES),
                "chunk_count": s["chunk_count"],
                "duration_sec": s["duration_sec"],
                "reference_anchor_required": s["reference_anchor_required"],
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


def save_plan_as_shot_spec(
    plan: dict[str, Any],
    out_path: Path | None = None,
    category_zh: str | None = None,
) -> Path:
    """Persist a compiled (e.g. LLM-generated) plan as a deterministic V4 shot spec JSON."""
    aid = plan["target_artifact"]["artifact_id"]
    target = out_path or (SHOT_SPECS_DIR / f"{aid}.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    spec_shots = []
    for s in plan.get("shots", []):
        entry: dict[str, Any] = {
            "shot_id": s["shot_id"],
            "shot_role": s["shot_role"],
            "shot_scale": s.get("shot_scale") or "medium",
            "num_latent_frames": s.get("num_latent_frames", DEFAULT_SHOT_LATENT_FRAMES),
            "camera_motion_budget": s.get("camera_motion_budget") or "medium",
            "scene_summary_zh": s.get("scene_summary_zh", ""),
            "key_entities": s.get("key_entities", []),
            "primary_motion": s.get("primary_motion_en", ""),
            "prompt_en": strip_negations(s.get("shot_prompt_en", ""))[0],
            "evidence_source_ids": s.get("evidence_source_ids", []),
        }
        if s.get("reference_image"):
            entry["reference_image"] = s["reference_image"]
            entry["reference_fit"] = s.get("reference_fit") or "pad"
        spec_shots.append(entry)

    payload: dict[str, Any] = {
        "artifact_id": aid,
        "spec_version": "v4",
        "archetype": normalize_category(category_zh or "") if category_zh else None,
        "notes_zh": f"由 HeritageFlow Planner ({plan.get('mode', 'unknown')}) 固化生成的 V4 可复现镜头规格。",
        "shots": spec_shots,
    }
    if not payload["archetype"]:
        payload.pop("archetype", None)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


def run_plan_comparison(
    user_request: str,
    knowledge_pack: dict[str, Any],
    model: str | None = None,
    out_dir: Path = PLAN_COMPARISONS_DIR,
    num_shots: int | None = None,
) -> dict[str, Path]:
    """Run paired No-RAG vs V3 RAG planning under identical LLM & V3 positive-only formatting rules."""
    artifact = knowledge_pack["primary_artifact"]
    if not artifact:
        raise ValueError(knowledge_pack.get("unmatched_reason") or "No matching artifact retrieved from KB.")

    spec = load_shot_spec(artifact["artifact_id"])
    if num_shots is None:
        num_shots = len(spec["shots"]) if spec else max(3, len(artifact.get("suggested_shots", [])))

    print(f"[1/2] Calling LLM (RAG-Enhanced V3, {num_shots} shots)...", flush=True)
    rag_plan = generate_grounded_plan_llm(
        user_request, knowledge_pack, model=model, target_shots=num_shots
    )

    print(f"[2/2] Calling LLM (No-RAG Baseline, {num_shots} shots)...", flush=True)
    no_rag_res = call_llm_json(build_no_rag_llm_messages(user_request, num_shots=num_shots), model=model)
    no_rag_parsed = no_rag_res["parsed"]
    valid_source_ids = {s["source_id"] for s in artifact.get("sources", [])}

    no_rag_shots = []
    for i, s in enumerate(no_rag_parsed.get("shots") or []):
        clean_prompt, _ = strip_negations(s.get("prompt_en", ""))
        raw_cites = s.get("evidence_source_ids") or []
        if isinstance(raw_cites, str):
            raw_cites = [raw_cites]
        # Ground-truth audit: count only citations that actually match authoritative KB source_ids
        verified_cites = [c for c in raw_cites if c in valid_source_ids]
        no_rag_shots.append(
            {
                "shot_id": i + 1,
                "shot_role": s.get("shot_role", f"shot_{i + 1}"),
                "shot_scale": s.get("shot_scale"),
                "scene_summary_zh": s.get("scene_summary_zh", ""),
                "primary_motion_en": s.get("primary_motion", ""),
                "shot_prompt_en": clean_prompt,
                "transition_type": "start" if i == 0 else "hard_cut",
                "kv_cache_policy": "init_from_anchor" if i == 0 else "reset_kv_cache",
                "claimed_citations": raw_cites,
                "verified_source_ids": verified_cites,
            }
        )

    aid = artifact["artifact_id"]
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / f"{aid}_plan_comparison.json"
    md_path = out_dir / f"{aid}_plan_comparison.md"
    ts = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    record = {
        "schema_version": "plan_comparison_v3",
        "created_at": ts,
        "query": user_request,
        "model": no_rag_res["model"],
        "artifact_id": aid,
        "artifact_name_zh": artifact["name_zh"],
        "retrieved_evidence_ids": rag_plan["retrieved_evidence_ids"],
        "no_rag": {
            "artifact_summary_zh": no_rag_parsed.get("artifact_summary_zh", ""),
            "global_visual_anchor_en": strip_negations(no_rag_parsed.get("global_visual_anchor_en", ""))[0],
            "audit_negative_tags_en": no_rag_parsed.get("audit_negative_tags_en", ""),
            "fact_vs_inference": None,
            "usage": no_rag_res["usage"],
            "shots": no_rag_shots,
        },
        "rag": {
            "artifact_summary_zh": rag_plan.get("artifact_summary_zh", ""),
            "global_visual_anchor_en": rag_plan["global_constraints"]["visual_anchor_en"],
            "audit_negative_tags_en": rag_plan["global_constraints"]["negative_prompt_en"],
            "fact_vs_inference": rag_plan["fact_vs_inference_audit"],
            "usage": rag_plan.get("llm_usage", {}),
            "shots": rag_plan["shots"],
        },
    }
    json_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    fvi = record["rag"]["fact_vs_inference"] or {}
    md_lines = [
        f"# 知识增强分镜规划对比报告（V3 统一纯正向协议）：{artifact['name_zh']}",
        "",
        f"- **生成时间**：{ts}",
        f"- **规划模型**：`{record['model']}`",
        f"- **输入指令**：`{user_request}`",
        f"- **检索命中**：`{aid}`（证据块：`{', '.join(record['retrieved_evidence_ids'])}`）",
        "",
        "## 一、核心维度对比",
        "",
        "| 维度 | Baseline（No-RAG 零外部知识） | Ours（RAG 知识增强 + V3 纯正向编译） |",
        "| :--- | :--- | :--- |",
        f"| **文物概述** | {record['no_rag']['artifact_summary_zh']} | {record['rag']['artifact_summary_zh']} |",
        f"| **主体视觉锚点** | {record['no_rag']['global_visual_anchor_en']} | {record['rag']['global_visual_anchor_en']} |",
        f"| **审计负向标签** | {record['no_rag']['audit_negative_tags_en']} | {record['rag']['audit_negative_tags_en']} |",
        f"| **史实/推演边界拆分** | 无 | 有（{len(fvi.get('verified_facts', []))} 条史实 / {len(fvi.get('reasonable_dramatization', []))} 条合理演绎） |",
        "",
        "## 二、逐镜规划对比（同模型、同镜头数、同纯正向无 CFG 约束）",
        "",
        "### 1. Baseline（No-RAG）",
        "```json",
        json.dumps(record["no_rag"]["shots"], ensure_ascii=False, indent=2),
        "```",
        "",
        "### 2. Ours（RAG + V3 编译路由）",
        "```json",
        json.dumps(record["rag"]["shots"], ensure_ascii=False, indent=2),
        "```",
    ]
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return {"json": json_path, "markdown": md_path}


# ---------------------------------------------------------------------------
# 5. Unified CLI Entrypoint
# ---------------------------------------------------------------------------


def print_plan_comparison_diff(comparison_path: Path) -> None:
    """Print a concise, terminal-friendly side-by-side summary of No-RAG vs RAG prompts."""
    data = json.loads(comparison_path.read_text(encoding="utf-8"))
    no_rag = data.get("no_rag") or {}
    rag = data.get("rag") or {}
    nr_shots = no_rag.get("shots") or []
    rg_shots = rag.get("shots") or []

    def _cites(shot: dict) -> list:
        return shot.get("verified_source_ids") or shot.get("evidence_source_ids") or []

    def _cite_rate(shots: list[dict]) -> float:
        if not shots:
            return 0.0
        return sum(1 for s in shots if _cites(s)) / len(shots)

    def _avg_words(shots: list[dict]) -> float:
        if not shots:
            return 0.0
        return sum(len((s.get("shot_prompt_en") or "").split()) for s in shots) / len(shots)

    sep = "=" * 78
    sub = "-" * 78
    print(f"\n{sep}")
    print(f"No-RAG vs RAG 提示词差距对比：{data.get('artifact_name_zh', '')} ({data.get('artifact_id', '')})")
    print(f"模型：{data.get('model', '')} | 时间：{data.get('created_at', '')}")
    print(f"文件：{comparison_path}")
    print(sep)
    print(f"[统计对比]")
    print(
        f"  镜头数        : No-RAG = {len(nr_shots)} 镜   |   RAG = {len(rg_shots)} 镜"
    )
    print(
        f"  可验证溯源率  : No-RAG = {_cite_rate(nr_shots)*100:5.1f}%  |   RAG = {_cite_rate(rg_shots)*100:5.1f}%"
    )
    print(
        f"  平均英文词数  : No-RAG = {_avg_words(nr_shots):5.1f} 词 |   RAG = {_avg_words(rg_shots):5.1f} 词"
    )
    fvi = rag.get("fact_vs_inference") or {}
    print(
        f"  史实/推演拆分 : No-RAG = 无      |   RAG = {len(fvi.get('verified_facts') or [])} 条史实 / {len(fvi.get('reasonable_dramatization') or [])} 条合理演绎"
    )
    print(f"\n[全局视觉锚点对比]")
    print(f"  No-RAG: {no_rag.get('global_visual_anchor_en', '(空)')}")
    print(f"  RAG   : {rag.get('global_visual_anchor_en', '(空)')}")

    max_n = max(len(nr_shots), len(rg_shots))
    for i in range(max_n):
        print(f"\n{sub}")
        print(f"Shot {i + 1}")
        print(sub)
        if i < len(nr_shots):
            s = nr_shots[i]
            wc = len((s.get("shot_prompt_en") or "").split())
            print(
                f"  [No-RAG] ({s.get('shot_role', '')} | {s.get('transition_type', '')} / {s.get('kv_cache_policy', '')} | {wc} words | cites={_cites(s)})"
            )
            print(f"    摘要: {s.get('scene_summary_zh', '')}")
            print(f"    Prompt: {s.get('shot_prompt_en', '')}")
        else:
            print("  [No-RAG] (无对应镜头)")
        if i < len(rg_shots):
            s = rg_shots[i]
            wc = len((s.get("shot_prompt_en") or "").split())
            print(
                f"  [RAG   ] ({s.get('shot_role', '')} | {s.get('transition_type', '')} / {s.get('kv_cache_policy', '')} | {wc} words | cites={_cites(s)})"
            )
            print(f"    摘要: {s.get('scene_summary_zh', '')}")
            print(f"    Prompt: {s.get('shot_prompt_en', '')}")
        else:
            print("  [RAG   ] (无对应镜头)")
    print(f"\n{sep}\n")


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(description="HeritageFlow Unified Narrative Planner & Protocol Compiler")
    parser.add_argument("query", nargs="?", type=str, help="中文或英文文物叙事需求")
    parser.add_argument("--top-k", type=int, default=4)
    parser.add_argument(
        "--planner",
        choices=["auto", "llm", "offline"],
        default="auto",
        help="规划模式：auto（配好 API Key 时走 LLM 动态规划，否则离线编译）| llm | offline",
    )
    parser.add_argument(
        "--compare-no-rag",
        action="store_true",
        help="同场运行 No-RAG 基线 vs RAG 知识增强规划对比，输出至 outputs/plan_comparisons/ 并打印差距",
    )
    parser.add_argument(
        "--show-diff",
        action="store_true",
        help="直接查看已有 No-RAG vs RAG 两套提示词的逐镜差距（零 LLM 消耗；不传 query 则列出全部已有对比）",
    )
    parser.add_argument(
        "--export-manifest",
        action="store_true",
        help="将生成的规划导出为 outputs/manifests/<id>_causvid_manifest.json",
    )
    parser.add_argument(
        "--export-all",
        action="store_true",
        help="批量编译导出全部已收录文物的基准 CausVid 多镜头清单至 outputs/manifests/",
    )
    parser.add_argument(
        "--num-shots",
        type=int,
        default=None,
        help="期望规划的总镜头数（如 4 / 6 / 8，支持更长多幕叙事视频；在 LLM 模式下精确控制分镜数）",
    )
    parser.add_argument(
        "--shot-latent-frames",
        type=int,
        default=DEFAULT_SHOT_LATENT_FRAMES,
        help=f"单镜默认潜帧数（需为 3 的倍数，默认 {DEFAULT_SHOT_LATENT_FRAMES} -> 81 帧约 5.06s）",
    )
    parser.add_argument("--model", type=str, default=os.environ.get("LLM_MODEL", "deepseek-chat"))
    parser.add_argument(
        "--save-shot-spec",
        action="store_true",
        help="将当前生成的规划固化写入 configs/shot_specs/<artifact_id>.json（V4 规格闭环）",
    )
    args = parser.parse_args()

    retriever = ArtifactHybridRetriever()

    if args.export_all:
        exported = []
        for path in sorted(ARTIFACTS_DIR.glob("*.json")):
            raw = json.loads(path.read_text(encoding="utf-8"))
            m = raw["metadata"]
            q = f"请为{m['dynasty']}{m['name_zh']}设计多镜头历史叙事视频规划"
            pack = retriever.get_knowledge_pack(q, top_k=args.top_k)
            plan = generate_grounded_plan_offline(
                q, pack, default_latent_frames=args.shot_latent_frames
            )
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

    if args.show_diff:
        if not args.query:
            files = sorted(PLAN_COMPARISONS_DIR.glob("*_plan_comparison.json")) if PLAN_COMPARISONS_DIR.exists() else []
            if not files:
                print("outputs/plan_comparisons/ 中尚无对比文件。请先执行：python3 -m src.planner \"<文物名>\" --compare-no-rag")
                return
            print(f"已生成的 No-RAG vs RAG 对比共 {len(files)} 份（传入文物名或 artifact_id 加 --show-diff 查看逐镜差距）：")
            for fp in files:
                d = json.loads(fp.read_text(encoding="utf-8"))
                nr_s = (d.get("no_rag") or {}).get("shots") or []
                rg_s = (d.get("rag") or {}).get("shots") or []
                rg_cite = sum(
                    1 for s in rg_s if (s.get("verified_source_ids") or s.get("evidence_source_ids"))
                ) / max(len(rg_s), 1) * 100
                print(
                    f"  - {d.get('artifact_id'):<36} | {d.get('artifact_name_zh', ''):<16} | "
                    f"No-RAG {len(nr_s)}镜 vs RAG {len(rg_s)}镜 (溯源率 {rg_cite:.0f}%)"
                )
            return
        # Allow passing artifact_id directly or a natural language query
        direct_fp = PLAN_COMPARISONS_DIR / f"{args.query.strip()}_plan_comparison.json"
        if direct_fp.exists():
            print_plan_comparison_diff(direct_fp)
            return
        pack = retriever.get_knowledge_pack(args.query, top_k=args.top_k)
        if not pack.get("primary_artifact"):
            raise SystemExit(pack.get("unmatched_reason") or "未在知识库中检索到匹配文物。")
        aid = pack["primary_artifact"]["artifact_id"]
        fp = PLAN_COMPARISONS_DIR / f"{aid}_plan_comparison.json"
        if not fp.exists():
            raise SystemExit(
                f"尚未生成 {aid} 的对比缓存 ({fp})。\n"
                f"请先运行：python3 -m src.planner \"{args.query}\" --compare-no-rag"
            )
        print_plan_comparison_diff(fp)
        return

    if not args.query:
        parser.error("请提供查询语句 query，或使用 --export-all / --show-diff。")

    pack = retriever.get_knowledge_pack(args.query, top_k=args.top_k)
    if not pack.get("primary_artifact"):
        raise SystemExit(pack.get("unmatched_reason") or "未在知识库中检索到匹配文物。")

    if args.compare_no_rag:
        paths = run_plan_comparison(
            args.query, pack, model=args.model, num_shots=args.num_shots
        )
        print(f"已完成同场 No-RAG vs RAG 规划对比：\n  JSON: {paths['json']}\n  MD:   {paths['markdown']}")
        print_plan_comparison_diff(paths["json"])
        return

    plan = generate_plan(
        args.query,
        pack,
        planner_mode=args.planner,
        prefer_dynamic=True,
        model=args.model,
        num_shots=args.num_shots,
        default_latent_frames=args.shot_latent_frames,
    )
    if args.export_manifest:
        paths = export_causvid_bundle(plan)
        print(f"已导出 CausVid 清单：{paths['manifest']}")
    if args.save_shot_spec:
        cat_raw = pack["primary_artifact"].get("category_norm") or pack["primary_artifact"].get("category", "")
        spec_path = save_plan_as_shot_spec(plan, category_zh=cat_raw)
        print(f"已固化 V4 镜头规格：{spec_path}")

    print(
        json.dumps(
            {
                "planner_mode": plan["mode"],
                "target_artifact": plan["target_artifact"],
                "num_shots": len(plan["shots"]),
                "retrieved_evidence_ids": plan["retrieved_evidence_ids"],
                "shots_preview": [
                    {
                        "shot_id": s["shot_id"],
                        "role": s["shot_role"],
                        "scale": s.get("shot_scale"),
                        "transition": s["transition_type"],
                        "kv_policy": s["kv_cache_policy"],
                        "ref_image": s.get("reference_image"),
                        "summary": s["scene_summary_zh"],
                        "prompt_en": s["shot_prompt_en"],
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
