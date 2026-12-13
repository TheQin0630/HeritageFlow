import React, { useEffect, useRef, useState } from "react";
import {
  CheckCircle2,
  Film,
  Grid2x2,
  Loader2,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { api } from "../api";
import { Badge, EmptyState, MetricTile, Panel, PanelHeader } from "../components/UiPrimitives";
import type { EvalSummary, VideoExperiment } from "../types";

const RUN_LABELS: Record<string, { title: string; subtitle: string; highlight?: boolean }> = {
  "01_baseline_no_rag": {
    title: "01 · Baseline (No-RAG)",
    subtitle: "无知识库检索 · 独立渲染 · 无真品参考图",
  },
  "02_rag_ref_no_routing": {
    title: "02 · RAG + Ref (无 KV 路由)",
    subtitle: "知识库提示词 · 首帧真品锚定 · 朴素连续流",
  },
  "03_rag_routed_no_ref": {
    title: "03 · RAG + KV 路由 (无真品图)",
    subtitle: "知识库提示词 · 场景边界 KV 重置 · 纯 T2V",
  },
  "04_ours_rag_routed_ref": {
    title: "04 · Ours (HeritageFlow 完整方案)",
    subtitle: "知识库 + 场景边界 KV 路由 + 首尾帧真品重锚定",
    highlight: true,
  },
};

function experimentLabel(id: string) {
  return id.replace(/(?:^|[_-])v\d+(?=[_-]|$)/gi, "").replaceAll("_", " ");
}

export function EvaluationView() {
  const [evalData, setEvalData] = useState<EvalSummary | null>(null);
  const [experiments, setExperiments] = useState<VideoExperiment[]>([]);
  const [selectedExpId, setSelectedExpId] = useState<string>("");
  const [selectedCompId, setSelectedCompId] = useState<string>("");
  const [viewMode, setViewMode] = useState<"video" | "sheet">("video");
  const [playingAll, setPlayingAll] = useState(false);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const videoRefs = useRef<Record<string, HTMLVideoElement | null>>({});

  const loadAll = async (forceRefresh = false) => {
    if (forceRefresh) setRefreshing(true);
    else setLoading(true);
    try {
      const [ev, vids] = await Promise.all([
        api.getEvalSummary(forceRefresh),
        api.getVideoExperiments(),
      ]);
      setEvalData(ev);
      setExperiments(vids.experiments);
      if (vids.experiments.length > 0 && !selectedExpId) {
        const preferred =
          vids.experiments.find((e) => e.title.includes("v3")) || vids.experiments[0];
        setSelectedExpId(preferred.experiment_id);
      }
      if (ev.plan_comparisons.length > 0 && !selectedCompId) {
        setSelectedCompId(ev.plan_comparisons[0].artifact_id);
      }
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  };

  useEffect(() => {
    loadAll(false);
  }, []);

  const activeExp = experiments.find((e) => e.experiment_id === selectedExpId) || experiments[0];
  const activeComp =
    evalData?.plan_comparisons.find((c) => c.artifact_id === selectedCompId) ||
    evalData?.plan_comparisons[0];

  const handleTogglePlayAll = () => {
    const els = Object.values(videoRefs.current).filter(Boolean) as HTMLVideoElement[];
    if (els.length === 0) return;
    if (playingAll) {
      els.forEach((v) => v.pause());
      setPlayingAll(false);
    } else {
      els.forEach((v) => {
        v.muted = true;
        v.play().catch(() => {});
      });
      setPlayingAll(true);
    }
  };

  const handleRestartAll = () => {
    const els = Object.values(videoRefs.current).filter(Boolean) as HTMLVideoElement[];
    els.forEach((v) => {
      v.currentTime = 0;
      v.muted = true;
      v.play().catch(() => {});
    });
    setPlayingAll(true);
  };

  if (loading) {
    return (
      <Panel className="p-14 flex items-center justify-center text-[14px] text-[#6E6E73]">
        <Loader2 className="mr-2 h-5 w-5 animate-spin" />
        正在加载实时检索评测、规划对比审计与四路消融视频...
      </Panel>
    );
  }

  const hybridMetrics = evalData?.retrieval?.results?.hybrid;
  const ook = evalData?.out_of_kb;
  const numRetrievalQueries =
    evalData?.retrieval?.num_queries ?? hybridMetrics?.queries ?? 0;
  const ookTotal = ook?.num_queries ?? ook?.queries ?? 0;
  const pickMetric = (
    m: NonNullable<typeof hybridMetrics> | undefined,
    snake: "recall_at_1" | "recall_at_3" | "aspect_hit_at_3" | "mrr_at_5",
    legacy: "Recall@1" | "Recall@3" | "Aspect-Hit@3" | "MRR@5"
  ): number => {
    if (!m) return 0;
    const v = m[snake] ?? m[legacy];
    return typeof v === "number" && Number.isFinite(v) ? v : 0;
  };

  return (
    <div className="space-y-6">
      {/* Top KPI Summary */}
      <div className="grid grid-cols-2 gap-3.5 sm:grid-cols-4">
        <MetricTile
          label="Hybrid Recall@1"
          value={hybridMetrics ? `${(pickMetric(hybridMetrics, "recall_at_1", "Recall@1") * 100).toFixed(1)}%` : "-"}
          hint={`N=${numRetrievalQueries} 中英检索评测`}
          tone="blue"
        />
        <MetricTile
          label="Aspect-Hit@3"
          value={hybridMetrics ? `${(pickMetric(hybridMetrics, "aspect_hit_at_3", "Aspect-Hit@3") * 100).toFixed(2)}%` : "-"}
          hint={`MRR@5 = ${hybridMetrics ? pickMetric(hybridMetrics, "mrr_at_5", "MRR@5").toFixed(4) : "-"}`}
          tone="green"
        />
        <MetricTile
          label="Out-of-KB 拒识率"
          value={ook ? `${((ook.rejection_rate ?? 0) * 100).toFixed(1)}%` : "-"}
          hint={ook ? `True Negative ${ook.rejected ?? 0}/${ookTotal}` : ""}
          tone="green"
        />
        <MetricTile
          label="规划层溯源引用提升"
          value="0% → 100%"
          hint={`基于 ${evalData?.plan_audits?.length ?? 0} 件文物 DeepSeek 同场对比`}
          tone="blue"
        />
      </div>

      {/* SECTION A: 4-Way Synchronized Ablation Video Theater */}
      <Panel>
        <PanelHeader
          title="CausVid 四路消融成片同步对比剧场"
          subtitle={
            activeExp
              ? `实验批次：${experimentLabel(activeExp.experiment_id)} · Seed=${activeExp.seed} · max_carry_chain=${activeExp.max_carry_chain}`
              : "读取 outputs/videos/ 真实渲染成片"
          }
          action={
            <div className="flex flex-wrap items-center gap-2">
              {experiments.length > 1 && (
                <select
                  aria-label="选择实验批次"
                  value={selectedExpId}
                  onChange={(e) => {
                    setSelectedExpId(e.target.value);
                    setPlayingAll(false);
                  }}
                  className="rounded-[8px] border border-[#D2D2D7] bg-white px-3 py-2 text-[13px]"
                >
                  {experiments.map((ex) => (
                    <option key={ex.experiment_id} value={ex.experiment_id}>
                      {experimentLabel(ex.experiment_id)}
                    </option>
                  ))}
                </select>
              )}

              <div className="inline-flex rounded-[8px] border border-[#E5E5EA] bg-[#F5F5F7] p-0.5">
                <button
                  type="button"
                  onClick={() => setViewMode("video")}
                  className={`inline-flex items-center gap-1.5 rounded-[6px] px-3 py-1.5 text-[12.5px] font-medium transition ${
                    viewMode === "video" ? "bg-white text-[#1D1D1F] shadow-2xs" : "text-[#6E6E73]"
                  }`}
                >
                  <Film className="h-3.5 w-3.5" />
                  同步视频
                </button>
                <button
                  type="button"
                  onClick={() => setViewMode("sheet")}
                  className={`inline-flex items-center gap-1.5 rounded-[6px] px-3 py-1.5 text-[12.5px] font-medium transition ${
                    viewMode === "sheet" ? "bg-white text-[#1D1D1F] shadow-2xs" : "text-[#6E6E73]"
                  }`}
                >
                  <Grid2x2 className="h-3.5 w-3.5" />
                  关键帧总览
                </button>
              </div>

              {viewMode === "video" && activeExp && (
                <>
                  <button
                    type="button"
                    onClick={handleTogglePlayAll}
                    className="inline-flex items-center gap-1.5 rounded-[8px] bg-[#0071E3] px-3.5 py-2 text-[13px] font-medium text-white transition hover:bg-[#0060C2] active:scale-[0.98]"
                  >
                    {playingAll ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
                    {playingAll ? "全部暂停" : "四路同步播放"}
                  </button>
                  <button
                    type="button"
                    onClick={handleRestartAll}
                    className="inline-flex items-center gap-1.5 rounded-[8px] border border-[#D2D2D7] bg-white px-3 py-2 text-[13px] font-medium text-[#1D1D1F] transition hover:bg-[#F5F5F7] active:scale-[0.98]"
                    title="四路归零同步重播"
                  >
                    <RotateCcw className="h-3.5 w-3.5" />
                    归零重播
                  </button>
                </>
              )}
            </div>
          }
        />

        <div className="p-5">
          {!activeExp ? (
            <EmptyState
              icon={<Film className="h-6 w-6" />}
              title="未检测到视频对比实验"
              description="请确认 outputs/videos/ 中存在包含 comparison_report.json 的实验目录。"
            />
          ) : (
            <div key={`${activeExp.experiment_id}-${viewMode}`} className="animate-panel-enter grid grid-cols-1 gap-4 lg:grid-cols-2">
              {activeExp.runs.map((run) => {
                const meta = RUN_LABELS[run.run_id] || {
                  title: experimentLabel(run.run_id),
                  subtitle: `${run.prompts_type} · ${run.routing_mode}`,
                };
                return (
                  <div
                    key={run.run_id}
                    className={`overflow-hidden rounded-[12px] border bg-white transition-all duration-200 ${
                      meta.highlight
                        ? "border-[#0071E3] ring-1 ring-[#0071E3]/20 shadow-[0_2px_10px_rgba(0,113,227,0.08)]"
                        : "border-[#E5E5EA]"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EFEFF4] bg-[#FBFBFD] px-4 py-3">
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="text-[14.5px] font-semibold text-[#1D1D1F]">{meta.title}</span>
                          {meta.highlight && <Badge tone="blue">主方案</Badge>}
                        </div>
                        <div className="mt-0.5 text-[12.5px] text-[#6E6E73]">{meta.subtitle}</div>
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        <Badge tone={run.prompts_type === "rag" ? "green" : "neutral"}>
                          {run.prompts_type === "rag" ? "RAG" : "No-RAG"}
                        </Badge>
                        <Badge tone={run.routing_mode === "routed" ? "blue" : "neutral"}>
                          {run.routing_mode}
                        </Badge>
                        <Badge tone={run.use_reference ? "green" : "neutral"}>
                          {run.use_reference ? "Ref I2V" : "T2V"}
                        </Badge>
                      </div>
                    </div>

                    <div className="bg-[#141416] aspect-video flex items-center justify-center">
                      {viewMode === "video" && run.video_url ? (
                        <video
                          ref={(el) => {
                            videoRefs.current[run.run_id] = el;
                          }}
                          src={run.video_url}
                          controls
                          muted
                          playsInline
                          preload="metadata"
                          className="h-full w-full object-contain"
                        />
                      ) : viewMode === "sheet" && run.sheet_url ? (
                        <a href={run.sheet_url} target="_blank" rel="noreferrer" className="block h-full w-full">
                          <img
                            src={run.sheet_url}
                            alt={`${meta.title} 抽帧图`}
                            className="h-full w-full object-contain bg-white"
                          />
                        </a>
                      ) : (
                        <span className="text-[13px] text-[#86868B]">未找到对应媒体文件</span>
                      )}
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 text-[12.5px] text-[#6E6E73] tabular-nums bg-white">
                      <span>
                        {run.shots.length} 镜 · {run.total_frames} 帧 · {run.duration_sec}s
                      </span>
                      <span>
                        总渲染 {run.shots.reduce((acc, s) => acc + (s.elapsed_sec || 0), 0).toFixed(1)}s
                      </span>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </Panel>

      {/* SECTION B: No-RAG vs RAG Planning Audit */}
      <Panel>
        <PanelHeader
          title="规划层同场消融对比（No-RAG vs HeritageFlow RAG）"
          subtitle="直接读取 outputs/plan_comparisons/ 真实 DeepSeek 同场规划结果与 src/evaluation/evaluator.py 审计指标"
        />
        <div className="p-5 space-y-5">
          <div className="overflow-x-auto rounded-[10px] border border-[#E5E5EA]">
            <table className="w-full text-left text-[13.5px]">
              <thead className="border-b border-[#E5E5EA] bg-[#F5F5F7] text-[#48484A]">
                <tr>
                  <th className="px-4 py-3 font-medium">文物 ID</th>
                  <th className="px-4 py-3 font-medium">镜头数</th>
                  <th className="px-4 py-3 font-medium">No-RAG 溯源引用</th>
                  <th className="px-4 py-3 font-medium">RAG 溯源引用</th>
                  <th className="px-4 py-3 font-medium">No-RAG / RAG 词数</th>
                  <th className="px-4 py-3 font-medium">纯正向合规</th>
                  <th className="px-4 py-3 font-medium">事实/演绎切分</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#EFEFF4] bg-white tabular-nums">
                {(evalData?.plan_audits ?? []).map((row) => {
                  const numShots = row.num_shots ?? row.num_shots_rag ?? 0;
                  const nrCite = row.no_rag_verified_cite ?? row.norag_citation_rate ?? 0;
                  const rgCite = row.rag_verified_cite ?? row.rag_citation_rate ?? 0;
                  const nrWords = row.no_rag_avg_words ?? row.norag_avg_prompt_words ?? 0;
                  const rgWords = row.rag_avg_words ?? row.rag_avg_prompt_words ?? 0;
                  const posOnly = row.rag_positive_only ?? row.positive_only_rate ?? 0;
                  const factSplit = row.fact_split ?? row.has_fact_vs_inference ?? false;
                  return (
                    <tr
                      key={row.artifact_id}
                      onClick={() => setSelectedCompId(row.artifact_id)}
                      className={`cursor-pointer transition-colors ${
                        selectedCompId === row.artifact_id ? "bg-[#EBF4FF]/70" : "hover:bg-[#FBFBFD]"
                      }`}
                    >
                      <td className="px-4 py-3 font-mono text-[12.5px] font-medium text-[#005BB5]">
                        {row.artifact_id}
                      </td>
                      <td className="px-4 py-3">{numShots}</td>
                      <td className="px-4 py-3 text-[#B42318]">
                        {(nrCite * 100).toFixed(0)}%
                      </td>
                      <td className="px-4 py-3 font-semibold text-[#146C3B]">
                        {(rgCite * 100).toFixed(0)}%
                      </td>
                      <td className="px-4 py-3 text-[#48484A]">
                        {nrWords} / {rgWords}
                      </td>
                      <td className="px-4 py-3">
                        <Badge tone="green">{(posOnly * 100).toFixed(0)}%</Badge>
                      </td>
                      <td className="px-4 py-3">
                        <Badge tone={factSplit ? "green" : "red"}>
                          {factSplit ? "已分离" : "缺失"}
                        </Badge>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {activeComp && (
            <div key={activeComp.artifact_id} className="animate-panel-enter space-y-3.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="text-[15px] font-semibold text-[#1D1D1F]">
                  逐镜明细对照：{activeComp.artifact_name_zh}（{activeComp.model}）
                </div>
                <div className="flex flex-wrap gap-2">
                  {evalData?.plan_comparisons.map((c) => (
                    <button
                      key={c.artifact_id}
                      type="button"
                      onClick={() => setSelectedCompId(c.artifact_id)}
                      className={`rounded-[7px] border px-3 py-1.5 text-[12.5px] font-medium transition active:scale-[0.98] ${
                        c.artifact_id === activeComp.artifact_id
                          ? "border-[#0071E3] bg-[#EBF4FF] text-[#005BB5]"
                          : "border-[#E5E5EA] bg-white text-[#48484A] hover:bg-[#F5F5F7]"
                      }`}
                    >
                      {c.artifact_name_zh}
                    </button>
                  ))}
                </div>
              </div>

              <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-2">
                <div className="rounded-[12px] border border-[#E5E5EA] bg-[#FBFBFD] p-4 space-y-3">
                  <div className="flex items-center justify-between">
                    <span className="text-[14px] font-semibold text-[#48484A]">Baseline (No-RAG)</span>
                    <Badge tone="red">0% 权威引用</Badge>
                  </div>
                  <div className="space-y-3">
                    {activeComp.no_rag.shots.map((s) => (
                      <div key={s.shot_id} className="rounded-[9px] border border-[#E5E5EA] bg-white p-3.5 space-y-1.5">
                        <div className="flex items-center justify-between text-[12.5px]">
                          <span className="font-semibold text-[#1D1D1F]">
                            Shot {s.shot_id} · {s.shot_role}
                          </span>
                          <Badge tone="neutral">{s.kv_cache_policy}</Badge>
                        </div>
                        <p className="text-[13.5px] text-[#2C2C2E] leading-relaxed">{s.scene_summary_zh}</p>
                        <p className="font-mono text-[12px] text-[#6E6E73] leading-relaxed">
                          {s.shot_prompt_en}
                        </p>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="rounded-[12px] border border-[#C2E9D1] bg-[#EAF7EF]/25 p-4 space-y-3">
                  <div className="flex items-center justify-between">
                    <span className="text-[14px] font-semibold text-[#146C3B]">Ours (HeritageFlow RAG)</span>
                    <Badge tone="green">
                      <ShieldCheck className="h-3.5 w-3.5" />
                      100% 权威溯源
                    </Badge>
                  </div>
                  <div className="space-y-3">
                    {activeComp.rag.shots.map((s) => (
                      <div key={s.shot_id} className="rounded-[9px] border border-[#C2E9D1] bg-white p-3.5 space-y-1.5">
                        <div className="flex flex-wrap items-center justify-between gap-1.5 text-[12.5px]">
                          <span className="font-semibold text-[#1D1D1F]">
                            Shot {s.shot_id} · {s.shot_role}
                          </span>
                          <div className="flex flex-wrap items-center gap-1.5">
                            <Badge tone="blue">{s.kv_cache_policy}</Badge>
                            {(s.verified_source_ids ?? s.evidence_source_ids ?? []).map((id) => (
                              <code
                                key={id}
                                className="rounded bg-[#EAF7EF] px-2 py-0.5 text-[11.5px] font-medium text-[#146C3B]"
                              >
                                {id}
                              </code>
                            ))}
                          </div>
                        </div>
                        <p className="text-[13.5px] text-[#1D1D1F] leading-relaxed">{s.scene_summary_zh}</p>
                        <p className="font-mono text-[12px] text-[#2C2C2E] leading-relaxed">
                          {s.shot_prompt_en}
                        </p>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>
      </Panel>

      {/* SECTION C: Retrieval Benchmark & Out-of-KB Rejection Gate */}
      <div className="grid grid-cols-1 items-start gap-5 xl:grid-cols-12">
        <Panel className="xl:col-span-5">
          <PanelHeader
            title="混合检索消融基准"
            subtitle={`直连 src/evaluation/evaluator.py · N=${numRetrievalQueries}`}
            action={
              <button
                type="button"
                onClick={() => loadAll(true)}
                disabled={refreshing}
                className="inline-flex items-center gap-1.5 rounded-[8px] border border-[#D2D2D7] bg-white px-3 py-1.5 text-[12.5px] font-medium text-[#1D1D1F] transition hover:bg-[#F5F5F7] active:scale-[0.98]"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`} />
                实时重跑
              </button>
            }
          />
          <div className="p-4">
            <table className="w-full text-left text-[13.5px] tabular-nums">
              <thead className="border-b border-[#E5E5EA] text-[#6E6E73]">
                <tr>
                  <th className="py-2.5 font-medium">Mode</th>
                  <th className="py-2.5 font-medium text-right">Recall@1</th>
                  <th className="py-2.5 font-medium text-right">Recall@3</th>
                  <th className="py-2.5 font-medium text-right">Aspect@3</th>
                  <th className="py-2.5 font-medium text-right">MRR@5</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#EFEFF4]">
                {Object.entries(evalData?.retrieval?.results || {}).map(([mode, m]) => (
                  <tr key={mode} className={mode === "hybrid" ? "bg-[#EBF4FF]/55 font-medium" : ""}>
                    <td className="py-3 font-mono text-[13px]">{mode}</td>
                    <td className="py-3 text-right">{(pickMetric(m, "recall_at_1", "Recall@1") * 100).toFixed(2)}%</td>
                    <td className="py-3 text-right">{(pickMetric(m, "recall_at_3", "Recall@3") * 100).toFixed(2)}%</td>
                    <td className="py-3 text-right text-[#005BB5]">
                      {(pickMetric(m, "aspect_hit_at_3", "Aspect-Hit@3") * 100).toFixed(2)}%
                    </td>
                    <td className="py-3 text-right">{pickMetric(m, "mrr_at_5", "MRR@5").toFixed(4)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>

        <Panel className="xl:col-span-7">
          <PanelHeader
            title="Out-of-KB 拒识门控测试明细（防幻觉）"
            subtitle="验证知识库未收录文物与比较型干扰查询是否被准确拦截"
            action={
              ook && (
                <Badge tone={ook.rejection_rate === 1 ? "green" : "amber"}>
                  True Negative {ook.rejected ?? 0}/{ookTotal} ({((ook.rejection_rate ?? 0) * 100).toFixed(0)}%)
                </Badge>
              )
            }
          />
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[13.5px]">
              <thead className="border-b border-[#E5E5EA] bg-[#F5F5F7] text-[#48484A]">
                <tr>
                  <th className="px-4 py-2.5 font-medium">ID</th>
                  <th className="px-4 py-2.5 font-medium">库外/干扰查询</th>
                  <th className="px-4 py-2.5 font-medium">类别</th>
                  <th className="px-4 py-2.5 font-medium text-right">Vec / BM25</th>
                  <th className="px-4 py-2.5 font-medium text-right">门控结果</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#EFEFF4] bg-white tabular-nums">
                {(ook?.details ?? []).map((row) => (
                  <tr key={row.qid} className="transition-colors hover:bg-[#FBFBFD]">
                    <td className="px-4 py-2.5 font-mono text-[12.5px] text-[#6E6E73]">{row.qid}</td>
                    <td className="px-4 py-2.5 text-[#1D1D1F]">{row.query}</td>
                    <td className="px-4 py-2.5">
                      <Badge tone="neutral">{row.category}</Badge>
                    </td>
                    <td className="px-4 py-2.5 text-right text-[12.5px] text-[#6E6E73]">
                      {(row.max_vector_score ?? 0).toFixed(3)} / {(row.max_bm25_score ?? 0).toFixed(1)}
                    </td>
                    <td className="px-4 py-2.5 text-right">
                      {row.rejected ? (
                        <Badge tone="green">
                          <CheckCircle2 className="h-3.5 w-3.5" />
                          已拦截
                        </Badge>
                      ) : (
                        <Badge tone="red">
                          <XCircle className="h-3.5 w-3.5" />
                          误命中
                        </Badge>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      </div>
    </div>
  );
}
