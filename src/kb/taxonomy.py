#!/usr/bin/env python3
"""Shared taxonomy normalization, lightweight KG triple extraction, and OOK holdout guards."""

from __future__ import annotations

import json
import re
from pathlib import Path

from src.paths import DATA_DIR, ROOT

CANONICAL_DYNASTIES: list[str] = [
    "新石器时代",
    "夏代",
    "商代",
    "西周",
    "春秋",
    "战国",
    "秦代",
    "西汉",
    "东汉",
    "魏晋南北朝",
    "隋代",
    "唐代",
    "五代十国",
    "北宋",
    "南宋",
    "辽代",
    "金代",
    "元代",
    "明代",
    "清代",
    "近现代",
]

CANONICAL_CATEGORIES: list[str] = [
    "青铜器",
    "陶瓷器",
    "金银器",
    "玉器",
    "陶俑雕塑",
    "书画法帖",
    "漆木纺织",
    "石刻杂项",
]

# Explicit core entity names extracted from data/eval/out_of_kb_queries.json
# so KB expansion never accidentally contaminates the Out-of-KB evaluation holdout set.
DEFAULT_OOK_HOLDOUT_KEYWORDS: list[str] = [
    "后母戊鼎",
    "司母戊鼎",
    "清明上河图",
    "四羊方尊",
    "萧何月下追韩信",
    "翠玉白菜",
    "孝端皇后凤冠",
    "吴王夫差矛",
    "错金博山炉",
]


def normalize_dynasty(raw: str) -> str:
    """Map free-text Chinese dynasty descriptions to canonical enum labels."""
    text = (raw or "").strip()
    if text in CANONICAL_DYNASTIES:
        return text
    rules = [
        ("新石器", "新石器时代"),
        ("仰韶", "新石器时代"),
        ("良渚", "新石器时代"),
        ("红山", "新石器时代"),
        ("龙山", "新石器时代"),
        ("河姆渡", "新石器时代"),
        ("二里头", "夏代"),
        ("夏", "夏代"),
        ("商", "商代"),
        ("殷墟", "商代"),
        ("古蜀", "商代"),
        ("西周", "西周"),
        ("春秋", "春秋"),
        ("战国", "战国"),
        ("秦", "秦代"),
        ("西汉", "西汉"),
        ("东汉", "东汉"),
        ("汉", "西汉"),
        ("三国", "魏晋南北朝"),
        ("魏晋", "魏晋南北朝"),
        ("东晋", "魏晋南北朝"),
        ("西晋", "魏晋南北朝"),
        ("北魏", "魏晋南北朝"),
        ("北齐", "魏晋南北朝"),
        ("南北朝", "魏晋南北朝"),
        ("隋", "隋代"),
        ("唐", "唐代"),
        ("五代", "五代十国"),
        ("十国", "五代十国"),
        ("北宋", "北宋"),
        ("南宋", "南宋"),
        ("宋", "北宋"),
        ("辽", "辽代"),
        ("金代", "金代"),
        ("金朝", "金代"),
        ("元", "元代"),
        ("明", "明代"),
        ("清", "清代"),
    ]
    for kw, label in rules:
        if kw in text:
            return label
    return "近现代"


def normalize_category(raw: str) -> str:
    """Map free-text artifact category strings to canonical 8-class museum taxonomy."""
    text = (raw or "").strip()
    if text in CANONICAL_CATEGORIES:
        return text
    rules = [
        (("金银", "金器", "银器", "鎏金银", "金冠", "金杯", "金碗", "金饰", "掐丝珐琅"), "金银器"),
        (("陶俑", "兵马俑", "三彩", "木雕", "彩塑"), "陶俑雕塑"),
        (("青铜", "铜器", "礼器", "乐器", "兵器", "铜镜", "铜灯", "铜马", "铜龙", "铜犀", "鼎", "尊", "编钟", "虎符"), "青铜器"),
        (("雕塑", "造像", "佛像", "俑"), "陶俑雕塑"),
        (("瓷", "陶", "青花", "釉里红", "粉彩", "斗彩", "汝窑", "官窑", "哥窑", "定窑", "钧窑", "紫砂"), "陶瓷器"),
        (("玉", "翡翠", "玛瑙", "玉琮", "玉璧", "玉龙", "金缕玉衣"), "玉器"),
        (("画", "书", "法帖", "卷", "碑帖", "墨迹", "山水", "花鸟"), "书画法帖"),
        (("漆", "丝", "织", "绣", "木", "竹简", "帛", "衣", "纱", "锦"), "漆木纺织"),
    ]
    for kws, label in rules:
        if any(k in text for k in kws):
            return label
    return "石刻杂项"


def infer_kb_tier(record: dict) -> str:
    """Infer gold / silver / bronze tier when kb_tier is not explicitly set."""
    explicit = record.get("kb_tier")
    if explicit in {"gold", "silver", "bronze"}:
        return explicit
    ref_imgs = record.get("media_assets", {}).get("reference_images", []) or []
    has_local_img = any((ROOT / p).exists() for p in ref_imgs)
    if has_local_img and len(record.get("narrative_cues", {}).get("suggested_shots", [])) >= 2:
        return "gold"
    if record.get("narrative_cues", {}).get("suggested_shots"):
        return "silver"
    return "bronze"


def extract_kg_triples(record: dict) -> list[dict]:
    """Return explicit kg_triples or deterministically derive core triples from record fields."""
    existing = record.get("kg_triples")
    if existing:
        return existing

    m = record.get("metadata", {})
    vs = record.get("visual_spec", {})
    hc = record.get("historical_context", {})
    subject = m.get("name_zh", record.get("artifact_id", ""))
    sources = m.get("sources", [])
    primary_sid = sources[0]["source_id"] if sources else ""

    triples: list[dict] = []

    def _add(rel: str, obj: str) -> None:
        val = (obj or "").strip()
        if not val:
            return
        item = {"subject": subject, "relation": rel, "object": val}
        if primary_sid:
            item["evidence_source_id"] = primary_sid
        triples.append(item)

    _add("belongs_to_dynasty", m.get("dynasty_norm") or normalize_dynasty(m.get("dynasty", "")))
    if m.get("excavation_site") and "传世" not in m["excavation_site"]:
        _add("excavated_at", m["excavation_site"])
    _add("housed_in", m.get("collection_museum", ""))
    if vs.get("material_and_craft"):
        _add("crafted_with", vs["material_and_craft"][:60])
    for motif in (vs.get("key_motifs") or [])[:3]:
        _add("depicts_motif", motif[:60])
    if hc.get("typical_setting"):
        _add("set_in_scene", hc["typical_setting"][:80])
    if hc.get("associated_figures_and_attire"):
        _add("associated_with_person", hc["associated_figures_and_attire"][:60])
    return triples


def load_ook_holdout_terms(eval_dir: Path | None = None) -> list[dict]:
    """Load Out-of-KB holdout queries to prevent accidental contamination during KB expansion."""
    target_dir = eval_dir or (DATA_DIR / "eval")
    ook_path = target_dir / "out_of_kb_queries.json"
    entries: list[dict] = []
    if ook_path.exists():
        try:
            raw = json.loads(ook_path.read_text(encoding="utf-8"))
            for item in raw:
                entries.append(
                    {
                        "qid": item.get("qid", ""),
                        "query": item.get("query", ""),
                        "category": item.get("category", ""),
                    }
                )
        except Exception:
            pass
    return entries


_COMPARATIVE_PREFIX_RE = re.compile(
    r"(?:(?:和|与|跟|不同于)[^，。！？；,.!?;]*?(?:同时期|同期|类似|相似|相比|不同|齐名|并称)的"
    r"|(?:类似于?|如同|像)[^，。！？；,.!?;]*?(?:一样|那样|般)?的)"
)


def _strip_comparative_clause(query: str) -> str:
    stripped = _COMPARATIVE_PREFIX_RE.sub("", query).strip()
    return stripped if len(stripped) >= 2 else query


def check_ook_collision(name_zh: str, aliases: list[str] | None = None, eval_dir: Path | None = None) -> list[str]:
    """Return a list of collision reasons if an artifact overlaps the Out-of-KB holdout evaluation set."""
    candidates = [name_zh.strip()] + [a.strip() for a in (aliases or []) if a and a.strip()]
    candidates = [c for c in candidates if len(c) >= 2]
    collisions: list[str] = []

    for kw in DEFAULT_OOK_HOLDOUT_KEYWORDS:
        for cand in candidates:
            if kw in cand or cand in kw:
                collisions.append(f"命中 OOK 保留评测文物关键词『{kw}』（候选名称：{cand}）")

    for entry in load_ook_holdout_terms(eval_dir=eval_dir):
        target_q = _strip_comparative_clause(entry["query"])
        for cand in candidates:
            cleaned = re.sub(r"[《》「」]", "", cand)
            if len(cleaned) >= 3 and cleaned in target_q:
                msg = f"与 {entry['qid']} ({entry['query']}) 目标文物重叠"
                if msg not in collisions:
                    collisions.append(msg)
    return collisions


AI_WATERMARK_SIGNATURES: tuple[bytes, ...] = (
    b"synthid",
    b"c2pa",
    b"trainedalgorithmicmedia",
    b"midjourney",
    b"stable diffusion",
    b"comfyui",
    b"dall-e",
    b"imagen",
)


def detect_ai_image_markers(data: bytes) -> list[str]:
    """Inspect raw image bytes for AI-generation provenance markers (SynthID, C2PA, etc.)."""
    lower = data.lower()
    found: list[str] = []
    for sig in AI_WATERMARK_SIGNATURES:
        if sig in lower:
            found.append(sig.decode("ascii"))
    return found


def read_image_dimensions(data: bytes) -> tuple[int, int]:
    """Zero-dependency JPEG / PNG / WEBP dimension parser."""
    # PNG
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n":
        w = int.from_bytes(data[16:20], "big")
        h = int.from_bytes(data[20:24], "big")
        return w, h
    # WEBP (VP8X / VP8 / VP8L)
    if len(data) >= 30 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        chunk = data[12:16]
        if chunk == b"VP8X" and len(data) >= 30:
            w = 1 + int.from_bytes(data[24:27], "little")
            h = 1 + int.from_bytes(data[27:30], "little")
            return w, h
    # JPEG SOF markers
    if len(data) >= 4 and data[:2] == b"\xff\xd8":
        i = 2
        n = len(data)
        while i < n:
            if data[i] != 0xFF:
                i += 1
                continue
            while i < n and data[i] == 0xFF:
                i += 1
            if i >= n:
                break
            marker = data[i]
            i += 1
            if marker in (0xD8, 0xD9, 0x01) or (0xD0 <= marker <= 0xD7):
                continue
            if i + 2 > n:
                break
            seg_len = int.from_bytes(data[i : i + 2], "big")
            if seg_len < 2 or i + seg_len > n:
                break
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                if i + 7 <= n:
                    h = int.from_bytes(data[i + 3 : i + 5], "big")
                    w = int.from_bytes(data[i + 5 : i + 7], "big")
                    return w, h
            i += seg_len
    return 0, 0

