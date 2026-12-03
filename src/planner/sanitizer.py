"""Shared prompt sanitization helpers for CausVid DMD 4-step inference."""

from __future__ import annotations

import re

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
