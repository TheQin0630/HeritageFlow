#!/usr/bin/env python3
"""
Kernel-level multi-shot narrative engine on CausVid (Wan2.1-T2V-1.3B), V3.

All runs share ONE loaded InferencePipeline and identical per-shot seeds:
  01_baseline_no_rag            : No-RAG prompts (DeepSeek ablation), every shot independent
  02_rag_ref_no_routing         : RAG prompts + reference anchor on shot 1, naive latent carry across ALL cuts
  03_rag_routed_no_ref          : RAG prompts + transition-aware KV routing, text-only (ablates the I2V anchor)
  04_ours_rag_routed_ref        : RAG prompts + KV routing + reference-image anchoring (full method)

Routing actions (kv_routed mode, driven by manifest kv_cache_policy):
  init_from_reference / reanchor_reference -> reset KV, start_latents = VAE(static clip of reference image)
  reset_kv_cache                           -> reset KV, start_latents = None
  keep_and_decay_kv                        -> carry overlap latents of previous shot (chain length capped)

V3 changes vs V2:
  * Prompts are positive-only. DMD 4-step inference has no CFG branch, so "no X" in the positive
    prompt activates X. Negation clauses are stripped and logged (safety net on top of the compiler).
  * RAG prompts come from the compiled manifest (not the DeepSeek ablation text, which contains negations).
  * Reference-image first-frame anchoring (I2V) for artifact shots.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
from pathlib import Path
from typing import Any

import numpy as np
import torch
from diffusers.utils import export_to_video
from omegaconf import OmegaConf
from PIL import Image

from causvid.models.wan.causal_inference import InferencePipeline

HEIGHT, WIDTH = 480, 832
NUM_LATENT_FRAMES = 21  # -> 81 pixel frames (~5 s @ 16 fps)
FPS = 16

try:
    from src.planner.planner import strip_negations
except ImportError:
    # Standalone fallback when uploaded as a single file onto a remote GPU worker.
    _NEGATION_CLAUSE = re.compile(
        r"(?:,|;|\.)?\s*\b(?:no|not(?!\s+only\b)|without|avoid|never)\b[^,.;]*", flags=re.IGNORECASE
    )
    _CJK_SPAN = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]+")
    _CROSSFADE_CLAUSE = re.compile(
        r"(?:,|;|\.)?\s*(?:then\s+|smoothly\s+|gradually\s+)?(?:cross-?fad(?:e|es|ing)|cross-?dissolv(?:e|es|ing)|dissolv(?:e|es|ing)\s+into)[^.;]*",
        flags=re.IGNORECASE,
    )

    def strip_negations(prompt: str) -> tuple[str, list[str]]:
        removed = [m.group(0).strip(" ,;.") for m in _NEGATION_CLAUSE.finditer(prompt)]
        removed.extend(m.group(0).strip(" ,;.") for m in _CROSSFADE_CLAUSE.finditer(prompt))
        clean = _NEGATION_CLAUSE.sub("", prompt)
        clean = _CROSSFADE_CLAUSE.sub("", clean)
        clean = _CJK_SPAN.sub(" ", clean)
        clean = re.sub(r"\s{2,}", " ", clean).strip()
        clean = re.sub(r"\s+([,.;])", r"\1", clean)
        clean = re.sub(r"([,.;])\s*[,;]+", r"\1", clean)
        clean = re.sub(r"^[,;.\s]+", "", clean)
        if clean and clean[-1] not in ".!?":
            clean += "."
        return clean, removed


def encode_vae_frames(vae, videos: torch.Tensor) -> torch.Tensor:
    """videos: [B, C, T, H, W] in [-1, 1] -> latents [B, 16, T', h, w]."""
    device, dtype = videos[0].device, videos[0].dtype
    scale = [vae.mean.to(device=device, dtype=dtype), 1.0 / vae.std.to(device=device, dtype=dtype)]
    output = [vae.model.encode(u.unsqueeze(0), scale).float().squeeze(0) for u in videos]
    return torch.stack(output, dim=0)


def fit_reference_image(path: Path, fit: str) -> np.ndarray:
    """Fit a reference image to HEIGHT x WIDTH. 'pad' keeps the whole object (edge-replicated sides),
    'crop' fills the frame with a center crop (for macro/detail shots)."""
    img = Image.open(path).convert("RGB")
    w, h = img.size
    if fit == "crop":
        s = max(WIDTH / w, HEIGHT / h)
        img = img.resize((round(w * s), round(h * s)), Image.LANCZOS)
        w2, h2 = img.size
        left, top = (w2 - WIDTH) // 2, (h2 - HEIGHT) // 2
        return np.asarray(img.crop((left, top, left + WIDTH, top + HEIGHT)))
    s = min(WIDTH / w, HEIGHT / h)
    img = img.resize((round(w * s), round(h * s)), Image.LANCZOS)
    arr = np.asarray(img)
    pad_y, pad_x = HEIGHT - arr.shape[0], WIDTH - arr.shape[1]
    return np.pad(
        arr,
        ((pad_y // 2, pad_y - pad_y // 2), (pad_x // 2, pad_x - pad_x // 2), (0, 0)),
        mode="edge",
    )


def reference_start_latents(pipeline: InferencePipeline, path: Path, fit: str) -> torch.Tensor:
    """Encode a static clip of the reference image into one causal block of start latents.

    Wan's causal VAE maps 1 + 4k pixel frames to 1 + k latent frames; a block of
    num_frame_per_block (=3) latents therefore needs 9 identical pixel frames.
    """
    n_lat = pipeline.num_frame_per_block
    n_pix = 4 * (n_lat - 1) + 1
    frame = torch.from_numpy(fit_reference_image(path, fit).copy()).float().div(127.5).sub(1.0)  # [H,W,3]
    clip = frame.permute(2, 0, 1).unsqueeze(1).repeat(1, n_pix, 1, 1)  # [3,T,H,W]
    clip = clip.unsqueeze(0).to(device="cuda", dtype=torch.bfloat16)  # [1,3,T,H,W]
    lat = encode_vae_frames(pipeline.vae, clip).transpose(2, 1).to(torch.bfloat16)  # [1,T',16,h,w]
    assert lat.shape[1] == n_lat, f"expected {n_lat} latent frames, got {lat.shape[1]}"
    return lat


def reset_pipeline_kv(pipeline: InferencePipeline) -> None:
    pipeline.kv_cache1 = None
    pipeline.crossattn_cache = None
    torch.cuda.empty_cache()


def decide_action(
    idx: int, shot: dict, routing_mode: str, use_reference: bool, carry_chain: int, max_carry_chain: int
) -> str:
    """Return one of: 'anchor_reference', 'reset', 'carry'."""
    has_ref = use_reference and bool(shot.get("reference_image_abs"))
    policy = shot.get("kv_cache_policy", "reset_kv_cache")
    if idx == 0:
        return "anchor_reference" if has_ref else "reset"
    if routing_mode == "independent":
        return "reset"
    if routing_mode == "naive_continuous":
        return "carry"
    # kv_routed
    if policy in ("reanchor_reference", "init_from_reference"):
        return "anchor_reference" if has_ref else "reset"
    if policy == "keep_and_decay_kv" and carry_chain < max_carry_chain:
        return "carry"
    return "reset"


def plan_shot_actions(
    shots: list[dict[str, Any]],
    routing_mode: str,
    use_reference: bool,
    max_carry_chain: int = 1,
) -> list[str]:
    """Pre-compute deterministic routing actions for all shots in a sequence."""
    actions: list[str] = []
    carry_chain = 0
    for idx, shot in enumerate(shots):
        action = decide_action(idx, shot, routing_mode, use_reference, carry_chain, max_carry_chain)
        actions.append(action)
        carry_chain = (carry_chain + 1) if action == "carry" else 0
    return actions


def resolve_shot_latent_frames(
    shot: dict[str, Any],
    n_lat: int,
    default_latent_frames: int = NUM_LATENT_FRAMES,
    override_latent_frames: int | None = None,
) -> int:
    """Resolve per-shot latent frame count as a positive multiple of causal block size `n_lat`."""
    raw = override_latent_frames if override_latent_frames is not None else shot.get("num_latent_frames")
    val = int(raw) if raw is not None else int(default_latent_frames)
    if val < n_lat:
        val = n_lat
    rem = val % n_lat
    if rem:
        val = val + (n_lat - rem)
    return val


def run_multishot_sequence(
    pipeline: InferencePipeline,
    shots: list[dict[str, Any]],
    routing_mode: str,
    use_reference: bool,
    seed: int,
    max_carry_chain: int = 1,
    trim_reference_hold: bool = False,
    default_latent_frames: int = NUM_LATENT_FRAMES,
    override_latent_frames: int | None = None,
    shot_clips_dir: Path | None = None,
) -> tuple[np.ndarray, list[dict[str, Any]]]:
    n_lat = pipeline.num_frame_per_block
    overlap_pixels = 4 * (n_lat - 1) + 1
    segments: list[np.ndarray] = []
    logs: list[dict[str, Any]] = []
    actions = plan_shot_actions(shots, routing_mode, use_reference, max_carry_chain=max_carry_chain)
    carry_latents = None
    if shot_clips_dir is not None:
        shot_clips_dir.mkdir(parents=True, exist_ok=True)

    for idx, shot in enumerate(shots):
        action = actions[idx]
        shot_latents = resolve_shot_latent_frames(
            shot,
            n_lat=n_lat,
            default_latent_frames=default_latent_frames,
            override_latent_frames=override_latent_frames,
        )
        reset_pipeline_kv(pipeline)  # KV is rebuilt from start_latents every shot

        if action == "carry":
            start_latents = carry_latents
            segments[-1] = segments[-1][:-overlap_pixels]  # overlap frames are regenerated by this shot
        elif action == "anchor_reference":
            start_latents = reference_start_latents(
                pipeline, Path(shot["reference_image_abs"]), shot.get("reference_fit") or "pad"
            )
        else:
            start_latents = None

        gen = torch.Generator(device="cuda").manual_seed(seed + idx)
        noise = torch.randn(
            [1, shot_latents, 16, HEIGHT // 8, WIDTH // 8],
            generator=gen, device="cuda", dtype=torch.bfloat16,
        )
        t0 = time.time()
        video, latents = pipeline.inference(
            noise=noise, text_prompts=[shot["prompt_en"]], return_latents=True, start_latents=start_latents
        )
        elapsed = round(time.time() - t0, 2)

        frames = video[0].permute(0, 2, 3, 1).float().cpu().numpy()
        if action == "anchor_reference" and trim_reference_hold:
            frames = frames[overlap_pixels:]
        segments.append(frames)
        if shot_clips_dir is not None:
            clip_path = shot_clips_dir / f"shot_{shot.get('shot_id', idx + 1):02d}.mp4"
            export_to_video(frames, str(clip_path), fps=FPS)

        # Only VAE-encode carry_latents when the next shot actually performs 'carry'.
        next_needs_carry = (idx + 1 < len(actions)) and (actions[idx + 1] == "carry")
        if next_needs_carry:
            last_frame = video[:, -overlap_pixels : -(overlap_pixels - 1)] * 2.0 - 1.0  # [1,1,3,H,W]
            start_frame = encode_vae_frames(
                pipeline.vae, last_frame.transpose(2, 1).to(torch.bfloat16)
            ).transpose(2, 1).to(torch.bfloat16)
            carry_latents = torch.cat([start_frame, latents[:, -(n_lat - 1):]], dim=1)
        else:
            carry_latents = None

        # Explicitly release per-shot GPU tensors to keep VRAM flat across long multi-shot sequences.
        del video, latents, noise, start_latents

        logs.append({
            "shot_id": shot.get("shot_id", idx + 1),
            "transition_type": shot.get("transition_type"),
            "kv_cache_policy": shot.get("kv_cache_policy"),
            "action": action,
            "num_latent_frames": shot_latents,
            "reference_image": shot.get("reference_image") if action == "anchor_reference" else None,
            "reference_fit": (shot.get("reference_fit") or "pad") if action == "anchor_reference" else None,
            "elapsed_sec": elapsed,
        })
        print(
            f"  [{routing_mode}|ref={use_reference}] shot {idx+1}/{len(shots)} "
            f"latents={shot_latents} action={action} time={elapsed}s",
            flush=True,
        )

    carry_latents = None
    reset_pipeline_kv(pipeline)
    for log, seg in zip(logs, segments):
        log["frames_kept"] = int(seg.shape[0])
    return np.concatenate(segments, axis=0), logs


def resolve_reference_image(ref: str, manifest_path: Path, ref_root: Path | None = None) -> Path:
    """Resolve a manifest's reference_image path across local HeritageFlow and remote GPU workers."""
    p = Path(ref).expanduser()
    if p.is_absolute() and p.exists():
        return p.resolve()
    candidates: list[Path] = []
    if ref_root is not None:
        candidates.append(ref_root / ref)
    candidates.extend([
        manifest_path.parent.parent / "data" / "reference_images" / ref,
        manifest_path.parent.parent.parent / "data" / "reference_images" / ref,
        manifest_path.parent.parent / "reference_images" / ref,
        manifest_path.parent / ref,
    ])
    for cand in candidates:
        if cand.exists():
            return cand.resolve()
    raise FileNotFoundError(
        f"reference image '{ref}' not found; searched: {[str(c) for c in candidates]}"
    )


def load_shots(
    manifest_path: Path,
    ablation_path: Path | None,
    ref_root: Path | None = None,
    require_ref_exists: bool = True,
) -> tuple[list[dict], list[dict], list[dict]]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    ablation = json.loads(ablation_path.read_text(encoding="utf-8")) if ablation_path and ablation_path.exists() else None
    sanitize_log: list[dict] = []

    def clean(tag: str, sid: Any, text: str) -> str:
        out, removed = strip_negations(text)
        if removed:
            sanitize_log.append({"set": tag, "shot_id": sid, "removed": removed})
        return out

    no_rag = []
    if ablation is not None:
        raw_no_rag = (
            ablation.get("no_rag", {}).get("shots")
            or ablation.get("no_rag", {}).get("parsed", {}).get("shots")
            or []
        )
        for i, s in enumerate(raw_no_rag):
            sid = s.get("shot_id", i + 1)
            raw_p = s.get("shot_prompt_en") or f"{s.get('prompt_en', '')} {s.get('motion_en', '')}".strip()
            no_rag.append({
                "shot_id": sid,
                "prompt_en": clean("no_rag", sid, raw_p),
                "transition_type": "start" if i == 0 else "hard_cut",
                "kv_cache_policy": "init_from_anchor" if i == 0 else "reset_kv_cache",
                "num_latent_frames": s.get("num_latent_frames"),
            })

    rag = []
    for s in manifest["shots"]:
        ref = s.get("reference_image")
        ref_abs: str | None = None
        if ref:
            try:
                ref_abs = str(resolve_reference_image(ref, manifest_path, ref_root=ref_root))
            except FileNotFoundError:
                if require_ref_exists:
                    raise
        rag.append({
            "shot_id": s["shot_id"],
            "prompt_en": clean("rag", s["shot_id"], s["shot_prompt_en"]),
            "transition_type": s["transition_type"],
            "kv_cache_policy": s["kv_cache_policy"],
            "num_latent_frames": s.get("num_latent_frames"),
            "reference_image": ref,
            "reference_image_abs": ref_abs,
            "reference_fit": s.get("reference_fit"),
        })
    return no_rag, rag, sanitize_log


RUNS = {
    "01_baseline_no_rag": ("no_rag", "independent", False),
    "02_rag_ref_no_routing": ("rag", "naive_continuous", True),
    "03_rag_routed_no_ref": ("rag", "kv_routed", False),
    "04_ours_rag_routed_ref": ("rag", "kv_routed", True),
}


def main() -> None:
    parser = argparse.ArgumentParser(description="CausVid multi-shot comparison engine (V3)")
    parser.add_argument("--manifest", required=True, help="Compiled CausVid manifest (causvid_multishot_v2)")
    parser.add_argument(
        "--plan-comparison-json",
        "--ablation-json",
        dest="plan_comparison_json",
        default=None,
        help="Plan comparison JSON containing No-RAG baseline shots (required only for 01_baseline_no_rag)",
    )
    parser.add_argument("--ref-root", default=None, help="Optional root directory containing <artifact_id>/<image> reference images")
    parser.add_argument("--config-path", default="configs/wan_causal_dmd.yaml")
    parser.add_argument("--checkpoint-folder", default="checkpoints/causvid_1.3b/autoregressive_checkpoint")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--runs", nargs="+", default=list(RUNS), choices=list(RUNS))
    parser.add_argument("--max-carry-chain", type=int, default=1,
                        help="Max consecutive continuous carries before forcing a reset (limits exposure drift)")
    parser.add_argument("--shot-latent-frames", type=int, default=None,
                        help="Optional global override for per-shot latent frames (multiple of 3, default from manifest or 21)")
    parser.add_argument("--trim-reference-hold", action="store_true",
                        help="Drop the 9 static reference frames at the start of anchored shots")
    parser.add_argument("--save-shot-clips", action="store_true",
                        help="Also export per-shot clip MP4 files under <output-dir>/<run_name>_shots/ for long-video editing")
    args = parser.parse_args()

    torch.set_grad_enabled(False)
    manifest_path = Path(args.manifest).resolve()
    comparison_path = Path(args.plan_comparison_json) if args.plan_comparison_json else None
    ref_root = Path(args.ref_root).expanduser().resolve() if args.ref_root else None
    needs_ref = any(RUNS[r][2] for r in args.runs)
    no_rag_shots, rag_shots, sanitize_log = load_shots(
        manifest_path, comparison_path, ref_root=ref_root, require_ref_exists=needs_ref
    )
    if "01_baseline_no_rag" in args.runs and not no_rag_shots:
        raise ValueError("01_baseline_no_rag requires --plan-comparison-json pointing to a valid *_plan_comparison.json.")
    shot_sets = {"no_rag": no_rag_shots, "rag": rag_shots}

    print("Loading CausVid InferencePipeline once...", flush=True)
    config = OmegaConf.load(args.config_path)
    pipeline = InferencePipeline(config, device="cuda")
    pipeline.to(device="cuda", dtype=torch.bfloat16)
    state_dict = torch.load(os.path.join(args.checkpoint_folder, "model.pt"), map_location="cpu")["generator"]
    pipeline.generator.load_state_dict(state_dict, strict=True)

    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    summary: dict[str, Any] = {
        "engine_version": "v3",
        "manifest": str(manifest_path),
        "seed": args.seed,
        "max_carry_chain": args.max_carry_chain,
        "shot_latent_frames_override": args.shot_latent_frames,
        "prompts": {k: [{"shot_id": s["shot_id"], "prompt_en": s["prompt_en"]} for s in v]
                    for k, v in shot_sets.items()},
        "negation_clauses_removed": sanitize_log,
        "runs": {},
    }

    for run_name in args.runs:
        set_name, mode, use_ref = RUNS[run_name]
        print(f"\n=== {run_name} (prompts={set_name}, mode={mode}, ref={use_ref}) ===", flush=True)
        clips_dir = (out_dir / f"{run_name}_shots") if args.save_shot_clips else None
        video_np, logs = run_multishot_sequence(
            pipeline,
            shot_sets[set_name],
            mode,
            use_ref,
            args.seed,
            max_carry_chain=args.max_carry_chain,
            trim_reference_hold=args.trim_reference_hold,
            override_latent_frames=args.shot_latent_frames,
            shot_clips_dir=clips_dir,
        )
        out_mp4 = out_dir / f"{run_name}.mp4"
        export_to_video(video_np, str(out_mp4), fps=FPS)
        summary["runs"][run_name] = {
            "prompts": set_name, "routing_mode": mode, "use_reference": use_ref,
            "video_path": str(out_mp4), "total_frames": int(video_np.shape[0]),
            "duration_sec": round(video_np.shape[0] / FPS, 2), "shots": logs,
        }
        print(f"Saved {out_mp4} ({video_np.shape[0]} frames, {video_np.shape[0]/FPS:.1f}s)", flush=True)
        (out_dir / "comparison_report.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    print(f"\nDONE. Report: {out_dir / 'comparison_report.json'}", flush=True)


if __name__ == "__main__":
    main()
