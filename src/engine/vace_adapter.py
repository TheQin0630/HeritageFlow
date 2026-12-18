#!/usr/bin/env python3
"""Batch worker for Wan2.1-VACE-1.3B multi-reference (R2V) video generation on 3090."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--weights", type=Path, required=True)
    cli.add_argument("--job-dir", type=Path, default=Path("."))
    args = cli.parse_args()

    import torch
    import wan
    from wan.configs import WAN_CONFIGS
    from wan.utils.utils import cache_video

    cfg = WAN_CONFIGS["vace-1.3B"]
    device = torch.device("cuda:0")

    print("Loading Wan2.1-VACE-1.3B...", flush=True)
    t_load0 = time.monotonic()
    pipe = wan.WanVace(
        config=cfg,
        checkpoint_dir=str(args.weights),
        device_id=0,
        rank=0,
        t5_cpu=True,
    )
    load_sec = time.monotonic() - t_load0
    print(f"Loaded Wan2.1-VACE-1.3B in {load_sec:.2f}s", flush=True)

    shot_dirs = sorted(p for p in args.job_dir.glob("shot_*") if p.is_dir())
    if not shot_dirs:
        raise RuntimeError(f"No shot_* directories found in {args.job_dir}")

    for idx, sdir in enumerate(shot_dirs):
        job_file = sdir / "job.json"
        job = json.loads(job_file.read_text(encoding="utf-8"))
        ref_rel_list = job.get("reference_images") or [job.get("reference_image", "input.jpg")]
        ref_paths = [str((args.job_dir / r).resolve() if (args.job_dir / r).is_file() else (sdir / r).resolve()) for r in ref_rel_list]
        size = tuple(job.get("size") or [832, 480])
        frame_num = int(job.get("frames") or 49)
        steps = int(job.get("steps") or 30)
        shift = float(job.get("shift") or 16.0)
        guide_scale = float(job.get("guide_scale") or 5.0)
        seed = int(job.get("seed") or 42)
        prompt = str(job.get("prompt") or "")

        print(f"=== {sdir.name} | refs={len(ref_paths)} | size={size} | frames={frame_num} ===", flush=True)
        torch.cuda.reset_peak_memory_stats(0)
        t0 = time.monotonic()
        src_video, src_mask, src_ref_images = pipe.prepare_source(
            [None], [None], [ref_paths], frame_num, size, device
        )
        video = pipe.generate(
            prompt,
            src_video,
            src_mask,
            src_ref_images,
            size=size,
            frame_num=frame_num,
            shift=shift,
            sample_solver="unipc",
            sampling_steps=steps,
            guide_scale=guide_scale,
            seed=seed,
            offload_model=True,
        )
        infer_sec = time.monotonic() - t0
        peak_bytes = int(torch.cuda.max_memory_allocated(0))

        out_mp4 = sdir / "output.mp4"
        cache_video(
            tensor=video[None],
            save_file=str(out_mp4),
            fps=int(getattr(cfg, "sample_fps", 16)),
            nrow=1,
            normalize=True,
            value_range=(-1, 1),
        )
        res = {
            "engine": "wan2.1-vace-1.3b",
            "fps": int(getattr(cfg, "sample_fps", 16)),
            "shape": list(video.shape),
            "reference_images": ref_rel_list,
            "load_sec": round(load_sec if idx == 0 else 0.0, 4),
            "inference_sec": round(infer_sec, 4),
            "gpu": torch.cuda.get_device_name(0),
            "peak_allocated_bytes": peak_bytes,
            "torch_version": torch.__version__,
            "video_sha256": sha256_file(out_mp4),
        }
        (sdir / "result.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
        print(json.dumps(res), flush=True)


if __name__ == "__main__":
    main()
