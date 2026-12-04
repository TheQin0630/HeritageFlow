#!/usr/bin/env python3
"""Validate all artifact JSON records (and optional Tier-3 extended corpus) against artifact.schema.json."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.kb.taxonomy import (
    CANONICAL_CATEGORIES,
    CANONICAL_DYNASTIES,
    check_ook_collision,
    detect_ai_image_markers,
    extract_kg_triples,
    infer_kb_tier,
    normalize_category,
    normalize_dynasty,
)
from src.paths import ARTIFACTS_DIR, DATA_DIR, REFERENCE_IMAGES_DIR, ROOT, SCHEMA_PATH, SHOT_SPECS_DIR

EXTENDED_CORPUS_DIR = DATA_DIR / "corpus_extended"


def basic_validate(record: dict, schema: dict) -> list[str]:
    errors: list[str] = []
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

    m = record.get("metadata", {})
    if "dynasty_norm" in m and m["dynasty_norm"] not in CANONICAL_DYNASTIES:
        errors.append(f"Invalid metadata.dynasty_norm: {m['dynasty_norm']}")
    if "category_norm" in m and m["category_norm"] not in CANONICAL_CATEGORIES:
        errors.append(f"Invalid metadata.category_norm: {m['category_norm']}")
    if "kb_tier" in record and record["kb_tier"] not in {"gold", "silver", "bronze"}:
        errors.append(f"Invalid kb_tier: {record['kb_tier']}")

    source_ids = {s["source_id"] for s in m.get("sources", [])}
    for p in record.get("source_passages", []):
        if p.get("source_id") not in source_ids:
            errors.append(f"Passage {p.get('passage_id')} references unknown source_id: {p.get('source_id')}")
    for shot in record.get("narrative_cues", {}).get("suggested_shots", []):
        for sid in shot.get("evidence_source_ids", []):
            if sid not in source_ids:
                errors.append(f"Shot {shot.get('shot_id')} references unknown source_id: {sid}")
    for idx, triple in enumerate(record.get("kg_triples", []), 1):
        esid = triple.get("evidence_source_id")
        if esid and esid not in source_ids:
            errors.append(f"kg_triples[{idx}] references unknown evidence_source_id: {esid}")
    return errors


def _has_specific_url(sources: list[dict]) -> bool:
    from src.kb.source_urls import is_generic_root_url

    for s in sources:
        url = (s.get("url") or "").strip()
        if url.startswith("http") and not is_generic_root_url(url):
            return True
    return False


def _validate_extended_corpus(strict_ook: bool) -> tuple[int, int]:
    """Validate optional Tier-3 JSONL files under data/corpus_extended/."""
    if not EXTENDED_CORPUS_DIR.exists():
        return 0, 0
    jsonl_files = sorted(EXTENDED_CORPUS_DIR.glob("*.jsonl"))
    if not jsonl_files:
        return 0, 0

    total = 0
    bad = 0
    seen_ids: set[str] = set()
    print(f"\nValidating Tier-3 extended corpus ({len(jsonl_files)} file(s) in {EXTENDED_CORPUS_DIR.name}/):")
    for jf in jsonl_files:
        file_ok = 0
        file_bad = 0
        with jf.open("r", encoding="utf-8") as f:
            for lineno, line in enumerate(f, 1):
                line = line.strip()
                if not line:
                    continue
                total += 1
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError as exc:
                    bad += 1
                    file_bad += 1
                    print(f"  [FAIL] {jf.name}:{lineno} invalid JSON: {exc}")
                    continue

                aid = rec.get("artifact_id", "")
                m = rec.get("metadata", {})
                errs = []
                if not aid:
                    errs.append("missing artifact_id")
                elif aid in seen_ids:
                    errs.append(f"duplicate artifact_id: {aid}")
                seen_ids.add(aid)
                if not m.get("name_zh"):
                    errs.append("missing metadata.name_zh")
                if not (rec.get("visual_spec", {}).get("shape_structure") or rec.get("source_passages")):
                    errs.append("missing descriptive text")
                ook_hits = check_ook_collision(m.get("name_zh", ""), m.get("aliases", []))
                if strict_ook and ook_hits:
                    errs.extend(f"OOK holdout collision: {h}" for h in ook_hits)

                if errs:
                    bad += 1
                    file_bad += 1
                    if file_bad <= 5:
                        print(f"  [FAIL] {jf.name}:{lineno} ({aid}): {'; '.join(errs)}")
                else:
                    file_ok += 1
        print(f"  [{'OK' if file_bad == 0 else 'FAIL'}] {jf.name:34s} | valid={file_ok}, invalid={file_bad}")
    return total, bad


def validate_shot_specs(strict_authentic_images: bool = True) -> tuple[int, list[str]]:
    """Validate V4 category archetypes and all per-artifact shot_specs JSON files."""
    from src.planner.planner import strip_negations

    errors: list[str] = []
    archetypes_path = SHOT_SPECS_DIR / "_archetypes" / "category_archetypes.json"
    if archetypes_path.exists():
        arch_data = json.loads(archetypes_path.read_text(encoding="utf-8"))
        arch_map = arch_data.get("archetypes", {})
        missing_cats = [c for c in CANONICAL_CATEGORIES if c not in arch_map]
        if missing_cats:
            errors.append(f"category_archetypes.json missing canonical categories: {missing_cats}")
    else:
        errors.append(f"Missing category archetypes file: {archetypes_path}")

    spec_files = sorted(p for p in SHOT_SPECS_DIR.glob("*.json") if p.is_file())
    for sp in spec_files:
        spec = json.loads(sp.read_text(encoding="utf-8"))
        aid = spec.get("artifact_id", sp.stem)
        art_fp = ARTIFACTS_DIR / f"{aid}.json"
        if not art_fp.exists():
            errors.append(f"{sp.name}: unknown artifact_id '{aid}'")
            continue
        art_rec = json.loads(art_fp.read_text(encoding="utf-8"))
        valid_sids = {s["source_id"] for s in art_rec.get("metadata", {}).get("sources", [])}
        shots = spec.get("shots") or []
        if not shots:
            errors.append(f"{sp.name}: empty shots list")
            continue
        for i, sh in enumerate(shots, 1):
            prompt = sh.get("prompt_en", "")
            if not prompt:
                errors.append(f"{sp.name} shot #{i}: missing prompt_en")
            else:
                _, removed = strip_negations(prompt)
                if removed:
                    errors.append(f"{sp.name} shot #{i}: negation tokens in prompt_en: {removed}")
            lf = sh.get("num_latent_frames")
            if lf is not None and (not isinstance(lf, int) or lf < 3 or lf % 3 != 0):
                errors.append(f"{sp.name} shot #{i}: num_latent_frames must be positive multiple of 3, got {lf}")
            mb = sh.get("camera_motion_budget")
            if mb is not None and mb not in {"low", "medium", "high"}:
                errors.append(f"{sp.name} shot #{i}: invalid camera_motion_budget '{mb}'")
            cites = sh.get("evidence_source_ids") or []
            bad_cites = [c for c in cites if c not in valid_sids]
            if not cites or bad_cites:
                errors.append(f"{sp.name} shot #{i}: invalid/missing evidence_source_ids {bad_cites or '(empty)'}")
            ref_rel = sh.get("reference_image")
            if ref_rel:
                ref_fp = REFERENCE_IMAGES_DIR / ref_rel
                if not ref_fp.exists():
                    errors.append(f"{sp.name} shot #{i}: reference_image not found: {ref_rel}")
                elif strict_authentic_images:
                    markers = detect_ai_image_markers(ref_fp.read_bytes())
                    if markers:
                        errors.append(f"{sp.name} shot #{i}: AI markers in {ref_rel}: {markers}")
    return len(spec_files), errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate HeritageFlow KB records and print coverage analytics.")
    parser.add_argument("--check-extended", action="store_true", help="Also validate data/corpus_extended/*.jsonl")
    parser.add_argument(
        "--allow-ook",
        action="store_true",
        help="Do not fail validation when an artifact overlaps data/eval/out_of_kb_queries.json",
    )
    parser.add_argument(
        "--strict-authentic-images",
        action="store_true",
        help="Fail validation if any local reference image contains AI-generation markers (SynthID/C2PA)",
    )
    args = parser.parse_args()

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
    total_triples = 0
    has_ref_img = 0
    has_detail_url = 0
    ai_flagged_total = 0
    has_error = False

    tier_counter: Counter[str] = Counter()
    dynasty_counter: Counter[str] = Counter()
    category_counter: Counter[str] = Counter()

    print(f"Validating {len(files)} artifact records (jsonschema={'yes' if has_jsonschema else 'builtin'}):")
    for fp in files:
        record = json.loads(fp.read_text(encoding="utf-8"))
        errs = basic_validate(record, schema)
        if has_jsonschema:
            validator = jsonschema.Draft202012Validator(schema)
            errs.extend(f"schema: {e.message}" for e in validator.iter_errors(record))

        m = record.get("metadata", {})
        ook_hits = check_ook_collision(m.get("name_zh", ""), m.get("aliases", []))
        if ook_hits and not args.allow_ook:
            errs.extend(f"OOK holdout collision (breaks out_of_kb_queries.json): {h}" for h in ook_hits)

        ref_imgs = record.get("media_assets", {}).get("reference_images", []) or []
        ai_hits_this: list[str] = []
        for rel_img in ref_imgs:
            img_path = ROOT / rel_img
            if img_path.exists() and img_path.is_file():
                markers = detect_ai_image_markers(img_path.read_bytes())
                if markers:
                    ai_hits_this.append(f"{img_path.name} ({','.join(markers)})")
        if ai_hits_this:
            ai_flagged_total += len(ai_hits_this)
            if args.strict_authentic_images:
                errs.append(f"AI-generated reference image(s) detected: {', '.join(ai_hits_this)}")

        if errs:
            has_error = True
            print(f"  [FAIL] {fp.name}:")
            for e in errs:
                print(f"    - {e}")
        else:
            p_cnt = len(record["source_passages"])
            s_cnt = len(record["narrative_cues"]["suggested_shots"])
            n_cnt = len(record["visual_spec"]["negative_constraints"])
            t_cnt = len(extract_kg_triples(record))
            tier = infer_kb_tier(record)
            dyn = m.get("dynasty_norm") or normalize_dynasty(m.get("dynasty", ""))
            cat = m.get("category_norm") or normalize_category(m.get("category", ""))

            ref_imgs = record.get("media_assets", {}).get("reference_images", []) or []
            img_ok = any((ROOT / p).exists() for p in ref_imgs)
            url_ok = _has_specific_url(m.get("sources", []))

            tier_counter[tier] += 1
            dynasty_counter[dyn] += 1
            category_counter[cat] += 1
            total_passages += p_cnt
            total_shots += s_cnt
            total_neg += n_cnt
            total_triples += t_cnt
            if img_ok:
                has_ref_img += 1
            if url_ok:
                has_detail_url += 1

            print(
                f"  [OK] [{tier:6s}] {record['artifact_id']:32s} | {m['name_zh']} ({dyn}, {cat}) "
                f"| passages={p_cnt}, shots={s_cnt}, neg={n_cnt}, img={'Y' if img_ok else 'N'}"
            )

    print(
        f"\nSummary: artifacts={len(files)}, passages={total_passages}, "
        f"suggested_shots={total_shots}, negative_constraints={total_neg}, kg_triples={total_triples}"
    )
    print(
        f"Coverage: tiers={dict(tier_counter)} | local_ref_images={has_ref_img}/{len(files)} "
        f"| detail_urls={has_detail_url}/{len(files)} | ai_flagged_images={ai_flagged_total}"
    )
    print(f"Dynasties ({len(dynasty_counter)}): {dict(dynasty_counter)}")
    print(f"Categories ({len(category_counter)}): {dict(category_counter)}")

    if args.check_extended:
        ext_total, ext_bad = _validate_extended_corpus(strict_ook=not args.allow_ook)
        if ext_bad > 0:
            has_error = True
        print(f"Extended Tier-3 Summary: records={ext_total}, invalid={ext_bad}")

    spec_cnt, spec_errs = validate_shot_specs(strict_authentic_images=args.strict_authentic_images)
    if spec_errs:
        has_error = True
        print(f"Shot Specs Validation: FAILED ({len(spec_errs)} errors across {spec_cnt} specs)")
        for e in spec_errs:
            print(f"  - {e}")
    else:
        print(f"Shot Specs Validation: OK ({spec_cnt} artifact specs + 8 category archetypes)")

    return 1 if has_error else 0


if __name__ == "__main__":
    raise SystemExit(main())
