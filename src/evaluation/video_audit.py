#!/usr/bin/env python3
"""T9 & T10: Structured video-layer human evaluation protocol & VLM-assisted audit pilot.

Design principles:
  1. Evaluations are performed strictly on NON-REFERENCE generated frames (after the 9-frame
     / ~0.56s reference prefix) to avoid mistaking copied reference frames for generation quality.
  2. Verdicts use a 4-way label set: `pass | partial | fail | uncertain`.
  3. VLM audit is an auxiliary tool calibrated against human labels (never treated as ground truth),
     explicitly allowed to answer `uncertain`, and fails loudly when no VLM API key is configured.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

VALID_VERDICTS = ("pass", "partial", "fail", "uncertain")
AUDIT_DIMENSIONS = (
    "shape_material_fidelity",
    "motif_recognizability",
    "cross_shot_identity",
    "motion_naturalness",
    "narration_visual_alignment",
)
REFERENCE_PREFIX_SEC = 9.0 / 16.0  # 0.5625s for CausVid 3-latent-frame reference prefix


@dataclass(frozen=True)
class ShotAssessment:
    """Per-shot video-layer assessment on non-reference generated frames."""

    experiment_group: str
    shot_id: int
    shot_role: str
    target_part_or_motif: str
    shot_start_sec: float
    sampled_timestamps_sec: list[float]
    human_verdicts: dict[str, str]
    human_notes_zh: str
    failure_tags: list[str] = field(default_factory=list)
    vlm_verdicts: dict[str, str] | None = None
    vlm_rationale_zh: str | None = None

    def validate(self) -> list[str]:
        errors: list[str] = []
        if not self.sampled_timestamps_sec:
            errors.append(f"{self.experiment_group} shot {self.shot_id}: sampled_timestamps_sec must be non-empty")
        for ts in self.sampled_timestamps_sec:
            rel_t = ts - self.shot_start_sec
            if rel_t < REFERENCE_PREFIX_SEC:
                errors.append(
                    f"{self.experiment_group} shot {self.shot_id}: timestamp {ts:.2f}s falls inside "
                    f"reference prefix (< {self.shot_start_sec + REFERENCE_PREFIX_SEC:.2f}s)"
                )
        for dim in AUDIT_DIMENSIONS:
            val = self.human_verdicts.get(dim)
            if val not in VALID_VERDICTS:
                errors.append(f"{self.experiment_group} shot {self.shot_id}: invalid human verdict {dim}={val!r}")
        if self.vlm_verdicts is not None:
            for dim in AUDIT_DIMENSIONS:
                val = self.vlm_verdicts.get(dim)
                if val not in VALID_VERDICTS:
                    errors.append(f"{self.experiment_group} shot {self.shot_id}: invalid vlm verdict {dim}={val!r}")
        return errors

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def load_assessments(path: Path) -> list[ShotAssessment]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    items = raw.get("assessments") if isinstance(raw, dict) else raw
    result: list[ShotAssessment] = []
    for item in items:
        sa = ShotAssessment(
            experiment_group=str(item["experiment_group"]),
            shot_id=int(item["shot_id"]),
            shot_role=str(item["shot_role"]),
            target_part_or_motif=str(item["target_part_or_motif"]),
            shot_start_sec=float(item["shot_start_sec"]),
            sampled_timestamps_sec=[float(t) for t in item["sampled_timestamps_sec"]],
            human_verdicts=dict(item["human_verdicts"]),
            human_notes_zh=str(item["human_notes_zh"]),
            failure_tags=list(item.get("failure_tags") or []),
            vlm_verdicts=dict(item["vlm_verdicts"]) if item.get("vlm_verdicts") else None,
            vlm_rationale_zh=item.get("vlm_rationale_zh"),
        )
        errs = sa.validate()
        if errs:
            raise ValueError("; ".join(errs))
        result.append(sa)
    return result


def summarize_human_assessments(assessments: list[ShotAssessment]) -> dict[str, dict[str, Any]]:
    """Aggregate human video-layer verdicts by experiment group."""
    grouped: dict[str, list[ShotAssessment]] = {}
    for a in assessments:
        grouped.setdefault(a.experiment_group, []).append(a)

    summary: dict[str, dict[str, Any]] = {}
    for gname, rows in grouped.items():
        dim_counts: dict[str, dict[str, int]] = {
            dim: {v: 0 for v in VALID_VERDICTS} for dim in AUDIT_DIMENSIONS
        }
        all_failures: list[str] = []
        for r in rows:
            for dim in AUDIT_DIMENSIONS:
                dim_counts[dim][r.human_verdicts[dim]] += 1
            all_failures.extend(r.failure_tags)
        total_cells = len(rows) * len(AUDIT_DIMENSIONS)
        pass_cells = sum(dim_counts[d]["pass"] for d in AUDIT_DIMENSIONS)
        partial_cells = sum(dim_counts[d]["partial"] for d in AUDIT_DIMENSIONS)
        fail_cells = sum(dim_counts[d]["fail"] for d in AUDIT_DIMENSIONS)
        summary[gname] = {
            "num_shots": len(rows),
            "pass_cells": pass_cells,
            "partial_cells": partial_cells,
            "fail_cells": fail_cells,
            "total_cells": total_cells,
            "strict_pass_rate": round(pass_cells / total_cells, 4) if total_cells else 0.0,
            "dimensions": dim_counts,
            "failure_tags": sorted(set(all_failures)),
        }
    return summary


def compare_vlm_against_human(assessments: list[ShotAssessment]) -> dict[str, Any]:
    """Compare VLM verdicts against human labels and explicitly record disagreements."""
    compared = 0
    exact_match = 0
    vlm_uncertain = 0
    false_pass: list[dict[str, Any]] = []
    false_fail: list[dict[str, Any]] = []

    for a in assessments:
        if not a.vlm_verdicts:
            continue
        for dim in AUDIT_DIMENSIONS:
            h = a.human_verdicts[dim]
            v = a.vlm_verdicts[dim]
            compared += 1
            if v == h:
                exact_match += 1
            elif v == "uncertain":
                vlm_uncertain += 1
            elif v == "pass" and h in ("fail", "partial"):
                false_pass.append(
                    {"group": a.experiment_group, "shot_id": a.shot_id, "dimension": dim, "human": h, "vlm": v}
                )
            elif v == "fail" and h == "pass":
                false_fail.append(
                    {"group": a.experiment_group, "shot_id": a.shot_id, "dimension": dim, "human": h, "vlm": v}
                )

    return {
        "compared_items": compared,
        "exact_match": exact_match,
        "agreement_rate": round(exact_match / compared, 4) if compared else 0.0,
        "vlm_uncertain_count": vlm_uncertain,
        "false_pass_cases": false_pass,
        "false_fail_cases": false_fail,
    }


def build_vlm_audit_prompt(
    shot_role: str,
    target_part_or_motif: str,
    narration_zh: str,
    verification_checks: list[str],
) -> str:
    """Build a strict, evidence-bounded VLM audit prompt that explicitly allows 'uncertain'."""
    checks_txt = "\n".join(f"- {c}" for c in verification_checks)
    return (
        "You are an objective cultural-heritage video quality auditor.\n"
        "Inspect ONLY the non-reference generated frames in the provided image.\n"
        f"Shot role: {shot_role}\n"
        f"Target part/motif: {target_part_or_motif}\n"
        f"Expected narration: {narration_zh}\n"
        f"Verification checks:\n{checks_txt}\n\n"
        "For each of the 5 dimensions below, output strictly one of: "
        "'pass', 'partial', 'fail', or 'uncertain' (use 'uncertain' whenever visual evidence is ambiguous or too small to judge reliably).\n"
        "Return JSON only:\n"
        "{\n"
        '  "verdicts": {\n'
        '    "shape_material_fidelity": "pass|partial|fail|uncertain",\n'
        '    "motif_recognizability": "pass|partial|fail|uncertain",\n'
        '    "cross_shot_identity": "pass|partial|fail|uncertain",\n'
        '    "motion_naturalness": "pass|partial|fail|uncertain",\n'
        '    "narration_visual_alignment": "pass|partial|fail|uncertain"\n'
        "  },\n"
        '  "rationale_zh": "简明列出观察到的优点与缺陷或不确定之处"\n'
        "}"
    )


def parse_vlm_audit_response(raw_text: str) -> dict[str, Any]:
    """Parse VLM JSON response; coerce any unknown/missing label to 'uncertain'."""
    cleaned = raw_text.strip()
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.DOTALL)
    if m:
        cleaned = m.group(1)
    parsed = json.loads(cleaned)
    raw_v = parsed.get("verdicts") or {}
    verdicts: dict[str, str] = {}
    coerced: list[str] = []
    for dim in AUDIT_DIMENSIONS:
        val = str(raw_v.get(dim, "uncertain")).strip().lower()
        if val not in VALID_VERDICTS:
            coerced.append(f"{dim}:{val}->uncertain")
            val = "uncertain"
        verdicts[dim] = val
    return {
        "verdicts": verdicts,
        "rationale_zh": str(parsed.get("rationale_zh", "")).strip(),
        "coerced_fields": coerced,
    }


def run_vlm_audit_for_image(
    image_path: Path,
    prompt_text: str,
    *,
    reference_image_path: Path | None = None,
    api_key: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
    timeout_sec: float = 60.0,
) -> dict[str, Any]:
    """Call an OpenAI-compatible Vision LLM endpoint. Raises RuntimeError if no API key is set.

    When `reference_image_path` is provided, sends the authentic museum reference image first
    followed by the generated-video frames contact sheet for strict side-by-side comparison.
    """
    key = api_key or os.getenv("VLM_API_KEY") or os.getenv("OPENAI_API_KEY")
    if not key:
        raise RuntimeError(
            "VLM_API_KEY is not configured. Refusing to fabricate VLM scores; set VLM_API_KEY/VLM_BASE_URL/VLM_MODEL."
        )
    endpoint = (base_url or os.getenv("VLM_BASE_URL") or "https://api.openai.com/v1").rstrip("/") + "/chat/completions"
    mdl = model or os.getenv("VLM_MODEL") or "gpt-4o-mini"

    def _encode_img(p: Path) -> str:
        mime = "image/png" if p.suffix.lower() == ".png" else "image/jpeg"
        return f"data:{mime};base64,{base64.b64encode(p.read_bytes()).decode('ascii')}"

    content_parts: list[dict[str, Any]] = []
    if reference_image_path is not None:
        content_parts.append(
            {
                "type": "text",
                "text": (
                    "IMAGE 1 below is the AUTHENTIC MUSEUM REFERENCE IMAGE (ground truth). "
                    "IMAGE 2 below is the GENERATED VIDEO CONTACT SHEET. "
                    "Strictly compare IMAGE 2's non-reference frames against IMAGE 1; "
                    "mark 'fail' or 'partial' whenever shape, proportions, lid/foot details, "
                    "motif scale/anatomy (e.g. oversized horse protruding from vessel), or material deviate from IMAGE 1."
                ),
            }
        )
        content_parts.append({"type": "image_url", "image_url": {"url": _encode_img(reference_image_path)}})
    content_parts.append({"type": "text", "text": prompt_text})
    content_parts.append({"type": "image_url", "image_url": {"url": _encode_img(image_path)}})

    payload = {
        "model": mdl,
        "temperature": 0.0,
        "messages": [{"role": "user", "content": content_parts}],
    }
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"VLM API call failed ({endpoint}): {exc}") from exc

    content = data["choices"][0]["message"]["content"]
    out = parse_vlm_audit_response(content)
    out["model"] = mdl
    out["reference_anchored"] = reference_image_path is not None
    return out


def format_summary_markdown(summary: dict[str, dict[str, Any]]) -> str:
    lines = [
        "| Experiment Group | Shots | Strict Pass | Partial | Fail | Strict Pass Rate | Recorded Failure Tags |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :--- |",
    ]
    for gname, s in summary.items():
        tags = ", ".join(s["failure_tags"]) if s["failure_tags"] else "none"
        lines.append(
            f"| `{gname}` | {s['num_shots']} | {s['pass_cells']}/{s['total_cells']} | "
            f"{s['partial_cells']} | {s['fail_cells']} | {s['strict_pass_rate']:.1%} | {tags} |"
        )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Summarize structured human/VLM video-layer audit JSON")
    parser.add_argument("--audit-json", type=str, required=True)
    args = parser.parse_args()
    assessments = load_assessments(Path(args.audit_json))
    summary = summarize_human_assessments(assessments)
    print(format_summary_markdown(summary))


if __name__ == "__main__":
    main()
