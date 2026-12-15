#!/usr/bin/env python3
"""Engine-agnostic ShotPlan contract and deterministic 3-shot silver ewer planner (T2)."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from src.kb.evidence import (
    EvidenceBundle,
    load_valid_passage_ids,
    load_valid_source_ids,
)
from src.paths import ARTIFACTS_DIR, SHOT_SPECS_DIR

ENGINE_PRIVATE_FIELDS = frozenset(
    {"kv_cache_policy", "kv_carry_policy_override", "num_latent_frames", "chunk_count"}
)

SILVER_EWER_V5_SPEC_PATH = SHOT_SPECS_DIR / "v5" / "tang_gilt_silver_ewer_artifact_only.json"


@dataclass(frozen=True)
class PlanningConstraints:
    """Explicit user constraints parsed or passed to the V5 narrative planner."""

    num_shots: int = 3
    allow_historical_reconstruction: bool = False
    focus_motifs: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ShotPlan:
    """Engine-agnostic semantic shot specification (free of CausVid/KV-cache parameters)."""

    shot_id: int
    shot_role: str
    narrative_goal_zh: str
    target_part_or_motif: str
    target_claim_ids: list[str]
    evidence_bundles: list[EvidenceBundle]
    shot_scale: str
    camera_motion_en: str
    narration_zh: str
    duration_sec: float
    identity_constraints: list[str]
    verification_checks: list[str]
    target_region_id: str | None = None
    requires_local_region_evidence: bool = False
    evidence_status: str = "ready"
    missing_evidence_reason: str | None = None
    evidence_boundary: str = "direct_artifact_fact"

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["evidence_bundles"] = [eb.to_dict() for eb in self.evidence_bundles]
        return data


@dataclass(frozen=True)
class NarrativePlanV5:
    """Top-level V5 engine-agnostic narrative plan."""

    contract_version: str
    artifact_id: str
    user_request: str
    constraints: PlanningConstraints
    shots: list[ShotPlan]
    unresolved_requirements: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "contract_version": self.contract_version,
            "artifact_id": self.artifact_id,
            "user_request": self.user_request,
            "constraints": asdict(self.constraints),
            "shots": [s.to_dict() for s in self.shots],
            "unresolved_requirements": list(self.unresolved_requirements),
        }


def parse_planning_constraints(
    user_request: str,
    num_shots: int | None = None,
    allow_historical_reconstruction: bool | None = None,
) -> PlanningConstraints:
    """Parse explicit shot count and historical-reconstruction constraints from user text."""
    text = user_request.strip()
    parsed_shots = num_shots
    if parsed_shots is None:
        m = re.search(r"(\d+)\s*(?:个)?镜(?:头)?", text)
        if m:
            parsed_shots = int(m.group(1))
        elif "三镜" in text or "三个镜头" in text:
            parsed_shots = 3
        elif "四镜" in text or "四个镜头" in text:
            parsed_shots = 4
        else:
            parsed_shots = 3

    if allow_historical_reconstruction is None:
        forbid_markers = (
            "不要历史复原",
            "不做历史复原",
            "只介绍实物",
            "仅介绍实物",
            "不要宫廷",
            "no historical reconstruction",
            "artifact only",
        )
        allow_hist = not any(marker in text.lower() or marker in text for marker in forbid_markers)
    else:
        allow_hist = bool(allow_historical_reconstruction)

    motifs: list[str] = []
    if "舞马" in text or "dancing horse" in text.lower():
        motifs.append("gilt_dancing_horse_cup_relief")
    if "提梁" in text or "银链" in text:
        motifs.append("arched_handle_and_silver_chain")

    return PlanningConstraints(
        num_shots=parsed_shots,
        allow_historical_reconstruction=allow_hist,
        focus_motifs=motifs,
    )


def build_artifact_only_three_shot_plan(
    user_request: str,
    artifact_id: str = "tang_gilt_silver_ewer",
    constraints: PlanningConstraints | None = None,
    available_region_ids: set[str] | None = None,
    spec_path: Path | None = None,
) -> NarrativePlanV5:
    """Build a strict, offline, engine-agnostic 3-shot artifact-only plan for the Tang silver ewer.

    Raises ValueError if the requested constraints cannot be satisfied by this contract
    (never silently falls back to the legacy 4-shot palace reconstruction template).
    """
    eff_constraints = constraints or parse_planning_constraints(user_request)
    cfg_path = spec_path or (SHOT_SPECS_DIR / "v5" / f"{artifact_id}_artifact_only.json")
    if not cfg_path.exists():
        raise ValueError(
            f"V5 artifact-only 3-shot contract not found for '{artifact_id}' at {cfg_path}."
        )
    if eff_constraints.num_shots != 3:
        raise ValueError(
            f"Requested num_shots={eff_constraints.num_shots}, but V5 artifact-only contract strictly requires 3 shots."
        )
    if eff_constraints.allow_historical_reconstruction:
        raise ValueError(
            "V5 artifact-only minimal contract forbids historical reconstruction; set allow_historical_reconstruction=False."
        )

    art_path = ARTIFACTS_DIR / f"{artifact_id}.json"
    if not art_path.exists():
        raise FileNotFoundError(f"Artifact JSON not found: {art_path}")
    artifact = json.loads(art_path.read_text(encoding="utf-8"))
    valid_source_ids = load_valid_source_ids(artifact)
    valid_passage_ids = load_valid_passage_ids(artifact)

    spec = json.loads(cfg_path.read_text(encoding="utf-8"))
    raw_shots = spec.get("shots") or []
    if len(raw_shots) != 3:
        raise ValueError(f"Spec {cfg_path.name} must define exactly 3 shots, found {len(raw_shots)}.")

    region_set = set(available_region_ids or set())
    shots: list[ShotPlan] = []
    unresolved_requirements: list[str] = []

    for raw in raw_shots:
        leaked = ENGINE_PRIVATE_FIELDS.intersection(raw.keys())
        if leaked:
            raise ValueError(f"Engine-private fields must not appear in V5 ShotPlan spec: {sorted(leaked)}")
        if raw.get("evidence_boundary") == "speculative_reconstruction":
            raise ValueError("Historical/speculative reconstruction shot is forbidden in artifact-only mode.")

        bundles: list[EvidenceBundle] = []
        for eb_raw in raw.get("evidence_bundles", []):
            eb = EvidenceBundle(
                artifact_id=artifact_id,
                claim_id=str(eb_raw["claim_id"]),
                claim_text_zh=str(eb_raw["claim_text_zh"]),
                source_id=str(eb_raw["source_id"]),
                passage_id=eb_raw.get("passage_id"),
                evidence_boundary=str(eb_raw.get("evidence_boundary", "direct_artifact_fact")),
                target_part_or_motif=eb_raw.get("target_part_or_motif"),
                visual_asset_id=eb_raw.get("visual_asset_id"),
                region_id=eb_raw.get("region_id"),
                graph_path=list(eb_raw.get("graph_path") or []),
                missing_evidence_reason=eb_raw.get("missing_evidence_reason"),
            )
            errs = eb.validate(valid_source_ids=valid_source_ids)
            if eb.passage_id and valid_passage_ids and eb.passage_id not in valid_passage_ids:
                errs.append(f"passage_id '{eb.passage_id}' not found in artifact source_passages")
            if errs:
                raise ValueError(f"Invalid EvidenceBundle {eb.claim_id}: {'; '.join(errs)}")
            bundles.append(eb)

        target_region_id = raw.get("target_region_id")
        requires_local = bool(raw.get("requires_local_region_evidence", False))
        if requires_local and (not target_region_id or target_region_id not in region_set):
            ev_status = "missing_visual_evidence"
            miss_reason = (
                f"Shot {raw['shot_id']} requires annotated local visual region '{target_region_id}', "
                "which is not yet registered; do NOT silently substitute a full-body image."
            )
            unresolved_requirements.append(miss_reason)
        else:
            ev_status = "ready"
            miss_reason = None

        shots.append(
            ShotPlan(
                shot_id=int(raw["shot_id"]),
                shot_role=str(raw["shot_role"]),
                narrative_goal_zh=str(raw["narrative_goal_zh"]),
                target_part_or_motif=str(raw["target_part_or_motif"]),
                target_claim_ids=[eb.claim_id for eb in bundles],
                evidence_bundles=bundles,
                target_region_id=target_region_id,
                requires_local_region_evidence=requires_local,
                shot_scale=str(raw["shot_scale"]),
                camera_motion_en=str(raw["camera_motion_en"]),
                narration_zh=str(raw["narration_zh"]),
                duration_sec=float(raw["duration_sec"]),
                identity_constraints=list(raw.get("identity_constraints") or []),
                verification_checks=list(raw.get("verification_checks") or []),
                evidence_status=ev_status,
                missing_evidence_reason=miss_reason,
                evidence_boundary=str(raw.get("evidence_boundary", "direct_artifact_fact")),
            )
        )

    return NarrativePlanV5(
        contract_version=str(spec.get("contract_version", "v5_artifact_only_3shot")),
        artifact_id=artifact_id,
        user_request=user_request,
        constraints=eff_constraints,
        shots=shots,
        unresolved_requirements=unresolved_requirements,
    )


def select_best_region(
    regions: list[dict[str, Any]],
    *,
    requires_local_region_evidence: bool,
    preferred_view_type: str | None = None,
) -> tuple[dict[str, Any] | None, str]:
    """Deterministically filter & rank Neo4j candidate regions by verification, view match, and provenance.

    Never blindly takes `regions[0]`, never accepts unverified regions, and never silently substitutes
    a `full_artifact` region when `requires_local_region_evidence=True`.
    """
    if not regions:
        return None, "no_candidate_regions"

    verified = [r for r in regions if bool(r.get("human_verified", False))]
    if not verified:
        return None, "no_human_verified_region"

    if requires_local_region_evidence:
        local_only = [r for r in verified if str(r.get("view_type", "")) != "full_artifact"]
        if not local_only:
            return None, "missing_local_closeup_region_only_full_artifact_found"
        pool = local_only
        desired_view = preferred_view_type or "motif_detail_closeup"
    else:
        pool = verified
        desired_view = preferred_view_type or "full_artifact"

    def _rank_key(r: dict[str, Any]) -> tuple[int, int, int, str]:
        view_match = 0 if str(r.get("view_type", "")) == desired_view else 1
        has_sha = 0 if r.get("derived_sha256") else 1
        has_src = 0 if r.get("source_id") else 1
        return (view_match, has_sha, has_src, str(r.get("region_id", "")))

    best = sorted(pool, key=_rank_key)[0]
    reason = (
        f"selected={best.get('region_id')} "
        f"(human_verified=True, view_type={best.get('view_type')}, desired={desired_view}, candidates={len(regions)})"
    )
    return best, reason


def build_v5_plan_from_neo4j(
    user_request: str,
    store: Any,
    artifact_id: str = "tang_gilt_silver_ewer",
    constraints: PlanningConstraints | None = None,
    spec_path: Path | None = None,
) -> NarrativePlanV5:
    """Build a 3-shot V5 ShotPlan for any supported V5 artifact by querying Neo4j per shot."""
    eff_constraints = constraints or parse_planning_constraints(user_request)
    if eff_constraints.num_shots != 3:
        raise ValueError(
            f"Requested num_shots={eff_constraints.num_shots}, but V5 artifact-only contract strictly requires 3 shots."
        )
    if eff_constraints.allow_historical_reconstruction:
        raise ValueError(
            "V5 artifact-only minimal contract forbids historical reconstruction; set allow_historical_reconstruction=False."
        )

    cfg_path = spec_path or (SHOT_SPECS_DIR / "v5" / f"{artifact_id}_artifact_only.json")
    if not cfg_path.exists():
        raise ValueError(f"V5 shot spec not found for '{artifact_id}': {cfg_path}")
    spec = json.loads(cfg_path.read_text(encoding="utf-8"))
    shots: list[ShotPlan] = []
    unresolved_requirements: list[str] = []

    for raw in spec.get("shots", []):
        target_id = str(raw["target_part_or_motif"])
        requires_local = bool(raw.get("requires_local_region_evidence", False))
        qres = store.query_evidence_for_target(artifact_id, target_id)

        bundles: list[EvidenceBundle] = []
        regions = qres.get("regions") or []
        chosen_region, sel_reason = select_best_region(
            regions,
            requires_local_region_evidence=requires_local,
        )
        chosen_region_id = chosen_region["region_id"] if chosen_region else None
        chosen_asset_id = chosen_region.get("asset_id") if chosen_region else None

        for c in qres.get("claims") or []:
            bundles.append(
                EvidenceBundle(
                    artifact_id=artifact_id,
                    claim_id=str(c["claim_id"]),
                    claim_text_zh=str(c["claim_text_zh"]),
                    source_id=str(c["source_id"]),
                    passage_id=c.get("passage_id"),
                    evidence_boundary=str(c.get("evidence_boundary", "direct_artifact_fact")),
                    target_part_or_motif=target_id,
                    visual_asset_id=chosen_asset_id,
                    region_id=chosen_region_id,
                    graph_path=list(qres.get("evidence_paths") or []),
                )
            )

        ev_status = str(qres.get("evidence_status", "missing_evidence"))
        miss_reason = qres.get("missing_evidence_reason")
        if chosen_region is None:
            ev_status = "missing_visual_evidence"
            miss_reason = miss_reason or f"Shot {raw['shot_id']} ({target_id}) region selection failed: {sel_reason}"
        if ev_status != "ready" and miss_reason:
            unresolved_requirements.append(miss_reason)

        shots.append(
            ShotPlan(
                shot_id=int(raw["shot_id"]),
                shot_role=str(raw["shot_role"]),
                narrative_goal_zh=str(raw["narrative_goal_zh"]),
                target_part_or_motif=target_id,
                target_claim_ids=[eb.claim_id for eb in bundles],
                evidence_bundles=bundles,
                target_region_id=chosen_region_id,
                requires_local_region_evidence=requires_local,
                shot_scale=str(raw["shot_scale"]),
                camera_motion_en=str(raw["camera_motion_en"]),
                narration_zh=str(raw["narration_zh"]),
                duration_sec=float(raw["duration_sec"]),
                identity_constraints=list(raw.get("identity_constraints") or []),
                verification_checks=list(raw.get("verification_checks") or []),
                evidence_status=ev_status,
                missing_evidence_reason=miss_reason,
                evidence_boundary=str(raw.get("evidence_boundary", "direct_artifact_fact")),
            )
        )

    return NarrativePlanV5(
        contract_version="v5_neo4j_grounded_3shot",
        artifact_id=artifact_id,
        user_request=user_request,
        constraints=eff_constraints,
        shots=shots,
        unresolved_requirements=unresolved_requirements,
    )


def build_silver_ewer_plan_from_neo4j(
    user_request: str,
    store: Any,
    constraints: PlanningConstraints | None = None,
    spec_path: Path | None = None,
) -> NarrativePlanV5:
    """Backward-compatible wrapper for silver ewer Neo4j-backed V5 planning."""
    return build_v5_plan_from_neo4j(
        user_request=user_request,
        store=store,
        artifact_id="tang_gilt_silver_ewer",
        constraints=constraints,
        spec_path=spec_path,
    )

