"""Stage a self-contained Wan TI2V job locally, or execute the staged job on a CUDA worker."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import time
from pathlib import Path


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stage(out):
    from src.paths import CONFIGS_DIR, REFERENCE_IMAGES_DIR

    cfg = json.loads((CONFIGS_DIR / "films/han_listening.json").read_text())
    root = REFERENCE_IMAGES_DIR / cfg["artifact_id"]
    asset = next(
        a
        for a in json.loads((root / "provenance.json").read_text())["images"]
        if a["filename"] == cfg["image"]
    )
    if digest(root / cfg["image"]) != asset["sha256"]:
        raise ValueError("Source checksum mismatch")
    cfg.update(sha256=asset["sha256"], source=asset["detail_page_url"])
    out.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(root / cfg["image"], out / "input.jpg")
    shutil.copyfile(__file__, out / "worker.py")
    (out / "job.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=2))


def validate_job(job):
    cfg = json.loads((job / "job.json").read_text())
    if digest(job / "input.jpg") != cfg["sha256"]:
        raise ValueError("Staged image does not match the source")
    if (
        cfg["frames"] < 5
        or (cfg["frames"] - 1) % 4
        or min(cfg["steps"], cfg["max_area"]) <= 0
    ):
        raise ValueError("Wan requires 4n+1 frames and positive steps/area")
    if (job / "output.mp4").exists():
        raise FileExistsError("Refusing to overwrite output.mp4")
    return cfg


def execute(job, weights, pipeline=None):
    cfg = validate_job(job)
    import imageio.v2 as imageio
    import torch
    from PIL import Image
    from wan import WanTI2V
    from wan.configs import WAN_CONFIGS
    from wan.utils.utils import save_video

    t0 = time.monotonic()
    model_cfg = WAN_CONFIGS["ti2v-5B"]
    print("Loading TI2V-5B", flush=True)
    pipeline = pipeline or WanTI2V(
        config=model_cfg,
        checkpoint_dir=str(weights),
        t5_cpu=True,
        convert_model_dtype=True,
    )
    t1 = time.monotonic()
    print("Generating", flush=True)
    tensor = pipeline.generate(
        cfg["prompt"],
        img=Image.open(job / "input.jpg").convert("RGB"),
        max_area=cfg["max_area"],
        frame_num=cfg["frames"],
        sampling_steps=cfg["steps"],
        guide_scale=cfg["guide_scale"],
        shift=cfg["shift"],
        sample_solver="unipc",
        n_prompt=cfg["negative"],
        seed=cfg["seed"],
        offload_model=True,
    )
    torch.cuda.synchronize()
    t2 = time.monotonic()
    target = job / "encoding.mp4"
    save_video(
        tensor=tensor[None],
        save_file=str(target),
        fps=model_cfg.sample_fps,
        nrow=1,
        normalize=True,
        value_range=(-1, 1),
    )
    with imageio.get_reader(str(target)) as reader:
        if reader.count_frames() != cfg["frames"]:
            raise RuntimeError("Incomplete video")
    result = {
        "fps": model_cfg.sample_fps,
        "shape": list(tensor.shape),
        "load_sec": t1 - t0,
        "inference_sec": t2 - t1,
        "gpu": torch.cuda.get_device_name(),
        "peak_allocated_bytes": torch.cuda.max_memory_allocated(),
        "torch_version": torch.__version__,
        "video_sha256": digest(target),
    }
    (job / "result.json").write_text(json.dumps(result, indent=2))
    target.rename(job / "output.mp4")
    print(result, flush=True)
    return pipeline


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--weights", type=Path, help="Worker only. Put official Wan2.2 on PYTHONPATH."
    )
    cli.add_argument("--batch", action="store_true")
    a = cli.parse_args()
    if a.weights:
        base = Path(__file__).resolve().parent
        pipeline = None
        for job in sorted(base.glob("shot_*")) if a.batch else [base]:
            print(job.name, flush=True)
            pipeline = execute(job, a.weights.resolve(), pipeline)
    else:
        from datetime import datetime

        from src.paths import VIDEOS_DIR

        directory = VIDEOS_DIR / datetime.now().strftime("wan_han_%Y%m%d_%H%M%S_%f")
        stage(directory)
        print(directory)
