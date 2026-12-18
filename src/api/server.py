#!/usr/bin/env python3
"""Zero-dependency thin HTTP API & static file server wrapping HeritageFlow `src/` directly.

Design contract:
- NEVER duplicates retrieval, planning, validation, ingestion, or evaluation logic.
- Every endpoint delegates directly to `src.kb.*`, `src.planner.*`, `src.evaluation.*`, or `run_demo.py`.
- Supports HTTP Range requests for smooth multi-video synchronized playback.
- Serves built frontend assets from `web/dist/` automatically when present.

Usage:
  python3 -m src.api.server --host 127.0.0.1 --port 8000
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import re
import shlex
import subprocess
import sys
import threading
import time
import urllib.parse
import uuid
from collections import Counter, deque
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.evaluation.evaluator import (
    audit_plan_comparisons,
    evaluate_out_of_kb_rejection,
    evaluate_retrieval,
)
from src.kb.batch_ingest import DEFAULT_MANIFEST_PATH, ingest_single_item, load_manifest
from src.kb.build_index import KB_OVERVIEW_PATH, build_index
from src.kb.region_evidence import load_region_registry
from src.kb.neo4j_store import Neo4jConnectionError, Neo4jEvidenceStore
from src.kb.retriever import ArtifactHybridRetriever
from src.kb.source_urls import enrich_record_sources
from src.kb.taxonomy import (
    CANONICAL_CATEGORIES,
    CANONICAL_DYNASTIES,
    check_ook_collision,
    extract_kg_triples,
    infer_kb_tier,
    load_ook_holdout_terms,
    normalize_category,
    normalize_dynasty,
)
from src.kb.validate_kb import basic_validate
from src.paths import (
    ARTIFACTS_DIR,
    AUDIO_DIR,
    AUDIO_REGISTRY_PATH,
    CHUNKS_PATH,
    CORPUS_EXTENDED_DIR,
    EVIDENCE_ASSETS_DIR,
    EVIDENCE_CONFIGS_DIR,
    PLAN_COMPARISONS_DIR,
    REFERENCE_IMAGES_DIR,
    REFERENCE_VIDEOS_DIR,
    ROOT,
    SCHEMA_PATH,
    TASK_QUEUE_DIR,
    VIDEO_REGISTRY_PATH,
    VIDEOS_DIR,
    default_video_output_base,
)
from src.planner.planner import (
    export_causvid_bundle,
    generate_plan,
    has_valid_llm_key,
    load_dotenv,
)

WEB_DIST_DIR = ROOT / "web" / "dist"


class TaskManager:
    """Persistent FIFO subprocess task queue & audit log for long-running CLI tasks.

    - Persists task metadata atomically to `outputs/task_queue/tasks.json`.
    - Streams complete stdout/stderr logs to `outputs/task_queue/logs/<task_id>.log`.
    - Executes queued tasks sequentially via a dedicated worker thread so video generation
      jobs never collide on the remote GPU and never get lost on browser refresh or network hiccups.
    """

    MAX_STORED_TASKS = 120
    MEMORY_LOG_TAIL = 400

    def __init__(self, storage_dir: Path | None = None) -> None:
        self._lock = threading.RLock()
        self._cond = threading.Condition(self._lock)
        self._storage_dir = storage_dir or TASK_QUEUE_DIR
        self._logs_dir = self._storage_dir / "logs"
        self._store_path = self._storage_dir / "tasks.json"
        self._tasks: dict[str, dict[str, Any]] = {}
        self._queue: deque[str] = deque()
        self._callbacks: dict[str, Any] = {}
        self._active_procs: dict[str, subprocess.Popen[str]] = {}

        self._storage_dir.mkdir(parents=True, exist_ok=True)
        self._logs_dir.mkdir(parents=True, exist_ok=True)
        self._load_persisted()

        self._dispatcher = threading.Thread(target=self._dispatch_loop, name="heritageflow-task-worker", daemon=True)
        self._dispatcher.start()

    def _log_path(self, task_id: str) -> Path:
        return self._logs_dir / f"{task_id}.log"

    def _load_persisted(self) -> None:
        if not self._store_path.exists():
            return
        try:
            raw = json.loads(self._store_path.read_text(encoding="utf-8"))
            items = raw.get("tasks", []) if isinstance(raw, dict) else raw
            now = datetime.now().isoformat(timespec="seconds")
            mutated = False
            for item in items:
                tid = item.get("task_id")
                if not tid:
                    continue
                if item.get("status") in {"running", "queued"}:
                    item["status"] = "interrupted"
                    item["finished_at"] = item.get("finished_at") or now
                    item["pid"] = None
                    lp = self._log_path(tid)
                    with lp.open("a", encoding="utf-8") as lf:
                        lf.write(f"\n[{now}] [SYSTEM] 后端服务重启，任务已标记为中断（可点击「重新入队」继续执行）。\n")
                    mutated = True
                item.setdefault("logs", [])
                self._tasks[tid] = item
            if mutated:
                self._persist_locked()
        except Exception:
            pass

    def _persist_locked(self) -> None:
        ordered = sorted(self._tasks.values(), key=lambda x: x.get("created_at", ""), reverse=True)
        if len(ordered) > self.MAX_STORED_TASKS:
            keep_ids = {t["task_id"] for t in ordered[: self.MAX_STORED_TASKS]}
            for tid in list(self._tasks.keys()):
                if tid not in keep_ids and self._tasks[tid].get("status") not in {"running", "queued"}:
                    self._tasks.pop(tid, None)
            ordered = sorted(self._tasks.values(), key=lambda x: x.get("created_at", ""), reverse=True)

        serializable = []
        for t in ordered:
            copy_t = {k: v for k, v in t.items() if k != "logs"}
            copy_t["logs_tail"] = (t.get("logs") or [])[-20:]
            serializable.append(copy_t)

        payload = {"updated_at": datetime.now().isoformat(timespec="seconds"), "tasks": serializable}
        tmp = self._store_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, self._store_path)

    def _read_disk_logs(self, task_id: str, max_lines: int = 400) -> tuple[list[str], int]:
        lp = self._log_path(task_id)
        if not lp.exists():
            return [], 0
        try:
            lines = lp.read_text(encoding="utf-8", errors="replace").splitlines()
            return lines[-max_lines:], len(lines)
        except Exception:
            return [], 0

    def _compute_duration(self, t: dict[str, Any]) -> float | None:
        started = t.get("started_at")
        if not started:
            return None
        try:
            t0 = datetime.fromisoformat(started)
            end_str = t.get("finished_at")
            t1 = datetime.fromisoformat(end_str) if end_str else datetime.now()
            return round(max(0.0, (t1 - t0).total_seconds()), 1)
        except Exception:
            return None

    def _queue_position_locked(self, task_id: str) -> int | None:
        t = self._tasks.get(task_id)
        if not t:
            return None
        if t.get("status") == "running":
            return 0
        if t.get("status") == "queued":
            try:
                return list(self._queue).index(task_id) + 1
            except ValueError:
                return None
        return None

    def _format_task_locked(self, t: dict[str, Any], include_full_logs: bool = False) -> dict[str, Any]:
        tid = t["task_id"]
        mem_logs = t.get("logs") or []
        if include_full_logs:
            if mem_logs:
                logs = list(mem_logs)
                log_count = max(len(logs), int(t.get("log_count") or 0))
            else:
                logs, log_count = self._read_disk_logs(tid, max_lines=self.MEMORY_LOG_TAIL)
        else:
            logs = list(mem_logs[-12:]) if mem_logs else list((t.get("logs_tail") or [])[-12:])
            log_count = max(len(mem_logs), int(t.get("log_count") or len(logs)))

        return {
            "task_id": tid,
            "kind": t.get("kind", "task"),
            "title": t.get("title", ""),
            "query": t.get("query", ""),
            "params": t.get("params") or {},
            "cmd": t.get("cmd", ""),
            "cmd_args": t.get("cmd_args") or [],
            "status": t.get("status", "queued"),
            "queue_position": self._queue_position_locked(tid),
            "created_at": t.get("created_at"),
            "started_at": t.get("started_at"),
            "finished_at": t.get("finished_at"),
            "duration_sec": self._compute_duration(t),
            "return_code": t.get("return_code"),
            "pid": t.get("pid"),
            "retried_from": t.get("retried_from"),
            "log_file": t.get("log_file"),
            "log_count": log_count,
            "logs": logs,
        }

    def enqueue_subprocess(
        self,
        kind: str,
        title: str,
        cmd: list[str],
        on_success=None,
        query: str = "",
        params: dict[str, Any] | None = None,
        retried_from: str | None = None,
    ) -> dict[str, Any]:
        task_id = uuid.uuid4().hex[:10]
        now = datetime.now().isoformat(timespec="seconds")
        lp = self._log_path(task_id)
        try:
            rel_log = str(lp.relative_to(ROOT))
        except ValueError:
            rel_log = str(lp)

        task = {
            "task_id": task_id,
            "kind": kind,
            "title": title,
            "query": query,
            "params": params or {},
            "cmd": " ".join(shlex.quote(c) for c in cmd),
            "cmd_args": list(cmd),
            "status": "queued",
            "created_at": now,
            "started_at": None,
            "finished_at": None,
            "return_code": None,
            "pid": None,
            "retried_from": retried_from,
            "log_file": rel_log,
            "log_count": 0,
            "logs": [f"[{now}] [QUEUE] 任务已进入队列：{title}"],
        }
        lp.write_text(f"[{now}] [QUEUE] 任务已进入队列：{title}\n[{now}] [CMD] {task['cmd']}\n", encoding="utf-8")
        task["log_count"] = 2

        with self._cond:
            self._tasks[task_id] = task
            self._queue.append(task_id)
            if on_success is not None:
                self._callbacks[task_id] = on_success
            self._persist_locked()
            self._cond.notify_all()
            return self._format_task_locked(task, include_full_logs=True)

    # Backward-compatible alias
    start_subprocess = enqueue_subprocess

    def _dispatch_loop(self) -> None:
        while True:
            with self._cond:
                while not self._queue:
                    self._cond.wait()
                task_id = self._queue.popleft()
                task = self._tasks.get(task_id)
                if not task or task.get("status") != "queued":
                    continue
                now = datetime.now().isoformat(timespec="seconds")
                task["status"] = "running"
                task["started_at"] = now
                cmd = list(task.get("cmd_args") or [])
                on_success = self._callbacks.pop(task_id, None)
                self._persist_locked()

            self._run_single_task(task_id, cmd, on_success)

    def _append_log(self, task_id: str, line: str, log_file_obj) -> None:
        log_file_obj.write(line + "\n")
        log_file_obj.flush()
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return
            task["logs"].append(line)
            task["log_count"] = int(task.get("log_count") or 0) + 1
            if len(task["logs"]) > self.MEMORY_LOG_TAIL:
                task["logs"] = task["logs"][-self.MEMORY_LOG_TAIL :]

    def _run_single_task(self, task_id: str, cmd: list[str], on_success=None) -> None:
        lp = self._log_path(task_id)
        try:
            with lp.open("a", encoding="utf-8") as lf:
                start_ts = datetime.now().isoformat(timespec="seconds")
                self._append_log(task_id, f"[{start_ts}] [START] 开始执行进程...", lf)
                proc = subprocess.Popen(
                    cmd,
                    cwd=str(ROOT),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    bufsize=1,
                )
                with self._lock:
                    self._active_procs[task_id] = proc
                    if task_id in self._tasks:
                        self._tasks[task_id]["pid"] = proc.pid
                        self._persist_locked()

                assert proc.stdout is not None
                for raw_line in proc.stdout:
                    self._append_log(task_id, raw_line.rstrip("\r\n"), lf)

                rc = proc.wait()
                end_ts = datetime.now().isoformat(timespec="seconds")
                with self._lock:
                    self._active_procs.pop(task_id, None)
                    task = self._tasks.get(task_id)
                    was_cancelled = bool(task and task.get("status") == "cancelled")
                    if task:
                        task["pid"] = None
                        task["return_code"] = rc
                        task["finished_at"] = end_ts
                        if not was_cancelled:
                            task["status"] = "succeeded" if rc == 0 else "failed"
                        self._persist_locked()

                if not was_cancelled and rc == 0 and on_success:
                    try:
                        on_success()
                    except Exception as exc:
                        self._append_log(task_id, f"[POST-HOOK WARN] {exc}", lf)

                self._append_log(
                    task_id,
                    f"[{end_ts}] [DONE] 状态={self._tasks.get(task_id, {}).get('status')} (exit={rc})",
                    lf,
                )
                with self._lock:
                    self._persist_locked()
        except Exception as exc:
            end_ts = datetime.now().isoformat(timespec="seconds")
            with lp.open("a", encoding="utf-8") as lf:
                self._append_log(task_id, f"[{end_ts}] [ERROR] {exc}", lf)
            with self._lock:
                self._active_procs.pop(task_id, None)
                task = self._tasks.get(task_id)
                if task:
                    task["pid"] = None
                    task["return_code"] = -1
                    task["status"] = "failed"
                    task["finished_at"] = end_ts
                    self._persist_locked()

    def cancel_task(self, task_id: str) -> tuple[dict[str, Any], int]:
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return {"error": f"Task not found: {task_id}"}, 404
            status = task.get("status")
            now = datetime.now().isoformat(timespec="seconds")
            if status == "queued":
                task["status"] = "cancelled"
                task["finished_at"] = now
                self._callbacks.pop(task_id, None)
                try:
                    self._queue.remove(task_id)
                except ValueError:
                    pass
                lp = self._log_path(task_id)
                with lp.open("a", encoding="utf-8") as lf:
                    lf.write(f"[{now}] [CANCEL] 用户在排队阶段取消了该任务。\n")
                task["logs"].append(f"[{now}] [CANCEL] 用户在排队阶段取消了该任务。")
                self._persist_locked()
                return self._format_task_locked(task, include_full_logs=True), 200

            if status == "running":
                task["status"] = "cancelled"
                task["finished_at"] = now
                proc = self._active_procs.get(task_id)
                lp = self._log_path(task_id)
                with lp.open("a", encoding="utf-8") as lf:
                    lf.write(f"[{now}] [CANCEL] 用户请求终止运行中的进程...\n")
                task["logs"].append(f"[{now}] [CANCEL] 用户请求终止运行中的进程...")
                self._persist_locked()
                if proc is not None and proc.poll() is None:
                    try:
                        proc.terminate()
                    except Exception:
                        pass
                return self._format_task_locked(task, include_full_logs=True), 200

            return {"error": f"任务当前状态为 {status}，无法取消"}, 400

    def retry_task(self, task_id: str, on_success=None) -> tuple[dict[str, Any], int]:
        with self._lock:
            old = self._tasks.get(task_id)
            if not old:
                return {"error": f"Task not found: {task_id}"}, 404
            cmd_args = old.get("cmd_args") or []
            if not cmd_args:
                return {"error": "该历史任务缺少可执行命令参数，无法重新入队"}, 400
            kind = old.get("kind", "task")
            title = old.get("title", "重试任务")
            if not title.startswith("[重试] "):
                title = f"[重试] {title}"
            query = old.get("query", "")
            params = dict(old.get("params") or {})

        new_task = self.enqueue_subprocess(
            kind=kind,
            title=title,
            cmd=cmd_args,
            on_success=on_success,
            query=query,
            params=params,
            retried_from=task_id,
        )
        return new_task, 202

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        with self._lock:
            t = self._tasks.get(task_id)
            if not t:
                return None
            return self._format_task_locked(t, include_full_logs=True)

    def list_tasks(self, limit: int = 50) -> dict[str, Any]:
        with self._lock:
            # Sort: running first, then queued (FIFO), then finished newest-first
            def _sort_key(t: dict[str, Any]) -> tuple[int, str]:
                st = t.get("status")
                if st == "running":
                    return (0, "")
                if st == "queued":
                    return (1, t.get("created_at", ""))
                # Invert created_at lexicographically for newest-first
                return (2, "")

            active = [t for t in self._tasks.values() if t.get("status") == "running"]
            queued = sorted(
                [t for t in self._tasks.values() if t.get("status") == "queued"],
                key=lambda x: x.get("created_at", ""),
            )
            history = sorted(
                [t for t in self._tasks.values() if t.get("status") not in {"running", "queued"}],
                key=lambda x: x.get("created_at", ""),
                reverse=True,
            )
            ordered = (active + queued + history)[: max(1, min(limit, 120))]
            counts = Counter(t.get("status", "unknown") for t in self._tasks.values())
            return {
                "tasks": [self._format_task_locked(t, include_full_logs=False) for t in ordered],
                "summary": {
                    "running": counts.get("running", 0),
                    "queued": counts.get("queued", 0),
                    "succeeded": counts.get("succeeded", 0),
                    "failed": counts.get("failed", 0),
                    "cancelled": counts.get("cancelled", 0),
                    "interrupted": counts.get("interrupted", 0),
                    "total": len(self._tasks),
                },
            }


class WorkbenchState:
    """Thread-safe holder around the live ArtifactHybridRetriever & cached eval stats."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        load_dotenv()
        if not CHUNKS_PATH.exists():
            build_index()
        self.retriever = ArtifactHybridRetriever()
        self.tasks = TaskManager()
        self._eval_cache: dict[str, Any] | None = None
        self._tier3_cache: list[dict[str, Any]] | None = None
        self._tier3_by_id: dict[str, dict[str, Any]] = {}

    def reload_kb(self, rebuild: bool = False) -> dict[str, Any]:
        with self._lock:
            stats = build_index() if rebuild else None
            self.retriever = ArtifactHybridRetriever()
            self._eval_cache = None
            return {
                "reloaded": True,
                "num_artifacts": len(self.retriever.artifacts),
                "num_chunks": len(self.retriever.chunks),
                "build_stats": stats,
            }

    def get_artifact_summary(self, rec: dict[str, Any]) -> dict[str, Any]:
        m = rec["metadata"]
        aid = rec["artifact_id"]
        dyn_norm = m.get("dynasty_norm") or normalize_dynasty(m.get("dynasty", ""))
        cat_norm = m.get("category_norm") or normalize_category(m.get("category", ""))
        tier = infer_kb_tier(rec)
        ref_urls = self._resolve_ref_image_urls(aid, rec)
        triples = extract_kg_triples(rec)
        return {
            "artifact_id": aid,
            "name_zh": m["name_zh"],
            "name_en": m["name_en"],
            "aliases": m.get("aliases", []),
            "dynasty": m["dynasty"],
            "dynasty_norm": dyn_norm,
            "date_range": m.get("date_range", ""),
            "collection_museum": m["collection_museum"],
            "collection_grade": m.get("collection_grade", ""),
            "category": m["category"],
            "category_norm": cat_norm,
            "kb_tier": tier,
            "passages_count": len(rec.get("source_passages", [])),
            "shots_count": len(rec.get("narrative_cues", {}).get("suggested_shots", [])),
            "negative_constraints_count": len(rec.get("visual_spec", {}).get("negative_constraints", [])),
            "kg_triples_count": len(triples),
            "reference_image_urls": ref_urls,
            "has_local_reference": len(ref_urls) > 0,
        }

    def _resolve_ref_image_urls(self, artifact_id: str, rec: dict[str, Any]) -> list[str]:
        urls: list[str] = []
        seen: set[str] = set()
        for rel in rec.get("media_assets", {}).get("reference_images", []) or []:
            p = (ROOT / rel).resolve()
            if p.exists() and p.is_file():
                try:
                    sub = p.relative_to(REFERENCE_IMAGES_DIR.resolve())
                    u = f"/media/refs/{urllib.parse.quote(sub.as_posix())}"
                    if u not in seen:
                        seen.add(u)
                        urls.append(u)
                except ValueError:
                    pass
        ref_dir = REFERENCE_IMAGES_DIR / artifact_id
        if ref_dir.exists():
            for fp in sorted(ref_dir.iterdir()):
                if fp.is_file() and fp.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}:
                    u = f"/media/refs/{urllib.parse.quote(f'{artifact_id}/{fp.name}')}"
                    if u not in seen:
                        seen.add(u)
                        urls.append(u)
        return urls

    def get_artifact_detail(self, artifact_id: str) -> dict[str, Any] | None:
        with self._lock:
            rec = self.retriever.artifacts.get(artifact_id)
            if not rec:
                return None
            summary = self.get_artifact_summary(rec)
            return {
                **summary,
                "record": enrich_record_sources(rec),
                "kg_triples": extract_kg_triples(rec),
            }

    def list_artifacts(
        self,
        q: str = "",
        dynasty: str = "",
        category: str = "",
        tier: str = "",
    ) -> list[dict[str, Any]]:
        with self._lock:
            items = [self.get_artifact_summary(rec) for rec in self.retriever.artifacts.values()]
        q_low = q.strip().lower()
        filtered: list[dict[str, Any]] = []
        for it in items:
            if dynasty and it["dynasty_norm"] != dynasty and dynasty not in it["dynasty"]:
                continue
            if category and it["category_norm"] != category and category not in it["category"]:
                continue
            if tier and it["kb_tier"] != tier:
                continue
            if q_low:
                hay = " ".join(
                    [
                        it["artifact_id"],
                        it["name_zh"],
                        it["name_en"],
                        *it["aliases"],
                        it["dynasty"],
                        it["collection_museum"],
                        it["category"],
                    ]
                ).lower()
                if q_low not in hay:
                    continue
            filtered.append(it)
        filtered.sort(key=lambda x: (0 if x["kb_tier"] == "gold" else 1, x["dynasty_norm"], x["artifact_id"]))
        return filtered

    def get_overview(self) -> dict[str, Any]:
        with self._lock:
            artifacts = [self.get_artifact_summary(r) for r in self.retriever.artifacts.values()]
            num_chunks = len(self.retriever.chunks)

        dyn_dist = dict(Counter(a["dynasty_norm"] for a in artifacts))
        cat_dist = dict(Counter(a["category_norm"] for a in artifacts))
        tier_dist = dict(Counter(a["kb_tier"] for a in artifacts))
        total_triples = sum(a["kg_triples_count"] for a in artifacts)
        ref_count = sum(1 for a in artifacts if a["has_local_reference"])

        staging_total = 0
        staging_pending = 0
        if DEFAULT_MANIFEST_PATH.exists():
            try:
                manifest_items = load_manifest(DEFAULT_MANIFEST_PATH)
                staging_total = len(manifest_items)
                existing_ids = {a["artifact_id"] for a in artifacts}
                staging_pending = sum(1 for it in manifest_items if it.get("artifact_id") not in existing_ids)
            except Exception:
                pass

        t3_items = self._ensure_tier3_loaded()
        promoted_map = self._promoted_tier3_map()
        t3_sources = dict(Counter(it["_source_dataset"] for it in t3_items))
        t3_files = (
            [p.name for p in sorted(CORPUS_EXTENDED_DIR.glob("*.jsonl"))]
            if CORPUS_EXTENDED_DIR.exists()
            else []
        )

        return {
            "num_artifacts": len(artifacts),
            "num_chunks": num_chunks,
            "num_kg_triples": total_triples,
            "local_ref_images_count": ref_count,
            "tiers": tier_dist,
            "dynasties": dyn_dist,
            "categories": cat_dist,
            "canonical_dynasties": CANONICAL_DYNASTIES,
            "canonical_categories": CANONICAL_CATEGORIES,
            "llm_ready": has_valid_llm_key(),
            "llm_model": os.environ.get("LLM_MODEL", "deepseek-chat"),
            "ook_holdout_count": len(load_ook_holdout_terms()),
            "staging_manifest": {
                "path": str(DEFAULT_MANIFEST_PATH.relative_to(ROOT)),
                "total": staging_total,
                "pending": staging_pending,
            },
            "tier3_corpus": {
                "dir": str(CORPUS_EXTENDED_DIR.relative_to(ROOT)),
                "total": len(t3_items),
                "promoted": len(promoted_map),
                "sources": t3_sources,
                "files": t3_files,
            },
            "video_experiments_count": len(self.list_video_experiments()),
        }

    def _ensure_tier3_loaded(self) -> list[dict[str, Any]]:
        with self._lock:
            if self._tier3_cache is not None:
                return self._tier3_cache
            items: list[dict[str, Any]] = []
            by_id: dict[str, dict[str, Any]] = {}
            if CORPUS_EXTENDED_DIR.exists():
                for fp in sorted(CORPUS_EXTENDED_DIR.glob("*.jsonl")):
                    ds = "npm_opendata" if "npm" in fp.name.lower() else "ciqi_vqa"
                    try:
                        with fp.open("r", encoding="utf-8") as f:
                            for line in f:
                                line = line.strip()
                                if not line:
                                    continue
                                rec = json.loads(line)
                                aid = rec.get("artifact_id", "")
                                if not aid or aid in by_id:
                                    continue
                                rec["_source_file"] = fp.name
                                rec["_source_dataset"] = ds
                                items.append(rec)
                                by_id[aid] = rec
                    except Exception:
                        continue
            self._tier3_cache = items
            self._tier3_by_id = by_id
            return items

    def _promoted_tier3_map(self) -> dict[str, str]:
        """Return mapping {bronze_id: core_artifact_id} for Tier-3 items already promoted into core KB."""
        with self._lock:
            core_artifacts = self.retriever.artifacts
            mapping: dict[str, str] = {}
            for aid, rec in core_artifacts.items():
                origin = (rec.get("metadata") or {}).get("promoted_from_tier3_id")
                if origin:
                    mapping[origin] = aid
                if aid in self._tier3_by_id:
                    mapping[aid] = aid
            return mapping

    def list_tier3(
        self,
        q: str = "",
        dynasty: str = "",
        category: str = "",
        source: str = "",
        page: int = 1,
        page_size: int = 20,
    ) -> dict[str, Any]:
        all_items = self._ensure_tier3_loaded()
        promoted_map = self._promoted_tier3_map()
        q_low = q.strip().lower()
        page = max(1, page)
        page_size = max(1, min(page_size, 100))

        dyn_counter: Counter[str] = Counter()
        cat_counter: Counter[str] = Counter()
        src_counter: Counter[str] = Counter()
        for rec in all_items:
            m = rec.get("metadata", {})
            dyn_counter[m.get("dynasty_norm") or normalize_dynasty(m.get("dynasty", ""))] += 1
            cat_counter[m.get("category_norm") or normalize_category(m.get("category", ""))] += 1
            src_counter[rec.get("_source_dataset", "other")] += 1

        filtered: list[dict[str, Any]] = []
        for rec in all_items:
            m = rec.get("metadata", {})
            vs = rec.get("visual_spec", {})
            ds = rec.get("_source_dataset", "other")
            dyn_norm = m.get("dynasty_norm") or normalize_dynasty(m.get("dynasty", ""))
            cat_norm = m.get("category_norm") or normalize_category(m.get("category", ""))
            if source and ds != source:
                continue
            if dynasty and dyn_norm != dynasty and dynasty not in (m.get("dynasty") or ""):
                continue
            if category and cat_norm != category and category not in (m.get("category") or ""):
                continue
            if q_low:
                passages = rec.get("source_passages") or []
                p0 = passages[0].get("content", "") if passages else ""
                hay = " ".join(
                    [
                        rec.get("artifact_id", ""),
                        m.get("name_zh", ""),
                        m.get("name_en", ""),
                        m.get("dynasty", ""),
                        m.get("collection_museum", ""),
                        vs.get("material_and_craft", ""),
                        p0[:220],
                    ]
                ).lower()
                if q_low not in hay:
                    continue
            filtered.append(rec)

        total = len(filtered)
        total_pages = max(1, (total + page_size - 1) // page_size)
        page = min(page, total_pages)
        start = (page - 1) * page_size
        page_slice = filtered[start : start + page_size]

        out_items: list[dict[str, Any]] = []
        for rec in page_slice:
            aid = rec["artifact_id"]
            m = rec.get("metadata", {})
            vs = rec.get("visual_spec", {})
            passages = rec.get("source_passages") or []
            raw_summary = (passages[0].get("content", "") if passages else "") or vs.get("shape_structure", "")
            sources = m.get("sources") or []
            out_items.append(
                {
                    "artifact_id": aid,
                    "name_zh": m.get("name_zh", aid),
                    "name_en": m.get("name_en", ""),
                    "dynasty": m.get("dynasty", ""),
                    "dynasty_norm": m.get("dynasty_norm") or normalize_dynasty(m.get("dynasty", "")),
                    "category": m.get("category", ""),
                    "category_norm": m.get("category_norm") or normalize_category(m.get("category", "")),
                    "collection_museum": m.get("collection_museum", ""),
                    "source_dataset": rec.get("_source_dataset", "other"),
                    "source_file": rec.get("_source_file", ""),
                    "source_url": (sources[0].get("url", "") if sources else ""),
                    "summary": raw_summary[:160],
                    "promoted": aid in promoted_map,
                    "promoted_artifact_id": promoted_map.get(aid),
                }
            )

        return {
            "items": out_items,
            "total": total,
            "corpus_total": len(all_items),
            "promoted_total": len(promoted_map),
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
            "dynasties": dict(dyn_counter.most_common()),
            "categories": dict(cat_counter.most_common()),
            "sources": dict(src_counter),
        }

    def get_tier3_detail(self, artifact_id: str) -> dict[str, Any] | None:
        self._ensure_tier3_loaded()
        rec = self._tier3_by_id.get(artifact_id)
        if not rec:
            return None
        promoted_map = self._promoted_tier3_map()
        m = rec.get("metadata", {})
        clean_rec = {k: v for k, v in rec.items() if not k.startswith("_")}
        return {
            "artifact_id": artifact_id,
            "source_dataset": rec.get("_source_dataset", "other"),
            "source_file": rec.get("_source_file", ""),
            "promoted": artifact_id in promoted_map,
            "promoted_artifact_id": promoted_map.get(artifact_id),
            "ook_collisions": check_ook_collision(m.get("name_zh", ""), m.get("aliases") or []),
            "record": enrich_record_sources(clean_rec),
        }

    def promote_tier3_to_tier2(
        self,
        bronze_id: str,
        use_llm: bool = True,
        allow_ook: bool = False,
    ) -> tuple[dict[str, Any], int]:
        self._ensure_tier3_loaded()
        rec = self._tier3_by_id.get(bronze_id)
        if not rec:
            return {"error": f"Tier-3 资料库中未找到记录：{bronze_id}"}, 404

        promoted_map = self._promoted_tier3_map()
        if bronze_id in promoted_map:
            return {
                "status": "already_promoted",
                "bronze_id": bronze_id,
                "artifact_id": promoted_map[bronze_id],
                "message": f"该文物已升级至核心库 ({promoted_map[bronze_id]})",
            }, 200

        m = rec.get("metadata", {})
        vs = rec.get("visual_spec", {})
        hc = rec.get("historical_context", {})
        name_zh = m.get("name_zh", bronze_id)
        ook_hits = check_ook_collision(name_zh, m.get("aliases") or [])
        if ook_hits and not allow_ook:
            return {
                "status": "blocked_ook",
                "error": "OOK 防污染拦截：" + "; ".join(ook_hits),
            }, 400

        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        passages = rec.get("source_passages") or []
        sources = m.get("sources") or []
        primary_src = sources[0] if sources else {}

        if use_llm and has_valid_llm_key():
            source_text_parts = [
                f"品名：{name_zh}",
                f"朝代：{m.get('dynasty', '')}",
                f"类别：{m.get('category', '')}",
                f"收藏机构：{m.get('collection_museum', '')}",
                f"尺寸：{vs.get('dimensions', '')}",
                f"材质与工艺：{vs.get('material_and_craft', '')}",
                f"器型与纹饰：{vs.get('shape_structure', '')}",
                f"历史背景：{hc.get('era_background', '')}",
            ]
            for p in passages:
                if p.get("content"):
                    source_text_parts.append(p["content"])
            item = {
                "artifact_id": None,
                "name_zh": name_zh,
                "dynasty": m.get("dynasty_norm") or m.get("dynasty", ""),
                "category": m.get("category_norm") or m.get("category", ""),
                "collection_museum": m.get("collection_museum", ""),
                "source_title": primary_src.get("title"),
                "source_institution": primary_src.get("institution_or_author") or m.get("collection_museum", ""),
                "source_url": primary_src.get("url"),
                "source_text": "\n".join(x for x in source_text_parts if x.strip()),
                "kb_tier": "silver",
            }
            res = ingest_single_item(
                item=item,
                schema=schema,
                model=os.environ.get("LLM_MODEL", "deepseek-chat"),
                overwrite=False,
                dry_run=False,
                allow_ook=allow_ook,
            )
            if res.get("status") not in {"ingested", "skipped_existing"}:
                return {"status": "failed", "error": res.get("reason") or "LLM 结构化升级失败"}, 400
            new_aid = res["artifact_id"]
            saved_fp = ARTIFACTS_DIR / f"{new_aid}.json"
            if saved_fp.exists():
                saved_rec = json.loads(saved_fp.read_text(encoding="utf-8"))
                saved_rec.setdefault("metadata", {})["promoted_from_tier3_id"] = bronze_id
                saved_rec["kb_tier"] = "silver"
                saved_fp.write_text(json.dumps(saved_rec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            self.reload_kb(rebuild=True)
            return {
                "status": "promoted",
                "mode": "llm_structured",
                "from_tier": "bronze",
                "to_tier": "silver",
                "bronze_id": bronze_id,
                "artifact_id": new_aid,
                "name_zh": res.get("name_zh", name_zh),
                "message": f"已通过 LLM 精编升级至 Tier-2 (Silver)：{res.get('name_zh', name_zh)} ({new_aid})",
            }, 200

        # Fast structured promotion (without LLM call)
        candidate = json.loads(json.dumps({k: v for k, v in rec.items() if not k.startswith("_")}))
        candidate["kb_tier"] = "silver"
        cm = candidate.setdefault("metadata", {})
        cm["dynasty_norm"] = normalize_dynasty(cm.get("dynasty_norm") or cm.get("dynasty", ""))
        cm["category_norm"] = normalize_category(cm.get("category_norm") or cm.get("category", ""))
        cm["promoted_from_tier3_id"] = bronze_id
        nc = candidate.setdefault("narrative_cues", {})
        src_ids = [s.get("source_id", "src_tier3") for s in (cm.get("sources") or []) if s.get("source_id")] or [
            "src_tier3"
        ]
        if not nc.get("suggested_shots"):
            nc["suggested_shots"] = [
                {
                    "shot_id": 1,
                    "shot_role": "establishing",
                    "scene_summary": f"博物馆静物镜头全景呈现{cm.get('dynasty_norm', '')}{name_zh}整体器型与材质特征。",
                    "key_entities": [name_zh, cm.get("category_norm", "文物")],
                    "primary_motion": "slow dolly-in across the authentic artifact in museum lighting",
                    "evidence_source_ids": src_ids[:1],
                },
                {
                    "shot_id": 2,
                    "shot_role": "detail",
                    "scene_summary": f"微距特写呈现{name_zh}局部工艺纹理与核心纹饰细节。",
                    "key_entities": [name_zh, *(candidate.get("visual_spec", {}).get("key_motifs") or [])[:2]],
                    "primary_motion": "gentle close-up tilt revealing surface craftsmanship and motifs",
                    "evidence_source_ids": src_ids[:1],
                },
            ]
        if not candidate.get("kg_triples"):
            candidate["kg_triples"] = extract_kg_triples(candidate)
        errs = basic_validate(candidate, schema)
        if errs:
            return {"status": "failed", "error": "Schema 校验未通过：" + "; ".join(errs[:3])}, 400

        out_fp = ARTIFACTS_DIR / f"{bronze_id}.json"
        out_fp.write_text(json.dumps(candidate, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        self.reload_kb(rebuild=True)
        return {
            "status": "promoted",
            "mode": "fast_structured",
            "from_tier": "bronze",
            "to_tier": "silver",
            "bronze_id": bronze_id,
            "artifact_id": bronze_id,
            "name_zh": name_zh,
            "message": f"已快速结构化升级至 Tier-2 (Silver)：{name_zh} ({bronze_id})",
        }, 200

    def promote_tier2_to_tier1(self, artifact_id: str, force: bool = False) -> tuple[dict[str, Any], int]:
        fp = ARTIFACTS_DIR / f"{artifact_id}.json"
        if not fp.exists():
            return {"error": f"核心知识库中未找到文物：{artifact_id}"}, 404
        rec = json.loads(fp.read_text(encoding="utf-8"))
        cur_tier = infer_kb_tier(rec)
        name_zh = rec.get("metadata", {}).get("name_zh", artifact_id)
        if cur_tier == "gold":
            return {
                "status": "already_gold",
                "artifact_id": artifact_id,
                "name_zh": name_zh,
                "message": f"{name_zh} 已经是 Tier-1 (Gold) 精编文物",
            }, 200

        ref_urls = self._resolve_ref_image_urls(artifact_id, rec)
        shots = rec.get("narrative_cues", {}).get("suggested_shots") or []
        missing: list[str] = []
        if not ref_urls:
            missing.append("缺少本地真品参考图（data/reference_images/<artifact_id>/）")
        if len(shots) < 2:
            missing.append(f"推荐分镜数不足 2 条（当前 {len(shots)} 条）")

        if missing and not force:
            return {
                "status": "needs_confirmation",
                "artifact_id": artifact_id,
                "name_zh": name_zh,
                "missing_requirements": missing,
                "message": "该文物尚未完全满足 Tier-1 (Gold) 推荐条件：" + "；".join(missing),
            }, 200

        rec["kb_tier"] = "gold"
        fp.write_text(json.dumps(rec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        self.reload_kb(rebuild=True)
        return {
            "status": "promoted",
            "from_tier": cur_tier,
            "to_tier": "gold",
            "artifact_id": artifact_id,
            "name_zh": name_zh,
            "message": f"已成功将 {name_zh} 升级为 Tier-1 (Gold) 核心精编文物并重建索引",
        }, 200

    def list_staging_manifest(self) -> list[dict[str, Any]]:
        if not DEFAULT_MANIFEST_PATH.exists():
            return []
        items = load_manifest(DEFAULT_MANIFEST_PATH)
        with self._lock:
            existing_ids = set(self.retriever.artifacts.keys())
        out = []
        for it in items:
            aid = it.get("artifact_id", "")
            out.append(
                {
                    "artifact_id": aid,
                    "name_zh": it.get("name_zh", ""),
                    "dynasty": it.get("dynasty", ""),
                    "category": it.get("category", ""),
                    "collection_museum": it.get("collection_museum", ""),
                    "source_url": it.get("source_url", ""),
                    "ingested": aid in existing_ids,
                }
            )
        return out

    def get_eval_summary(self, refresh: bool = False) -> dict[str, Any]:
        with self._lock:
            if self._eval_cache is not None and not refresh:
                return self._eval_cache

        retrieval = evaluate_retrieval(backend="tfidf", top_k=5)
        ook = evaluate_out_of_kb_rejection(backend="tfidf")
        # Enrich out_of_kb with per-query details for the frontend audit table
        if ook is not None and "details" not in ook:
            ook_details: list[dict[str, Any]] = []
            for entry in load_ook_holdout_terms():
                with self._lock:
                    pack = self.retriever.get_knowledge_pack(entry["query"], top_k=5, mode="hybrid")
                conf = pack.get("confidence") or {}
                matched = bool(pack.get("matched"))
                ook_details.append(
                    {
                        "qid": entry.get("qid", ""),
                        "query": entry.get("query", ""),
                        "category": entry.get("category", ""),
                        "rejected": not matched,
                        "matched_artifact_id": (pack.get("primary_artifact") or {}).get("artifact_id") if matched else None,
                        "closest_candidate": conf.get("closest_candidate"),
                        "max_vector_score": float(conf.get("max_vector_score") or 0.0),
                        "max_bm25_score": float(conf.get("max_bm25_score") or 0.0),
                    }
                )
            ook = {
                **ook,
                "num_queries": ook.get("queries", len(ook_details)),
                "details": ook_details,
            }
        plan_audits = audit_plan_comparisons()

        comparisons_detail: list[dict[str, Any]] = []
        if PLAN_COMPARISONS_DIR.exists():
            for fp in sorted(PLAN_COMPARISONS_DIR.glob("*_plan_comparison.json")):
                try:
                    comparisons_detail.append(json.loads(fp.read_text(encoding="utf-8")))
                except Exception:
                    pass

        payload = {
            "retrieval": retrieval,
            "out_of_kb": ook,
            "plan_audits": plan_audits,
            "plan_comparisons": comparisons_detail,
            "evaluated_at": datetime.now().isoformat(timespec="seconds"),
        }
        with self._lock:
            self._eval_cache = payload
        return payload

    def list_video_experiments(self) -> list[dict[str, Any]]:
        base = default_video_output_base()
        if not base.exists():
            return []
        experiments: list[dict[str, Any]] = []
        for report_fp in sorted(base.glob("**/comparison_report.json")):
            exp_dir = report_fp.parent
            if exp_dir.name.startswith("_archive"):
                continue
            try:
                report = json.loads(report_fp.read_text(encoding="utf-8"))
            except Exception:
                continue
            rel_dir = exp_dir.relative_to(base).as_posix()
            runs_out: list[dict[str, Any]] = []
            for run_key, run_meta in report.get("runs", {}).items():
                mp4_name = Path(run_meta.get("video_path", f"{run_key}.mp4")).name
                mp4_fp = exp_dir / mp4_name
                sheet_fp = exp_dir / f"{run_key}_sheet.jpg"
                runs_out.append(
                    {
                        "run_id": run_key,
                        "prompts_type": run_meta.get("prompts", ""),
                        "routing_mode": run_meta.get("routing_mode", ""),
                        "use_reference": bool(run_meta.get("use_reference", False)),
                        "total_frames": run_meta.get("total_frames", 0),
                        "duration_sec": run_meta.get("duration_sec", 0.0),
                        "shots": run_meta.get("shots", []),
                        "video_url": (
                            f"/media/videos/{urllib.parse.quote(f'{rel_dir}/{mp4_name}')}"
                            if mp4_fp.exists()
                            else None
                        ),
                        "sheet_url": (
                            f"/media/videos/{urllib.parse.quote(f'{rel_dir}/{sheet_fp.name}')}"
                            if sheet_fp.exists()
                            else None
                        ),
                    }
                )
            experiments.append(
                {
                    "experiment_id": rel_dir,
                    "title": exp_dir.name,
                    "engine_version": report.get("engine_version", "v3"),
                    "seed": report.get("seed"),
                    "max_carry_chain": report.get("max_carry_chain"),
                    "prompts": report.get("prompts", {}),
                    "runs": runs_out,
                }
            )
        return experiments


def _build_v5_overview() -> dict[str, Any]:
    """Assemble live Neo4j graph counts, region evidence assets, and full audio database."""
    neo4j_info: dict[str, Any] = {"connected": False, "error": None, "counts": {}}
    try:
        with Neo4jEvidenceStore() as store:
            if store.ping():
                rows = store.run_cypher(
                    """
                    CALL { MATCH (a:Artifact) RETURN count(a) AS artifacts }
                    CALL { MATCH (d:Dynasty)<-[:BELONGS_TO_DYNASTY]-(:Artifact) RETURN count(DISTINCT d) AS dynasties }
                    CALL { MATCH (m:Museum)<-[:HOUSED_IN]-(:Artifact) RETURN count(DISTINCT m) AS museums }
                    CALL { MATCH (p:Part) RETURN count(p) AS parts }
                    CALL { MATCH (m:Motif) RETURN count(m) AS motifs }
                    CALL { MATCH (c:Claim) RETURN count(c) AS claims }
                    CALL { MATCH (r:Region) RETURN count(r) AS regions }
                    CALL { MATCH (v:VisualAsset) RETURN count(v) AS visual_assets }
                    CALL { MATCH (au:AudioAsset) RETURN count(au) AS audio_assets }
                    CALL { MATCH (vd:VideoAsset) RETURN count(vd) AS video_assets }
                    CALL { MATCH (s:Source) RETURN count(s) AS sources }
                    RETURN artifacts, dynasties, museums, parts, motifs, claims, regions, visual_assets, audio_assets, video_assets, sources
                    """
                )
                neo4j_info["connected"] = True
                neo4j_info["counts"] = rows[0] if rows else {}
    except (Neo4jConnectionError, Exception) as exc:
        neo4j_info["error"] = str(exc)

    artifact_labels: dict[str, str] = {}
    if ARTIFACTS_DIR.exists():
        for af in sorted(ARTIFACTS_DIR.glob("*.json")):
            try:
                doc = json.loads(af.read_text(encoding="utf-8"))
                aid = doc.get("artifact_id")
                name_zh = (doc.get("metadata") or {}).get("name_zh")
                if aid and name_zh:
                    artifact_labels[str(aid)] = str(name_zh)
            except Exception:
                continue

    region_registries: list[dict[str, Any]] = []
    if EVIDENCE_CONFIGS_DIR.exists():
        for reg_fp in sorted(EVIDENCE_CONFIGS_DIR.glob("*_regions.json")):
            reg = json.loads(reg_fp.read_text(encoding="utf-8"))
            aid = reg.get("artifact_id", reg_fp.stem)
            items = []
            for r in reg.get("regions", []):
                rid = r["region_id"]
                crop_path = EVIDENCE_ASSETS_DIR / aid / f"{rid}.jpg"
                items.append(
                    {
                        "region_id": rid,
                        "part_or_motif": r.get("part_or_motif"),
                        "view_type": r.get("view_type"),
                        "human_verified": bool(r.get("human_verified", False)),
                        "notes": r.get("notes", ""),
                        "image_url": f"/media/evidence/{aid}/{rid}.jpg" if crop_path.exists() else None,
                    }
                )
            region_registries.append({"artifact_id": aid, "regions": items})

    audio_assets: list[dict[str, Any]] = []
    audio_reference_records: list[dict[str, Any]] = []
    for reg_path in (AUDIO_REGISTRY_PATH, AUDIO_DIR / "local_academic_registry.json"):
        if not reg_path.exists():
            continue
        raw_audio = json.loads(reg_path.read_text(encoding="utf-8"))
        for item in raw_audio.get("assets", []):
            rel = str(item.get("rel_path", ""))
            audio_url = None
            if rel.startswith("data/audio/"):
                sub = rel[len("data/audio/") :]
                m4a_companion = AUDIO_DIR / "web_playable" / f"{Path(sub).stem}.m4a"
                if sub.endswith(".ogg") and m4a_companion.is_file():
                    audio_url = f"/media/audio/{urllib.parse.quote(f'web_playable/{m4a_companion.name}')}"
                elif (AUDIO_DIR / sub).is_file():
                    audio_url = f"/media/audio/{urllib.parse.quote(sub)}"
            audio_assets.append({**item, "audio_url": audio_url})
        audio_reference_records.extend(raw_audio.get("reference_records", []))

    video_assets: list[dict[str, Any]] = []
    video_reference_records: list[dict[str, Any]] = []
    for reg_path in (VIDEO_REGISTRY_PATH, REFERENCE_VIDEOS_DIR / "local_academic_registry.json"):
        if not reg_path.exists():
            continue
        raw_vid = json.loads(reg_path.read_text(encoding="utf-8"))
        for item in raw_vid.get("assets", []):
            rel = str(item.get("rel_path", ""))
            video_url = None
            if rel.startswith("data/reference_videos/"):
                sub = rel[len("data/reference_videos/") :]
                if (REFERENCE_VIDEOS_DIR / sub).is_file():
                    video_url = f"/media/ref_videos/{urllib.parse.quote(sub)}"
            video_assets.append({**item, "video_url": video_url})
        video_reference_records.extend(raw_vid.get("reference_records", []))

    return {
        "neo4j": neo4j_info,
        "artifact_labels": artifact_labels,
        "region_registries": region_registries,
        "audio_assets": audio_assets,
        "audio_reference_records": audio_reference_records,
        "video_assets": video_assets,
        "video_reference_records": video_reference_records,
    }


STATE = WorkbenchState()


FEATURED_FILM_ARTIFACTS: list[dict[str, Any]] = [
    {
        "artifact_id": "tang_gilt_silver_ewer",
        "name_zh": "鎏金舞马衔杯纹银壶",
        "tag": "基准成片",
        "sample_query": "为唐代鎏金舞马衔杯纹银壶生成一段20秒的文物介绍视频，突出提梁银链、舞马纹饰和衔杯细节",
    },
    {
        "artifact_id": "qin_kneeling_archer",
        "name_zh": "秦始皇陵跪射武士俑",
        "tag": "阶段一验证",
        "sample_query": "为秦始皇兵马俑跪射俑生成一段20秒的文物介绍视频，突出铠甲细节和鞋底纹理",
    },
    {
        "artifact_id": "tang_sancai_camel_musicians",
        "name_zh": "唐三彩载乐骆驼俑",
        "tag": "阶段一验证",
        "sample_query": "为唐三彩骆驼载乐俑生成一段20秒的文物介绍视频，突出双峰骆驼、彩毯平台与乐伎歌舞细节",
    },
    {
        "artifact_id": "five_dynasties_han_xizai_night_banquet",
        "name_zh": "五代顾闳中《韩熙载夜宴图》",
        "tag": "阶段一验证",
        "sample_query": "为五代南唐韩熙载夜宴图生成一段20秒的文物介绍视频，依次展现听乐、观舞、清吹与散宴长卷意境",
    },
]


def _resolve_film_python() -> str:
    venv_py = ROOT / ".venv-film" / "bin" / "python"
    if venv_py.is_file():
        return str(venv_py)
    return sys.executable


def _film_shot_inputs(shot: dict, plan: dict) -> dict:
    """Resolve inputs by actual clip, including reused shots in hybrid edits."""
    source = shot.get("visual_source")
    if not source:
        return {}
    path = (ROOT / source).resolve()

    def image_url(image: Path, base: Path, prefix: str):
        image = image.resolve()
        if (image.is_relative_to(base.resolve()) and image.is_file()
                and image.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}):
            return prefix + urllib.parse.quote(image.relative_to(base.resolve()).as_posix())
        return None

    if path.suffix.lower() != ".mp4":
        return dict(input_kind="photo", reference_url=image_url(path, REFERENCE_IMAGES_DIR, "/media/refs/"),
                    motion=shot.get("motion"), start=shot.get("start"), end=shot.get("end"))

    info = {"input_kind": "clip"}
    if not path.is_relative_to(VIDEOS_DIR.resolve()):
        return info
    try:
        clip_id = int(path.stem.removeprefix("shot_"))
        base = path.parent
        if base.name.endswith("_shots") and (base.parent / "v5_comparison_report.json").is_file():
            report = json.loads((base.parent / "v5_comparison_report.json").read_text())
            run = report["runs"][base.name.removesuffix("_shots")]
            shot = next(j for j in run["shots"] if int(j["shot_id"]) == clip_id)
            ref = shot.get("reference_image")
            info.update(model=report.get("base_model"),
                        reference_url=image_url(ROOT / ref, EVIDENCE_ASSETS_DIR, "/media/evidence/") if ref else None,
                        params={"seed": report["seed"], "fps": report["fps"], "frames": shot["frames_kept"]})
            return info
        if base.name == "clips" and (base.parent / "manifest.json").is_file():
            base = base.parent
            config = json.loads((base / "manifest.json").read_text())
        elif base.name == "clips" and (base.parent / f"shot_{clip_id:02d}" / "job.json").is_file():
            base = base.parent
            job_doc = json.loads((base / f"shot_{clip_id:02d}" / "job.json").read_text())
            res_doc = json.loads(path.with_suffix(".json").read_text()) if path.with_suffix(".json").is_file() else {}
            eng = str(res_doc.get("engine") or "vace")
            config = {"engine": "vace" if "vace" in eng else eng, "shots": [job_doc]}
        else:
            config = json.loads((base / "jobs.json").read_text())
        if config.get("artifact_id") and config["artifact_id"] != plan.get("artifact_id"):
            return info
        job = next(j for j in config["shots"] if int(j["shot_id"]) == clip_id)
        ref = job.get("ref_image") or job.get("reference_image") or (
            (job.get("reference_images") or [None])[0]
        )
        engine = config.get("engine")
        model = config.get("model") or {
            "wan": "Wan2.2-TI2V-5B",
            "vace": "Wan2.1-VACE-1.3B",
            "causvid": "CausVid 1.3B",
            "gemini": "Gemini Omni 1.2 Flash",
            "seedance": "Seedance",
        }.get(engine)
        info.update(model=model, prompt=job.get("prompt") or job.get("shot_prompt_en"),
                    negative=job.get("negative"), reference_url=image_url(base / ref, VIDEOS_DIR, "/media/videos/") if ref else None,
                    params={k: job.get(k, config.get(k)) for k in
                            ("duration", "resolution", "seed", "frames", "num_latent_frames", "steps", "guide_scale", "shift", "max_area")
                            if job.get(k, config.get(k)) is not None})
        result = path.with_name(path.stem + "_result.json")
        if not result.is_file():
            result = path.with_suffix(".json")
        if result.is_file():
            metrics = json.loads(result.read_text())
            if len(metrics.get("shape", [])) == 4:
                info["params"].update(width=metrics["shape"][3], height=metrics["shape"][2],
                                      fps=metrics.get("fps"))
            if metrics.get("inference_sec"):
                info["params"]["sec"] = round(float(metrics["inference_sec"]), 1)
            if metrics.get("peak_allocated_bytes"):
                info["params"]["vram_gb"] = round(float(metrics["peak_allocated_bytes"]) / (1024 ** 3), 2)
    except (OSError, ValueError, KeyError, TypeError, StopIteration, AttributeError):
        pass  # Imported MP4s may not have a recoverable generation manifest.
    return info


def _list_rendered_films() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    if not VIDEOS_DIR.is_dir():
        return items
    candidates = [
        p.parent
        for p in VIDEOS_DIR.glob("*/film_plan.json")
        if (p.parent / "film.mp4").is_file()
        and (p.parent / "README.md").is_file()
        and not (p.parent / ".archived").exists()
    ]
    candidates.sort(key=lambda d: d.stat().st_mtime, reverse=True)
    for folder in candidates:
        fid = folder.name
        plan_file = folder / "film_plan.json"
        frames_file = folder / "frames.json"
        entry: dict[str, Any] = {
            "film_id": fid,
            "artifact_id": None,
            "name": fid,
            "title": fid,
            "url": f"/media/videos/{fid}/film.mp4",
            "sheet_url": f"/media/videos/{fid}/film_sheet.jpg" if (folder / "film_sheet.jpg").is_file() else None,
            "srt_url": f"/media/videos/{fid}/subtitles.srt" if (folder / "subtitles.srt").is_file() else None,
            "ass_url": f"/media/videos/{fid}/subtitles.ass" if (folder / "subtitles.ass").is_file() else None,
            "readme_url": f"/media/videos/{fid}/README.md",
            "voice": None,
            "duration": None,
            "fps": 24,
            "planner_provider": None,
            "subtitle_mode": None,
            "subtitle_aligner": None,
            "visual_mode": "authentic_photo",
            "music_credit": None,
            "shots": [],
            "audit": None,
        }
        if plan_file.is_file():
            try:
                p_data = json.loads(plan_file.read_text(encoding="utf-8"))
                shots_raw = p_data.get("shots") or []
                has_model_clip = any(
                    str(s.get("visual_source") or "").lower().endswith(".mp4")
                    for s in shots_raw
                )
                has_photo = any(
                    s.get("visual_kind") == "authentic_photo"
                    or (
                        s.get("visual_source")
                        and not str(s.get("visual_source")).lower().endswith(".mp4")
                    )
                    for s in shots_raw
                )
                declared_vmode = p_data.get("visual_mode")
                if declared_vmode in {"photo", "model", "hybrid"}:
                    vmode = declared_vmode
                elif has_model_clip and has_photo:
                    vmode = "hybrid"
                elif has_model_clip:
                    vmode = "model"
                else:
                    vmode = "photo"
                sub_meta = p_data.get("subtitles") or {}
                entry.update(
                    {
                        "artifact_id": p_data.get("artifact_id"),
                        "name": p_data.get("name") or fid,
                        "title": p_data.get("title") or p_data.get("name") or fid,
                        "voice": p_data.get("voice"),
                        "duration": p_data.get("duration"),
                        "fps": p_data.get("fps") or 24,
                        "planner_provider": p_data.get("planner_provider")
                        or p_data.get("planner_used")
                        or ("static_config" if fid.startswith("ewer_film_") else None),
                        "subtitle_mode": p_data.get("subtitle_mode") or "pil",
                        "subtitle_aligner": sub_meta.get("aligner"),
                        "visual_mode": vmode,
                        "user_prompt": p_data.get("user_prompt"),
                        "evidence_mode": p_data.get("evidence_mode"),
                        "av_alignment_metrics": p_data.get("av_alignment_metrics"),
                        "video_engine": p_data.get("video_engine"),
                        "music_credit": p_data.get("music_credit"),
                        "shots": [
                            {
                                "shot_id": idx,
                                "label": s.get("label") or f"镜头 {idx}",
                                "role": s.get("role") or "",
                                "line": s.get("line") or "",
                                "duration_sec": round(
                                    float(s.get("frames", 0)) / float(p_data.get("fps") or 24), 2
                                )
                                if s.get("frames")
                                else s.get("seconds"),
                                "visual_source": s.get("visual_source"),
                                "inputs": _film_shot_inputs(s, p_data),
                                "region_id": s.get("region_id")
                                or (s.get("semantic") or {}).get("target_region_id"),
                            }
                            for idx, s in enumerate(shots_raw, 1)
                        ],
                    }
                )
            except Exception:
                pass
        if frames_file.is_file():
            try:
                f_data = json.loads(frames_file.read_text(encoding="utf-8"))
                summary = f_data.get("summary") or {}
                entry["audit"] = {
                    "count": summary.get("count"),
                    "black_count": len(summary.get("black") or []),
                    "duplicate_count": len(summary.get("duplicate") or []),
                }
            except Exception:
                pass
        items.append(entry)
    return items


def _discover_shot_clip_dirs() -> list[dict[str, Any]]:
    dirs: list[dict[str, Any]] = []
    if not VIDEOS_DIR.is_dir():
        return dirs
    for first_clip in sorted(VIDEOS_DIR.rglob("shot_01.mp4")):
        parent = first_clip.parent
        rel = str(parent.relative_to(ROOT))
        count = len(list(parent.glob("shot_*.mp4")))
        dirs.append({"rel_path": rel, "label": parent.name, "clip_count": count})
    return dirs


class HeritageFlowRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
        # Concise structured access log
        sys.stderr.write(f"[{datetime.now().strftime('%H:%M:%S')}] {self.command} {self.path} -> {args[1] if len(args) > 1 else ''}\n")

    def _send_cors_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def _send_json(self, data: Any, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self._send_cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def _serve_file_with_range(self, file_path: Path) -> None:
        if not file_path.exists() or not file_path.is_file():
            self._send_json({"error": "File not found"}, status=404)
            return

        file_size = file_path.stat().st_size
        ctype, _ = mimetypes.guess_type(str(file_path))
        ctype = ctype or "application/octet-stream"
        range_header = self.headers.get("Range")

        if range_header:
            m = re.match(r"bytes=(\d*)-(\d*)", range_header.strip())
            if m:
                start_s, end_s = m.groups()
                start = int(start_s) if start_s else 0
                end = int(end_s) if end_s else file_size - 1
                end = min(end, file_size - 1)
                if start > end or start >= file_size:
                    self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                    self.send_header("Content-Range", f"bytes */{file_size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                chunk_len = end - start + 1
                self.send_response(HTTPStatus.PARTIAL_CONTENT)
                self._send_cors_headers()
                self.send_header("Content-Type", ctype)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
                self.send_header("Content-Length", str(chunk_len))
                self.end_headers()
                with file_path.open("rb") as f:
                    f.seek(start)
                    remaining = chunk_len
                    while remaining > 0:
                        buf = f.read(min(65536, remaining))
                        if not buf:
                            break
                        self.wfile.write(buf)
                        remaining -= len(buf)
                return

        self.send_response(HTTPStatus.OK)
        self._send_cors_headers()
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(file_size))
        self.end_headers()
        with file_path.open("rb") as f:
            while True:
                buf = f.read(65536)
                if not buf:
                    break
                self.wfile.write(buf)

    def _safe_subpath(self, base_dir: Path, rel_path: str) -> Path | None:
        decoded = urllib.parse.unquote(rel_path).lstrip("/")
        candidate = (base_dir / decoded).resolve()
        try:
            candidate.relative_to(base_dir.resolve())
        except ValueError:
            return None
        return candidate

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(HTTPStatus.NO_CONTENT)
        self._send_cors_headers()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        try:
            if path == "/api/films":
                self._send_json(
                    {
                        "films": _list_rendered_films(),
                        "featured_artifacts": FEATURED_FILM_ARTIFACTS,
                        "shot_clip_dirs": _discover_shot_clip_dirs(),
                    }
                )
                return

            if path == "/api/health":
                self._send_json({"ok": True, "service": "HeritageFlow Thin API"})
                return

            if path == "/api/overview":
                self._send_json(STATE.get_overview())
                return

            if path == "/api/artifacts":
                items = STATE.list_artifacts(
                    q=qs.get("q", [""])[0],
                    dynasty=qs.get("dynasty", [""])[0],
                    category=qs.get("category", [""])[0],
                    tier=qs.get("tier", [""])[0],
                )
                self._send_json({"items": items, "total": len(items)})
                return

            if path.startswith("/api/artifacts/"):
                aid = urllib.parse.unquote(path[len("/api/artifacts/") :]).strip("/")
                detail = STATE.get_artifact_detail(aid)
                if not detail:
                    self._send_json({"error": f"Artifact not found: {aid}"}, status=404)
                    return
                self._send_json(detail)
                return

            if path == "/api/kb/staging":
                items = STATE.list_staging_manifest()
                self._send_json({"items": items, "total": len(items)})
                return

            if path == "/api/kb/tier3":
                res = STATE.list_tier3(
                    q=qs.get("q", [""])[0],
                    dynasty=qs.get("dynasty", [""])[0],
                    category=qs.get("category", [""])[0],
                    source=qs.get("source", [""])[0],
                    page=int(qs.get("page", ["1"])[0] or "1"),
                    page_size=int(qs.get("page_size", ["20"])[0] or "20"),
                )
                self._send_json(res)
                return

            if path.startswith("/api/kb/tier3/"):
                aid = urllib.parse.unquote(path[len("/api/kb/tier3/") :]).strip("/")
                detail = STATE.get_tier3_detail(aid)
                if not detail:
                    self._send_json({"error": f"Tier-3 item not found: {aid}"}, status=404)
                    return
                self._send_json(detail)
                return

            if path == "/api/eval/summary":
                refresh = qs.get("refresh", ["0"])[0] in {"1", "true", "yes"}
                self._send_json(STATE.get_eval_summary(refresh=refresh))
                return

            if path == "/api/videos/experiments":
                self._send_json({"experiments": STATE.list_video_experiments()})
                return

            if path == "/api/tasks":
                limit = int(qs.get("limit", ["50"])[0] or "50")
                self._send_json(STATE.tasks.list_tasks(limit=limit))
                return

            if path.startswith("/api/tasks/"):
                tid = path[len("/api/tasks/") :].strip("/")
                t = STATE.tasks.get_task(tid)
                if not t:
                    self._send_json({"error": f"Task not found: {tid}"}, status=404)
                    return
                self._send_json(t)
                return

            if path == "/api/v5/graph":
                aid = qs.get("artifact_id", [""])[0]
                if not STATE.get_artifact_detail(aid):
                    self._send_json({"error": "未找到文物档案"}, status=404)
                    return
                try:
                    with Neo4jEvidenceStore() as store:
                        graph = store.catalog_graph(aid)
                except Neo4jConnectionError:
                    self._send_json({"error": "Neo4j 查询失败，请检查本地服务。"}, status=503)
                    return
                if not graph:
                    self._send_json({"error": "尚未同步该文物，请运行 python3 -m src.kb.neo4j_store --import-catalog"}, status=404)
                    return
                try:
                    regions = load_region_registry(aid)["regions"]
                except FileNotFoundError:
                    regions = []
                for item in graph["evidence"]:
                    item["images"] = [
                        f"/media/evidence/{aid}/{region['region_id']}.jpg"
                        for region in regions
                        if region["part_or_motif"] == item["target"]
                        and (EVIDENCE_ASSETS_DIR / aid / f"{region['region_id']}.jpg").is_file()
                    ]
                self._send_json(graph)
                return

            if path == "/api/v5/overview":
                self._send_json(_build_v5_overview())
                return

            if path.startswith("/media/evidence/"):
                target = self._safe_subpath(EVIDENCE_ASSETS_DIR, path[len("/media/evidence/") :])
                if not target:
                    self._send_json({"error": "Invalid evidence path"}, status=400)
                    return
                self._serve_file_with_range(target)
                return

            if path.startswith("/media/videos/"):
                target = self._safe_subpath(default_video_output_base(), path[len("/media/videos/") :])
                if not target:
                    self._send_json({"error": "Invalid media path"}, status=400)
                    return
                self._serve_file_with_range(target)
                return

            if path.startswith("/media/refs/"):
                target = self._safe_subpath(REFERENCE_IMAGES_DIR, path[len("/media/refs/") :])
                if not target:
                    self._send_json({"error": "Invalid reference path"}, status=400)
                    return
                self._serve_file_with_range(target)
                return

            if path.startswith("/media/audio/"):
                target = self._safe_subpath(AUDIO_DIR, path[len("/media/audio/") :])
                if not target:
                    self._send_json({"error": "Invalid audio path"}, status=400)
                    return
                self._serve_file_with_range(target)
                return

            if path.startswith("/media/ref_videos/"):
                target = self._safe_subpath(REFERENCE_VIDEOS_DIR, path[len("/media/ref_videos/") :])
                if not target:
                    self._send_json({"error": "Invalid reference video path"}, status=400)
                    return
                self._serve_file_with_range(target)
                return

            # Never serve SPA index.html for unknown /api/* routes
            if path.startswith("/api/"):
                self._send_json({"error": f"Unknown API endpoint: {path}"}, status=404)
                return

            # Static SPA fallback when web/dist is built
            if WEB_DIST_DIR.exists():
                rel = "index.html" if path in {"", "/"} else path.lstrip("/")
                target = self._safe_subpath(WEB_DIST_DIR, rel)
                if target and target.exists() and target.is_file():
                    self._serve_file_with_range(target)
                    return
                index_fp = WEB_DIST_DIR / "index.html"
                if index_fp.exists():
                    self._serve_file_with_range(index_fp)
                    return

            self._send_json(
                {
                    "error": "Not found",
                    "hint": "API routes live under /api/*. Build frontend with `cd web && npm run build` or run Vite dev server.",
                },
                status=404,
            )
        except Exception as exc:
            self._send_json({"error": str(exc)}, status=500)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path

        try:
            body = self._read_json_body()
            # A third-party web page must not be able to start or replay paid jobs.
            if path == "/api/films/generate" or path.endswith("/retry"):
                origin = self.headers.get("Origin")
                if origin and urllib.parse.urlsplit(origin).hostname not in {"localhost", "127.0.0.1", "::1"}:
                    self._send_json({"error": "请从本机工作台提交任务"}, status=403)
                    return

            if path == "/api/search":
                query = (body.get("query") or "").strip()
                if not query:
                    self._send_json({"error": "query 不能为空"}, status=400)
                    return
                mode = body.get("mode", "hybrid")
                top_k = int(body.get("top_k", 5))
                dynasty = body.get("dynasty") or None
                museum = body.get("museum") or None

                t0 = time.perf_counter()
                with STATE._lock:
                    pack = STATE.retriever.get_knowledge_pack(
                        query=query, top_k=top_k, mode=mode, dynasty=dynasty, museum=museum
                    )
                    hits = STATE.retriever.search(
                        query=query, top_k=top_k, mode=mode, dynasty=dynasty, museum=museum
                    )
                elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                self._send_json({"elapsed_ms": elapsed_ms, "knowledge_pack": pack, "raw_hits": hits})
                return

            if path == "/api/plan":
                query = (body.get("query") or "").strip()
                if not query:
                    self._send_json({"error": "query 不能为空"}, status=400)
                    return
                retrieval_mode = body.get("retrieval_mode", "hybrid")
                planner_mode = body.get("planner_mode", "llm")
                if planner_mode not in {"offline", "llm", "auto"}:
                    planner_mode = "llm"
                top_k = int(body.get("top_k", 5))
                export_bundle = bool(body.get("export_bundle", True))
                num_shots_raw = body.get("num_shots")
                num_shots = int(num_shots_raw) if num_shots_raw not in (None, "", 0) else None
                shot_latents_raw = body.get("shot_latent_frames")
                shot_latents = int(shot_latents_raw) if shot_latents_raw not in (None, "", 0) else 21

                t0 = time.perf_counter()
                with STATE._lock:
                    pack = STATE.retriever.get_knowledge_pack(query=query, top_k=top_k, mode=retrieval_mode)
                if not pack.get("matched"):
                    self._send_json(
                        {
                            "matched": False,
                            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                            "knowledge_pack": pack,
                            "plan": None,
                        }
                    )
                    return

                plan = generate_plan(
                    user_request=query,
                    knowledge_pack=pack,
                    planner_mode=planner_mode,
                    prefer_dynamic=(planner_mode == "llm" or num_shots is not None),
                    num_shots=num_shots,
                    default_latent_frames=shot_latents,
                )
                exported_paths: dict[str, str] = {}
                if export_bundle:
                    bundle = export_causvid_bundle(plan)
                    exported_paths = {k: str(v.relative_to(ROOT)) for k, v in bundle.items()}

                aid = plan["target_artifact"]["artifact_id"]
                rec = STATE.retriever.artifacts.get(aid)
                ref_urls = STATE._resolve_ref_image_urls(aid, rec) if rec else []

                cli_parts = [
                    f'python3 run_demo.py --query "{query}"',
                    f"--planner {planner_mode}",
                    "--mode ours",
                ]
                if num_shots is not None:
                    cli_parts.append(f"--num-shots {num_shots}")
                cli_cmd = " ".join(cli_parts)
                self._send_json(
                    {
                        "matched": True,
                        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                        "knowledge_pack": pack,
                        "plan": plan,
                        "exported": exported_paths,
                        "reference_image_urls": ref_urls,
                        "cli_command": cli_cmd,
                    }
                )
                return

            if path == "/api/kb/ingest":
                name_zh = (body.get("name_zh") or "").strip()
                source_text = (body.get("source_text") or "").strip()
                if not name_zh or not source_text:
                    self._send_json({"error": "请填写文物名称与权威介绍文本"}, status=400)
                    return
                if not has_valid_llm_key():
                    self._send_json({"error": "未配置有效的 LLM API Key（请检查 .env）"}, status=400)
                    return

                dry_run = bool(body.get("dry_run", False))
                overwrite = bool(body.get("overwrite", False))
                allow_ook = bool(body.get("allow_ook", False))
                schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
                item = {
                    "artifact_id": (body.get("artifact_id") or "").strip() or None,
                    "name_zh": name_zh,
                    "dynasty": (body.get("dynasty") or "").strip(),
                    "category": (body.get("category") or "").strip(),
                    "collection_museum": (body.get("collection_museum") or "").strip(),
                    "source_title": (body.get("source_title") or "").strip() or None,
                    "source_institution": (body.get("source_institution") or body.get("collection_museum") or "").strip() or None,
                    "source_url": (body.get("source_url") or "").strip() or None,
                    "source_text": source_text,
                    "kb_tier": body.get("kb_tier") or "silver",
                }
                result = ingest_single_item(
                    item=item,
                    schema=schema,
                    model=os.environ.get("LLM_MODEL", "deepseek-chat"),
                    overwrite=overwrite,
                    dry_run=dry_run,
                    allow_ook=allow_ook,
                )
                if result["status"] == "ingested":
                    STATE.reload_kb(rebuild=True)
                status_code = 200 if result["status"] in {"ingested", "dry_run_ok", "skipped_existing"} else 400
                self._send_json(result, status=status_code)
                return

            if path == "/api/kb/batch-ingest":
                limit = int(body.get("limit", 5))
                workers = max(1, min(int(body.get("workers", 3)), 6))
                dry_run = bool(body.get("dry_run", False))
                only_ids = body.get("only_ids") or []
                cmd = [
                    sys.executable,
                    "-m",
                    "src.kb.batch_ingest",
                    "--manifest",
                    str(DEFAULT_MANIFEST_PATH),
                    "--workers",
                    str(workers),
                ]
                if limit > 0 and not only_ids:
                    cmd.extend(["--limit", str(limit)])
                if only_ids:
                    cmd.append("--only-ids")
                    cmd.extend(str(x) for x in only_ids)
                if dry_run:
                    cmd.append("--dry-run")

                title = f"批量入库 Tier-2 ({'Dry-Run ' if dry_run else ''}{len(only_ids) if only_ids else f'limit={limit}'})"
                task = STATE.tasks.enqueue_subprocess(
                    kind="batch_ingest",
                    title=title,
                    cmd=cmd,
                    query=f"only_ids={len(only_ids)}" if only_ids else f"limit={limit}",
                    params={"limit": limit, "workers": workers, "dry_run": dry_run, "only_ids": only_ids},
                    on_success=(lambda: STATE.reload_kb(rebuild=False)) if not dry_run else None,
                )
                self._send_json(task, status=202)
                return

            if path == "/api/kb/rebuild-index":
                res = STATE.reload_kb(rebuild=True)
                self._send_json(res)
                return

            if path == "/api/kb/promote":
                direction = (body.get("direction") or "").strip()
                aid = (body.get("artifact_id") or "").strip()
                if not aid:
                    self._send_json({"error": "artifact_id 不能为空"}, status=400)
                    return
                if direction == "tier3_to_tier2":
                    use_llm = bool(body.get("use_llm", True))
                    allow_ook = bool(body.get("allow_ook", False))
                    res, status_code = STATE.promote_tier3_to_tier2(
                        bronze_id=aid,
                        use_llm=use_llm,
                        allow_ook=allow_ook,
                    )
                    self._send_json(res, status=status_code)
                    return
                if direction == "tier2_to_tier1":
                    force = bool(body.get("force", False))
                    res, status_code = STATE.promote_tier2_to_tier1(artifact_id=aid, force=force)
                    self._send_json(res, status=status_code)
                    return
                self._send_json(
                    {"error": f"不支持的升级方向：{direction}（可选 tier3_to_tier2 / tier2_to_tier1）"},
                    status=400,
                )
                return

            if path == "/api/films/generate":
                artifact_query = str(
                    body.get("artifact") or body.get("query") or "tang_gilt_silver_ewer"
                ).strip()
                if not artifact_query:
                    self._send_json({"error": "artifact 或 query 不能为空"}, status=400)
                    return
                planner = str(body.get("planner") or "auto").strip()
                if planner not in {"auto", "llm", "offline", "static"}:
                    self._send_json({"error": f"不支持的 planner 模式：{planner}"}, status=400)
                    return
                tts_engine = str(body.get("tts_engine") or "auto").strip()
                if tts_engine not in {"auto", "gemini", "say"}:
                    self._send_json({"error": f"不支持的 tts_engine：{tts_engine}"}, status=400)
                    return
                subtitle_mode = str(body.get("subtitle_mode") or "ass").strip()
                if subtitle_mode not in {"ass", "pil"}:
                    self._send_json({"error": f"不支持的 subtitle_mode：{subtitle_mode}"}, status=400)
                    return
                try:
                    target_duration = float(body.get("target_duration") or 20.0)
                except Exception:
                    target_duration = 20.0
                target_duration = max(12.0, min(35.0, target_duration))

                from src.planner.film_narrative_planner import resolve_artifact_id

                try:
                    resolved_id = resolve_artifact_id(artifact_query, STATE.retriever)
                except ValueError as exc:
                    self._send_json({"error": str(exc)}, status=422)
                    return

                cmd = [
                    _resolve_film_python(),
                    "-m",
                    "src.engine.run_film",
                    "--artifact",
                    resolved_id,
                    "--planner",
                    planner,
                    "--target-duration",
                    f"{target_duration:.1f}",
                    "--tts-engine",
                    tts_engine,
                    "--subtitle-mode",
                    subtitle_mode,
                ]
                user_prompt = str(body.get("prompt") or "").strip()
                if not user_prompt and artifact_query != resolved_id:
                    user_prompt = artifact_query
                if user_prompt:
                    cmd.extend(["--prompt", user_prompt])

                shot_clips_rel = str(body.get("shot_clips_dir") or "").strip()
                visual_mode = str(body.get("visual_mode") or "auto").strip()
                if visual_mode not in {"auto", "photo", "model", "hybrid"}:
                    self._send_json({"error": f"不支持的 visual_mode：{visual_mode}"}, status=400)
                    return
                engine = body.get("video_engine")
                if engine is not None:
                    if engine not in ("causvid", "wan", "vace", "seedance", "gemini") or shot_clips_rel or visual_mode not in ("auto", "model"):
                        self._send_json({"error": "请选择单一视频模型，不能同时导入素材"}, status=400)
                        return
                    if engine == "seedance":
                        from src.engine.seedance import settings
                        try:
                            settings()
                        except ValueError as exc:
                            self._send_json({"error": str(exc)}, status=400)
                            return
                    elif engine == "gemini":
                        from src.engine.gemini_video import settings
                        try:
                            settings()
                        except ValueError as exc:
                            self._send_json({"error": str(exc)}, status=400)
                            return
                    cmd.extend(["--video-engine", engine])
                cmd.extend(["--visual-mode", visual_mode])

                hybrid_shots = str(body.get("hybrid_model_shots") or "").strip()
                if hybrid_shots:
                    cmd.extend(["--hybrid-model-shots", hybrid_shots])

                if shot_clips_rel:
                    outputs_root = (ROOT / "outputs").resolve()
                    clip_dir = (ROOT / shot_clips_rel).resolve()
                    if not (clip_dir == outputs_root or outputs_root in clip_dir.parents) or not clip_dir.is_dir():
                        self._send_json(
                            {"error": "shot_clips_dir 必须位于 outputs/ 下的有效目录"},
                            status=400,
                        )
                        return
                    cmd.extend(["--shot-clips", str(clip_dir)])

                short_label = artifact_query if len(artifact_query) <= 18 else artifact_query[:18] + "…"
                mode_tag = engine or ("模型素材合成" if shot_clips_rel else "有声微纪录片")
                task = STATE.tasks.enqueue_subprocess(
                    kind="film",
                    title=f"{mode_tag} · {short_label}",
                    cmd=cmd,
                )
                self._send_json(task, status=202)
                return

            if path == "/api/run-demo":
                query = (body.get("query") or "").strip()
                if not query:
                    self._send_json({"error": "query 不能为空"}, status=400)
                    return
                exec_target = body.get("mode", "remote")
                planner_mode = body.get("planner_mode", "llm")
                if planner_mode not in {"offline", "llm", "auto"}:
                    planner_mode = "llm"
                dry_run = bool(body.get("dry_run", True))
                routing_mode = body.get("routing_mode", "routed")
                run_mode_map = {
                    "routed": "ours",
                    "ours": "ours",
                    "ablation": "ablation",
                    "naive_continuous": "no_routing",
                    "no_routing": "no_routing",
                    "independent": "no_ref",
                    "no_ref": "no_ref",
                    "no_rag": "no_rag",
                }
                run_mode = run_mode_map.get(routing_mode, "ours")
                cmd = [
                    sys.executable,
                    str(ROOT / "run_demo.py"),
                    "--query",
                    query,
                    "--mode",
                    run_mode,
                    "--planner",
                    planner_mode,
                ]
                if exec_target == "local":
                    cmd.append("--local")
                if body.get("num_shots"):
                    cmd.extend(["--num-shots", str(int(body["num_shots"]))])
                if body.get("shot_latent_frames"):
                    cmd.extend(["--shot-latent-frames", str(int(body["shot_latent_frames"]))])
                for spec in body.get("shot_refs") or []:
                    cmd.extend(["--shot-ref", str(spec)])
                if body.get("save_shot_clips"):
                    cmd.append("--save-shot-clips")
                if dry_run:
                    cmd.append("--dry-run")
                task = STATE.tasks.enqueue_subprocess(
                    kind="run_demo",
                    title=f"视频生成 ({run_mode}{' · Dry-Run' if dry_run else ''})：{query[:26]}",
                    cmd=cmd,
                    query=query,
                    params={
                        "mode": exec_target,
                        "run_mode": run_mode,
                        "planner_mode": planner_mode,
                        "dry_run": dry_run,
                        "num_shots": body.get("num_shots"),
                        "shot_latent_frames": body.get("shot_latent_frames"),
                    },
                )
                self._send_json(task, status=202)
                return

            if path.startswith("/api/tasks/") and path.endswith("/cancel"):
                tid = path[len("/api/tasks/") : -len("/cancel")].strip("/")
                res, status_code = STATE.tasks.cancel_task(tid)
                self._send_json(res, status=status_code)
                return

            if path.startswith("/api/tasks/") and path.endswith("/retry"):
                tid = path[len("/api/tasks/") : -len("/retry")].strip("/")
                existing = STATE.tasks.get_task(tid)
                cb = None
                if existing and existing.get("kind") == "batch_ingest" and not (existing.get("params") or {}).get("dry_run"):
                    cb = lambda: STATE.reload_kb(rebuild=False)
                res, status_code = STATE.tasks.retry_task(tid, on_success=cb)
                self._send_json(res, status=status_code)
                return

            self._send_json({"error": f"Unknown endpoint: {path}"}, status=404)
        except Exception as exc:
            self._send_json({"error": str(exc)}, status=500)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run HeritageFlow Thin HTTP API + Web Workbench Server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    server = ThreadingHTTPServer((args.host, args.port), HeritageFlowRequestHandler)
    print(f"=== HeritageFlow Workbench API running on http://{args.host}:{args.port} ===", flush=True)
    print(f"    Core KB: {len(STATE.retriever.artifacts)} artifacts, {len(STATE.retriever.chunks)} chunks", flush=True)
    print(f"    Static Web UI: {'ENABLED (' + str(WEB_DIST_DIR) + ')' if WEB_DIST_DIR.exists() else 'DEV MODE (start Vite in web/)'}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server...")
        server.server_close()


if __name__ == "__main__":
    main()
