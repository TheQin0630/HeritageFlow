"""Render a knowledge-enhanced, narrated documentary film with automated ASS/SRT subtitles.

Workflow (V6 Automated Pipeline):
  1. Knowledge-Enhanced Narrative Planning (`src.planner.film_narrative_planner`):
     Extracts verified KB / Neo4j facts & regions -> calls DeepSeek LLM (70% artifact
     intro / 20% historical narrative / 10% aesthetic elevation) -> solves 16:9 camera windows.
  2. Audio-First Timeline (`src.engine.film_audio`):
     Synthesizes per-shot narration via Gemini 3.8 Flash TTS (Tingting fallback), measures
     exact speech durations, computes frame counts, and mixes sidechain-ducked BGM.
  3. Automated Subtitle Alignment (`src.engine.subtitle_builder`):
     Runs local `faster-whisper` on each shot WAV to align verified Chinese clauses (14-18 chars)
     -> exports editable `subtitles.srt` and documentary-styled `subtitles.ass`.
  4. Museum Spatial Lighting & Late-Stage FFmpeg Burn-in:
     Renders 1080p@24fps authentic photography with museum vignette, spotlight fade-in, and
     subtle metallic specular sweep, burning `subtitles.ass` in a single FFmpeg pass.
"""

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
from src.engine.subtitle_builder import build_and_write_subtitles
from src.evaluation.av_alignment import evaluate_av_evidence_alignment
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
from src.planner.film_narrative_planner import plan_documentary_film
from src.planner.shot_plan import (
    PlanningConstraints,
    build_artifact_only_three_shot_plan,
)

FPS = 24
W, H = 1920, 1080


def load_plan():
    """Legacy static 4-shot silver ewer plan loader (preserved for regression & tests)."""
    plan = json.loads((CONFIGS_DIR / "films/ewer.json").read_text())
    aid = plan["artifact_id"]
    source = REFERENCE_IMAGES_DIR / aid
    meta = json.loads((ARTIFACTS_DIR / f"{aid}.json").read_text())["metadata"]
    plan.update(
        name=meta["name_zh"],
        dynasty=meta.get("dynasty", ""),
        dynasty_badge=str(meta.get("dynasty", "唐")).split("（")[0],
        museum=meta["collection_museum"],
        planner_provider="static_config",
    )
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


def _build_lighting_lut():
    """Precompute 1080p spatial museum vignette, bottom subtitle scrim, and sweep coords."""
    import numpy as np

    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    nx = (xx - W * 0.5) / (W * 0.5)
    ny = (yy - H * 0.46) / (H * 0.54)
    r2 = nx * nx * 0.85 + ny * ny * 0.95
    # Subtle museum showcase vignette (center=1.0, outer corners~0.68)
    vignette = np.clip(1.04 - 0.34 * np.power(np.clip(r2, 0.0, 2.0), 1.15), 0.66, 1.02)

    # Restrained bottom gradient scrim for crisp late-stage ASS subtitle legibility
    scrim_t = np.clip((yy - 790.0) / (H - 790.0), 0.0, 1.0)
    scrim = 1.0 - 0.52 * np.power(scrim_t, 1.45)

    base_mul = (vignette * scrim)[..., None]  # (H, W, 1)
    # Diagonal coordinate [-1, 1] for subtle metallic specular sheen
    diag = (nx * 0.78 + ny * 0.42).astype(np.float32)
    return base_mul, diag


def _escape_ffmpeg_filter_path(path: Path) -> str:
    """Escape a filesystem path for FFmpeg's libass `ass=` filter argument."""
    s = str(path.resolve())
    return s.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def _probe_video_duration_sec(clip_path: Path, ffmpeg: str) -> float | None:
    """Return clip duration in seconds parsed from `ffmpeg -i` stderr, or None."""
    import re

    proc = subprocess.run(
        [ffmpeg, "-i", str(clip_path)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr or "")
    if not m:
        return None
    total = int(m.group(1)) * 3600.0 + int(m.group(2)) * 60.0 + float(m.group(3))
    return total if total > 0 else None


def _iter_video_clip_frames(
    clip_path: Path,
    target_frames: int,
    ffmpeg: str,
    fps: int = FPS,
):
    """Decode a generated video clip (Wan/CausVid/API) to exact 1920x1080 rgb24 target_frames."""
    import numpy as np

    frame_bytes = W * H * 3
    src_sec = _probe_video_duration_sec(clip_path, ffmpeg)
    target_sec = target_frames / float(fps)
    scale_crop = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}"
    if src_sec is not None and target_sec / src_sec > 1.05:
        stretch = target_sec / src_sec
        vf = (
            f"setpts={stretch:.6f}*PTS,"
            f"minterpolate=fps={fps}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1,"
            f"{scale_crop}"
        )
    else:
        vf = f"fps={fps},{scale_crop}"

    cmd = [
        ffmpeg,
        "-v",
        "error",
        "-i",
        str(clip_path),
        "-an",
        "-vf",
        vf,
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-",
    ]
    decoded: list[bytes] = []
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as proc:
        while True:
            buf = proc.stdout.read(frame_bytes)
            if len(buf) < frame_bytes:
                break
            decoded.append(buf)
        if proc.returncode:
            raise subprocess.CalledProcessError(proc.returncode, cmd)
    if not decoded:
        raise ValueError(f"Video clip produced 0 frames: {clip_path}")

    # Align smoothly to exact Audio-First target_frames without abrupt freeze-frames
    src_n = len(decoded)
    if src_n == target_frames:
        yield from decoded
        return
    if src_n < target_frames and src_n > 1:
        positions = np.linspace(0.0, src_n - 1, target_frames)
        for pos in positions:
            i0 = int(pos)
            i1 = min(src_n - 1, i0 + 1)
            alpha = float(pos - i0)
            if alpha <= 1e-3 or i0 == i1:
                yield decoded[i0]
            else:
                f0 = np.frombuffer(decoded[i0], dtype=np.uint8).astype(np.float32)
                f1 = np.frombuffer(decoded[i1], dtype=np.uint8).astype(np.float32)
                blended = np.clip((1.0 - alpha) * f0 + alpha * f1, 0, 255).astype(np.uint8)
                yield blended.tobytes()
        return
    indices = np.linspace(0, src_n - 1, target_frames).round().astype(int)
    for idx in indices:
        yield decoded[int(idx)]


def _parse_shot_index_set(spec: str | None) -> set[int] | None:
    if not spec:
        return None
    out: set[int] = set()
    for part in str(spec).split(","):
        p = part.strip()
        if not p:
            continue
        out.add(int(p))
    return out or None


def resolve_shot_visual_sources(
    shots: list[dict],
    *,
    visual_mode: str,
    shot_clips_dir: Path | None = None,
    hybrid_model_shots: set[int] | None = None,
) -> list[Path | None]:
    """Resolve and validate per-shot visual input paths with zero silent fallback in `model` mode."""
    if visual_mode not in {"photo", "model", "hybrid"}:
        raise ValueError(f"Unsupported visual_mode: {visual_mode}")

    resolved: list[Path | None] = []
    missing: list[str] = []
    for idx, s in enumerate(shots, 1):
        if visual_mode == "photo":
            resolved.append(None)
            continue

        use_model = (
            visual_mode == "model"
            or hybrid_model_shots is None
            or idx in hybrid_model_shots
        )
        if not use_model:
            resolved.append(None)
            continue

        clip_path: Path | None = None
        if shot_clips_dir is not None:
            cand = shot_clips_dir / f"shot_{idx:02d}.mp4"
            if cand.is_file():
                clip_path = cand
        elif s.get("clip_path") and Path(s["clip_path"]).is_file():
            clip_path = Path(s["clip_path"])

        if clip_path is None:
            if visual_mode == "model":
                expected = (
                    str(shot_clips_dir / f"shot_{idx:02d}.mp4")
                    if shot_clips_dir is not None
                    else f"shot_{idx:02d}.mp4"
                )
                missing.append(expected)
            elif visual_mode == "hybrid" and hybrid_model_shots is not None and idx in hybrid_model_shots:
                expected = (
                    str(shot_clips_dir / f"shot_{idx:02d}.mp4")
                    if shot_clips_dir is not None
                    else f"shot_{idx:02d}.mp4"
                )
                missing.append(expected)
        resolved.append(clip_path)

    if missing:
        raise FileNotFoundError(
            f"visual_mode='{visual_mode}' requires model video clips for all selected shots; "
            f"missing: {', '.join(missing)}"
        )
    return resolved


def render(
    plan,
    out: Path,
    ffmpeg: str,
    font_path: Path | None = None,
    *,
    subtitle_mode: str = "ass",
    ass_path: Path | None = None,
    shot_clips_dir: Path | None = None,
    visual_mode: str = "photo",
    hybrid_model_shots: set[int] | None = None,
):
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont

    shot_clips = resolve_shot_visual_sources(
        plan["shots"],
        visual_mode=visual_mode,
        shot_clips_dir=shot_clips_dir,
        hybrid_model_shots=hybrid_model_shots,
    )
    needs_photo = any(c is None for c in shot_clips)
    img_cache: dict[str, Image.Image] = {}

    def get_shot_image(s: dict) -> tuple[Image.Image, float, str]:
        rel = str(s.get("image_rel_path") or plan["source"]["rel_path"])
        if rel not in img_cache:
            img_cache[rel] = Image.open(ROOT / rel).convert("RGB")
        im_obj = img_cache[rel]
        ref_w = float(s.get("image_width") or plan.get("canvas_width") or im_obj.width)
        return im_obj, (im_obj.width / max(1.0, ref_w)), rel

    if needs_photo:
        get_shot_image({})
    base_mul, diag_coord = _build_lighting_lut()

    def font(size, index=3):
        if font_path is None or not font_path.is_file():
            return ImageFont.load_default()
        return ImageFont.truetype(
            str(font_path), size, index=index if font_path.name == "Songti.ttc" else 0
        )

    def pil_overlay(s):
        a = Image.new("RGBA", (W, H))
        d = ImageDraw.Draw(a)
        if s["role"] not in {"reveal", "closing_elevation"}:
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

    def compose_frame(s, i, layer, is_last_shot: bool, shot_src: Image.Image, shot_factor: float):
        n, a, b = s["frames"], s["start"], s["end"]
        t = i / max(1, n - 1)
        ease = t * 0.45 + 0.55 * t * t * (3 - 2 * t)
        x, y, w = [(aa + (bb - aa) * ease) * shot_factor for aa, bb in zip(a, b)]
        h = w * H / W
        role = s.get("role", "")
        scale = s.get("scale", "")
        mood = s.get("lighting_mood", "")
        is_ultrawide = bool(
            s.get("is_ultrawide_scroll")
            or (shot_src.width / max(1.0, float(shot_src.height)) > 2.2)
        )

        if (scale == "full" or role in {"reveal", "intro_reveal", "closing_elevation"}) and not is_ultrawide:
            # Museum dark gallery showcase framing with feathered edges
            im = Image.new("RGB", (W, H), (15, 14, 13))
            sw = max(64, min(W, round(shot_src.width * W / max(1.0, w))))
            # Clamp vertical crop safely
            y0 = max(0.0, y - h / 2.0)
            y1 = min(float(shot_src.height), y + h / 2.0)
            if y1 - y0 < 32:
                y0, y1 = 0.0, float(shot_src.height)
            side = shot_src.resize(
                (sw, H),
                Image.Resampling.BICUBIC,
                box=(0, y0, shot_src.width, y1),
            )
            feather = max(32, min(175, sw // 5))
            mask = Image.new("L", (sw, 1))
            mask.putdata(
                [int(255 * min(1.0, z / feather, (sw - 1 - z) / feather)) for z in range(sw)]
            )
            center_x = 1340 if (subtitle_mode == "pil" and role in {"reveal", "closing_elevation"}) else W // 2
            im.paste(side, (center_x - sw // 2, 0), mask.resize((sw, H)))
        else:
            # Clamp close-up/macro/ultrawide-scroll viewport inside image bounds
            bx0 = max(0.0, min(shot_src.width - 32.0, x - w / 2.0))
            by0 = max(0.0, min(shot_src.height - 32.0, y - h / 2.0))
            bx1 = max(bx0 + 32.0, min(float(shot_src.width), x + w / 2.0))
            by1 = max(by0 + 32.0, min(float(shot_src.height), y + h / 2.0))
            im = shot_src.resize(
                (W, H),
                Image.Resampling.BICUBIC,
                box=(bx0, by0, bx1, by1),
            )

        # Apply museum spatial lighting (vignette + spotlight fade-in + subtle specular sweep)
        arr = np.asarray(im, dtype=np.float32)
        mul = base_mul

        if mood == "specular_sweep" or mood == "dramatic_macro":
            # Gentle diagonal metallic sheen sweeping across the artifact surface
            sweep_pos = -0.85 + 1.70 * ease
            band = np.exp(-np.square((diag_coord - sweep_pos) / 0.32))
            lift = 1.0 + (0.11 if mood == "specular_sweep" else 0.08) * band[..., None]
            arr = arr * (mul * lift)
        else:
            arr = arr * mul

        # Opening spotlight fade-in (starts at 0.24 so peak luminance stays > 10, zero black frames)
        if mood == "spotlight_fade_in" and i < 28:
            fade = 0.24 + 0.76 * (i / 28.0) ** 0.85
            arr = arr * fade

        # Closing gentle dim-out on final 16 frames (stays >= 0.18 to avoid black-frame false flags)
        if is_last_shot and n - i <= 16:
            fade_out = 0.18 + 0.82 * ((n - i) / 16.0)
            arr = arr * fade_out

        im = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB")

        if subtitle_mode == "pil" and layer is not None:
            o = layer
            opacity = min(1, max(0, (i - 4) / 12), max(0, (n - i - 1) / 9))
            if opacity < 1:
                o = o.copy()
                o.putalpha(o.getchannel("A").point(lambda p: p * opacity))
            im.paste(o, (0, 0), o.getchannel("A"))
        return im

    vf_args: list[str] = []
    if subtitle_mode == "ass" and ass_path is not None and ass_path.is_file():
        vf_args = ["-vf", f"ass={_escape_ffmpeg_filter_path(ass_path)}"]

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
        *vf_args,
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
    total_shots = len(plan["shots"])
    with subprocess.Popen(args, stdin=subprocess.PIPE) as proc:
        for idx, (s, clip_path) in enumerate(zip(plan["shots"], shot_clips)):
            start = time.monotonic()
            layer = pil_overlay(s) if subtitle_mode == "pil" else None
            is_last = idx == total_shots - 1

            if clip_path is not None:
                s["visual_kind"] = "model_clip"
                s["visual_source"] = str(clip_path)
                n = s["frames"]
                for i, raw in enumerate(_iter_video_clip_frames(clip_path, n, ffmpeg, FPS)):
                    arr = np.frombuffer(raw, dtype=np.uint8).reshape((H, W, 3)).astype(np.float32)
                    arr = arr * base_mul
                    if is_last and n - i <= 16:
                        arr = arr * (0.18 + 0.82 * ((n - i) / 16.0))
                    proc.stdin.write(np.clip(arr, 0, 255).astype(np.uint8).tobytes())
            else:
                shot_src, shot_factor, shot_rel = get_shot_image(s)
                s["visual_kind"] = "authentic_photo"
                s["visual_source"] = shot_rel
                for i in range(s["frames"]):
                    proc.stdin.write(
                        compose_frame(s, i, layer, is_last, shot_src, shot_factor).tobytes()
                    )
            s["encode_seconds"] = round(time.monotonic() - start, 3)
    if proc.returncode:
        raise subprocess.CalledProcessError(proc.returncode, args)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--artifact",
        default="tang_gilt_silver_ewer",
        help="Artifact ID or natural-language query (default: tang_gilt_silver_ewer)",
    )
    cli.add_argument(
        "--planner",
        choices=["auto", "llm", "offline", "static"],
        default="auto",
        help="Narrative planner mode: auto (DeepSeek LLM with KB fallback), llm, offline, or static (legacy ewer.json)",
    )
    cli.add_argument(
        "--target-duration",
        type=float,
        default=20.0,
        help="Target documentary duration in seconds (default: 20.0)",
    )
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
        "--subtitle-mode",
        choices=["ass", "pil"],
        default="ass",
        help="Subtitle rendering stage: ass (late-stage FFmpeg libass + SRT/ASS export) or pil (legacy)",
    )
    cli.add_argument(
        "--subtitle-aligner",
        choices=["auto", "faster-whisper", "proportional"],
        default="auto",
        help="Voice-to-subtitle alignment backend (default: auto -> local faster-whisper)",
    )
    cli.add_argument(
        "--whisper-model",
        default="small",
        help="faster-whisper model size (default: small)",
    )
    cli.add_argument(
        "--shot-clips",
        type=Path,
        help="Optional directory of model-generated clean clips (shot_01.mp4..shot_04.mp4 from Wan/CausVid) for post-production editing",
    )
    cli.add_argument(
        "--visual-mode",
        choices=["auto", "photo", "model", "hybrid"],
        default="auto",
        help="Visual source policy: photo (all authentic photos), model (strict all model clips, error if any missing), hybrid (per-shot mix), or auto (model if --shot-clips set else photo)",
    )
    cli.add_argument(
        "--hybrid-model-shots",
        default=None,
        help="Comma-separated 1-based shot indices to use model clips in hybrid mode (e.g. '2,3')",
    )
    cli.add_argument(
        "--plan-file",
        type=Path,
        help="Optional frozen film_plan.json to reuse exact shots/narration across controlled A/B/C experiments",
    )
    cli.add_argument(
        "--output-dir",
        type=Path,
        help="Optional explicit output folder name or path (defaults to outputs/videos/<prefix>_<timestamp>)",
    )
    cli.add_argument(
        "--font",
        type=Path,
        default=Path("/System/Library/Fonts/Supplemental/Songti.ttc"),
    )
    cli.add_argument(
        "--prompt",
        default=None,
        help="Optional natural-language narrative focus prompt from the user",
    )
    cli.add_argument(
        "--evidence-mode",
        choices=["region_grounded", "single_primary"],
        default="region_grounded",
        help="Visual evidence policy: region_grounded (KG gate + multi-view region selection) or single_primary (ablation baseline A)",
    )
    cli.add_argument("--video-engine", choices=["wan", "vace", "causvid", "seedance", "gemini"])
    cli.add_argument("--plan-only", action="store_true")
    a = cli.parse_args(argv)

    if not a.plan_only:
        if a.video_engine == "seedance":
            from src.engine.seedance import settings
            settings()
        elif a.video_engine == "gemini":
            from src.engine.gemini_video import settings
            settings()
        print("正在准备文物资料与分镜…", flush=True)
    if a.plan_file is not None:
        plan = json.loads(a.plan_file.read_text(encoding="utf-8"))
        plan["plan_source"] = str(a.plan_file)
    elif a.planner == "static":
        plan = load_plan()
        plan["plan_source"] = "static_ewer"
    else:
        plan = plan_documentary_film(
            a.artifact,
            planner_mode=a.planner,
            target_duration_sec=a.target_duration,
            evidence_mode=a.evidence_mode,
            user_prompt=a.prompt,
        )
        plan["plan_source"] = f"dynamic:{a.planner}"

    if a.video_engine:
        if a.shot_clips or a.visual_mode not in ("auto", "model"):
            cli.error("Direct inference cannot be combined with imported clips or photo mode")
        plan["video_engine"] = a.video_engine
        if a.plan_only:
            plan["visual_mode"] = "model"
            print(json.dumps(plan, ensure_ascii=False, indent=2))
            return
        if a.video_engine == "seedance":
            from src.engine.seedance import generate_clips
        elif a.video_engine == "gemini":
            from src.engine.gemini_video import generate_clips
        else:
            from src.engine.film_gpu import generate_clips
        a.shot_clips = generate_clips(plan, a.video_engine)

    resolved_visual_mode = (
        ("model" if a.shot_clips else "photo")
        if a.visual_mode == "auto"
        else a.visual_mode
    )
    hybrid_shots = _parse_shot_index_set(a.hybrid_model_shots)
    # Fail fast before TTS if model/hybrid selected shots are missing
    resolve_shot_visual_sources(
        plan["shots"],
        visual_mode=resolved_visual_mode,
        shot_clips_dir=a.shot_clips,
        hybrid_model_shots=hybrid_shots,
    )

    if a.plan_only:
        plan["visual_mode"] = resolved_visual_mode
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        return

    ffmpeg = _find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("Install requirements-film.txt so imageio-ffmpeg is available")
    if a.subtitle_mode == "pil" and not a.font.is_file():
        raise RuntimeError("Select a Chinese font with --font when using --subtitle-mode pil")

    if a.output_dir is not None:
        out = a.output_dir if a.output_dir.is_absolute() else (VIDEOS_DIR / a.output_dir)
        out.mkdir(parents=True, exist_ok=True)
    else:
        prefix = "ewer_film" if plan["artifact_id"] == "tang_gilt_silver_ewer" else f"{plan['artifact_id']}_film"
        out = VIDEOS_DIR / dt.datetime.now().strftime(f"{prefix}_%Y%m%d_%H%M%S_%f")
        out.mkdir(parents=True)
    print(out, flush=True)

    shots = plan["shots"]
    print("正在生成旁白并计算镜头时长…", flush=True)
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
        audio_channels=2,
        visual_mode=resolved_visual_mode,
        hybrid_model_shots=sorted(hybrid_shots) if hybrid_shots else None,
        voice=(shots[0].get("tts_provider") if shots else None)
        or str(a.recordings or a.voice),
        tts_engine=a.tts_engine,
        subtitle_mode=a.subtitle_mode,
        rate=a.rate,
    )

    # Automated late-stage subtitle alignment -> subtitles.srt + subtitles.ass
    print("正在对齐字幕…", flush=True)
    sub_meta = build_and_write_subtitles(
        plan,
        out,
        fps=FPS,
        aligner=a.subtitle_aligner,
        whisper_model=a.whisper_model,
    )
    plan["subtitles"] = sub_meta
    plan["av_alignment_metrics"] = evaluate_av_evidence_alignment(plan, sub_meta)

    print("正在混音并合成视频…", flush=True)
    mix(ffmpeg, out, shots, AUDIO_DIR / plan["music"], plan["music_offset"], duration)
    render(
        plan,
        out,
        ffmpeg,
        a.font,
        subtitle_mode=a.subtitle_mode,
        ass_path=out / "subtitles.ass",
        shot_clips_dir=a.shot_clips,
        visual_mode=resolved_visual_mode,
        hybrid_model_shots=hybrid_shots,
    )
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
