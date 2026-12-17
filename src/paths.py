"""Centralized filesystem layout for HeritageFlow.

Five-layer repository structure:
  configs/  -> Hand-maintained server profiles & model shot specifications
  data/     -> Read-only source-of-truth assets (schema, artifacts, reference images, eval queries)
  src/      -> Core Python packages (kb, planner, engine, evaluation)
  scripts/  -> Environment provisioning & operational shell scripts
  outputs/  -> Generated indices, compiled manifests, plan comparisons, and video runs
"""

from __future__ import annotations

from pathlib import Path

ROOT: Path = Path(__file__).resolve().parent.parent
ENV_PATH: Path = ROOT / ".env"

# 1. Configuration layer
CONFIGS_DIR: Path = ROOT / "configs"
SERVERS_CONFIG_PATH: Path = CONFIGS_DIR / "servers.json"
SHOT_SPECS_DIR: Path = CONFIGS_DIR / "shot_specs"
EVIDENCE_CONFIGS_DIR: Path = CONFIGS_DIR / "evidence"

# 2. Read-only static data layer
DATA_DIR: Path = ROOT / "data"
SCHEMA_PATH: Path = DATA_DIR / "schema" / "artifact.schema.json"
ARTIFACTS_DIR: Path = DATA_DIR / "artifacts"
CORPUS_EXTENDED_DIR: Path = DATA_DIR / "corpus_extended"
REFERENCE_IMAGES_DIR: Path = DATA_DIR / "reference_images"
REFERENCE_VIDEOS_DIR: Path = DATA_DIR / "reference_videos"
VIDEO_REGISTRY_PATH: Path = REFERENCE_VIDEOS_DIR / "video_registry.json"
HISTORICAL_CONTEXT_DIR: Path = DATA_DIR / "historical_context"
AUDIO_DIR: Path = DATA_DIR / "audio"
AUDIO_REGISTRY_PATH: Path = AUDIO_DIR / "audio_registry.json"
EVAL_DIR: Path = DATA_DIR / "eval"
EVAL_QUERIES_PATH: Path = EVAL_DIR / "retrieval_eval_queries.json"
OUT_OF_KB_EVAL_QUERIES_PATH: Path = EVAL_DIR / "out_of_kb_queries.json"

# 3. Core engine entrypoints (uploaded to remote GPU workers when running in SSH mode)
ENGINE_DIR: Path = ROOT / "src" / "engine"
ENGINE_SCRIPT_PATH: Path = ENGINE_DIR / "causvid_multishot_engine.py"
CONTACT_SHEET_SCRIPT_PATH: Path = ENGINE_DIR / "make_contact_sheets.py"

# 4. Generated build & experiment outputs layer
OUTPUTS_DIR: Path = ROOT / "outputs"
INDEX_DIR: Path = OUTPUTS_DIR / "index"
CHUNKS_PATH: Path = INDEX_DIR / "chunks.jsonl"
INDEX_STATS_PATH: Path = INDEX_DIR / "index_stats.json"
MANIFESTS_DIR: Path = OUTPUTS_DIR / "manifests"
PLAN_COMPARISONS_DIR: Path = OUTPUTS_DIR / "plan_comparisons"
VIDEOS_DIR: Path = OUTPUTS_DIR / "videos"
TASK_QUEUE_DIR: Path = OUTPUTS_DIR / "task_queue"
EVIDENCE_ASSETS_DIR: Path = OUTPUTS_DIR / "evidence_assets"


def default_video_output_base() -> Path:
    """Default local directory for generated video runs inside the project (`outputs/videos/`)."""
    return VIDEOS_DIR
