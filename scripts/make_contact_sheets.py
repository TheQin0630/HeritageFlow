#!/usr/bin/env python3
"""Build per-video contact sheets (1 frame every N seconds, timestamped) for quick visual QA."""

from __future__ import annotations

import argparse
from pathlib import Path

import imageio.v3 as iio
import numpy as np
from PIL import Image, ImageDraw


def contact_sheet(mp4: Path, every_sec: float, cols: int, thumb_w: int) -> Image.Image:
    frames = iio.imread(mp4, plugin="pyav")  # [T,H,W,3]
    fps = iio.immeta(mp4, plugin="pyav").get("fps", 16) or 16
    step = max(1, int(round(every_sec * fps)))
    idxs = list(range(0, len(frames), step))
    h, w = frames.shape[1:3]
    th = int(h * thumb_w / w)
    rows = (len(idxs) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * thumb_w, rows * th), "black")
    for k, i in enumerate(idxs):
        im = Image.fromarray(np.asarray(frames[i])).resize((thumb_w, th))
        ImageDraw.Draw(im).text((6, 4), f"{i / fps:05.2f}s", fill=(255, 255, 0))
        sheet.paste(im, ((k % cols) * thumb_w, (k // cols) * th))
    return sheet


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("video_dir")
    p.add_argument("--every-sec", type=float, default=1.0)
    p.add_argument("--cols", type=int, default=5)
    p.add_argument("--thumb-w", type=int, default=416)
    a = p.parse_args()
    for mp4 in sorted(Path(a.video_dir).glob("*.mp4")):
        out = mp4.with_name(mp4.stem + "_sheet.jpg")
        contact_sheet(mp4, a.every_sec, a.cols, a.thumb_w).save(out, quality=88)
        print(out)


if __name__ == "__main__":
    main()
