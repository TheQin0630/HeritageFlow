"""Stage only reference crops, prompts and worker code on the lab GPU host."""
import json
import shutil
import subprocess
import uuid

from PIL import Image, ImageOps

from src.engine.wan_adapter import digest
from src.paths import ENGINE_DIR, ENGINE_SCRIPT_PATH, ROOT, VIDEOS_DIR

HOST = "lab-3090-6"
OPTIONS = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=12", "-o", "ServerAliveInterval=30"]


def stage(plan, engine, folder):
    if engine not in ("wan", "vace", "causvid", "seedance", "gemini"):
        raise ValueError("Unknown GPU engine")
    cloud_engine = engine in ("seedance", "gemini")
    folder.mkdir(parents=True, exist_ok=False)
    source = Image.open(ROOT / plan["source"]["rel_path"]).convert("RGB")
    if cloud_engine:
        ImageOps.contain(source, (1920, 1080)).save(folder / "artifact.jpg", quality=96)
    elif engine == "vace":
        ImageOps.pad(source, (832, 480), color=(15, 14, 13)).save(folder / "artifact.jpg", quality=96)
    img_cache = {str(plan["source"]["rel_path"]): source}
    jobs = []
    for i, shot in enumerate(plan["shots"], 1):
        path = folder / f"shot_{i:02d}"
        path.mkdir()
        shot_rel = str(shot.get("image_rel_path") or plan["source"]["rel_path"])
        if shot_rel not in img_cache:
            img_cache[shot_rel] = Image.open(ROOT / shot_rel).convert("RGB")
        shot_src = img_cache[shot_rel]
        ref_w = float(shot.get("image_width") or plan["canvas_width"] or shot_src.width)
        factor = shot_src.width / max(1.0, ref_w)
        x, y, w = [v * factor for v in shot["start"]]
        h = w * 9 / 16
        is_ultrawide = bool(
            shot.get("is_ultrawide_scroll")
            or (shot_src.width / max(1.0, float(shot_src.height)) > 2.2)
        )
        full = (
            shot["scale"] == "full"
            or shot["role"] in ("reveal", "intro_reveal", "closing_elevation")
        ) and not is_ultrawide
        box = (0, 0, shot_src.width, shot_src.height) if full else (
            max(0, round(x-w/2)), max(0, round(y-h/2)),
            min(shot_src.width, round(x+w/2)), min(shot_src.height, round(y+h/2)),
        )
        size = (832, 480) if engine in ("causvid", "vace") else (832, 448)
        if cloud_engine:
            size = (1280, 720)
        image = ImageOps.pad(shot_src.crop(box), size, color=(15, 14, 13))
        image.save(path / "input.jpg", quality=96)
        motion = shot["motion"].replace("_", " ")
        prompt = (f"Museum documentary, {shot['scale'].replace('_', ' ')}. "
                  f"Slow camera {motion}. Preserve the exact artifact, decoration, texture "
                  "and framing of the reference. Stable light, continuous subtle motion.")
        job = dict(shot_id=i, crop=list(box), fit="pad", size=list(size), sha256=digest(path / "input.jpg"),
                   source_image_rel_path=shot_rel, resolved_region_id=shot.get("resolved_region_id"),
                   evidence_relation=shot.get("evidence_relation", "same_artifact_visible"),
                   reference_image=f"{path.name}/input.jpg", seed=42)
        if cloud_engine:
            refs = [job["reference_image"]]
            if not full:
                refs.append("artifact.jpg")
            facts = "；".join(shot.get("evidence_facts") or [])
            context = "图2仅用于核对同一件文物的整体结构。" if not full else ""
            job.pop("seed")
            min_sec = 3 if engine == "gemini" else 4
            job.update(references=refs, duration=max(min_sec, min(15, round(shot.get("seconds", 5)))),
                       resolution="720p", prompt=(
                           f"按图1的构图拍摄{plan.get('name', '这件文物')}。{context}"
                           f"本镜讲解重点（不生成文字）：{shot.get('line', '')}。参考事实：{facts}。"
                           "保留可见部件的连接、纹饰和细节，文物静止，禁止增加部件或字幕。 " + prompt))
        elif engine == "wan":
            wan_prompt = (
                f"Museum documentary, {shot['scale'].replace('_', ' ')}. "
                f"Slow {motion}, motorized slider shot, perfectly steady linear camera movement, "
                "tripod-mounted. Preserve the exact artifact, decoration, texture "
                "and framing of the reference. Stable light, continuous subtle motion."
            )
            job.update(
                prompt=wan_prompt,
                negative=(
                    "text, subtitles, watermark, distortion, flicker, morphing, "
                    "handheld, camera shake, jitter, wobble"
                ),
                frames=121,
                steps=30,
                guide_scale=5.0,
                shift=5.0,
                max_area=399360,
            )
            (path / "job.json").write_text(json.dumps(job))
        elif engine == "vace":
            refs = [job["reference_image"]] if full else [job["reference_image"], "artifact.jpg"]
            job.update(
                prompt=prompt,
                reference_images=refs,
                frames=49,
                steps=30,
                guide_scale=5.0,
                shift=16.0,
            )
            (path / "job.json").write_text(json.dumps(job))
        else:
            job.update(shot_prompt_en=prompt, reference_fit="pad", num_latent_frames=21,
                       transition_type="cut", kv_cache_policy="reanchor_reference")
        jobs.append(job)
    if not cloud_engine:
        worker_src = (
            ENGINE_DIR / "wan_adapter.py"
            if engine == "wan"
            else (ENGINE_DIR / "vace_adapter.py" if engine == "vace" else ENGINE_SCRIPT_PATH)
        )
        shutil.copyfile(worker_src, folder / "worker.py")
    manifest = dict(engine=engine, shots=jobs)
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2))
    return manifest


# All shell arguments below are internal constants or a generated UUID, never user text.
WORKER = r"""
set -eu
job="$HOME/$1"
cd "$job"
mkdir clips
gpu=$(nvidia-smi --query-gpu=index,memory.free,utilization.gpu --format=csv,noheader,nounits |
      awk -F, '$2+0>23000 && $3+0==0 {print $1;exit}')
if [ -z "$gpu" ]; then echo "暂无空闲 3090，请稍后重试"; exit 2; fi
exec 9>"$HOME/.hf-film-gpu-$gpu.lock"
flock -n 9 || { echo "GPU 正忙，请稍后重试"; exit 2; }
export CUDA_VISIBLE_DEVICES="$gpu" OMP_NUM_THREADS=6 HF_HUB_OFFLINE=1
echo "GPU $gpu / $2"
if [ "$2" = wan ]; then
  cd "$HOME/projects/hf_wan22"
  export PYTHONPATH="$PWD/Wan2.2-main"
  venv/bin/python -u "$job/worker.py" --weights weights --batch
  for shot in "$job"/shot_*; do
    cp "$shot/output.mp4" "$job/clips/$(basename "$shot").mp4"
    cp "$shot/result.json" "$job/clips/$(basename "$shot").json"
  done
elif [ "$2" = vace ]; then
  export PYTHONPATH="$HOME/projects/hf_wan21_vace/Wan2.1-main"
  "$HOME/projects/hf_wan22/venv/bin/python" -u "$job/worker.py" --weights "$HOME/projects/hf_wan21_vace/weights" --job-dir "$job"
  for shot in "$job"/shot_*; do
    cp "$shot/output.mp4" "$job/clips/$(basename "$shot").mp4"
    cp "$shot/result.json" "$job/clips/$(basename "$shot").json"
  done
else
  cd "$HOME/projects/CausVid"
  export PYTHONPATH="$PWD"
  "$HOME/.conda/envs/causvid/bin/python" -u "$job/worker.py" --manifest "$job/manifest.json" \
    --ref-root "$job" --output-dir "$job/results" --seed 42 --runs 04_ours_rag_routed_ref --save-shot-clips
  cp "$job/results/comparison_report.json" "$job/clips/"
  cp "$job"/results/04_ours_rag_routed_ref_shots/*.mp4 "$job/clips/"
fi
"""


def generate_clips(plan, engine):
    key = "hf_" + uuid.uuid4().hex
    folder = VIDEOS_DIR / key
    remote = "projects/" + key
    plan["generation"] = stage(plan, engine, folder)
    (folder / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2))
    print(f"{engine}: 上传 {len(plan['shots'])} 镜参考图与提示词 / {key}", flush=True)
    ssh = ["ssh", *OPTIONS, HOST]
    scp = ["scp", *OPTIONS, "-r"]
    subprocess.run([*ssh, "mkdir", remote], check=True)
    inputs = [folder / "worker.py", folder / "manifest.json", *sorted(folder.glob("shot_*"))]
    if (folder / "artifact.jpg").is_file():
        inputs.append(folder / "artifact.jpg")
    subprocess.run([*scp, *inputs, f"{HOST}:{remote}/"], check=True)
    subprocess.run([*ssh, "bash", "-s", "--", remote, engine], input=WORKER, text=True, check=True)
    subprocess.run([*scp, f"{HOST}:{remote}/clips", folder], check=True)
    print("已回收模型镜头，开始配音与合成", flush=True)
    return folder / "clips"
