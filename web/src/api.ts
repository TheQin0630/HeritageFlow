import type {
  ArtifactDetail,
  ArtifactSummary,
  BackgroundTask,
  EvalSummary,
  OverviewData,
  PlanResponse,
  PromoteResponse,
  StagingItem,
  TaskListResponse,
  Tier3Detail,
  Tier3ListResponse,
  VideoExperiment,
} from "./types";

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
    ...init,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.error || data.reason || `请求失败 (${res.status})`);
  }
  return data as T;
}

type Peer = Pick<ArtifactSummary, "artifact_id" | "name_zh">;

export interface CatalogGraph {
  dynasty: string;
  museum: string;
  same_dynasty: Peer[];
  same_museum: Peer[];
  evidence: {
    target: string;
    name: string;
    images: string[];
    claims: { claim_text_zh: string; title: string; url?: string }[];
  }[];
}

export const api = {
  getGraph: (id: string) => requestJson<CatalogGraph>(`/api/v5/graph?artifact_id=${encodeURIComponent(id)}`),
  getOverview: () => requestJson<OverviewData>("/api/overview"),
  getV5Overview: () => requestJson<Record<string, any>>("/api/v5/overview"),

  listArtifacts: (params?: { q?: string; dynasty?: string; category?: string; tier?: string }) => {
    const sp = new URLSearchParams();
    if (params?.q) sp.set("q", params.q);
    if (params?.dynasty) sp.set("dynasty", params.dynasty);
    if (params?.category) sp.set("category", params.category);
    if (params?.tier) sp.set("tier", params.tier);
    const qs = sp.toString();
    return requestJson<{ items: ArtifactSummary[]; total: number }>(`/api/artifacts${qs ? `?${qs}` : ""}`);
  },

  getArtifact: (id: string) => requestJson<ArtifactDetail>(`/api/artifacts/${encodeURIComponent(id)}`),

  generatePlan: (payload: {
    query: string;
    retrieval_mode: "hybrid" | "bm25" | "dense";
    planner_mode: "offline" | "llm";
    top_k?: number;
  }) =>
    requestJson<PlanResponse>("/api/plan", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  ingestSingle: (payload: {
    name_zh: string;
    artifact_id?: string;
    dynasty?: string;
    category?: string;
    collection_museum?: string;
    source_title?: string;
    source_url?: string;
    source_text: string;
    dry_run?: boolean;
    overwrite?: boolean;
  }) =>
    requestJson<Record<string, unknown>>("/api/kb/ingest", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listStaging: () => requestJson<{ items: StagingItem[]; total: number }>("/api/kb/staging"),

  listTier3: (params?: {
    q?: string;
    dynasty?: string;
    category?: string;
    source?: string;
    page?: number;
    page_size?: number;
  }) => {
    const sp = new URLSearchParams();
    if (params?.q) sp.set("q", params.q);
    if (params?.dynasty) sp.set("dynasty", params.dynasty);
    if (params?.category) sp.set("category", params.category);
    if (params?.source) sp.set("source", params.source);
    if (params?.page) sp.set("page", String(params.page));
    if (params?.page_size) sp.set("page_size", String(params.page_size));
    const qs = sp.toString();
    return requestJson<Tier3ListResponse>(`/api/kb/tier3${qs ? `?${qs}` : ""}`);
  },

  getTier3Detail: (id: string) =>
    requestJson<Tier3Detail>(`/api/kb/tier3/${encodeURIComponent(id)}`),

  promoteArtifact: (payload: {
    direction: "tier3_to_tier2" | "tier2_to_tier1";
    artifact_id: string;
    use_llm?: boolean;
    force?: boolean;
    allow_ook?: boolean;
  }) =>
    requestJson<PromoteResponse>("/api/kb/promote", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  startBatchIngest: (payload: { limit?: number; workers?: number; dry_run?: boolean; only_ids?: string[] }) =>
    requestJson<BackgroundTask>("/api/kb/batch-ingest", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  rebuildIndex: () =>
    requestJson<{ reloaded: boolean; num_artifacts: number; num_chunks: number }>("/api/kb/rebuild-index", {
      method: "POST",
      body: JSON.stringify({}),
    }),

  getEwerFilm: () =>
    requestJson<{
      url: string | null;
      voice?: string | null;
      duration?: number | null;
      film_id?: string | null;
    }>("/api/films/ewer"),
  renderEwerFilm: () => requestJson<BackgroundTask>("/api/films/ewer", { method: "POST", body: "{}" }),

  listFilms: () => requestJson<import("./types").FilmCatalogResponse>("/api/films"),
  generateFilm: (payload: {
    artifact: string;
    planner?: "auto" | "llm" | "offline" | "static";
    tts_engine?: "auto" | "gemini" | "say";
    subtitle_mode?: "ass" | "pil";
    target_duration?: number;
    shot_clips_dir?: string;
    visual_mode?: "auto" | "photo" | "model" | "hybrid";
    hybrid_model_shots?: string;
  }) =>
    requestJson<BackgroundTask>("/api/films/generate", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  startRunDemo: (payload: {
    query: string;
    mode: "remote" | "local";
    planner_mode: "offline" | "llm" | "auto";
    routing_mode: "ours" | "ablation" | "no_ref" | "no_routing" | "no_rag";
    dry_run: boolean;
  }) =>
    requestJson<BackgroundTask>("/api/run-demo", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listTasks: (limit = 50) =>
    requestJson<TaskListResponse>(`/api/tasks?limit=${encodeURIComponent(String(limit))}`),

  getTask: (taskId: string) => requestJson<BackgroundTask>(`/api/tasks/${encodeURIComponent(taskId)}`),

  cancelTask: (taskId: string) =>
    requestJson<BackgroundTask>(`/api/tasks/${encodeURIComponent(taskId)}/cancel`, {
      method: "POST",
      body: JSON.stringify({}),
    }),

  retryTask: (taskId: string) =>
    requestJson<BackgroundTask>(`/api/tasks/${encodeURIComponent(taskId)}/retry`, {
      method: "POST",
      body: JSON.stringify({}),
    }),

  getEvalSummary: (refresh = false) =>
    requestJson<EvalSummary>(`/api/eval/summary${refresh ? "?refresh=1" : ""}`),

  getVideoExperiments: () => requestJson<{ experiments: VideoExperiment[] }>("/api/videos/experiments"),
};
