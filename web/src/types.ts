export interface OverviewData {
  num_artifacts: number;
  num_chunks: number;
  num_kg_triples: number;
  local_ref_images_count: number;
  tiers: Record<string, number>;
  dynasties: Record<string, number>;
  categories: Record<string, number>;
  canonical_dynasties: string[];
  canonical_categories: string[];
  llm_ready: boolean;
  llm_model: string;
  ook_holdout_count: number;
  staging_manifest: {
    path: string;
    total: number;
    pending: number;
  };
  tier3_corpus?: {
    dir: string;
    total: number;
    promoted: number;
    sources: Record<string, number>;
    files: string[];
  };
  video_experiments_count: number;
}

export interface Tier3Summary {
  artifact_id: string;
  name_zh: string;
  name_en: string;
  dynasty: string;
  dynasty_norm: string;
  category: string;
  category_norm: string;
  collection_museum: string;
  source_dataset: string;
  source_file: string;
  source_url: string;
  summary: string;
  promoted: boolean;
  promoted_artifact_id: string | null;
}

export interface Tier3ListResponse {
  items: Tier3Summary[];
  total: number;
  corpus_total: number;
  promoted_total: number;
  page: number;
  page_size: number;
  total_pages: number;
  dynasties: Record<string, number>;
  categories: Record<string, number>;
  sources: Record<string, number>;
}

export interface Tier3Detail {
  artifact_id: string;
  source_dataset: string;
  source_file: string;
  promoted: boolean;
  promoted_artifact_id: string | null;
  ook_collisions: string[];
  record: ArtifactDetail["record"] & {
    kg_triples?: KgTriple[];
  };
}

export interface PromoteResponse {
  status: "promoted" | "already_promoted" | "already_gold" | "needs_confirmation" | "blocked_ook" | "failed";
  mode?: string;
  from_tier?: string;
  to_tier?: string;
  bronze_id?: string;
  artifact_id?: string;
  name_zh?: string;
  missing_requirements?: string[];
  message?: string;
  error?: string;
}

export interface ArtifactSummary {
  artifact_id: string;
  name_zh: string;
  name_en: string;
  aliases: string[];
  dynasty: string;
  dynasty_norm: string;
  date_range: string;
  collection_museum: string;
  collection_grade: string;
  category: string;
  category_norm: string;
  kb_tier: "gold" | "silver" | "bronze";
  passages_count: number;
  shots_count: number;
  negative_constraints_count: number;
  kg_triples_count: number;
  reference_image_urls: string[];
  has_local_reference: boolean;
}

export interface SourceItem {
  source_id: string;
  title: string;
  institution_or_author: string;
  type: string;
  url?: string;
  resolved_url?: string | null;
  url_kind?: "detail_page" | "museum_search" | "none";
}

export interface KgTriple {
  subject: string;
  relation: string;
  object: string;
  evidence_source_id?: string;
}

export interface ArtifactDetail extends ArtifactSummary {
  kg_triples: KgTriple[];
  record: {
    artifact_id: string;
    metadata: {
      name_zh: string;
      name_en: string;
      aliases?: string[];
      dynasty: string;
      date_range: string;
      excavation_site: string;
      excavation_year?: string;
      collection_museum: string;
      collection_grade?: string;
      category: string;
      sources: SourceItem[];
    };
    visual_spec: {
      dimensions: string;
      material_and_craft: string;
      shape_structure: string;
      key_motifs: string[];
      color_palette: string;
      visual_prompt_en: string;
      negative_constraints: string[];
    };
    historical_context: {
      era_background: string;
      typical_setting: string;
      associated_figures_and_attire: string;
      anachronism_warnings: string[];
    };
    narrative_cues: {
      historical_events_or_usage: string;
      visualizable_action_chain: string[];
      fact_vs_inference_boundary: {
        verified_facts: string[];
        reasonable_dramatization: string[];
      };
      suggested_shots: Array<{
        shot_id: number;
        shot_role: string;
        scene_summary: string;
        key_entities: string[];
        primary_motion: string;
        evidence_source_ids: string[];
      }>;
    };
    source_passages: Array<{
      passage_id: string;
      source_id: string;
      topic: string;
      content: string;
      fact_level: string;
    }>;
  };
}

export interface EvidenceChunk {
  chunk_id: string;
  artifact_id: string;
  name_zh: string;
  chunk_type: string;
  fact_level: string;
  source_ids: string[];
  score: number;
  bm25_score: number;
  vector_score: number;
  text: string;
}

export interface KnowledgePack {
  query: string;
  matched: boolean;
  unmatched_reason?: string;
  confidence?: {
    direct_entity_mention: boolean;
    max_vector_score: number;
    max_bm25_score: number;
    closest_candidate?: string;
  };
  primary_artifact?: {
    artifact_id: string;
    name_zh: string;
    name_en: string;
    dynasty: string;
    museum: string;
    visual_prompt_en: string;
    typical_setting: string;
    associated_figures_and_attire: string;
    negative_constraints: string[];
    anachronism_warnings: string[];
    fact_vs_inference_boundary: {
      verified_facts: string[];
      reasonable_dramatization: string[];
    };
    sources: SourceItem[];
  };
  evidence_chunks: EvidenceChunk[];
}

export interface CompiledShot {
  shot_id: number;
  shot_role: string;
  shot_scale?: string;
  scene_summary_zh: string;
  primary_motion_en: string;
  shot_prompt_en: string;
  transition_type: string;
  kv_cache_policy: string;
  chunk_count: number;
  num_latent_frames?: number;
  duration_sec: number;
  reference_image?: string | null;
  reference_fit?: string | null;
  reference_image_rel?: string | null;
  verified_source_ids?: string[];
  evidence_source_ids?: string[];
  stripped_negation_clauses?: string[];
}

export interface NarrativePlan {
  plan_version: string;
  mode: string;
  user_request: string;
  shot_spec_version?: string;
  target_artifact: {
    artifact_id: string;
    name_zh: string;
    name_en: string;
    dynasty: string;
    museum: string;
  };
  global_constraints: {
    visual_anchor_en: string;
    negative_prompt_en: string;
    anachronism_warnings: string[];
    negative_constraints_zh?: string[];
  };
  fact_vs_inference_audit?: {
    verified_facts: string[];
    reasonable_dramatization: string[];
  };
  shots: CompiledShot[];
  retrieved_evidence_ids: string[];
  sources: SourceItem[];
}

export interface PlanResponse {
  matched: boolean;
  elapsed_ms: number;
  knowledge_pack: KnowledgePack;
  plan: NarrativePlan | null;
  exported?: Record<string, string>;
  reference_image_urls?: string[];
  cli_command?: string;
}

export interface StagingItem {
  artifact_id: string;
  name_zh: string;
  dynasty: string;
  category: string;
  collection_museum: string;
  source_url: string;
  ingested: boolean;
}

export type TaskStatus =
  | "queued"
  | "running"
  | "succeeded"
  | "failed"
  | "cancelled"
  | "interrupted";

export interface BackgroundTask {
  task_id: string;
  kind: string;
  title: string;
  query?: string;
  params?: Record<string, unknown>;
  cmd: string;
  status: TaskStatus;
  queue_position?: number | null;
  created_at: string;
  started_at?: string | null;
  finished_at: string | null;
  duration_sec?: number | null;
  return_code: number | null;
  pid?: number | null;
  retried_from?: string | null;
  log_file?: string | null;
  log_count?: number;
  logs: string[];
}

export interface TaskQueueSummary {
  running: number;
  queued: number;
  succeeded: number;
  failed: number;
  cancelled: number;
  interrupted: number;
  total: number;
}

export interface TaskListResponse {
  tasks: BackgroundTask[];
  summary: TaskQueueSummary;
}

export interface EvalSummary {
  evaluated_at: string;
  retrieval: {
    backend: string;
    num_queries?: number;
    results: Record<
      string,
      {
        queries?: number;
        recall_at_1?: number;
        recall_at_3?: number;
        aspect_hit_at_3?: number;
        mrr_at_5?: number;
        "Recall@1"?: number;
        "Recall@3"?: number;
        "Aspect-Hit@3"?: number;
        "MRR@5"?: number;
      }
    >;
  };
  out_of_kb: {
    queries?: number;
    num_queries?: number;
    rejected: number;
    rejection_rate: number;
    details?: Array<{
      qid: string;
      query: string;
      category: string;
      rejected: boolean;
      matched_artifact_id: string | null;
      closest_candidate: string | null;
      max_vector_score: number;
      max_bm25_score: number;
    }>;
  } | null;
  plan_audits: Array<{
    artifact_id: string;
    model?: string;
    num_shots?: number;
    num_shots_rag?: number;
    no_rag_verified_cite?: number;
    norag_citation_rate?: number;
    rag_verified_cite?: number;
    rag_citation_rate?: number;
    no_rag_avg_words?: number;
    norag_avg_prompt_words?: number;
    rag_avg_words?: number;
    rag_avg_prompt_words?: number;
    rag_positive_only?: number;
    positive_only_rate?: number;
    fact_split?: boolean;
    has_fact_vs_inference?: boolean;
    neg_tag_ok?: boolean;
    neg_tag_format_ok?: boolean;
  }>;
  plan_comparisons: Array<{
    artifact_id: string;
    artifact_name_zh: string;
    query: string;
    model: string;
    created_at: string;
    no_rag: {
      artifact_summary_zh: string;
      global_visual_anchor_en: string;
      shots: Array<{
        shot_id: number;
        shot_role: string;
        scene_summary_zh: string;
        shot_prompt_en: string;
        transition_type: string;
        kv_cache_policy: string;
        verified_source_ids?: string[];
        evidence_source_ids?: string[];
      }>;
    };
    rag: {
      artifact_summary_zh: string;
      global_visual_anchor_en: string;
      fact_vs_inference?: {
        verified_facts: string[];
        reasonable_dramatization: string[];
      };
      shots: Array<{
        shot_id: number;
        shot_role: string;
        scene_summary_zh: string;
        shot_prompt_en: string;
        transition_type: string;
        kv_cache_policy: string;
        verified_source_ids?: string[];
        evidence_source_ids?: string[];
      }>;
    };
  }>;
}

export interface VideoExperiment {
  experiment_id: string;
  title: string;
  engine_version: string;
  seed: number;
  max_carry_chain: number;
  prompts: {
    no_rag?: Array<{ shot_id: number; prompt_en: string }>;
    rag?: Array<{ shot_id: number; prompt_en: string }>;
  };
  runs: Array<{
    run_id: string;
    prompts_type: string;
    routing_mode: string;
    use_reference: boolean;
    total_frames: number;
    duration_sec: number;
    video_url: string | null;
    sheet_url: string | null;
    shots: Array<{
      shot_id: number;
      transition_type: string;
      kv_cache_policy: string;
      action: string;
      reference_image: string | null;
      elapsed_sec: number;
      frames_kept: number;
    }>;
  }>;
}

export interface RenderedFilmShot {
  inputs?: {
    input_kind?: "clip" | "photo";
    reference_url?: string | null;
    motion?: string;
    start?: number[];
    end?: number[];
    prompt?: string;
    negative?: string;
    model?: string;
    params?: Record<string,number>;
  };
  shot_id: number;
  label: string;
  role: string;
  line: string;
  duration_sec?: number | null;
  visual_source?: string | null;
  region_id?: string | null;
}

export interface RenderedFilmItem {
  film_id: string;
  artifact_id: string | null;
  name: string;
  title: string;
  url: string;
  sheet_url: string | null;
  srt_url: string | null;
  ass_url: string | null;
  readme_url: string | null;
  voice: string | null;
  duration: number | null;
  fps: number;
  planner_provider: string | null;
  subtitle_mode: string | null;
  subtitle_aligner: string | null;
  video_engine?: "wan" | "vace" | "causvid" | "seedance" | "gemini" | null;
  visual_mode: "photo" | "model" | "hybrid" | "model_clips" | "authentic_photo";
  user_prompt?: string | null;
  evidence_mode?: "region_grounded" | "single_primary" | string | null;
  av_alignment_metrics?: {
    evidence_coverage_ratio?: number;
    wrong_view_or_object_count?: number;
    multi_view_switched_shots?: number;
    mean_abs_keyword_lag_sec?: number;
  } | null;
  music_credit: string | null;
  shots: RenderedFilmShot[];
  audit: {
    count?: number;
    black_count: number;
    duplicate_count: number;
  } | null;
}

export interface FeaturedFilmArtifact {
  artifact_id: string;
  name_zh: string;
  tag: string;
  sample_query: string;
}

export interface ShotClipDirOption {
  rel_path: string;
  label: string;
  clip_count: number;
}

export interface FilmCatalogResponse {
  films: RenderedFilmItem[];
  featured_artifacts: FeaturedFilmArtifact[];
  shot_clip_dirs: ShotClipDirOption[];
}
