#!/usr/bin/env python3
"""T3: Region-level visual evidence validation & traceable asset derivation.

Read-only source images under `data/` are NEVER modified.
Annotations live under `configs/evidence/<artifact_id>_regions.json`.
Derived 832x480 model-ready reference assets and manifests live under `outputs/evidence_assets/<artifact_id>/`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.paths import EVIDENCE_ASSETS_DIR, EVIDENCE_CONFIGS_DIR, ROOT

try:
    from PIL import Image  # type: ignore
except ImportError:  # pragma: no cover - fallback to macOS sips
    Image = None  # type: ignore


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _probe_image_size(path: Path) -> tuple[int, int]:
    if Image is not None:
        with Image.open(path) as im:
            return im.size
    if shutil.which("sips"):
        out = subprocess.check_output(
            ["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(path)],
            text=True,
            stderr=subprocess.STDOUT,
        )
        w = h = 0
        for line in out.splitlines():
            line = line.strip()
            if line.startswith("pixelWidth:"):
                w = int(line.split(":", 1)[1].strip())
            elif line.startswith("pixelHeight:"):
                h = int(line.split(":", 1)[1].strip())
        if w > 0 and h > 0:
            return w, h
    raise RuntimeError(f"Cannot inspect image dimensions for {path}: install Pillow or run on macOS with sips.")


def load_region_registry(artifact_id: str, config_dir: Path = EVIDENCE_CONFIGS_DIR) -> dict[str, Any]:
    path = config_dir / f"{artifact_id}_regions.json"
    if not path.exists():
        raise FileNotFoundError(f"Region evidence config not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def list_registered_region_ids(artifact_id: str, config_dir: Path = EVIDENCE_CONFIGS_DIR) -> set[str]:
    path = config_dir / f"{artifact_id}_regions.json"
    if not path.exists():
        return set()
    reg = json.loads(path.read_text(encoding="utf-8"))
    return {str(r["region_id"]) for r in reg.get("regions", []) if r.get("region_id")}


def validate_region_registry(
    registry: dict[str, Any],
    root_dir: Path = ROOT,
    verify_hashes: bool = True,
) -> list[str]:
    """Validate source asset integrity, normalized bboxes, and minimum crop resolution."""
    errors: list[str] = []
    assets_by_id: dict[str, dict[str, Any]] = {}
    actual_sizes: dict[str, tuple[int, int]] = {}

    for asset in registry.get("assets", []):
        aid = str(asset.get("asset_id", "")).strip()
        if not aid:
            errors.append("Asset entry missing asset_id")
            continue
        rel_path = asset.get("rel_path", "")
        full_path = (root_dir / rel_path).resolve()
        if not full_path.exists():
            errors.append(f"Asset '{aid}' file not found: {rel_path}")
            continue
        w, h = _probe_image_size(full_path)
        actual_sizes[aid] = (w, h)
        if asset.get("width") and int(asset["width"]) != w:
            errors.append(f"Asset '{aid}' width mismatch: expected {asset['width']}, got {w}")
        if asset.get("height") and int(asset["height"]) != h:
            errors.append(f"Asset '{aid}' height mismatch: expected {asset['height']}, got {h}")
        if verify_hashes and asset.get("sha256"):
            actual_hash = sha256_file(full_path)
            if actual_hash != asset["sha256"]:
                errors.append(f"Asset '{aid}' sha256 mismatch: expected {asset['sha256'][:12]}, got {actual_hash[:12]}")
        assets_by_id[aid] = asset

    seen_regions: set[str] = set()
    for reg in registry.get("regions", []):
        rid = str(reg.get("region_id", "")).strip()
        if not rid:
            errors.append("Region entry missing region_id")
            continue
        if rid in seen_regions:
            errors.append(f"Duplicate region_id: {rid}")
        seen_regions.add(rid)

        aid = str(reg.get("asset_id", "")).strip()
        if aid not in assets_by_id:
            errors.append(f"Region '{rid}' references unknown/missing asset_id '{aid}'")
            continue

        bbox = reg.get("bbox_norm")
        if not isinstance(bbox, list) or len(bbox) != 4:
            errors.append(f"Region '{rid}' bbox_norm must be [x1, y1, x2, y2]")
            continue
        x1, y1, x2, y2 = [float(v) for v in bbox]
        if not (0.0 <= x1 < x2 <= 1.0 and 0.0 <= y1 < y2 <= 1.0):
            errors.append(f"Region '{rid}' bbox_norm out of bounds or inverted: {bbox}")
            continue

        src_w, src_h = actual_sizes[aid]
        crop_w = int(round((x2 - x1) * src_w))
        crop_h = int(round((y2 - y1) * src_h))
        min_w = int(reg.get("min_crop_width", 256))
        min_h = int(reg.get("min_crop_height", 256))
        if crop_w < min_w or crop_h < min_h:
            errors.append(
                f"Region '{rid}' crop resolution {crop_w}x{crop_h} is below minimum {min_w}x{min_h}"
            )

    return errors


def _parse_hex_rgb(hex_color: str) -> tuple[int, int, int]:
    hc = hex_color.lstrip("#").strip()
    if len(hc) != 6:
        raise ValueError(f"Invalid pad_color_hex: {hex_color}")
    return int(hc[0:2], 16), int(hc[2:4], 16), int(hc[4:6], 16)


def _derive_with_pillow(
    src_path: Path,
    dst_path: Path,
    crop_box: tuple[int, int, int, int],
    target_w: int,
    target_h: int,
    pad_color_hex: str,
    inner_margin_ratio: float,
) -> dict[str, Any]:
    bg_rgb = _parse_hex_rgb(pad_color_hex)
    with Image.open(src_path) as im:
        cropped = im.crop(crop_box)
        if cropped.mode in ("RGBA", "LA") or ("transparency" in cropped.info):
            rgba = cropped.convert("RGBA")
            flat = Image.new("RGB", rgba.size, bg_rgb)
            flat.paste(rgba, mask=rgba.split()[-1])
            cropped_rgb = flat
        else:
            cropped_rgb = cropped.convert("RGB")

        usable_w = max(1, int(round(target_w * (1.0 - 2.0 * inner_margin_ratio))))
        usable_h = max(1, int(round(target_h * (1.0 - 2.0 * inner_margin_ratio))))
        scale = min(usable_w / cropped_rgb.width, usable_h / cropped_rgb.height)
        new_w = max(1, int(round(cropped_rgb.width * scale)))
        new_h = max(1, int(round(cropped_rgb.height * scale)))
        resized = cropped_rgb.resize((new_w, new_h), Image.Resampling.LANCZOS)

        canvas = Image.new("RGB", (target_w, target_h), bg_rgb)
        off_x = (target_w - new_w) // 2
        off_y = (target_h - new_h) // 2
        canvas.paste(resized, (off_x, off_y))
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        canvas.save(dst_path, format="JPEG", quality=95)
        return {
            "backend": "pillow",
            "resized_wh": [new_w, new_h],
            "paste_offset_xy": [off_x, off_y],
        }


def _derive_with_sips(
    src_path: Path,
    dst_path: Path,
    crop_box: tuple[int, int, int, int],
    target_w: int,
    target_h: int,
    pad_color_hex: str,
    inner_margin_ratio: float,
) -> dict[str, Any]:
    x1, y1, x2, y2 = crop_box
    crop_w = x2 - x1
    crop_h = y2 - y1
    usable_w = max(1, int(round(target_w * (1.0 - 2.0 * inner_margin_ratio))))
    usable_h = max(1, int(round(target_h * (1.0 - 2.0 * inner_margin_ratio))))
    scale = min(usable_w / crop_w, usable_h / crop_h)
    new_w = max(1, int(round(crop_w * scale)))
    new_h = max(1, int(round(crop_h * scale)))
    pad_hex = pad_color_hex.lstrip("#").upper()

    dst_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        step1 = tmp / "cropped.png"
        step2 = tmp / "resized.png"
        # 1) Crop exact region (keep PNG to preserve alpha if present)
        subprocess.run(
            [
                "sips",
                "--cropOffset",
                str(y1),
                str(x1),
                "--cropToHeightWidth",
                str(crop_h),
                str(crop_w),
                "-s",
                "format",
                "png",
                str(src_path),
                "--out",
                str(step1),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        # 2) Resample to fitted size
        subprocess.run(
            [
                "sips",
                "--resampleHeightWidth",
                str(new_h),
                str(new_w),
                str(step1),
                "--out",
                str(step2),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        step3 = tmp / "padded.png"
        # 3) Pad onto target canvas with dark museum background color
        subprocess.run(
            [
                "sips",
                "--padToHeightWidth",
                str(target_h),
                str(target_w),
                "--padColor",
                pad_hex,
                str(step2),
                "--out",
                str(step3),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        # 4) Convert to genuine JPEG with quality 95
        subprocess.run(
            [
                "sips",
                "-s",
                "format",
                "jpeg",
                "-s",
                "formatOptions",
                "95",
                str(step3),
                "--out",
                str(dst_path),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
    return {
        "backend": "sips",
        "resized_wh": [new_w, new_h],
        "paste_offset_xy": [(target_w - new_w) // 2, (target_h - new_h) // 2],
    }


def materialize_region_assets(
    artifact_id: str,
    config_dir: Path = EVIDENCE_CONFIGS_DIR,
    out_base_dir: Path = EVIDENCE_ASSETS_DIR,
    root_dir: Path = ROOT,
    verify_hashes: bool = True,
) -> dict[str, Any]:
    """Validate region registry and generate traceable derived images under outputs/evidence_assets/."""
    registry = load_region_registry(artifact_id, config_dir=config_dir)
    errors = validate_region_registry(registry, root_dir=root_dir, verify_hashes=verify_hashes)
    if errors:
        raise ValueError(f"Region registry validation failed for {artifact_id}: {'; '.join(errors)}")

    assets_by_id = {a["asset_id"]: a for a in registry["assets"]}
    out_dir = out_base_dir / artifact_id
    out_dir.mkdir(parents=True, exist_ok=True)
    derived_entries: list[dict[str, Any]] = []

    for reg in registry["regions"]:
        rid = reg["region_id"]
        asset = assets_by_id[reg["asset_id"]]
        src_path = (root_dir / asset["rel_path"]).resolve()
        src_w, src_h = _probe_image_size(src_path)
        x1_n, y1_n, x2_n, y2_n = [float(v) for v in reg["bbox_norm"]]
        crop_box = (
            int(round(x1_n * src_w)),
            int(round(y1_n * src_h)),
            int(round(x2_n * src_w)),
            int(round(y2_n * src_h)),
        )
        target_w = int(reg.get("target_width", 832))
        target_h = int(reg.get("target_height", 480))
        pad_hex = str(reg.get("pad_color_hex", "2B2C28"))
        margin = float(reg.get("inner_margin_ratio", 0.0))
        dst_path = out_dir / f"{rid}.jpg"

        if Image is not None:
            meta = _derive_with_pillow(src_path, dst_path, crop_box, target_w, target_h, pad_hex, margin)
        elif shutil.which("sips"):
            meta = _derive_with_sips(src_path, dst_path, crop_box, target_w, target_h, pad_hex, margin)
        else:
            raise RuntimeError("No image processing backend available (Pillow or macOS sips required).")

        derived_entries.append(
            {
                "region_id": rid,
                "part_or_motif": reg["part_or_motif"],
                "view_type": reg["view_type"],
                "supported_claim_ids": list(reg.get("supported_claim_ids") or []),
                "source_asset_id": asset["asset_id"],
                "source_rel_path": asset["rel_path"],
                "source_sha256": sha256_file(src_path),
                "source_size_wh": [src_w, src_h],
                "bbox_norm": reg["bbox_norm"],
                "crop_box_px": list(crop_box),
                "crop_size_wh": [crop_box[2] - crop_box[0], crop_box[3] - crop_box[1]],
                "target_size_wh": [target_w, target_h],
                "pad_color_hex": pad_hex,
                "inner_margin_ratio": margin,
                "derived_path": str(dst_path.relative_to(root_dir)) if dst_path.is_relative_to(root_dir) else str(dst_path),
                "derived_sha256": sha256_file(dst_path),
                **meta,
            }
        )

    manifest = {
        "schema_version": "v5_derived_evidence_manifest_1",
        "artifact_id": artifact_id,
        "regions": derived_entries,
    }
    manifest_path = out_dir / "derived_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate region evidence annotations and materialize derived crops")
    parser.add_argument("--artifact", type=str, default="tang_gilt_silver_ewer")
    args = parser.parse_args()
    manifest = materialize_region_assets(args.artifact)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
