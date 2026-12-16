"""Render an evidence-backed narrated photo film. No GPU or model API required."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import time
from dataclasses import replace
from pathlib import Path

from src.engine.av_composer import _find_ffmpeg
from src.engine.film_audio import (
    DEFAULT_GEMINI_TTS_MODEL,
    DEFAULT_GEMINI_TTS_VOICE,
    mix,
    prepare_audio,
)
from src.evaluation.check_render import check, film_report
from src.kb.region_evidence import list_registered_region_ids, sha256_file
from src.paths import (
    ARTIFACTS_DIR,
    AUDIO_DIR,
    AUDIO_REGISTRY_PATH,
    CONFIGS_DIR,
    REFERENCE_IMAGES_DIR,
    ROOT,
    VIDEOS_DIR,
)
from src.planner.shot_plan import (
    PlanningConstraints,
    build_artifact_only_three_shot_plan,
)

FPS = 24
W, H = 1920, 1080


def load_plan():
    plan = json.loads((CONFIGS_DIR / "films/ewer.json").read_text())
    aid = plan["artifact_id"]
    source = REFERENCE_IMAGES_DIR / aid
    meta = json.loads((ARTIFACTS_DIR / f"{aid}.json").read_text())["metadata"]
    plan.update(name=meta["name_zh"], museum=meta["collection_museum"])
    image = source / plan["image"]
    record = next(
        r
        for r in json.loads((source / "provenance.json").read_text())["images"]
        if r["filename"] == image.name
    )
    music = AUDIO_DIR / plan["music"]
    audio = next(
        r
        for r in json.loads(AUDIO_REGISTRY_PATH.read_text())["assets"]
        if ROOT / r["rel_path"] == music
    )
    for key, path, item in [("source", image, record), ("bgm", music, audio)]:
        if sha256_file(path) != item["sha256"]:
            raise ValueError(f"Source checksum mismatch: {path}")
        plan[key] = item
    base = build_artifact_only_three_shot_plan(
        "银壶实物",
        artifact_id=aid,
        constraints=PlanningConstraints(),
        available_region_ids=list_registered_region_ids(aid),
    )
    for i, s in enumerate(plan["shots"], 1):
        original = base.shots[s["base"] - 1]
        if original.evidence_status != "ready":
            raise ValueError(f"Missing evidence for {s['role']}")
        # Reuse verified factual claims. Crop coordinates refer to the original photo.
        facts = [
            replace(b, region_id=None, visual_asset_id=None, graph_path=[])
            for b in original.evidence_bundles
            if b.source_id == "sxhm_ewer"
        ]
        if not facts:
            raise ValueError("No museum claim")
        s["semantic"] = replace(
            original,
            shot_id=i,
            shot_role=s["role"],
            shot_scale=s["scale"],
            camera_motion_en=s["motion"],
            narration_zh=s["line"],
            narrative_goal_zh=s["line"],
            target_part_or_motif=s["role"],
            target_claim_ids=[b.claim_id for b in facts],
            evidence_bundles=facts,
            requires_local_region_evidence=False,
            target_region_id=None,
            verification_checks=[s["line"]],
            duration_sec=s["seconds"],
        ).to_dict()
    return plan


def render(plan, out, ffmpeg, font_path):
    from PIL import Image, ImageDraw, ImageFont

    src = Image.open(ROOT / plan["source"]["rel_path"]).convert("RGB")
    factor = src.width / plan["canvas_width"]

    def font(size, index=3):
        return ImageFont.truetype(
            str(font_path), size, index=index if font_path.name == "Songti.ttc" else 0
        )

    def overlay(s):
        a = Image.new("RGBA", (W, H))
        d = ImageDraw.Draw(a)
        if s["role"] != "reveal":
            for y in range(700, H):
                d.line(
                    (0, y, W, y), fill=(10, 9, 8, int(224 * ((y - 700) / 380) ** 1.3))
                )
            d.text((110, 859), s["label"], font=font(34, 1), fill="#e7c58a")
            d.line((110, 916, 176, 916), fill="#e7c58a", width=2)
            d.text((108, 942), s["line"], font=font(48), fill="#fff8e8")
        else:
            d.text((176, 322), s["label"], font=font(40), fill="#e4c28c")
            for j, c in enumerate(plan["title"]):
                d.text((164 + j * 154, 399), c, font=font(135), fill="#fff5de")
            d.line((179, 628, 760, 628), fill="#917956", width=2)
            d.text((176, 675), plan["name"], font=font(49), fill="#eee6d4")
            d.text((176, 767), plan["museum"] + "藏", font=font(34), fill="#d4bf9a")
            d.text((178, 981), plan["music_credit"], font=font(24), fill="#bdb3a1")
        return a

    def frame(s, i, layer):
        n, a, b = s["frames"], s["start"], s["end"]
        t = i / (n - 1)
        t = t * 0.45 + 0.55 * t * t * (3 - 2 * t)
        x, y, w = [(aa + (bb - aa) * t) * factor for aa, bb in zip(a, b)]
        h = w * H / W
        if s["role"] == "reveal":
            im = Image.new("RGB", (W, H), (17, 16, 15))
            sw = round(src.width * W / w)
            side = src.resize(
                (sw, H),
                Image.Resampling.BICUBIC,
                box=(0, y - h / 2, src.width, y + h / 2),
            )
            mask = Image.new("L", (sw, 1))
            mask.putdata(
                [int(255 * min(1, z / 175, (sw - 1 - z) / 175)) for z in range(sw)]
            )
            im.paste(side, (1400 - sw // 2, 0), mask.resize((sw, H)))
        else:
            im = src.resize(
                (W, H),
                Image.Resampling.BICUBIC,
                box=(x - w / 2, y - h / 2, x + w / 2, y + h / 2),
            )
        o = layer
        opacity = min(1, max(0, (i - 4) / 12), max(0, (n - i - 1) / 9))
        if opacity < 1:
            o = o.copy()
            o.putalpha(o.getchannel("A").point(lambda p: p * opacity))
        im.paste(o, (0, 0), o.getchannel("A"))
        if s["role"] == "reveal" and n - i < 17:
            im = im.point(lambda p: p * (n - i) / 17)
        return im

    args = [
        ffmpeg,
        "-v",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{W}x{H}",
        "-r",
        str(FPS),
        "-i",
        "-",
        "-i",
        str(out / "mix.wav"),
        "-c:v",
        "libx264",
        "-threads",
        "4",
        "-crf",
        "16",
        "-preset",
        "veryfast",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        str(out / "film.mp4"),
    ]
    with subprocess.Popen(args, stdin=subprocess.PIPE) as proc:
        for s in plan["shots"]:
            start = time.monotonic()
            layer = overlay(s)
            for i in range(s["frames"]):
                proc.stdin.write(frame(s, i, layer).tobytes())
            s["encode_seconds"] = round(time.monotonic() - start, 3)
    if proc.returncode:
        raise subprocess.CalledProcessError(proc.returncode, args)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--tts-engine",
        choices=["auto", "gemini", "say"],
        default="auto",
        help="TTS backend: auto (Gemini 3.8 Flash TTS with Tingting fallback), gemini, or say",
    )
    cli.add_argument("--gemini-voice", default=DEFAULT_GEMINI_TTS_VOICE)
    cli.add_argument("--gemini-model", default=DEFAULT_GEMINI_TTS_MODEL)
    cli.add_argument("--voice", default="Tingting")
    cli.add_argument("--rate", type=int, default=178)
    cli.add_argument(
        "--recordings", type=Path, help="Directory of voice_01.wav through voice_04.wav"
    )
    cli.add_argument(
        "--font",
        type=Path,
        default=Path("/System/Library/Fonts/Supplemental/Songti.ttc"),
    )
    cli.add_argument("--plan-only", action="store_true")
    a = cli.parse_args(argv)
    plan = load_plan()
    if a.plan_only:
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        return
    ffmpeg = _find_ffmpeg()
    if not ffmpeg or not a.font.is_file():
        raise RuntimeError(
            "Install requirements-film.txt and select a Chinese font with --font"
        )
    out = VIDEOS_DIR / dt.datetime.now().strftime("ewer_film_%Y%m%d_%H%M%S_%f")
    out.mkdir(parents=True)
    print(out, flush=True)
    shots = plan["shots"]
    plan["audio"] = prepare_audio(
        shots,
        out,
        ffmpeg,
        a.voice,
        a.rate,
        a.recordings,
        FPS,
        tts_engine=a.tts_engine,
        gemini_voice=a.gemini_voice,
        gemini_model=a.gemini_model,
    )
    for s in shots:
        s["semantic"]["duration_sec"] = s["frames"] / FPS
    duration = sum(s["frames"] for s in shots) / FPS
    plan.update(
        fps=FPS,
        duration=duration,
        voice=(shots[0].get("tts_provider") if shots else None)
        or str(a.recordings or a.voice),
        tts_engine=a.tts_engine,
        rate=a.rate,
    )
    mix(ffmpeg, out, shots, AUDIO_DIR / plan["music"], plan["music_offset"], duration)
    render(plan, out, ffmpeg, a.font)
    (out / "film_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2))
    subprocess.run(
        [
            ffmpeg,
            "-v",
            "error",
            "-i",
            str(out / "film.mp4"),
            "-vf",
            "fps=1,scale=384:216,tile=4x" + str(int(duration // 4) + 1),
            "-frames:v",
            "1",
            str(out / "film_sheet.jpg"),
        ],
        check=True,
    )

    film_report(out, plan, check(out))


if __name__ == "__main__":
    main()
