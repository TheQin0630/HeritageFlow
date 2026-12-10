#!/usr/bin/env python3
"""Minimal structured evidence contracts for HeritageFlow V5 (T2)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

VALID_EVIDENCE_BOUNDARIES = (
    "direct_artifact_fact",
    "historical_context_record",
    "speculative_reconstruction",
)


@dataclass(frozen=True)
class EvidenceBundle:
    """Traceable unit of artifact knowledge bound to source passages and optional visual regions."""

    artifact_id: str
    claim_id: str
    claim_text_zh: str
    source_id: str
    passage_id: str | None = None
    evidence_boundary: str = "direct_artifact_fact"
    target_part_or_motif: str | None = None
    visual_asset_id: str | None = None
    region_id: str | None = None
    graph_path: list[str] = field(default_factory=list)
    missing_evidence_reason: str | None = None

    def validate(self, valid_source_ids: set[str] | None = None) -> list[str]:
        errors: list[str] = []
        if not self.artifact_id.strip():
            errors.append("artifact_id must be non-empty")
        if not self.claim_id.strip():
            errors.append("claim_id must be non-empty")
        if not self.claim_text_zh.strip():
            errors.append("claim_text_zh must be non-empty")
        if self.evidence_boundary not in VALID_EVIDENCE_BOUNDARIES:
            errors.append(
                f"evidence_boundary '{self.evidence_boundary}' not in {VALID_EVIDENCE_BOUNDARIES}"
            )
        if not self.source_id.strip():
            errors.append("source_id must be non-empty (no silent backfill)")
        elif valid_source_ids is not None and self.source_id not in valid_source_ids:
            errors.append(f"source_id '{self.source_id}' is not in artifact valid sources")
        return errors

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def load_valid_source_ids(artifact: dict[str, Any]) -> set[str]:
    """Extract valid source_id values from either raw artifact JSON or normalized KB dict."""
    sources = artifact.get("sources")
    if sources is None:
        sources = artifact.get("metadata", {}).get("sources", [])
    return {
        str(s["source_id"]).strip()
        for s in (sources or [])
        if isinstance(s, dict) and str(s.get("source_id", "")).strip()
    }


def load_valid_passage_ids(artifact: dict[str, Any]) -> set[str]:
    passages = artifact.get("source_passages") or []
    return {
        str(p["passage_id"]).strip()
        for p in passages
        if isinstance(p, dict) and str(p.get("passage_id", "")).strip()
    }
