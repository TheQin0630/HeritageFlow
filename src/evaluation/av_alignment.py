#!/usr/bin/env python3
"""Knowledge-Guided Audio-Visual Temporal Alignment & EvidenceCoverage Evaluator (V6.2).

Measures whether the visual evidence bound to each shot actually matches and
covers the knowledge entities spoken in the aligned subtitle timeline:

  - `evidence_coverage_ratio`: fraction of fact-narration duration during which
    a view-compatible, gate-passed visual evidence region is on screen.
  - `keyword_first_appearance_lag_sec`: shot visual entry time minus the first
    spoken mention of the shot's target fact/entity (negative means visual arrives
    slightly before the keyword — ideal documentary lead-in of ~ -0.3 to -0.5s).
  - `wrong_view_or_object_count`: number of shots with view/object mismatch
    (e.g., discussing shoe sole stitches while showing the front photograph).
"""

from __future__ import annotations

from typing import Any

from src.kb.evidence_gate import PART_SYNONYM_GROUPS, infer_required_view


def _find_keyword_onset_sec(
    shot_cues: list[dict[str, Any]],
    shot_start_sec: float,
    narration_zh: str,
    evidence_facts: list[str],
) -> tuple[float, list[str]]:
    """Estimate when the key knowledge entity is first spoken inside a shot."""
    target_blob = (narration_zh + " " + " ".join(evidence_facts)).lower()
    matched_terms: list[str] = []
    for group in PART_SYNONYM_GROUPS:
        for term in group:
            if any("\u4e00" <= ch <= "\u9fff" for ch in term) and term in target_blob:
                matched_terms.append(term)

    if not shot_cues:
        return shot_start_sec, matched_terms

    # Check which cue first contains one of the matched entity terms
    for cue in shot_cues:
        cue_text = str(cue.get("text") or "")
        cue_start = float(cue.get("start_sec", shot_start_sec))
        cue_end = float(cue.get("end_sec", cue_start))
        for term in matched_terms:
            pos = cue_text.find(term)
            if pos >= 0:
                ratio = pos / max(1, len(cue_text))
                onset = cue_start + ratio * max(0.0, cue_end - cue_start)
                return round(onset, 3), matched_terms

    return round(float(shot_cues[0].get("start_sec", shot_start_sec)), 3), matched_terms


def evaluate_av_evidence_alignment(
    plan: dict[str, Any],
    sub_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute per-shot and film-level EvidenceCoverage & temporal alignment metrics."""
    fps = float(plan.get("fps") or 24.0)
    shots = plan.get("shots") or []
    all_cues = (sub_meta or {}).get("cues") or []

    cues_by_shot: dict[int, list[dict[str, Any]]] = {}
    for cue in all_cues:
        sid = int(cue.get("shot_id") or 0)
        cues_by_shot.setdefault(sid, []).append(cue)

    shot_reports: list[dict[str, Any]] = []
    total_fact_sec = 0.0
    covered_fact_sec = 0.0
    wrong_view_count = 0
    lags: list[float] = []
    switched_shots = 0

    cursor_sec = 0.0
    for idx, shot in enumerate(shots, 1):
        sid = int(shot.get("shot_id") or idx)
        frames = int(shot.get("frames") or round(float(shot.get("seconds") or 5.0) * fps))
        shot_dur = frames / fps
        shot_start = cursor_sec
        shot_end = cursor_sec + shot_dur
        cursor_sec = shot_end

        trace = shot.get("grounding_trace") or {}
        narration_zh = str(shot.get("line") or "")
        evidence_facts = list(shot.get("evidence_facts") or [])
        required_view = trace.get("required_view") or infer_required_view(
            narration_zh + " " + " ".join(evidence_facts)
        )
        view_mismatch = bool(trace.get("view_mismatch", False))
        gate_passed = bool(trace.get("gate_passed", not view_mismatch))
        switched = bool(trace.get("switched_from_primary", False))
        if switched:
            switched_shots += 1
        if view_mismatch:
            wrong_view_count += 1

        shot_cues = cues_by_shot.get(sid, [])
        if shot_cues:
            speech_start = min(float(c.get("start_sec", shot_start)) for c in shot_cues)
            speech_end = max(float(c.get("end_sec", shot_end)) for c in shot_cues)
            fact_dur = max(0.0, speech_end - speech_start)
        else:
            fact_dur = shot_dur

        keyword_onset, matched_terms = _find_keyword_onset_sec(
            shot_cues, shot_start, narration_zh, evidence_facts
        )
        # Visual enters at shot_start; negative lag = visual leads narration keyword
        lag_sec = round(shot_start - keyword_onset, 3)
        lags.append(lag_sec)

        # Evidence is covered during fact_dur iff gate passed and no view mismatch
        cov_ratio = 1.0 if (gate_passed and not view_mismatch) else 0.0
        total_fact_sec += fact_dur
        covered_fact_sec += fact_dur * cov_ratio

        shot_reports.append(
            {
                "shot_id": sid,
                "role": shot.get("role"),
                "shot_window_sec": [round(shot_start, 3), round(shot_end, 3)],
                "image_rel_path": shot.get("image_rel_path")
                or (plan.get("source") or {}).get("rel_path"),
                "resolved_region_id": shot.get("resolved_region_id"),
                "evidence_relation": shot.get("evidence_relation", "same_artifact_visible"),
                "required_view": required_view,
                "view_mismatch": view_mismatch,
                "gate_passed": gate_passed,
                "switched_from_primary": switched,
                "matched_entity_terms": matched_terms[:6],
                "keyword_onset_sec": keyword_onset,
                "visual_lead_lag_sec": lag_sec,
                "fact_duration_sec": round(fact_dur, 3),
                "evidence_coverage_ratio": cov_ratio,
            }
        )

    overall_coverage = (
        round(covered_fact_sec / total_fact_sec, 4) if total_fact_sec > 0 else 1.0
    )
    mean_abs_lag = (
        round(sum(abs(x) for x in lags) / len(lags), 3) if lags else 0.0
    )

    return {
        "schema_version": "heritageflow_av_alignment_v1",
        "evidence_mode": plan.get("evidence_mode", "region_grounded"),
        "evidence_coverage_ratio": overall_coverage,
        "wrong_view_or_object_count": wrong_view_count,
        "multi_view_switched_shots": switched_shots,
        "mean_abs_keyword_lag_sec": mean_abs_lag,
        "total_fact_duration_sec": round(total_fact_sec, 3),
        "covered_fact_duration_sec": round(covered_fact_sec, 3),
        "shots": shot_reports,
    }
