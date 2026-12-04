#!/usr/bin/env python3
"""Authoritative source URL validation and specific sub-link resolution for HeritageFlow.

Design goals:
1. Detect generic museum homepage/root URLs (e.g. `https://digicol.dpm.org.cn/`, `https://www.chnmuseum.cn/`)
   that do not point to a specific artifact detail page.
2. Provide deterministic, honest link resolution for API/Web rendering:
   - Keep verified specific detail-page sub-links as-is (`url_kind = "detail_page"`).
   - Upgrade known museum homepage roots to site-specific collection search / sub-links when no
     static detail URL is recorded (`url_kind = "museum_search"`), rather than dumping users on a bare homepage.
3. Supply validation helpers used by `validate_kb.py` and `ingest_artifact.py` so future ingested
   artifacts always store genuine sub-links instead of generic homepages.
"""

from __future__ import annotations

import re
import urllib.parse
from typing import Any

# Paths considered generic landing pages rather than specific artifact detail pages
_GENERIC_ROOT_PATHS: set[str] = {
    "",
    "index.html",
    "index.htm",
    "index.shtml",
    "index.php",
    "home.html",
    "home",
    "cn",
    "zh",
    "en",
    "collection",
    "collections",
    "zp",
}


def is_generic_root_url(url: str | None) -> bool:
    """Return True if `url` is just a museum/site homepage rather than a specific sub-page."""
    raw = (url or "").strip()
    if not raw:
        return False
    parsed = urllib.parse.urlsplit(raw)
    if not parsed.netloc:
        return True
    path = parsed.path.strip("/").lower()
    has_query = bool(parsed.query.strip())
    has_frag_route = bool(parsed.fragment.strip().lstrip("/"))
    if has_query or has_frag_route:
        return False
    return path in _GENERIC_ROOT_PATHS


_DYNASTY_PREFIX_RE = re.compile(
    r"^(?:新石器时代|仰韶文化|红山文化|良渚文化|二里头|商周|商代|西周|东周|春秋|战国|秦代|西汉|东汉|汉代|魏晋南北朝|北魏|东晋|隋代|唐代|五代十国|五代|北宋|南宋|宋辽|宋代|辽代|金代|元代|明代|清代|商|唐|宋|元|明|清)(?:前期|中期|晚期)?[·\s]*"
)


def _clean_search_keyword(name_zh: str) -> str:
    """Extract a clean, high-recall artifact keyword from its full Chinese name."""
    text = (name_zh or "").strip()
    # Prefer title inside 《...》 for paintings/calligraphy (e.g., 五代顾闳中《韩熙载夜宴图》 -> 韩熙载夜宴图)
    m = re.search(r"《([^》]+)》", text)
    if m:
        return m.group(1).strip()
    # Strip parenthetical notes like （宋摹本） and quotes
    text = re.sub(r"[（(][^）)]*[）)]", "", text).strip()
    text = re.sub(r"[“”\"「」]", "", text).strip()
    # Strip leading dynasty/culture prefixes so museum searches match reliably
    stripped = _DYNASTY_PREFIX_RE.sub("", text).strip()
    return stripped if len(stripped) >= 2 else (text or (name_zh or "").strip())


# Museum-specific native collection search / deep-link templates when only a root URL is present
_MUSEUM_SEARCH_BUILDERS: dict[str, str] = {
    "digicol.dpm.org.cn": "https://digicol.dpm.org.cn/?keyword={q}",
    "www.dpm.org.cn": "https://www.dpm.org.cn/searchs/p/{q}.html",
    "dpm.org.cn": "https://www.dpm.org.cn/searchs/p/{q}.html",
    "www.npm.gov.tw": "https://digitalarchive.npm.gov.tw/Search/Index?q={q}",
    "digitalarchive.npm.gov.tw": "https://digitalarchive.npm.gov.tw/Search/Index?q={q}",
}


def resolve_source_link(
    source: dict[str, Any],
    artifact_name_zh: str = "",
    museum_name: str = "",
) -> dict[str, Any]:
    """Return a copy of `source` enriched with `resolved_url` and `url_kind`.

    `url_kind` values:
      - `"detail_page"`: Direct verified sub-page URL pointing to the artifact/archive.
      - `"museum_search"`: Native museum search or `<museum> <artifact>` authoritative search URL.
      - `"none"`: No external URL available (e.g., offline monograph / ancient text citation).
    """
    enriched = dict(source)
    raw_url = (source.get("url") or "").strip()
    if not raw_url:
        enriched["resolved_url"] = None
        enriched["url_kind"] = "none"
        return enriched

    if not is_generic_root_url(raw_url):
        enriched["resolved_url"] = raw_url
        enriched["url_kind"] = "detail_page"
        return enriched

    # Generic homepage URL detected -> upgrade to museum-native search or `<museum> <artifact>` query
    parsed = urllib.parse.urlsplit(raw_url)
    host = parsed.netloc.lower()
    kw = _clean_search_keyword(artifact_name_zh or source.get("title", ""))
    if kw:
        q_enc = urllib.parse.quote(kw)
        if host in _MUSEUM_SEARCH_BUILDERS:
            enriched["resolved_url"] = _MUSEUM_SEARCH_BUILDERS[host].format(q=q_enc)
            enriched["url_kind"] = "museum_search"
            return enriched
        # Avoid `site:` on JS-SPA provincial museum websites (Baidu rarely indexes their sub-pages);
        # search `<museum_name> <artifact_keyword>` so results always hit official museum entries.
        inst = (source.get("institution_or_author") or museum_name or "").strip()
        inst = re.sub(r"[（(][^）)]*[）)]", "", inst).strip()
        query_text = f"{inst} {kw}".strip() if inst and inst not in kw else kw
        enriched["resolved_url"] = f"https://www.baidu.com/s?wd={urllib.parse.quote(query_text)}"
        enriched["url_kind"] = "museum_search"
        return enriched

    enriched["resolved_url"] = raw_url
    enriched["url_kind"] = "museum_search"
    return enriched


def enrich_record_sources(record: dict[str, Any]) -> dict[str, Any]:
    """Return a shallow-copied record whose `metadata.sources` items include `resolved_url` & `url_kind`."""
    meta = record.get("metadata") or {}
    sources = meta.get("sources")
    if not isinstance(sources, list):
        return record
    name_zh = meta.get("name_zh", "")
    museum = meta.get("collection_museum", "")
    new_sources = [resolve_source_link(s, artifact_name_zh=name_zh, museum_name=museum) for s in sources]
    new_meta = {**meta, "sources": new_sources}
    return {**record, "metadata": new_meta}
