#!/usr/bin/env python3
"""T7: End-to-end V5 pipeline CLI (Neo4j -> ShotPlanV5 -> Region Assets -> CausVid Manifests -> GPU Execution).

Every run is isolated under `outputs/experiments/<run_id>/` with full input snapshots:
  - shot_plan_v5.json
  - run_snapshot.json
  - V0_text_only_manifest.json / V1_full_ref_all_manifest.json / V2_region_bound_ref_manifest.json
  - execution_plan.json (and execution_summary.json when executed on GPU)
"""

from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import shlex
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.engine.causvid_adapter import (
    DEFAULT_SILVER_EWER_QUERY,
    DEFAULT_V5_SEED,
    export_v5_experiment_bundle,
)
from src.engine.engine_cli import (
    V5_ENGINE_RUN_GROUP,
    validate_engine_argv,
    verify_variant_outputs,
)
from src.paths import (
    CONTACT_SHEET_SCRIPT_PATH,
    ENGINE_SCRIPT_PATH,
    OUTPUTS_DIR,
    ROOT,
    SERVERS_CONFIG_PATH,
)

ALL_VARIANTS = ("V0_text_only", "V1_full_ref_all", "V2_region_bound_ref")


def _scp_path(remote_path: str) -> str:
    return remote_path[2:] if remote_path.startswith("~/") else remote_path


def _shell_quote_path(path_str: str) -> str:
    if path_str == "~":
        return "~"
    if path_str.startswith("~/"):
        return "~/" + shlex.quote(path_str[2:])
    return shlex.quote(path_str)


def _run_cmd(cmd: list[str], dry_run: bool = False, capture: bool = False) -> str:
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


def _generate_unique_run_id(prefix: str = "v5_silver_ewer") -> str:
    ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    suffix = uuid.uuid4().hex[:6]
    return f"{prefix}_{ts}_{suffix}"


def load_server_profile(
    server_name: str | None = None,
    servers_config_path: Path = SERVERS_CONFIG_PATH,
    gpu_override: str | None = None,
) -> dict[str, Any]:
    cfg = json.loads(servers_config_path.read_text(encoding="utf-8"))
    name = server_name or cfg["default_server"]
    if name not in cfg["servers"]:
        raise ValueError(f"Unknown server profile '{name}'; available: {sorted(cfg['servers'].keys())}")
    profile = dict(cfg["servers"][name])
    profile["profile_name"] = name
    if gpu_override:
        profile["gpu"] = gpu_override
    return profile


def detect_best_gpu(profile: dict[str, Any], *, dry_run: bool) -> str:
    """Resolve `gpu='auto'` via nvidia-smi lowest memory usage in live mode; never hardcode GPU 5."""
    gpu_req = str(profile.get("gpu", "auto"))
    if gpu_req != "auto":
        return gpu_req
    if dry_run:
        return "0"
    smi_cmd = "nvidia-smi --query-gpu=index,memory.used --format=csv,noheader,nounits"
    if profile.get("mode") == "ssh":
        out = _run_cmd(
            [
                "ssh",
                "-o",
                "BatchMode=yes",
                "-p",
                str(profile.get("ssh_port", 22)),
                str(profile["ssh_host"]),
                smi_cmd,
            ],
            capture=True,
        )
    else:
        out = _run_cmd(["bash", "-lc", smi_cmd], capture=True)
    candidates: list[tuple[int, str]] = []
    for line in out.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) == 2 and parts[1].isdigit():
            candidates.append((int(parts[1]), parts[0]))
    if not candidates:
        return "0"
    candidates.sort()
    return candidates[0][1]


def _prepare_staged_manifest(
    manifest: dict[str, Any],
    *,
    remote_assets_dir: str | None,
) -> tuple[dict[str, Any], list[Path]]:
    """Return a copy of manifest with image paths resolved cleanly for either SSH or local execution.

    - SSH mode (`remote_assets_dir` set): remap to `<remote_assets_dir>/<filename>`.
    - Local mode (`remote_assets_dir` is None): resolve to verified absolute path so engine finds it
      even after `cd ~/projects/CausVid`.
    """
    staged = copy.deepcopy(manifest)
    unique_assets: dict[str, Path] = {}
    for shot in staged.get("shots", []):
        ref = shot.get("reference_image")
        if not ref:
            continue
        raw_p = Path(ref)
        local_p = (raw_p if raw_p.is_absolute() else (ROOT / raw_p)).resolve()
        if not local_p.exists():
            raise FileNotFoundError(f"Referenced visual evidence file does not exist: {local_p}")
        unique_assets[local_p.name] = local_p
        if remote_assets_dir is not None:
            shot["reference_image"] = f"{remote_assets_dir}/{local_p.name}"
        else:
            shot["reference_image"] = str(local_p)
    return staged, list(unique_assets.values())


def build_execution_plan(
    run_dir: Path,
    *,
    run_id: str,
    variants: list[str],
    profile: dict[str, Any],
    dry_run: bool = True,
) -> dict[str, Any]:
    """Build deterministic execution plan & frame accounting for selected variants."""
    mode = profile.get("mode", "ssh")
    work_dir = str(profile.get("work_dir", "~/projects/heritageflow_worker"))
    causvid_dir = str(profile.get("causvid_dir", "~/projects/CausVid"))
    python_bin = str(profile.get("python_bin", "python3"))
    config_path = str(profile.get("config_path", "configs/wan_causal_dmd.yaml"))
    checkpoint_folder = str(profile.get("checkpoint_folder", "checkpoints/causvid_1.3b/autoregressive_checkpoint"))
    resolved_gpu = detect_best_gpu(profile, dry_run=dry_run)

    remote_run_dir = f"{work_dir}/v5_runs/{run_id}" if mode == "ssh" else str(run_dir.resolve())
    remote_assets_dir = f"{remote_run_dir}/assets" if mode == "ssh" else None
    staged_dir = run_dir / "staged_manifests"
    staged_dir.mkdir(parents=True, exist_ok=True)

    variant_plans: list[dict[str, Any]] = []
    for var_name in variants:
        manifest_path = run_dir / f"{var_name}_manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        staged, asset_paths = _prepare_staged_manifest(manifest, remote_assets_dir=remote_assets_dir)
        staged_manifest_path = staged_dir / f"{var_name}_staged_manifest.json"
        staged_manifest_path.write_text(json.dumps(staged, ensure_ascii=False, indent=2), encoding="utf-8")

        target_manifest_arg = (
            f"{remote_run_dir}/{staged_manifest_path.name}" if mode == "ssh" else str(staged_manifest_path.resolve())
        )
        target_out_dir = (
            f"{remote_run_dir}/videos/{var_name}" if mode == "ssh" else str((run_dir / "videos" / var_name).resolve())
        )
        engine_arg = (
            f"{remote_run_dir}/causvid_multishot_engine.py" if mode == "ssh" else str(ENGINE_SCRIPT_PATH.resolve())
        )

        # Build & strictly preflight-validate exact engine CLI args (matching causvid_multishot_engine.py)
        engine_argv = [
            "--config-path",
            config_path,
            "--checkpoint-folder",
            checkpoint_folder,
            "--manifest",
            target_manifest_arg,
            "--output-dir",
            target_out_dir,
            "--seed",
            str(int(manifest["seed"])),
            "--runs",
            V5_ENGINE_RUN_GROUP,
            "--save-shot-clips",
        ]
        validate_engine_argv(engine_argv)

        quoted_engine_args = " ".join(
            _shell_quote_path(tok) if tok.startswith("~/") else shlex.quote(tok) for tok in engine_argv
        )
        render_cmd = (
            f"cd {_shell_quote_path(causvid_dir)} && "
            f"PYTHONPATH=. CUDA_VISIBLE_DEVICES={shlex.quote(resolved_gpu)} {shlex.quote(python_bin)} "
            f"{_shell_quote_path(engine_arg)} {quoted_engine_args}"
        )

        total_pixel_frames = sum(int(s["num_latent_frames"] - 1) * 4 + 1 for s in manifest["shots"])
        total_ref_prefix_frames = sum(int(s["reference_prefix_pixel_frames"]) for s in manifest["shots"])
        total_effective_generated_frames = sum(int(s["effective_generated_pixel_frames"]) for s in manifest["shots"])

        variant_plans.append(
            {
                "variant": var_name,
                "engine_run_group": V5_ENGINE_RUN_GROUP,
                "evidence_backend": manifest.get("evidence_backend"),
                "seed": manifest["seed"],
                "local_manifest": str(manifest_path),
                "staged_manifest": str(staged_manifest_path),
                "asset_files": [str(p) for p in asset_paths],
                "remote_output_dir": target_out_dir,
                "local_video_dir": str(run_dir / "videos" / var_name),
                "engine_argv": engine_argv,
                "frame_accounting": {
                    "num_shots": len(manifest["shots"]),
                    "total_expected_pixel_frames": total_pixel_frames,
                    "total_reference_prefix_pixel_frames": total_ref_prefix_frames,
                    "total_effective_generated_pixel_frames": total_effective_generated_frames,
                    "per_shot": [
                        {
                            "shot_id": s["shot_id"],
                            "reference_region_id": s["reference_region_id"],
                            "actual_engine_action": s["actual_engine_action"],
                            "reference_prefix_pixel_frames": s["reference_prefix_pixel_frames"],
                            "effective_generated_pixel_frames": s["effective_generated_pixel_frames"],
                            "evidence_graph_path_count": len(s.get("evidence_graph_paths", [])),
                        }
                        for s in manifest["shots"]
                    ],
                },
                "render_command": render_cmd,
            }
        )

    plan_doc = {
        "schema_version": "v5_execution_plan_2",
        "run_id": run_id,
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "server_profile": profile["profile_name"],
        "mode": mode,
        "gpu_requested": str(profile.get("gpu", "auto")),
        "gpu": resolved_gpu,
        "remote_run_dir": remote_run_dir,
        "variants": variant_plans,
    }
    (run_dir / "execution_plan.json").write_text(json.dumps(plan_doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return plan_doc


def run_v5_pipeline(
    *,
    run_id: str | None = None,
    artifact_id: str = "tang_gilt_silver_ewer",
    variant: str = "V2_region_bound_ref",
    evidence_source: str = "neo4j",
    sync_neo4j: bool = True,
    seed: int = DEFAULT_V5_SEED,
    user_request: str | None = None,
    server: str | None = None,
    gpu: str | None = None,
    out_dir: Path | None = None,
    dry_run: bool = False,
    overwrite: bool = False,
    neo4j_store: Any = None,
) -> dict[str, Any]:
    """Execute the full T7 isolated V5 pipeline (or dry-run with real Neo4j query & snapshot)."""
    eff_run_id = run_id or _generate_unique_run_id(prefix=f"v5_{artifact_id}")
    selected_variants = list(ALL_VARIANTS) if variant == "all" else [variant]
    for v in selected_variants:
        if v not in ALL_VARIANTS:
            raise ValueError(f"Unsupported variant '{v}'; choose from {ALL_VARIANTS} or 'all'.")

    run_dir = export_v5_experiment_bundle(
        run_id=eff_run_id,
        out_dir=out_dir or (OUTPUTS_DIR / "experiments" / eff_run_id),
        seed=seed,
        artifact_id=artifact_id,
        user_request=user_request,
        evidence_source=evidence_source,
        sync_neo4j=sync_neo4j,
        neo4j_store=neo4j_store,
        overwrite=overwrite,
    )
    profile = load_server_profile(server_name=server, gpu_override=gpu)
    exec_plan = build_execution_plan(
        run_dir,
        run_id=eff_run_id,
        variants=selected_variants,
        profile=profile,
        dry_run=dry_run,
    )

    if dry_run:
        return {
            "status": "dry_run_ready",
            "run_id": eff_run_id,
            "run_dir": str(run_dir),
            "evidence_source": evidence_source,
            "execution_plan": exec_plan,
        }

    mode = profile.get("mode", "ssh")
    ssh_host = str(profile.get("ssh_host", ""))
    ssh_port = str(profile.get("ssh_port", 22))
    remote_run_dir = exec_plan["remote_run_dir"]
    python_bin = str(profile.get("python_bin", "python3"))

    if mode == "ssh":
        _run_cmd(
            [
                "ssh",
                "-p",
                ssh_port,
                ssh_host,
                f"mkdir -p {_shell_quote_path(remote_run_dir)}/assets {_shell_quote_path(remote_run_dir)}/videos",
            ]
        )
        _run_cmd(
            [
                "scp",
                "-P",
                ssh_port,
                str(ENGINE_SCRIPT_PATH),
                f"{ssh_host}:{_scp_path(remote_run_dir)}/causvid_multishot_engine.py",
            ]
        )
        if CONTACT_SHEET_SCRIPT_PATH.exists():
            _run_cmd(
                [
                    "scp",
                    "-P",
                    ssh_port,
                    str(CONTACT_SHEET_SCRIPT_PATH),
                    f"{ssh_host}:{_scp_path(remote_run_dir)}/make_contact_sheets.py",
                ]
            )
        uploaded_assets: set[str] = set()
        for vp in exec_plan["variants"]:
            _run_cmd(
                [
                    "scp",
                    "-P",
                    ssh_port,
                    vp["staged_manifest"],
                    f"{ssh_host}:{_scp_path(remote_run_dir)}/{Path(vp['staged_manifest']).name}",
                ]
            )
            for asset in vp["asset_files"]:
                if asset not in uploaded_assets:
                    _run_cmd(
                        [
                            "scp",
                            "-P",
                            ssh_port,
                            asset,
                            f"{ssh_host}:{_scp_path(remote_run_dir)}/assets/{Path(asset).name}",
                        ]
                    )
                    uploaded_assets.add(asset)

        for vp in exec_plan["variants"]:
            _run_cmd(["ssh", "-p", ssh_port, ssh_host, vp["render_command"]])
            # Build contact sheets on remote GPU worker (which has imageio/pyav/PIL) using directory CLI
            if CONTACT_SHEET_SCRIPT_PATH.exists():
                sheet_cmd = (
                    f"{shlex.quote(python_bin)} {_shell_quote_path(remote_run_dir + '/make_contact_sheets.py')} "
                    f"{_shell_quote_path(vp['remote_output_dir'])}"
                )
                _run_cmd(["ssh", "-p", ssh_port, ssh_host, sheet_cmd])
            local_vid_dir = Path(vp["local_video_dir"])
            local_vid_dir.mkdir(parents=True, exist_ok=True)
            _run_cmd(
                [
                    "scp",
                    "-r",
                    "-P",
                    ssh_port,
                    f"{ssh_host}:{_scp_path(vp['remote_output_dir'])}/.",
                    str(local_vid_dir),
                ]
            )
    else:
        for vp in exec_plan["variants"]:
            local_vid_dir = Path(vp["local_video_dir"])
            local_vid_dir.mkdir(parents=True, exist_ok=True)
            _run_cmd(["bash", "-lc", vp["render_command"]])
            if CONTACT_SHEET_SCRIPT_PATH.exists():
                _run_cmd([sys.executable, str(CONTACT_SHEET_SCRIPT_PATH), str(local_vid_dir)])

    # Strict post-execution verification before marking completed (refuses empty/missing MP4s or sheets)
    verified_outputs: dict[str, Any] = {}
    for vp in exec_plan["variants"]:
        verified_outputs[vp["variant"]] = verify_variant_outputs(
            Path(vp["local_video_dir"]),
            expected_run_group=V5_ENGINE_RUN_GROUP,
            expected_shots=int(vp["frame_accounting"]["num_shots"]),
            require_contact_sheet=CONTACT_SHEET_SCRIPT_PATH.exists(),
        )

    summary = {
        "schema_version": "v5_execution_summary_2",
        "status": "completed",
        "run_id": eff_run_id,
        "completed_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "evidence_source": evidence_source,
        "gpu": exec_plan["gpu"],
        "variants_executed": selected_variants,
        "verified_outputs": verified_outputs,
        "run_dir": str(run_dir),
    }
    (run_dir / "execution_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(
        description="T7: Run isolated V5 pipeline (Neo4j -> ShotPlanV5 -> CausVid manifests -> GPU execution)"
    )
    parser.add_argument("--run-id", type=str, default=None, help="Isolated run ID (auto-generated with UUID if omitted)")
    parser.add_argument(
        "--artifact",
        type=str,
        default="tang_gilt_silver_ewer",
        help="Target V5 artifact ID (tang_gilt_silver_ewer / tang_sancai_camel_musicians / qin_kneeling_archer)",
    )
    parser.add_argument(
        "--variant",
        type=str,
        choices=[*ALL_VARIANTS, "all"],
        default="V2_region_bound_ref",
        help="Experiment group to execute (default: V2_region_bound_ref)",
    )
    parser.add_argument(
        "--evidence-source",
        type=str,
        choices=["neo4j", "local"],
        default="neo4j",
        help="Evidence source (default: neo4j; fails loudly if unreachable, no silent fallback)",
    )
    parser.add_argument("--no-sync-neo4j", action="store_true", help="Skip idempotent Neo4j MERGE before query")
    parser.add_argument("--seed", type=int, default=DEFAULT_V5_SEED)
    parser.add_argument("--query", type=str, default=None)
    parser.add_argument("--server", type=str, default=None, help="Server profile name from configs/servers.json")
    parser.add_argument("--gpu", type=str, default=None, help="GPU index override (e.g. 5)")
    parser.add_argument("--out-dir", type=Path, default=None)
    parser.add_argument("--overwrite", action="store_true", help="Explicitly allow overwriting an existing run directory")
    parser.add_argument("--dry-run", action="store_true", help="Run Neo4j query + manifest compilation without GPU")
    args = parser.parse_args()

    res = run_v5_pipeline(
        run_id=args.run_id,
        artifact_id=args.artifact,
        variant=args.variant,
        evidence_source=args.evidence_source,
        sync_neo4j=not args.no_sync_neo4j,
        seed=args.seed,
        user_request=args.query,
        server=args.server,
        gpu=args.gpu,
        out_dir=args.out_dir,
        overwrite=args.overwrite,
        dry_run=args.dry_run,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
