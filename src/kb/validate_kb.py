#!/usr/bin/env python3
"""Validate all artifact JSON records against artifact.schema.json and print KB stats."""

import json
import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.paths import ARTIFACTS_DIR, SCHEMA_PATH


def basic_validate(record: dict, schema: dict) -> list[str]:
    errors = []
    for req_key in schema.get("required", []):
        if req_key not in record:
            errors.append(f"Missing top-level required field: {req_key}")
    for section_key in ["metadata", "visual_spec", "historical_context", "narrative_cues"]:
        if section_key in record and section_key in schema.get("properties", {}):
            sec_req = schema["properties"][section_key].get("required", [])
            for k in sec_req:
                if k not in record[section_key]:
                    errors.append(f"Missing {section_key}.{k}")
    if not record.get("source_passages"):
        errors.append("source_passages must not be empty")
    source_ids = {s["source_id"] for s in record.get("metadata", {}).get("sources", [])}
    for p in record.get("source_passages", []):
        if p.get("source_id") not in source_ids:
            errors.append(f"Passage {p.get('passage_id')} references unknown source_id: {p.get('source_id')}")
    for shot in record.get("narrative_cues", {}).get("suggested_shots", []):
        for sid in shot.get("evidence_source_ids", []):
            if sid not in source_ids:
                errors.append(f"Shot {shot.get('shot_id')} references unknown source_id: {sid}")
    return errors


def main() -> int:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    files = sorted(ARTIFACTS_DIR.glob("*.json"))
    if not files:
        print("No artifact JSON files found.")
        return 1

    try:
        import jsonschema  # type: ignore
        has_jsonschema = True
    except ImportError:
        has_jsonschema = False

    total_passages = 0
    total_shots = 0
    total_neg = 0
    has_error = False

    print(f"Validating {len(files)} artifact records (jsonschema={'yes' if has_jsonschema else 'builtin'}):")
    for fp in files:
        record = json.loads(fp.read_text(encoding="utf-8"))
        errs = basic_validate(record, schema)
        if has_jsonschema:
            validator = jsonschema.Draft202012Validator(schema)
            errs.extend(f"schema: {e.message}" for e in validator.iter_errors(record))

        if errs:
            has_error = True
            print(f"  [FAIL] {fp.name}:")
            for e in errs:
                print(f"    - {e}")
        else:
            m = record["metadata"]
            p_cnt = len(record["source_passages"])
            s_cnt = len(record["narrative_cues"]["suggested_shots"])
            n_cnt = len(record["visual_spec"]["negative_constraints"])
            total_passages += p_cnt
            total_shots += s_cnt
            total_neg += n_cnt
            print(
                f"  [OK] {record['artifact_id']:32s} | {m['name_zh']} ({m['dynasty']}, {m['collection_museum']}) "
                f"| passages={p_cnt}, shots={s_cnt}, neg_constraints={n_cnt}"
            )

    print(
        f"\nSummary: artifacts={len(files)}, passages={total_passages}, "
        f"suggested_shots={total_shots}, negative_constraints={total_neg}"
    )
    return 1 if has_error else 0


if __name__ == "__main__":
    raise SystemExit(main())
