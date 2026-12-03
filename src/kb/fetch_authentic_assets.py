#!/usr/bin/env python3
"""Reproducible authentic museum photo & provenance fetcher with AI-watermark blocking.

Multi-tier authoritative acquisition pipeline (zero external dependencies):
  1. Official Museum Direct Adapters:
     - Shaanxi History Museum (sxhm.com) public collection search & detail parser
     - Palace Museum (dpm.org.cn) public collection detail parser
  2. Open Museum Photo Repositories (CC / Public Domain):
     - zh.wikipedia.org / en.wikipedia.org exact article pageimages API
     - commons.wikimedia.org File-namespace search API with strict relevance & resolution filtering
  3. Anti-AI-Hallucination Guard:
     - Scans raw bytes of every downloaded or existing image for AI provenance signatures
       (SynthID, C2PA, Midjourney, Stable Diffusion, ComfyUI, DALL-E, Imagen).
     - Automatically blocks AI-generated images and can quarantine legacy AI placeholders (`--replace-ai`).
  4. Full Provenance Ledger:
     - Writes `data/reference_images/<artifact_id>/provenance.json` with detail URL, image URL,
       license, artist/institution, pixel dimensions, SHA-256 hash, and AI-check status.
     - Syncs verified local image paths & official detail URLs back into `data/artifacts/<artifact_id>.json`.

Examples:
  # Audit current KB reference images & detect any AI-generated placeholders
  python3 -m src.kb.fetch_authentic_assets --audit-only

  # Reproduce authentic photos + provenance for the original 12 core artifacts (quarantining AI placeholders)
  python3 -m src.kb.fetch_authentic_assets --set original12 --replace-ai

  # Reproduce across all 60 artifacts in data/artifacts/
  python3 -m src.kb.fetch_authentic_assets --set all --workers 2

  # Fetch a single artifact by ID
  python3 -m src.kb.fetch_authentic_assets --only-ids tang_gilt_silver_ewer --replace-ai
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Any

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.kb.build_index import build_index
from src.kb.taxonomy import detect_ai_image_markers, read_image_dimensions
from src.paths import ARTIFACTS_DIR, DATA_DIR, OUTPUTS_DIR, REFERENCE_IMAGES_DIR, ROOT

OVERRIDES_PATH = DATA_DIR / "ingest" / "authentic_source_overrides.json"
KB_REPORTS_DIR = OUTPUTS_DIR / "kb_reports"
QUARANTINE_DIR = REFERENCE_IMAGES_DIR / "_quarantine_ai"

ORIGINAL_12_IDS: list[str] = [
    "tang_gilt_silver_ewer",
    "qin_kneeling_archer",
    "tang_sancai_camel_musicians",
    "han_galloping_horse",
    "spring_autumn_goujian_sword",
    "warring_states_zenghouyi_bells",
    "shang_fuhao_owl_zun",
    "shang_sanxingdui_standing_figure",
    "spring_autumn_lotus_crane_fanghu",
    "western_han_changxin_palace_lamp",
    "western_han_plain_gauze_gown",
    "northern_song_thousand_li_rivers",
]

BROWSER_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
WIKI_UA = "HeritageFlow-Academic-Research/1.0 (Xidian University Thesis; https://github.com/TheQin0630/HeritageFlow)"

# Filenames / titles that indicate buildings, maps, icons, or non-artifact photos
REJECT_IMAGE_KEYWORDS: tuple[str, ...] = (
    "building",
    "facade",
    "exterior",
    "entrance",
    "square",
    "airport",
    "terminal",
    "map",
    "location",
    "flag",
    "logo",
    "icon",
    "commons-logo",
    "wikipedia-logo",
    "wikimedia-logo",
    "portrait_of_",
    "tomb_exterior",
    "museum_hall",
    "street",
    "cadal",
    "(ia ",
    "(ia_",
    "park",
    "forest",
    "grave_mound",
)


_WIKI_RATE_LOCK = threading.Lock()
_WIKI_LAST_REQ_TS = 0.0
_WIKI_MIN_INTERVAL_SEC = 0.85


def _polite_throttle(url: str) -> None:
    global _WIKI_LAST_REQ_TS
    host = urllib.parse.urlsplit(url).netloc.lower()
    if "wikimedia.org" not in host and "wikipedia.org" not in host:
        return
    with _WIKI_RATE_LOCK:
        now = time.monotonic()
        wait = _WIKI_MIN_INTERVAL_SEC - (now - _WIKI_LAST_REQ_TS)
        if wait > 0:
            time.sleep(wait)
        _WIKI_LAST_REQ_TS = time.monotonic()


def _http_get(url: str, headers: dict[str, str], timeout: int = 18, retries: int = 4) -> bytes:
    last_err: Exception | None = None
    for attempt in range(retries):
        _polite_throttle(url)
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            last_err = exc
            if attempt < retries - 1:
                if exc.code in (429, 503):
                    retry_after = exc.headers.get("Retry-After") if exc.headers else None
                    try:
                        delay = float(retry_after) if retry_after else 4.0 * (attempt + 1)
                    except ValueError:
                        delay = 4.0 * (attempt + 1)
                    time.sleep(min(max(delay, 2.0), 20.0))
                else:
                    time.sleep(1.2 * (attempt + 1))
        except Exception as exc:
            last_err = exc
            if attempt < retries - 1:
                time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"GET failed after {retries} attempts ({url}): {last_err}")


def _http_get_json(url: str, headers: dict[str, str], timeout: int = 18, retries: int = 3) -> dict[str, Any]:
    raw = _http_get(url, headers=headers, timeout=timeout, retries=retries)
    return json.loads(raw.decode("utf-8"))


def _clean_html_text(raw: str) -> str:
    txt = re.sub(r"<[^>]+>", " ", raw or "")
    txt = re.sub(r"\s+", " ", txt)
    return txt.strip()


def _is_acceptable_image_url(url: str, title: str = "") -> bool:
    low = f"{url} {title}".lower()
    if any(ext in low for ext in (".svg", ".gif", ".ogv", ".webm", ".pdf", ".djvu", ".tif.jpg.svg")):
        return False
    if any(bad in low for bad in REJECT_IMAGE_KEYWORDS):
        return False
    return True


GENERIC_EN_STOPWORDS = {
    "the", "of", "and", "with", "in", "on", "to", "a", "an", "from", "by", "for",
    "chinese", "china", "dynasty", "ancient", "period", "museum", "palace", "national",
    "tang", "song", "northern", "southern", "yuan", "ming", "qing", "han", "western",
    "eastern", "shang", "zhou", "qin", "warring", "states", "spring", "autumn", "neolithic",
}


def _passes_commons_relevance(title: str, record: dict[str, Any], has_override: bool) -> bool:
    if has_override:
        return True
    t_low = title.lower()
    m = record["metadata"]
    # Check distinctive English tokens
    en_tokens = [
        tok
        for tok in re.findall(r"[a-z]{4,}", m.get("name_en", "").lower())
        if tok not in GENERIC_EN_STOPWORDS
    ]
    en_hits = sum(1 for tok in set(en_tokens) if tok in t_low)
    if en_hits >= 2:
        return True
    # Or distinctive Chinese core substring (3+ chars)
    core_zh = re.sub(
        r"^(新石器时代|仰韶文化|良渚文化|红山文化|商代?晚期?|商周|西周|春秋|战国楚?秦?|秦始皇陵|秦代?|西汉|东汉|汉代?|东晋|北魏|唐代?|五代|北宋|南宋|宋代?|宋辽|元代?|明代?永乐?|明成化|明景泰|清代?乾隆?|清雍正)",
        "",
        m["name_zh"],
    ).strip("《》“”（）() ")
    if len(core_zh) >= 3 and core_zh in title:
        return True
    return False


# ---------------------------------------------------------------------------
# Adapter 1: Shaanxi History Museum (sxhm.com) official public search/detail
# ---------------------------------------------------------------------------
def fetch_sxhm_candidates(record: dict[str, Any], override: dict[str, Any]) -> list[dict[str, Any]]:
    museum = record.get("metadata", {}).get("collection_museum", "")
    if "陕西历史博物馆" not in museum and not override.get("sxhm_query") and not override.get("sxhm_detail_ids"):
        return []

    hdr_ajax = {"User-Agent": BROWSER_UA, "X-Requested-With": "XMLHttpRequest"}
    hdr_html = {"User-Agent": BROWSER_UA}
    candidates: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    # Search official collection endpoint
    queries: list[str] = []
    if override.get("sxhm_query"):
        queries.append(override["sxhm_query"])
    else:
        name_zh = record["metadata"]["name_zh"]
        short_q = re.sub(r"^(唐代?|西汉|东汉|战国秦?|秦代?)", "", name_zh).strip("《》")
        queries.append(short_q)

    detail_ids: list[str] = list(override.get("sxhm_detail_ids") or [])
    for q in queries:
        try:
            url = "https://www.sxhm.com/searchs/collections.html?" + urllib.parse.urlencode(
                {"pagesize": 6, "tpl_file": "collection", "p": 1, "zhenguan": 2, "title": q}
            )
            html = _http_get(url, headers=hdr_ajax, timeout=12).decode("utf-8", errors="ignore")
            blocks = re.findall(
                r'<a\s+href="(/collections/detail/(\d+)\.html)"[^>]*>[\s\S]*?<img\s+src="([^"]+)"[\s\S]*?<div\s+class="h">([^<]+)</div>',
                html,
                re.I,
            )
            for rel_href, did, img_src, item_title in blocks:
                if detail_ids and did not in detail_ids:
                    continue
                img_full = urllib.parse.urljoin("https://www.sxhm.com", img_src)
                detail_full = urllib.parse.urljoin("https://www.sxhm.com", rel_href)
                if img_full in seen_urls:
                    continue
                seen_urls.add(img_full)
                candidates.append(
                    {
                        "source_adapter": "sxhm_official",
                        "detail_page_url": detail_full,
                        "image_url": img_full,
                        "original_image_url": img_full,
                        "title": item_title.strip(),
                        "artist_or_institution": "陕西历史博物馆",
                        "license": "Museum Official Digital Collection (Academic Research Use)",
                        "priority": 100,
                    }
                )
        except Exception:
            pass

    # If specific detail_ids were provided but not yet captured from search, fetch detail directly
    for did in detail_ids:
        detail_full = f"https://www.sxhm.com/collections/detail/{did}.html"
        if any(c["detail_page_url"] == detail_full for c in candidates):
            continue
        try:
            html = _http_get(detail_full, headers=hdr_html, timeout=12).decode("utf-8", errors="ignore")
            imgs = re.findall(r'/Uploads/Picture/[^"\'\s]+\.(?:jpg|jpeg|png|JPG|PNG)', html)
            # Filter out tiny site chrome logos (2021/11/05, 2023/02/14, 2023/02/15 banners)
            chrome = {"s6188bef4d304f.png", "s6185032db4faf.png", "s63eae4ff6f316.png", "s63ec8c8fc4e56.png"}
            for img_rel in imgs:
                if Path(img_rel).name in chrome:
                    continue
                img_full = urllib.parse.urljoin("https://www.sxhm.com", img_rel)
                if img_full in seen_urls:
                    continue
                seen_urls.add(img_full)
                candidates.append(
                    {
                        "source_adapter": "sxhm_official",
                        "detail_page_url": detail_full,
                        "image_url": img_full,
                        "original_image_url": img_full,
                        "title": record["metadata"]["name_zh"],
                        "artist_or_institution": "陕西历史博物馆",
                        "license": "Museum Official Digital Collection (Academic Research Use)",
                        "priority": 100,
                    }
                )
        except Exception:
            pass

    return candidates


# ---------------------------------------------------------------------------
# Adapter 2: Palace Museum (dpm.org.cn) public collection detail page
# ---------------------------------------------------------------------------
def fetch_dpm_candidates(record: dict[str, Any], override: dict[str, Any]) -> list[dict[str, Any]]:
    detail_url = override.get("dpm_detail_url")
    if not detail_url:
        for src in record.get("metadata", {}).get("sources", []):
            u = (src.get("url") or "").strip()
            if "dpm.org.cn/collection/" in u:
                detail_url = u
                break
    if not detail_url:
        return []

    candidates: list[dict[str, Any]] = []
    try:
        html = _http_get(detail_url, headers={"User-Agent": BROWSER_UA}, timeout=12).decode("utf-8", errors="ignore")
        imgs = sorted(
            set(
                re.findall(
                    r"https?://img\.dpm\.org\.cn/Uploads/Picture/[^\"'\s]+\.(?:jpg|jpeg|png)",
                    html,
                    re.I,
                )
            )
        )
        for img_url in imgs:
            if not _is_acceptable_image_url(img_url):
                continue
            candidates.append(
                {
                    "source_adapter": "dpm_official",
                    "detail_page_url": detail_url,
                    "image_url": img_url,
                    "original_image_url": img_url,
                    "title": record["metadata"]["name_zh"],
                    "artist_or_institution": "故宫博物院",
                    "license": "Palace Museum Official Digital Collection (Academic Research Use)",
                    "priority": 100,
                }
            )
    except Exception:
        pass
    return candidates


# ---------------------------------------------------------------------------
# Adapter 3: Wikipedia Exact Article Pageimages (zh / en) -> Wikimedia Commons
# ---------------------------------------------------------------------------
def fetch_wikipedia_exact_candidates(record: dict[str, Any], override: dict[str, Any]) -> list[dict[str, Any]]:
    m = record["metadata"]
    zh_titles: list[str] = list(override.get("zh_wiki_titles") or [])
    if not zh_titles:
        name = m["name_zh"].strip("《》")
        stripped = re.sub(r"^(新石器时代|仰韶文化|良渚文化|红山文化|商代?晚期?|商周|西周|春秋|战国楚?秦?|秦始皇陵|秦代?|西汉|东汉|汉代?|东晋|北魏|唐代?|五代|北宋|南宋|宋代?|宋辽|元代?|明代?永乐?|明成化|明景泰|清代?乾隆?|清雍正|王希孟|顾恺之|王羲之|阎立本|周昉|韩滉|顾闳中|黄公望)", "", name).strip("《》“”（）() ")
        zh_titles = [t for t in dict.fromkeys([name, stripped, *(m.get("aliases") or [])]) if len(t) >= 2]

    candidates: list[dict[str, Any]] = []
    seen: set[str] = set()
    if zh_titles:
        try:
            url = "https://zh.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
                {
                    "action": "query",
                    "titles": "|".join(zh_titles[:6]),
                    "redirects": 1,
                    "prop": "pageimages|info",
                    "piprop": "original|thumbnail|name",
                    "pithumbsize": 1600,
                    "inprop": "url",
                    "format": "json",
                }
            )
            data = _http_get_json(url, headers={"User-Agent": WIKI_UA}, timeout=15)
            for page in data.get("query", {}).get("pages", {}).values():
                if page.get("missing") is not None:
                    continue
                orig = page.get("original") or {}
                thumb = page.get("thumbnail") or {}
                orig_url = orig.get("source")
                dl_url = thumb.get("source") or orig_url
                w = int(orig.get("width") or 0)
                h = int(orig.get("height") or 0)
                fname = page.get("pageimage") or ""
                if not dl_url or not orig_url or dl_url in seen:
                    continue
                if max(w, h) < 400 or not _is_acceptable_image_url(orig_url, fname):
                    continue
                seen.add(dl_url)
                candidates.append(
                    {
                        "source_adapter": "wikipedia_zh_commons",
                        "detail_page_url": page.get("fullurl", ""),
                        "image_url": dl_url,
                        "original_image_url": orig_url,
                        "title": f"{page.get('title', '')} ({fname})",
                        "artist_or_institution": "Wikimedia Commons (Museum Photograph)",
                        "license": "CC / Public Domain (see Wikimedia Commons file page)",
                        "priority": 85,
                    }
                )
        except Exception:
            pass
    return candidates


# ---------------------------------------------------------------------------
# Adapter 3b: Wikimedia Commons Exact File Titles (Deterministic Override)
# ---------------------------------------------------------------------------
def fetch_commons_exact_candidates(record: dict[str, Any], override: dict[str, Any]) -> list[dict[str, Any]]:
    exact_files: list[str] = list(override.get("commons_exact_files") or [])
    if not exact_files:
        return []
    norm_titles = [t if t.startswith("File:") else f"File:{t}" for t in exact_files]
    candidates: list[dict[str, Any]] = []
    seen: set[str] = set()
    try:
        url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(
            {
                "action": "query",
                "titles": "|".join(norm_titles[:4]),
                "redirects": 1,
                "prop": "imageinfo",
                "iiprop": "url|size|mime|extmetadata",
                "iiurlwidth": 1600,
                "format": "json",
            }
        )
        data = _http_get_json(url, headers={"User-Agent": WIKI_UA}, timeout=18)
        for page in data.get("query", {}).get("pages", {}).values():
            if page.get("missing") is not None:
                continue
            title = page.get("title", "")
            ii_list = page.get("imageinfo") or []
            if not ii_list:
                continue
            ii = ii_list[0]
            orig_url = ii.get("url", "")
            dl_url = ii.get("thumburl") or orig_url
            if not dl_url or dl_url in seen:
                continue
            ext = ii.get("extmetadata") or {}
            lic = _clean_html_text((ext.get("LicenseShortName") or {}).get("value", "CC / Public Domain"))
            artist = _clean_html_text((ext.get("Artist") or {}).get("value", "Wikimedia Commons Contributor"))
            desc_url = ii.get("descriptionurl", "")
            seen.add(dl_url)
            candidates.append(
                {
                    "source_adapter": "wikimedia_commons",
                    "detail_page_url": desc_url,
                    "image_url": dl_url,
                    "original_image_url": orig_url,
                    "title": title,
                    "artist_or_institution": artist[:120],
                    "license": lic[:80],
                    "priority": 95,
                }
            )
    except Exception:
        pass
    return candidates


# ---------------------------------------------------------------------------
# Adapter 4: Wikimedia Commons File-Namespace Search (High-Res Authentic Photos)
# ---------------------------------------------------------------------------
def fetch_commons_search_candidates(record: dict[str, Any], override: dict[str, Any]) -> list[dict[str, Any]]:
    m = record["metadata"]
    queries: list[str] = list(override.get("commons_queries") or [])
    if not queries:
        name_en = m.get("name_en", "")
        # Build concise English query removing generic dynasty/filler words if too long
        clean_en = re.sub(r"\([^)]*\)", "", name_en).strip()
        if clean_en:
            queries.append(clean_en)
        queries.append(m["name_zh"].strip("《》"))

    candidates: list[dict[str, Any]] = []
    seen: set[str] = set()
    for q in queries[:2]:
        try:
            url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(
                {
                    "action": "query",
                    "generator": "search",
                    "gsrnamespace": 6,
                    "gsrsearch": q,
                    "gsrlimit": 5,
                    "prop": "imageinfo",
                    "iiprop": "url|size|mime|extmetadata",
                    "iiurlwidth": 1600,
                    "format": "json",
                }
            )
            data = _http_get_json(url, headers={"User-Agent": WIKI_UA}, timeout=15)
            for page in data.get("query", {}).get("pages", {}).values():
                title = page.get("title", "")
                ii_list = page.get("imageinfo") or []
                if not ii_list:
                    continue
                ii = ii_list[0]
                mime = (ii.get("mime") or "").lower()
                if mime not in {"image/jpeg", "image/png", "image/webp"}:
                    continue
                orig_url = ii.get("url", "")
                dl_url = ii.get("thumburl") or orig_url
                w = int(ii.get("width") or 0)
                h = int(ii.get("height") or 0)
                if not dl_url or dl_url in seen or max(w, h) < 480:
                    continue
                if not _is_acceptable_image_url(orig_url, title):
                    continue
                if not _passes_commons_relevance(title, record, bool(override.get("commons_queries"))):
                    continue
                ext = ii.get("extmetadata") or {}
                lic = _clean_html_text((ext.get("LicenseShortName") or {}).get("value", "CC / Public Domain"))
                artist = _clean_html_text((ext.get("Artist") or {}).get("value", "Wikimedia Commons Contributor"))
                desc_url = ii.get("descriptionurl", "")
                seen.add(dl_url)
                candidates.append(
                    {
                        "source_adapter": "wikimedia_commons",
                        "detail_page_url": desc_url,
                        "image_url": dl_url,
                        "original_image_url": orig_url,
                        "title": title,
                        "artist_or_institution": artist[:120],
                        "license": lic[:80],
                        "priority": 75,
                    }
                )
        except Exception:
            pass
    return candidates


def _ext_from_bytes_and_url(data: bytes, url: str) -> str:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:2] == b"\xff\xd8":
        return ".jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    path_low = urllib.parse.urlsplit(url).path.lower()
    for ext in (".jpg", ".jpeg", ".png", ".webp"):
        if path_low.endswith(ext):
            return ".jpg" if ext == ".jpeg" else ext
    return ".jpg"


def audit_artifact_images(artifact_id: str, record: dict[str, Any]) -> dict[str, Any]:
    ref_dir = REFERENCE_IMAGES_DIR / artifact_id
    authentic_files: list[str] = []
    ai_flagged_files: list[dict[str, Any]] = []
    if ref_dir.exists():
        for fp in sorted(ref_dir.iterdir()):
            if not fp.is_file() or fp.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"}:
                continue
            raw = fp.read_bytes()
            markers = detect_ai_image_markers(raw)
            if markers:
                ai_flagged_files.append({"file": fp.name, "markers": markers})
            else:
                authentic_files.append(fp.name)
    has_provenance = (ref_dir / "provenance.json").exists()
    urls = [s.get("url", "") for s in record.get("metadata", {}).get("sources", []) if s.get("url")]
    has_detail_url = any(u.startswith("http") and u.rstrip("/").count("/") >= 3 for u in urls)
    return {
        "artifact_id": artifact_id,
        "name_zh": record["metadata"]["name_zh"],
        "authentic_count": len(authentic_files),
        "authentic_files": authentic_files,
        "ai_flagged_count": len(ai_flagged_files),
        "ai_flagged_files": ai_flagged_files,
        "has_provenance_json": has_provenance,
        "has_detail_url": has_detail_url,
    }


def process_artifact(
    artifact_id: str,
    overrides: dict[str, Any],
    max_images: int = 2,
    replace_ai: bool = False,
    overwrite: bool = False,
) -> dict[str, Any]:
    t0 = time.time()
    fp = ARTIFACTS_DIR / f"{artifact_id}.json"
    if not fp.exists():
        return {"artifact_id": artifact_id, "status": "missing_json", "elapsed_sec": 0.0}

    record = json.loads(fp.read_text(encoding="utf-8"))
    ref_dir = REFERENCE_IMAGES_DIR / artifact_id
    override = overrides.get(artifact_id, {})

    # Inspect existing local files first
    quarantined: list[str] = []
    existing_authentic: list[Path] = []
    if ref_dir.exists():
        for img_fp in sorted(ref_dir.iterdir()):
            if not img_fp.is_file() or img_fp.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"}:
                continue
            raw = img_fp.read_bytes()
            markers = detect_ai_image_markers(raw)
            if markers:
                if replace_ai:
                    q_dir = QUARANTINE_DIR / artifact_id
                    q_dir.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(img_fp), str(q_dir / img_fp.name))
                    quarantined.append(f"{img_fp.name} ({','.join(markers)})")
            else:
                existing_authentic.append(img_fp)

    if existing_authentic and not overwrite:
        return {
            "artifact_id": artifact_id,
            "name_zh": record["metadata"]["name_zh"],
            "status": "already_authentic",
            "downloaded": 0,
            "existing_authentic": len(existing_authentic),
            "quarantined_ai": quarantined,
            "elapsed_sec": round(time.time() - t0, 2),
        }

    # Gather candidate URLs from all adapters in authoritative priority order
    candidates: list[dict[str, Any]] = []
    candidates.extend(fetch_sxhm_candidates(record, override))
    candidates.extend(fetch_dpm_candidates(record, override))
    candidates.extend(fetch_commons_exact_candidates(record, override))
    if len(candidates) < max_images:
        candidates.extend(fetch_wikipedia_exact_candidates(record, override))
    if len(candidates) < max_images:
        candidates.extend(fetch_commons_search_candidates(record, override))

    candidates.sort(key=lambda c: c.get("priority", 0), reverse=True)

    if overwrite and ref_dir.exists():
        for old_fp in list(ref_dir.iterdir()):
            if old_fp.is_file() and old_fp.name.startswith("authentic_") and old_fp.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}:
                old_fp.unlink()

    ref_dir.mkdir(parents=True, exist_ok=True)
    saved_entries: list[dict[str, Any]] = []
    blocked_ai: list[dict[str, Any]] = []
    seen_hashes: set[str] = set()
    official_detail_url: str | None = None

    for cand in candidates:
        if len(saved_entries) >= max_images:
            break
        img_url = cand["image_url"]
        ua = BROWSER_UA if cand["source_adapter"] in {"sxhm_official", "dpm_official"} else WIKI_UA
        try:
            raw = _http_get(img_url, headers={"User-Agent": ua}, timeout=20, retries=3)
        except Exception:
            continue

        if len(raw) < 8_000:
            continue

        # AI watermark guard
        ai_markers = detect_ai_image_markers(raw)
        if ai_markers:
            blocked_ai.append({"url": img_url, "markers": ai_markers})
            continue

        w, h = read_image_dimensions(raw)
        if max(w, h) > 0 and max(w, h) < 350:
            continue

        digest = hashlib.sha256(raw).hexdigest()
        if digest in seen_hashes:
            continue
        seen_hashes.add(digest)

        ext = _ext_from_bytes_and_url(raw, img_url)
        idx = len(saved_entries) + 1
        fname = f"authentic_{idx:02d}_{cand['source_adapter']}{ext}"
        out_fp = ref_dir / fname
        out_fp.write_bytes(raw)

        entry = {
            "filename": fname,
            "rel_path": f"data/reference_images/{artifact_id}/{fname}",
            "source_adapter": cand["source_adapter"],
            "detail_page_url": cand["detail_page_url"],
            "image_url": img_url,
            "original_image_url": cand["original_image_url"],
            "title": cand["title"],
            "artist_or_institution": cand["artist_or_institution"],
            "license": cand["license"],
            "width": w,
            "height": h,
            "size_bytes": len(raw),
            "sha256": digest,
            "ai_marker_check": "passed",
            "fetched_at": datetime.now().isoformat(timespec="seconds"),
        }
        saved_entries.append(entry)
        if cand["source_adapter"] in {"sxhm_official", "dpm_official"} and not official_detail_url:
            official_detail_url = cand["detail_page_url"]

    if not saved_entries:
        return {
            "artifact_id": artifact_id,
            "name_zh": record["metadata"]["name_zh"],
            "status": "no_match_found",
            "downloaded": 0,
            "quarantined_ai": quarantined,
            "blocked_ai": blocked_ai,
            "elapsed_sec": round(time.time() - t0, 2),
        }

    # Write provenance.json ledger
    prov_path = ref_dir / "provenance.json"
    prov_payload = {
        "artifact_id": artifact_id,
        "name_zh": record["metadata"]["name_zh"],
        "updated_at": datetime.now().isoformat(timespec="seconds"),
        "images": saved_entries,
        "quarantined_ai_files": quarantined,
        "blocked_ai_candidates": blocked_ai,
    }
    prov_path.write_text(json.dumps(prov_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Sync artifact JSON (media_assets.reference_images + official detail URL if discovered)
    record.setdefault("media_assets", {"reference_images": [], "motion_reference_videos": [], "lora_weights": {}})
    record["media_assets"]["reference_images"] = [e["rel_path"] for e in saved_entries]

    sources = record.get("metadata", {}).get("sources", [])
    if official_detail_url and sources:
        for src in sources:
            if src.get("type") == "museum_official":
                src["url"] = official_detail_url
                break
    elif saved_entries and sources:
        # Add open museum photo provenance reference if no specific detail URL exists yet
        first_detail = saved_entries[0].get("detail_page_url", "")
        if first_detail and not any(s.get("url") == first_detail for s in sources):
            existing_sids = {s["source_id"] for s in sources}
            new_sid = "wikimedia_authentic_photo"
            if new_sid not in existing_sids:
                sources.append(
                    {
                        "source_id": new_sid,
                        "title": f"{record['metadata']['name_zh']} 博物馆实拍图档案",
                        "institution_or_author": saved_entries[0]["artist_or_institution"],
                        "type": "national_database",
                        "url": first_detail,
                    }
                )

    fp.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return {
        "artifact_id": artifact_id,
        "name_zh": record["metadata"]["name_zh"],
        "status": "fetched",
        "downloaded": len(saved_entries),
        "adapters": sorted({e["source_adapter"] for e in saved_entries}),
        "detail_url": official_detail_url or saved_entries[0].get("detail_page_url", ""),
        "quarantined_ai": quarantined,
        "blocked_ai": blocked_ai,
        "elapsed_sec": round(time.time() - t0, 2),
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Reproducible authentic museum image & provenance fetcher with AI-watermark guard."
    )
    parser.add_argument(
        "--set",
        choices=["original12", "all"],
        default="original12",
        help="Target artifact subset (default: original12)",
    )
    parser.add_argument("--only-ids", nargs="*", default=[], help="Explicit list of artifact_id(s)")
    parser.add_argument("--max-images", type=int, default=2, help="Max authentic photos per artifact (default: 2)")
    parser.add_argument("--workers", type=int, default=2, help="Polite concurrent workers (default: 2)")
    parser.add_argument(
        "--replace-ai",
        action="store_true",
        help="Quarantine existing AI-generated images (SynthID/C2PA) into _quarantine_ai/ and replace with authentic photos",
    )
    parser.add_argument("--overwrite", action="store_true", help="Re-fetch even if authentic local photos exist")
    parser.add_argument("--audit-only", action="store_true", help="Audit local images & AI markers without downloading")
    parser.add_argument("--no-rebuild-index", action="store_true", help="Skip rebuilding KB index after sync")
    args = parser.parse_args()

    all_ids = sorted(fp.stem for fp in ARTIFACTS_DIR.glob("*.json"))
    if args.only_ids:
        target_ids = args.only_ids
    elif args.set == "original12":
        target_ids = [aid for aid in ORIGINAL_12_IDS if (ARTIFACTS_DIR / f"{aid}.json").exists()]
    else:
        target_ids = all_ids

    if args.audit_only:
        audits = [
            audit_artifact_images(aid, json.loads((ARTIFACTS_DIR / f"{aid}.json").read_text(encoding="utf-8")))
            for aid in target_ids
        ]
        auth_ok = sum(1 for a in audits if a["authentic_count"] > 0)
        ai_bad = [a for a in audits if a["ai_flagged_count"] > 0]
        detail_ok = sum(1 for a in audits if a["has_detail_url"])
        print(
            f"=== Authentic Asset Audit ({len(audits)} artifacts) ===\n"
            f"  Authentic local photos : {auth_ok}/{len(audits)}\n"
            f"  Specific detail URLs   : {detail_ok}/{len(audits)}\n"
            f"  AI-watermarked flagged : {len(ai_bad)}"
        )
        for bad in ai_bad:
            print(f"  [AI-ALERT] {bad['artifact_id']} ({bad['name_zh']}): {bad['ai_flagged_files']}")
        return 1 if ai_bad else 0

    overrides = json.loads(OVERRIDES_PATH.read_text(encoding="utf-8")) if OVERRIDES_PATH.exists() else {}
    print(
        f"=== HeritageFlow 真品图与权威溯源复现流水线 | target={len(target_ids)} "
        f"| max_images={args.max_images} | workers={args.workers} | replace_ai={args.replace_ai} ===",
        flush=True,
    )

    results: list[dict[str, Any]] = []
    max_workers = max(1, min(args.workers, len(target_ids)))
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futs = {
            pool.submit(
                process_artifact,
                aid,
                overrides,
                args.max_images,
                args.replace_ai,
                args.overwrite,
            ): aid
            for aid in target_ids
        }
        for idx, fut in enumerate(as_completed(futs), 1):
            res = fut.result()
            results.append(res)
            tag = res["status"].upper()
            extra = (
                f"imgs={res.get('downloaded', 0)}, adapters={res.get('adapters', [])}"
                if res["status"] == "fetched"
                else f"existing={res.get('existing_authentic', 0)}"
            )
            if res.get("quarantined_ai"):
                extra += f", quarantined_ai={len(res['quarantined_ai'])}"
            print(
                f"[{idx:02d}/{len(target_ids):02d}] [{tag:17s}] {res['artifact_id']:36s} | "
                f"{res.get('name_zh', '')} ({extra}) [{res['elapsed_sec']}s]",
                flush=True,
            )

    summary: dict[str, int] = {}
    for r in results:
        summary[r["status"]] = summary.get(r["status"], 0) + 1

    if not args.no_rebuild_index and summary.get("fetched", 0) > 0:
        print("\n[POST] 正在重建混合检索索引与概览统计...", flush=True)
        stats = build_index()
        print(f"       [OK] 核心库 {stats['num_artifacts']} 件文物，{stats['num_chunks']} 条分块", flush=True)

    KB_REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    report_path = KB_REPORTS_DIR / f"authentic_assets_report_{args.set}.json"
    report_path.write_text(
        json.dumps(
            {
                "timestamp": datetime.now().isoformat(timespec="seconds"),
                "target_set": args.set,
                "summary": summary,
                "results": sorted(results, key=lambda x: x["artifact_id"]),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"\n=== 复现采集完成 | 统计: {summary} | 报告: {report_path} ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
