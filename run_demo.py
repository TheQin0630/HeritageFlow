#!/usr/bin/env python3
"""
HeritageFlow 一键端到端运行入口（本地 RAG 编译 -> 服务器/本机 GPU 推理 -> 拉回成片与规范 README）。

常用示例：
  # 1. 最常用：按中文需求只跑完整方法 Ours（约 2 分钟）
  python3 run_demo.py --query "唐代鎏金舞马衔杯纹银壶"

  # 2. 跑完整 4 组消融对比（约 8 分钟）
  python3 run_demo.py --artifact tang_gilt_silver_ewer --mode ablation

  # 3. 任意指定多镜参考图（支持按镜号、last、none 禁用，及 :pad / :crop 模式）
  python3 run_demo.py --artifact tang_sancai_camel_musicians \
    --shot-ref 1=/path/to/camel_full.jpg:pad \
    --shot-ref 3=/path/to/camel_macro.jpg:crop \
    --shot-ref last=/path/to/camel_side.jpg:crop

  # 4. 生成更长、镜头更多的多幕视频（如 6~8 镜，约 30~40 秒）
  python3 run_demo.py --query "请为唐三彩载乐骆驼俑生成6镜头丝路纪录片" --num-shots 6 --save-shot-clips

  # 5. 换新服务器 / 升级设备后切换配置，或直接在本机 GPU 上运行
  python3 run_demo.py --artifact tang_gilt_silver_ewer --server my_a100_server
  python3 run_demo.py --artifact tang_gilt_silver_ewer --local --gpu 0

  # 6. 只做编译和命令预览，不实际占用 GPU
  python3 run_demo.py --query "鎏金舞马衔杯纹银壶" --dry-run
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from src.kb.retriever import ArtifactHybridRetriever
from src.paths import (
    ARTIFACTS_DIR,
    CONTACT_SHEET_SCRIPT_PATH,
    ENGINE_SCRIPT_PATH,
    PLAN_COMPARISONS_DIR,
    REFERENCE_IMAGES_DIR,
    SERVERS_CONFIG_PATH as DEFAULT_SERVERS_CONFIG,
    SHOT_SPECS_DIR,
    default_video_output_base,
)
from src.planner.planner import (
    DEFAULT_SHOT_LATENT_FRAMES,
    export_causvid_bundle,
    generate_plan,
    has_valid_llm_key,
    run_plan_comparison,
)

MODE_TO_RUNS: dict[str, list[str]] = {
    "ours": ["04_ours_rag_routed_ref"],
    "ablation": [
        "01_baseline_no_rag",
        "02_rag_ref_no_routing",
        "03_rag_routed_no_ref",
        "04_ours_rag_routed_ref",
    ],
    "no_ref": ["03_rag_routed_no_ref"],
    "no_routing": ["02_rag_ref_no_routing"],
    "no_rag": ["01_baseline_no_rag"],
}

RUN_DESC_ZH: dict[str, tuple[str, str]] = {
    "01_baseline_no_rag": ("No-RAG 提示词 + 独立重置", "验证无外部文物知识约束时的材质与器型幻觉"),
    "02_rag_ref_no_routing": ("RAG 正向提示词 + 首帧参考图 + 全程强连", "验证跨时空切场不重置 KV-Cache 导致的残影粘连"),
    "03_rag_routed_no_ref": ("RAG 正向提示词 + KV 路由（无参考图）", "验证纯文本条件下对复杂器型轮廓与细节的约束局限"),
    "04_ours_rag_routed_ref": ("RAG 正向提示词 + KV 路由 + 真品图多镜重锚定", "完整方法（Ours）：语义、跨镜隔离与多镜器型保真协同验证"),
}


def scp_path(remote_path: str) -> str:
    """OpenSSH macOS 默认走 SFTP 协议，'host:~/...' 可能不展开波浪号；相对家目录路径更稳妥。"""
    return remote_path[2:] if remote_path.startswith("~/") else remote_path


def shell_quote_path(path_str: str) -> str:
    """Safely quote a shell path while preserving leading `~/` expansion for remote/local shells."""
    if path_str == "~":
        return "~"
    if path_str.startswith("~/"):
        return "~/" + shlex.quote(path_str[2:])
    return shlex.quote(path_str)


def run_cmd(cmd: list[str], dry_run: bool = False, capture: bool = False) -> str:
    printable = " ".join(shlex.quote(c) for c in cmd)
    if dry_run:
        print(f"[DRY-RUN] {printable}")
        return ""
    print(f"[RUN] {printable}", flush=True)
    if capture:
        res = subprocess.run(cmd, check=True, text=True, capture_output=True)
        return res.stdout.strip()
    subprocess.run(cmd, check=True)
    return ""


def load_server_profile(args: argparse.Namespace) -> dict[str, Any]:
    cfg_path = Path(args.servers_config)
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    profile_name = args.server or cfg["default_server"]
    if args.local:
        profile_name = "local_gpu"
    if profile_name not in cfg["servers"]:
        available = ", ".join(cfg["servers"].keys())
        raise SystemExit(f"未找到服务器配置 '{profile_name}'，可用配置：{available}")
    profile = dict(cfg["servers"][profile_name])
    profile["profile_name"] = profile_name

    # CLI 显式参数优先覆盖配置文件
    if args.local:
        profile["mode"] = "local"
    if args.ssh_host:
        profile["mode"] = "ssh"
        profile["ssh_host"] = args.ssh_host
    if args.ssh_port is not None:
        profile["ssh_port"] = args.ssh_port
    if args.gpu:
        profile["gpu"] = args.gpu
    if args.python_bin:
        profile["python_bin"] = args.python_bin
    if args.causvid_dir:
        profile["causvid_dir"] = args.causvid_dir
    if args.remote_work_dir:
        profile["work_dir"] = args.remote_work_dir
    return profile


def detect_best_gpu(profile: dict[str, Any], dry_run: bool) -> str:
    gpu_req = str(profile.get("gpu", "auto"))
    if gpu_req != "auto":
        return gpu_req
    if dry_run:
        return "auto(运行时按显存占用最低自动选择)"
    smi_cmd = "nvidia-smi --query-gpu=index,memory.used --format=csv,noheader,nounits"
    if profile["mode"] == "ssh":
        out = run_cmd(
            ["ssh", "-o", "BatchMode=yes", "-p", str(profile["ssh_port"]), profile["ssh_host"], smi_cmd],
            capture=True,
        )
    else:
        out = run_cmd(["bash", "-lc", smi_cmd], capture=True)
    candidates: list[tuple[int, str]] = []
    for line in out.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) == 2 and parts[1].isdigit():
            candidates.append((int(parts[1]), parts[0]))
    if not candidates:
        return "0"
    candidates.sort()
    chosen_mem, chosen_idx = candidates[0]
    print(f"[GPU] 自动选择显存最空闲显卡：GPU {chosen_idx}（当前已用 {chosen_mem} MiB）", flush=True)
    return chosen_idx


def resolve_query(args: argparse.Namespace) -> str:
    if args.query:
        return args.query
    if args.artifact:
        artifact_path = ARTIFACTS_DIR / f"{args.artifact}.json"
        if not artifact_path.exists():
            raise SystemExit(f"未找到文物档案：{artifact_path}（可用 --list-artifacts 查看全部 ID）")
        rec = json.loads(artifact_path.read_text(encoding="utf-8"))
        m = rec["metadata"]
        return f"请为{m['dynasty']}{m['name_zh']}设计多镜头历史叙事视频规划"
    raise SystemExit("请至少提供 --query \"中文需求\" 或 --artifact <artifact_id>。")


def _infer_default_fit_for_manifest_shot(shot: dict[str, Any], idx: int, total: int) -> str:
    scale = str(shot.get("shot_scale") or "").lower()
    role = str(shot.get("shot_role") or "").lower()
    if scale in {"macro", "close", "close_up", "closeup"}:
        return "crop"
    if scale in {"wide", "medium", "full"}:
        return "pad"
    if any(k in role for k in ("macro", "detail", "relief", "craft")) or (idx == total - 1 and idx >= 2):
        return "crop"
    return "pad"


def _resolve_shot_selector(selector: str, total_shots: int) -> int:
    """Resolve 1-based shot_id, 'first', 'last', or negative index into 0-based list index."""
    sel = selector.strip().lower()
    if total_shots <= 0:
        raise SystemExit("当前分镜列表为空，无法绑定参考图。")
    if sel == "first":
        return 0
    if sel == "last":
        return total_shots - 1
    try:
        num = int(sel)
    except ValueError as exc:
        raise SystemExit(
            f"无效的镜号选择器 '{selector}'（应为 1..{total_shots}、first、last 或负数索引如 -1）。"
        ) from exc
    if num == 0:
        raise SystemExit("镜号从 1 开始编号（不能为 0），请使用 1 表示第 1 镜或 last 表示最后一镜。")
    idx = (num - 1) if num > 0 else (total_shots + num)
    if not (0 <= idx < total_shots):
        raise SystemExit(f"镜号 '{selector}' 超出当前总镜数范围（当前共 {total_shots} 镜，合法范围 1..{total_shots}）。")
    return idx


def _parse_ref_value(raw_val: str) -> tuple[str | None, str | None]:
    """Parse '<path>[:pad|crop]' or 'none' into (path_or_none, fit_or_none)."""
    val = raw_val.strip()
    if not val or val.lower() in {"none", "null", "off", "false"}:
        return None, None
    fit: str | None = None
    lower = val.lower()
    if lower.endswith(":pad"):
        val, fit = val[:-4].strip(), "pad"
    elif lower.endswith(":crop"):
        val, fit = val[:-5].strip(), "crop"
    if not val or val.lower() in {"none", "null", "off", "false"}:
        return None, None
    return val, fit


def parse_shot_ref_overrides(
    total_shots: int,
    shot_refs_cli: list[str] | None = None,
    shot_refs_json: str | None = None,
    ref_image: str | None = None,
    ref_fit: str = "pad",
    return_ref_image: str | None = None,
    return_ref_fit: str = "crop",
) -> dict[int, tuple[str | None, str | None]]:
    """Merge JSON, legacy intro/return flags, and repeatable `--shot-ref` overrides into {shot_idx: (path|None, fit|None)}."""
    overrides: dict[int, tuple[str | None, str | None]] = {}

    # 1. Batch JSON mapping (lowest precedence)
    if shot_refs_json:
        cfg_path = Path(shot_refs_json).expanduser().resolve()
        if not cfg_path.exists():
            raise SystemExit(f"--shot-refs-json 文件不存在：{cfg_path}")
        raw_map = json.loads(cfg_path.read_text(encoding="utf-8"))
        if not isinstance(raw_map, dict):
            raise SystemExit(f"--shot-refs-json 内容必须为 JSON 对象（镜号 -> 路径或 {{image, fit}}）：{cfg_path}")
        for key, item in raw_map.items():
            idx = _resolve_shot_selector(str(key), total_shots)
            if item is None:
                overrides[idx] = (None, None)
            elif isinstance(item, str):
                overrides[idx] = _parse_ref_value(item)
            elif isinstance(item, dict):
                img = item.get("image") or item.get("reference_image") or item.get("path")
                fit = item.get("fit") or item.get("reference_fit")
                if fit is not None and fit not in {"pad", "crop"}:
                    raise SystemExit(f"--shot-refs-json 镜号 '{key}' 的 fit 必须为 pad 或 crop，收到：{fit}")
                if img is None or str(img).strip().lower() in {"", "none", "null", "off", "false"}:
                    overrides[idx] = (None, None)
                else:
                    overrides[idx] = (str(img).strip(), fit)
            else:
                raise SystemExit(f"--shot-refs-json 镜号 '{key}' 的值格式不支持：{item!r}")

    # 2. Backward-compatible --ref-image (Shot 1) and --return-ref-image (last shot)
    if ref_image and total_shots >= 1:
        overrides[0] = (ref_image, ref_fit)
    if return_ref_image and total_shots >= 2:
        overrides[total_shots - 1] = (return_ref_image, return_ref_fit)

    # 3. Repeatable --shot-ref <selector>=<path|none>[:pad|crop] (highest precedence)
    for spec in shot_refs_cli or []:
        if "=" not in spec:
            raise SystemExit(
                f"无效的 --shot-ref 参数 '{spec}'，格式应为 <镜号>=<图片路径|none>[:pad|crop]，"
                "例如：--shot-ref 3=/path/to/macro.jpg:crop 或 --shot-ref last=none"
            )
        selector, raw_val = spec.split("=", 1)
        idx = _resolve_shot_selector(selector, total_shots)
        overrides[idx] = _parse_ref_value(raw_val)

    return overrides


def prepare_run_manifest(
    base_manifest_path: Path,
    stage_dir: Path,
    artifact_id: str,
    ref_image: str | None = None,
    ref_fit: str = "pad",
    return_ref_image: str | None = None,
    return_ref_fit: str = "crop",
    shot_refs_cli: list[str] | None = None,
    shot_refs_json: str | None = None,
) -> tuple[Path, dict[str, Any], list[tuple[Path, str]]]:
    """Prepare manifest and reference image (src_path, rel_path_under_ref_root) pairs without mutating tracked files."""
    manifest = json.loads(base_manifest_path.read_text(encoding="utf-8"))
    shots = manifest.get("shots") or []
    extra_files: dict[str, Path] = {}
    changed = False

    def register_override(src_str: str, shot_id: int) -> str:
        src = Path(src_str).expanduser().resolve()
        if not src.exists():
            raise SystemExit(f"Shot {shot_id} 参考图不存在：{src}")
        dest_name = f"override_shot{shot_id}_{src.name}"
        rel = f"{artifact_id}/{dest_name}"
        extra_files[rel] = src
        return rel

    overrides = parse_shot_ref_overrides(
        total_shots=len(shots),
        shot_refs_cli=shot_refs_cli,
        shot_refs_json=shot_refs_json,
        ref_image=ref_image,
        ref_fit=ref_fit,
        return_ref_image=return_ref_image,
        return_ref_fit=return_ref_fit,
    )

    total = len(shots)
    for idx, (img_path, fit_opt) in sorted(overrides.items()):
        shot = shots[idx]
        shot_id = shot.get("shot_id", idx + 1)
        if img_path is None:
            shot["reference_image"] = None
            shot["reference_fit"] = None
            shot["reference_anchor_required"] = False
            if shot.get("kv_cache_policy") == "init_from_reference":
                shot["kv_cache_policy"] = "init_from_anchor"
            elif shot.get("kv_cache_policy") == "reanchor_reference":
                shot["kv_cache_policy"] = "reset_kv_cache"
            shot["routing_reason"] = "reference image explicitly disabled via CLI"
        else:
            shot["reference_image"] = register_override(img_path, shot_id)
            shot["reference_fit"] = fit_opt or _infer_default_fit_for_manifest_shot(shot, idx, total)
            shot["reference_anchor_required"] = True
            shot["kv_cache_policy"] = "init_from_reference" if idx == 0 else "reanchor_reference"
            shot["routing_reason"] = (
                "first shot anchored on CLI reference image"
                if idx == 0
                else f"shot {shot_id} re-anchored on CLI reference image"
            )
        changed = True

    if changed:
        stage_dir.mkdir(parents=True, exist_ok=True)
        active_manifest_path = stage_dir / base_manifest_path.name
        active_manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        active_manifest_path = base_manifest_path

    ref_files: list[tuple[Path, str]] = []
    seen_rels: set[str] = set()
    for shot in shots:
        rel = shot.get("reference_image")
        if not rel or rel in seen_rels:
            continue
        if rel in extra_files:
            cand = extra_files[rel]
            norm_rel = rel
        else:
            p = Path(rel).expanduser()
            if p.is_absolute():
                cand = p.resolve()
                norm_rel = f"{artifact_id}/{cand.name}"
                shot["reference_image"] = norm_rel
                changed = True
            else:
                cand = (REFERENCE_IMAGES_DIR / rel).resolve()
                norm_rel = rel
        if cand.exists():
            ref_files.append((cand, norm_rel))
            seen_rels.add(norm_rel)

    if changed and active_manifest_path == base_manifest_path:
        stage_dir.mkdir(parents=True, exist_ok=True)
        active_manifest_path = stage_dir / base_manifest_path.name
        active_manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    return active_manifest_path, manifest, ref_files


def generate_experiment_readme(
    out_dir: Path,
    manifest: dict[str, Any],
    report: dict[str, Any],
    profile: dict[str, Any],
    gpu_id: str,
    user_query: str,
) -> Path:
    """按 .agents/rules/video-experiment-reporting.md 规范自动生成实验输入输出 README.md。"""
    today = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    latent_set = sorted({s.get("num_latent_frames", DEFAULT_SHOT_LATENT_FRAMES) for s in manifest["shots"]})
    latent_desc = (
        f"单镜默认 `{latent_set[0]}` 潜帧（`{4 * (latent_set[0] - 1) + 1}` 像素帧 ≈ `{(4 * (latent_set[0] - 1) + 1) / 16:.2f}s`）"
        if len(latent_set) == 1
        else f"多镜可变潜帧（`{latent_set}` 潜帧，详见逐镜明细）"
    )
    lines: list[str] = [
        f"# {manifest['artifact_name_zh']}（`{manifest['artifact_id']}`）CausVid 测试实验说明（{today}）",
        "",
        "## 一、共享不变控制条件",
        f"- **用户触发输入（Query）**：`{user_query}`",
        f"- **执行环境**：`{profile['profile_name']}`（模式：`{profile['mode']}`，GPU：`{gpu_id}`）",
        f"- **生成底座**：`CausVid`（`Wan2.1-T2V-1.3B`，4 步 DMD 自回归蒸馏推理，`num_frame_per_block = 3` 潜帧 = 9 像素帧）",
        f"- **分辨率与帧率**：`832 × 480`、`16 fps`、共 `{len(manifest['shots'])}` 镜，{latent_desc}",
        f"- **随机种子与长链上限**：`seed = {report.get('seed')}`（逐镜递增 `+shot_idx`），`max_carry_chain = {report.get('max_carry_chain')}`",
        "- **反向提示词（Negative Prompt）**：无（CausVid 4 步 DMD 不走 CFG 分支，编译期已自动剥离正向否定词）",
        "",
        "## 二、各实验组核心输入差异总表",
        "",
        "| 实验组 | 文本提示词来源 | 图片参考（I2V `start_latents`） | 跨镜头控制方法 | 说明与验证目标 |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]
    for run_name, info in report.get("runs", {}).items():
        desc, goal = RUN_DESC_ZH.get(run_name, (info.get("routing_mode", ""), ""))
        ref_str = "启用（见逐镜明细）" if info.get("use_reference") else "无（纯文本生成）"
        lines.append(
            f"| `{run_name}` | `{info.get('prompts')}` | {ref_str} | `{info.get('routing_mode')}` | {desc}：{goal} |"
        )

    lines += ["", "## 三、逐镜输入明细", ""]
    for shot in manifest["shots"]:
        ref_txt = (
            f"`{shot['reference_image']}`（模式：`{shot.get('reference_fit') or 'pad'}`）"
            if shot.get("reference_image")
            else "无"
        )
        n_lat = shot.get("num_latent_frames", DEFAULT_SHOT_LATENT_FRAMES)
        lines += [
            f"- **Shot {shot['shot_id']}**（角色：`{shot['shot_role']}`，景别：`{shot.get('shot_scale') or '-'}`，潜帧：`{n_lat}`，转场：`{shot['transition_type']}`，KV 策略：`{shot['kv_cache_policy']}`）",
            f"  - **参考图**：{ref_txt}",
            f"  - **Prompt**：`{shot['shot_prompt_en']}`",
        ]

    lines += [
        "",
        "## 四、输出产物与实测耗时",
        "",
        "| 成片文件 | 抽帧总览图 | 帧数 / 时长 | 逐镜动作与耗时 |",
        "| :--- | :--- | :---: | :--- |",
    ]
    for run_name, info in report.get("runs", {}).items():
        mp4_name = f"{run_name}.mp4"
        sheet_name = f"{run_name}_sheet.jpg" if (out_dir / f"{run_name}_sheet.jpg").exists() else "-"
        shot_brief = "；".join(
            f"S{s['shot_id']}:{s['action']}({s['elapsed_sec']}s)" for s in info.get("shots", [])
        )
        lines.append(
            f"| `{mp4_name}` | `{sheet_name}` | {info['total_frames']} 帧 / `{info['duration_sec']}s` | {shot_brief} |"
        )

    readme_path = out_dir / "README.md"
    readme_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return readme_path


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="HeritageFlow 一键端到端运行入口（本地 RAG 编译 -> 远程/本机 GPU 生成 -> 拉回成片与实验说明）",
        formatter_class=argparse.RawTextHelpFormatter,
    )
    p.add_argument("--film", type=str, help="生成文物知识增强有声微纪录片（如 ewer 或任意 artifact_id），--dry-run 只查看计划")
    # 1. 输入内容
    g_in = p.add_argument_group("输入参数（二选一指定目标文物）")
    g_in.add_argument("--query", type=str, help="中文或英文自然语言需求（走 RAG 混合检索自动匹配文物）")
    g_in.add_argument("--artifact", type=str, help="直接指定文物 artifact_id（跳过手写长句，如 tang_gilt_silver_ewer）")
    g_in.add_argument(
        "--shot-ref",
        action="append",
        default=[],
        metavar="SHOT=PATH[:pad|crop]",
        help=(
            "按任意镜号挂载或禁用参考图（可重复传入多次，优先级最高）。\n"
            "支持 1-based 镜号、first、last 或负数索引；支持末尾 :pad / :crop；传 none 可禁用该镜自动参考图。\n"
            "示例：--shot-ref 1=full.jpg:pad --shot-ref 3=macro.jpg:crop --shot-ref last=detail.jpg:crop --shot-ref 4=none"
        ),
    )
    g_in.add_argument(
        "--shot-refs-json",
        type=str,
        default=None,
        help="从 JSON 文件批量指定多镜参考图映射（适合 6+ 镜长视频），如 {\"1\": {\"image\": \"a.jpg\", \"fit\": \"pad\"}, \"3\": \"b.jpg:crop\", \"6\": \"none\"}",
    )
    g_in.add_argument("--ref-image", type=str, help="快捷参数：自定义覆盖 Shot 1 首帧参考图（等价于 --shot-ref 1=<path>）")
    g_in.add_argument("--ref-fit", choices=["pad", "crop"], default="pad", help="Shot 1 参考图缩放模式（pad=保比例补边，crop=居中裁切）")
    g_in.add_argument("--return-ref-image", type=str, help="快捷参数：自定义覆盖尾镜参考图（等价于 --shot-ref last=<path>）")
    g_in.add_argument("--return-ref-fit", choices=["pad", "crop"], default="crop", help="尾镜参考图缩放模式（默认 crop）")

    # 2. 规划器与采样参数
    g_gen = p.add_argument_group("规划器与生成模式参数")
    g_gen.add_argument(
        "--planner",
        choices=["auto", "llm", "offline"],
        default="auto",
        help="分镜规划后端：\n  auto    = 传入自定义 --query 或 --num-shots 且已配好 API Key 时调 DeepSeek 动态细粒度规划；否则走固化规格\n  llm     = 强制调 DeepSeek 按本次输入意图实时生成分镜与正向 Prompt\n  offline = 强制使用离线精调规格 / 知识库模板（零 API 消耗，适合复现固定基线）",
    )
    g_gen.add_argument("--num-shots", type=int, default=None, help="期望总镜头数（如 4 / 6 / 8，用于生成更长多幕视频；需 LLM 动态规划生效）")
    g_gen.add_argument(
        "--shot-latent-frames",
        type=int,
        default=None,
        help=f"全局覆盖单镜潜帧数（需为 3 的倍数，默认按 manifest 或 {DEFAULT_SHOT_LATENT_FRAMES} 潜帧 ≈ 5.06s）",
    )
    g_gen.add_argument("--llm-model", type=str, default=None, help="指定动态规划 LLM 模型名（默认读取 .env 中的 LLM_MODEL 或 deepseek-chat）")
    g_gen.add_argument(
        "--mode",
        choices=list(MODE_TO_RUNS.keys()),
        default="ours",
        help="预设运行模式：\n  ours       = 仅跑完整方法 04_ours_rag_routed_ref（最快，约 2 分钟）\n  ablation   = 跑全套 4 组消融对比（约 8 分钟）\n  no_ref     = 仅跑 03_rag_routed_no_ref\n  no_routing = 仅跑 02_rag_ref_no_routing\n  no_rag     = 仅跑 01_baseline_no_rag",
    )
    g_gen.add_argument("--runs", nargs="+", choices=MODE_TO_RUNS["ablation"], help="高级选项：自定义指定要跑的具体实验组（覆盖 --mode）")
    g_gen.add_argument("--seed", type=int, default=42, help="基础随机种子（默认 42，逐镜递增 +shot_idx）")
    g_gen.add_argument("--max-carry-chain", type=int, default=1, help="最大连续潜变量继承次数（默认 1，抑制曝光漂移）")
    g_gen.add_argument("--trim-reference-hold", action="store_true", help="裁掉参考图锚定镜头开头 9 帧静止缓冲帧")
    g_gen.add_argument("--save-shot-clips", action="store_true", help="额外保存每镜独立 MP4 切片（适合长视频逐镜检查或二次剪辑）")

    # 3. 服务器与硬件切换（预留升级/换机）
    g_srv = p.add_argument_group("服务器与硬件配置（换服务器/升级显卡用）")
    g_srv.add_argument("--server", type=str, default=None, help="选择 configs/servers.json 中的服务器配置名（默认 server3090-6）")
    g_srv.add_argument("--servers-config", type=str, default=str(DEFAULT_SERVERS_CONFIG), help="自定义服务器配置文件路径")
    g_srv.add_argument("--local", action="store_true", help="直接在本机 GPU 上运行（不走 SSH/SCP，适合升级工作站或云主机内直跑）")
    g_srv.add_argument("--ssh-host", type=str, default=None, help="临时覆盖 SSH 地址（如 user@new-ip），无需修改配置文件")
    g_srv.add_argument("--ssh-port", type=int, default=None, help="临时覆盖 SSH 端口（默认按配置文件，通常为 22）")
    g_srv.add_argument("--gpu", type=str, default=None, help="指定 GPU 卡号（如 5），默认 auto 自动挑显存最空闲的卡")
    g_srv.add_argument("--python-bin", type=str, default=None, help="临时覆盖目标机器上的 CausVid Python 解释器路径")
    g_srv.add_argument("--causvid-dir", type=str, default=None, help="临时覆盖目标机器上的 CausVid 仓库目录")
    g_srv.add_argument("--remote-work-dir", type=str, default=None, help="临时覆盖目标机器上的任务工作目录")

    # 4. 输出与辅助工具
    g_out = p.add_argument_group("输出控制与查询辅助")
    g_out.add_argument("--run-name", type=str, default=None, help="本次实验输出目录名（默认 <artifact_id>_<mode>_<时间戳>）")
    g_out.add_argument("--output-dir", type=str, default=None, help="自定义本地输出目录路径（默认 outputs/videos/<run_name>）")
    g_out.add_argument("--skip-sheet", action="store_true", help="跳过生成每秒抽帧总览图 (*_sheet.jpg)")
    g_out.add_argument("--dry-run", action="store_true", help="仅执行本地 RAG 编译并打印完整同步/推理命令，不实际运行 GPU")
    g_out.add_argument("--list-servers", action="store_true", help="列出当前已配置的全部服务器配置并退出")
    g_out.add_argument("--list-artifacts", action="store_true", help="列出知识库中全部 12 件文物的 artifact_id 并退出")
    return p


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    if args.film:
        from src.engine.run_film import main as run_film
        defaults = parser.parse_args([])
        conflicts = [k for k, v in vars(args).items()
                     if k not in ("film", "dry_run") and v != getattr(defaults, k)]
        if conflicts:
            parser.error("实拍图模式不支持这些生成参数 " + ", ".join(conflicts))
        artifact_arg = "tang_gilt_silver_ewer" if args.film == "ewer" else args.film
        film_argv = ["--artifact", artifact_arg]
        if args.dry_run:
            film_argv.append("--plan-only")
        run_film(film_argv)
        return

    if args.list_servers:
        cfg = json.loads(Path(args.servers_config).read_text(encoding="utf-8"))
        print(f"默认服务器：{cfg['default_server']}\n")
        for name, item in cfg["servers"].items():
            host = item.get("ssh_host", "localhost")
            print(f"  - {name:24s} | mode={item['mode']:5s} | host={host} | {item.get('description', '')}")
        return

    if args.list_artifacts:
        for fp in sorted(ARTIFACTS_DIR.glob("*.json")):
            rec = json.loads(fp.read_text(encoding="utf-8"))
            m = rec["metadata"]
            has_spec = (SHOT_SPECS_DIR / f"{rec['artifact_id']}.json").exists()
            print(f"  - {rec['artifact_id']:34s} | {m['dynasty']} | {m['name_zh']} | 精调镜头规格={'是' if has_spec else '否(走通用模板)'}")
        return

    profile = load_server_profile(args)
    user_query = resolve_query(args)
    target_runs = args.runs or MODE_TO_RUNS[args.mode]

    # Step 1: 本地 RAG 检索与纯正向协议编译
    print(f"[1/4] 本地 RAG 检索与编译：{user_query}", flush=True)
    retriever = ArtifactHybridRetriever()
    pack = retriever.get_knowledge_pack(user_query, top_k=4)
    if not pack.get("primary_artifact"):
        raise SystemExit(f"[拦截] {pack.get('unmatched_reason')}")

    prefer_dynamic = (bool(args.query) or args.num_shots is not None) and args.mode != "ablation"
    default_latents = args.shot_latent_frames if args.shot_latent_frames is not None else DEFAULT_SHOT_LATENT_FRAMES
    plan = generate_plan(
        user_query,
        pack,
        planner_mode=args.planner,
        prefer_dynamic=prefer_dynamic,
        model=args.llm_model,
        num_shots=args.num_shots,
        default_latent_frames=default_latents,
    )
    print(f"      规划后端：{plan['mode']}（共 {len(plan['shots'])} 镜）", flush=True)
    artifact_id = plan["target_artifact"]["artifact_id"]

    comparison_local = PLAN_COMPARISONS_DIR / f"{artifact_id}_plan_comparison.json"
    if "01_baseline_no_rag" in target_runs:
        if not comparison_local.exists():
            if not args.dry_run and has_valid_llm_key():
                print("      未检测到 No-RAG 对比基线，自动调用统一规划器生成 plan_comparison...", flush=True)
                run_plan_comparison(user_query, pack, model=args.llm_model, num_shots=len(plan["shots"]))
            elif not args.dry_run:
                raise SystemExit(
                    f"运行 01_baseline_no_rag 需要对比基线 {comparison_local}，请先配置 API Key 并运行：\n"
                    f"  python3 -m src.planner \"{user_query}\" --compare-no-rag"
                )
        else:
            cmp_rec = json.loads(comparison_local.read_text(encoding="utf-8"))
            no_rag_count = len(cmp_rec.get("no_rag", {}).get("shots", []))
            if no_rag_count and no_rag_count != len(plan["shots"]):
                print(
                    f"[警告] No-RAG 对比基线为 {no_rag_count} 镜，但当前 RAG 规划为 {len(plan['shots'])} 镜，"
                    f"消融成片总时长将不一致（建议使用 `--planner llm` 或重新生成匹配镜头数的对比基线）。",
                    flush=True,
                )

    ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    run_name = args.run_name or f"{artifact_id}_{args.mode}_{ts}"
    out_base = default_video_output_base()
    local_out_dir = Path(args.output_dir).expanduser().resolve() if args.output_dir else (out_base / run_name)
    gpu_id = detect_best_gpu(profile, dry_run=args.dry_run)

    with tempfile.TemporaryDirectory(prefix="heritageflow_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        exported = export_causvid_bundle(plan, out_dir=tmp_path / "base")
        base_manifest_path = exported["manifest"]
        manifest_path, manifest, ref_files = prepare_run_manifest(
            base_manifest_path=base_manifest_path,
            stage_dir=tmp_path,
            artifact_id=artifact_id,
            ref_image=args.ref_image,
            ref_fit=args.ref_fit,
            return_ref_image=args.return_ref_image,
            return_ref_fit=args.return_ref_fit,
            shot_refs_cli=args.shot_ref,
            shot_refs_json=args.shot_refs_json,
        )
        for s in manifest["shots"]:
            ref_disp = f"{s['reference_image']} ({s.get('reference_fit') or 'pad'})" if s.get("reference_image") else "无"
            print(
                f"      - Shot {s['shot_id']:02d} [{s['shot_role']}|{s.get('shot_scale') or '-'}] "
                f"kv={s['kv_cache_policy']} | latents={s.get('num_latent_frames', DEFAULT_SHOT_LATENT_FRAMES)} | ref={ref_disp}",
                flush=True,
            )
        if (
            not ref_files
            and "03_rag_routed_no_ref" in target_runs
            and "04_ours_rag_routed_ref" in target_runs
        ):
            print(
                f"[警告] 文物 `{artifact_id}` 当前无真品参考图，`03_rag_routed_no_ref` 与 `04_ours_rag_routed_ref` "
                f"执行路径完全相同；建议传入 `--shot-ref 1=/path/to/img.jpg` 或在 `data/reference_images/{artifact_id}/` 补充参考图。",
                flush=True,
            )

        # Step 2: 同步代码、manifest 与参考图
        work_dir = profile["work_dir"]
        causvid_dir = profile["causvid_dir"]
        python_bin = profile["python_bin"]
        remote_out_dir = f"{work_dir}/outputs/{run_name}"
        remote_manifest = f"{work_dir}/manifests/{manifest_path.name}"
        remote_ref_root = f"{work_dir}/reference_images"
        remote_comparison = (
            f"{work_dir}/plan_comparisons/{comparison_local.name}" if comparison_local.exists() else None
        )

        ref_parent_dirs = sorted(
            {f"{work_dir}/reference_images/{artifact_id}"}
            | {f"{work_dir}/reference_images/{Path(rel).parent.as_posix()}" for _, rel in ref_files if Path(rel).parent.as_posix() != "."}
        )

        print(f"[2/4] 准备运行环境（server={profile['profile_name']}, mode={profile['mode']}, gpu={gpu_id}）", flush=True)
        if profile["mode"] == "ssh":
            ssh_base = ["ssh", "-o", "BatchMode=yes", "-p", str(profile["ssh_port"]), profile["ssh_host"]]
            scp_base = ["scp", "-o", "BatchMode=yes", "-P", str(profile["ssh_port"]), "-q"]
            run_cmd(
                ssh_base
                + [
                    "mkdir -p "
                    + " ".join(
                        shell_quote_path(p)
                        for p in [
                            f"{work_dir}/manifests",
                            f"{work_dir}/plan_comparisons",
                            *ref_parent_dirs,
                            remote_out_dir,
                        ]
                    )
                ],
                dry_run=args.dry_run,
            )
            run_cmd(
                scp_base
                + [
                    str(ENGINE_SCRIPT_PATH),
                    str(CONTACT_SHEET_SCRIPT_PATH),
                    f"{profile['ssh_host']}:{scp_path(work_dir)}/",
                ],
                dry_run=args.dry_run,
            )
            run_cmd(
                scp_base + [str(manifest_path), f"{profile['ssh_host']}:{scp_path(work_dir)}/manifests/"],
                dry_run=args.dry_run,
            )
            if comparison_local.exists():
                run_cmd(
                    scp_base + [str(comparison_local), f"{profile['ssh_host']}:{scp_path(work_dir)}/plan_comparisons/"],
                    dry_run=args.dry_run,
                )
            for src_path, rel_path in ref_files:
                run_cmd(
                    scp_base
                    + [
                        str(src_path),
                        f"{profile['ssh_host']}:{scp_path(work_dir)}/reference_images/{rel_path}",
                    ],
                    dry_run=args.dry_run,
                )
        else:
            local_work = Path(work_dir).expanduser()
            if not args.dry_run:
                (local_work / "manifests").mkdir(parents=True, exist_ok=True)
                (local_work / "plan_comparisons").mkdir(parents=True, exist_ok=True)
                (local_work / "reference_images" / artifact_id).mkdir(parents=True, exist_ok=True)
                Path(remote_out_dir).expanduser().mkdir(parents=True, exist_ok=True)
                shutil.copy2(ENGINE_SCRIPT_PATH, local_work / "causvid_multishot_engine.py")
                shutil.copy2(CONTACT_SHEET_SCRIPT_PATH, local_work / "make_contact_sheets.py")
                shutil.copy2(manifest_path, local_work / "manifests" / manifest_path.name)
                if comparison_local.exists():
                    shutil.copy2(comparison_local, local_work / "plan_comparisons" / comparison_local.name)
                for src_path, rel_path in ref_files:
                    dest_file = local_work / "reference_images" / rel_path
                    dest_file.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src_path, dest_file)

        # Step 3: 执行 CausVid 推理 + 抽帧总览图
        print(f"[3/4] 启动 CausVid 推理（runs={target_runs}, seed={args.seed}）", flush=True)
        engine_cmd = [
            f"CUDA_VISIBLE_DEVICES={shlex.quote(str(gpu_id))}",
            f"PYTHONPATH={shell_quote_path(causvid_dir)}",
            shell_quote_path(python_bin),
            shell_quote_path(f"{work_dir}/causvid_multishot_engine.py"),
            "--manifest", shell_quote_path(remote_manifest),
            "--ref-root", shell_quote_path(remote_ref_root),
            "--config-path", shlex.quote(profile["config_path"]),
            "--checkpoint-folder", shlex.quote(profile["checkpoint_folder"]),
            "--output-dir", shell_quote_path(remote_out_dir),
            "--seed", shlex.quote(str(args.seed)),
            "--max-carry-chain", shlex.quote(str(args.max_carry_chain)),
            "--runs", *(shlex.quote(r) for r in target_runs),
        ]
        if remote_comparison:
            engine_cmd += ["--plan-comparison-json", shell_quote_path(remote_comparison)]
        if args.shot_latent_frames is not None:
            engine_cmd += ["--shot-latent-frames", shlex.quote(str(args.shot_latent_frames))]
        if args.trim_reference_hold:
            engine_cmd.append("--trim-reference-hold")
        if args.save_shot_clips:
            engine_cmd.append("--save-shot-clips")

        shell_pipeline = f"cd {shell_quote_path(causvid_dir)} && " + " ".join(engine_cmd)
        if not args.skip_sheet:
            shell_pipeline += (
                f" && {shell_quote_path(python_bin)} "
                f"{shell_quote_path(f'{work_dir}/make_contact_sheets.py')} "
                f"{shell_quote_path(remote_out_dir)}"
            )

        if profile["mode"] == "ssh":
            run_cmd(
                ["ssh", "-o", "BatchMode=yes", "-p", str(profile["ssh_port"]), profile["ssh_host"], shell_pipeline],
                dry_run=args.dry_run,
            )
        else:
            run_cmd(["bash", "-lc", shell_pipeline], dry_run=args.dry_run)

    # Step 4: 拉回结果并自动生成符合项目规范的 README.md
    print(f"[4/4] 拉回产物并生成规范实验说明 -> {local_out_dir}", flush=True)
    if args.dry_run:
        print(f"[DRY-RUN] 完成后结果将保存至：{local_out_dir}（含 .mp4、_sheet.jpg、comparison_report.json、README.md）")
        return

    local_out_dir.mkdir(parents=True, exist_ok=True)
    (local_out_dir / f"{artifact_id}_causvid_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    if profile["mode"] == "ssh":
        run_cmd(
            [
                "scp", "-o", "BatchMode=yes", "-P", str(profile["ssh_port"]), "-r",
                f"{profile['ssh_host']}:{scp_path(remote_out_dir)}/.",
                str(local_out_dir),
            ]
        )
    else:
        src_out = Path(remote_out_dir).expanduser()
        if src_out.resolve() != local_out_dir.resolve():
            shutil.copytree(src_out, local_out_dir, dirs_exist_ok=True)

    report_path = local_out_dir / "comparison_report.json"
    if report_path.exists():
        report = json.loads(report_path.read_text(encoding="utf-8"))
        readme_path = generate_experiment_readme(local_out_dir, manifest, report, profile, gpu_id, user_query)
        print(f"\n全部完成！输出目录：{local_out_dir}\n实验说明：{readme_path}", flush=True)
    else:
        print(f"\n完成！输出目录：{local_out_dir}", flush=True)


if __name__ == "__main__":
    main()
