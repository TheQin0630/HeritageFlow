import React, { useCallback, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  BookOpen,
  Check,
  Copy,
  Film,
  Layers,
  Loader2,
  Play,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Terminal,
} from "lucide-react";
import { api } from "../api";
import { Badge, EmptyState, Panel, PanelHeader, TaskLogCard } from "../components/UiPrimitives";
import type { BackgroundTask, OverviewData, PlanResponse } from "../types";

const SAMPLE_QUERIES: Array<{ label: string; query: string; kind: "in_kb" | "ook" }> = [
  {
    label: "鎏金舞马衔杯纹银壶",
    query: "请为唐代鎏金舞马衔杯纹银壶设计多镜头历史叙事视频规划，突出纯银胎体与千秋节舞马衔杯典故",
    kind: "in_kb",
  },
  {
    label: "秦始皇陵跪射武士俑",
    query: "秦始皇陵二号坑弓弩兵阵心单膝跪地武士俑的铠甲、彩绘与历史叙事分镜",
    kind: "in_kb",
  },
  {
    label: "曾侯乙编钟",
    query: "战国随州擂鼓墩65件一钟双音青铜礼乐器曾侯乙编钟多人演奏历史场景",
    kind: "in_kb",
  },
  {
    label: "OOK测试：后母戊鼎",
    query: "商代后母戊鼎青铜铸造工艺与历史叙事视频",
    kind: "ook",
  },
  {
    label: "OOK比较干扰：吴王夫差矛",
    query: "和越王勾践剑同时期的吴王夫差矛",
    kind: "ook",
  },
];

function kvTone(policy: string): "blue" | "green" | "amber" | "neutral" {
  if (policy.includes("reference")) return "green";
  if (policy.includes("keep")) return "blue";
  if (policy.includes("reset")) return "amber";
  return "neutral";
}

function transitionLabel(t: string): string {
  const map: Record<string, string> = {
    start: "起始锚定",
    hard_cut: "硬切重置",
    in_scene_evolution: "同景演进",
    return_to_artifact: "回归文物",
  };
  return map[t] || t;
}

export function StudioView({
  overview,
  onNavigateIngest,
}: {
  overview: OverviewData | null;
  onNavigateIngest: (prefillName: string) => void;
}) {
  const [query, setQuery] = useState(SAMPLE_QUERIES[0].query);
  const [retrievalMode, setRetrievalMode] = useState<"hybrid" | "bm25" | "dense">("hybrid");
  const [plannerMode, setPlannerMode] = useState<"offline" | "llm">("offline");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<PlanResponse | null>(null);
  const [copiedCmd, setCopiedCmd] = useState(false);
  const [expandedChunk, setExpandedChunk] = useState<string | null>(null);
  const [demoTask, setDemoTask] = useState<BackgroundTask | null>(null);
  const [demoBusy, setDemoBusy] = useState(false);

  const runPlan = async (customQuery?: string) => {
    const q = (customQuery ?? query).trim();
    if (!q) return;
    setLoading(true);
    setError(null);
    try {
      const data = await api.generatePlan({
        query: q,
        retrieval_mode: retrievalMode,
        planner_mode: plannerMode,
        top_k: 5,
      });
      setResult(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  const pollDemoTask = useCallback(async (taskId: string) => {
    try {
      const updated = await api.getTask(taskId);
      setDemoTask(updated);
    } catch {
      // ignore transient poll error
    }
  }, []);

  const triggerRunDemo = async (dryRun: boolean) => {
    if (!result?.matched || !result.plan) return;
    setDemoBusy(true);
    setError(null);
    try {
      const task = await api.startRunDemo({
        query: result.plan.user_request,
        mode: "remote",
        planner_mode: plannerMode,
        routing_mode: "routed",
        dry_run: dryRun,
      });
      setDemoTask(task);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setDemoBusy(false);
    }
  };

  const handleCopyCommand = () => {
    if (!result?.cli_command) return;
    navigator.clipboard?.writeText(result.cli_command);
    setCopiedCmd(true);
    window.setTimeout(() => setCopiedCmd(false), 1800);
  };

  return (
    <div className="space-y-5">
      {/* Query & Controls Bar */}
      <Panel>
        <PanelHeader
          title="知识增强叙事规划与生成工作台"
          subtitle="直连 src/kb/retriever.py + src/planner/planner.py + run_demo.py，实时执行混合检索、OOK 门控拒识与 CausVid 正向路由编译"
          action={
            <div className="flex items-center gap-2">
              <Badge tone={overview?.llm_ready ? "green" : "amber"}>
                {overview?.llm_ready ? `LLM 已就绪 (${overview.llm_model})` : "未检测 LLM Key（支持离线规划）"}
              </Badge>
            </div>
          }
        />
        <div className="p-5 space-y-4">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              runPlan();
            }}
            className="flex flex-col gap-3 lg:flex-row"
          >
            <div className="relative flex-1">
              <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-[#86868B]" />
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="输入文物名称、历史典故或叙事诉求（支持中英文查询及 OOK 库外测试）..."
                className="w-full rounded-[8px] border border-[#D2D2D7] bg-[#FBFBFD] py-2.5 pl-10 pr-4 text-[13px] text-[#1D1D1F] placeholder:text-[#86868B] focus:border-[#0071E3] focus:bg-white"
              />
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <select
                aria-label="检索策略"
                value={retrievalMode}
                onChange={(e) => setRetrievalMode(e.target.value as "hybrid" | "bm25" | "dense")}
                className="rounded-[8px] border border-[#D2D2D7] bg-white px-3 py-2.5 text-[12px] font-medium text-[#1D1D1F]"
              >
                <option value="hybrid">Hybrid RRF</option>
                <option value="bm25">BM25 词法</option>
                <option value="dense">Dense 向量</option>
              </select>

              <select
                aria-label="规划引擎"
                value={plannerMode}
                onChange={(e) => setPlannerMode(e.target.value as "offline" | "llm")}
                className="rounded-[8px] border border-[#D2D2D7] bg-white px-3 py-2.5 text-[12px] font-medium text-[#1D1D1F]"
              >
                <option value="offline">离线确定性编译 (0 延迟)</option>
                <option value="llm" disabled={!overview?.llm_ready}>
                  DeepSeek 动态规划 (LLM)
                </option>
              </select>

              <button
                type="submit"
                disabled={loading || !query.trim()}
                className="inline-flex items-center gap-1.5 rounded-[8px] bg-[#0071E3] px-4 py-2.5 text-[13px] font-medium text-white transition hover:bg-[#0060C2] disabled:cursor-not-allowed disabled:opacity-50"
              >
                {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
                {loading ? "检索编译中..." : "检索并编译分镜"}
              </button>
            </div>
          </form>

          {/* Sample prompt chips */}
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[11px] font-medium text-[#86868B] mr-1">快捷测试：</span>
            {SAMPLE_QUERIES.map((sample) => (
              <button
                key={sample.label}
                type="button"
                onClick={() => {
                  setQuery(sample.query);
                  runPlan(sample.query);
                }}
                className={`rounded-[6px] border px-2.5 py-1 text-[11px] font-medium transition ${
                  sample.kind === "ook"
                    ? "border-[#F8DFB0] bg-[#FEF6E7] text-[#9A5B00] hover:bg-[#FDECC8]"
                    : "border-[#E5E5EA] bg-[#F5F5F7] text-[#3A3A3C] hover:border-[#D2D2D7] hover:bg-[#EBEBF0]"
                }`}
              >
                {sample.label}
              </button>
            ))}
          </div>

          {error && (
            <div className="flex items-start gap-2 rounded-[8px] border border-[#F9C6C6] bg-[#FDECEC] px-4 py-3 text-[12px] text-[#B42318]">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}
        </div>
      </Panel>

      {/* Initial empty state */}
      {!result && !loading && (
        <EmptyState
          icon={<Film className="h-5 w-5" />}
          title="输入文物查询，启动知识增强多镜头叙事编译"
          description="系统将实时调用 src/kb/retriever.py 执行混合检索与库外拒识门控，再经由 src/planner/planner.py 编译为纯正向 CausVid 分镜协议与 KV-Cache 路由策略。"
        />
      )}

      {/* Out-of-KB Rejection Gate Panel */}
      {result && !result.matched && (
        <Panel className="border-[#F8DFB0]">
          <div className="p-5">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div className="flex items-start gap-3">
                <div className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-[8px] bg-[#FEF6E7] text-[#9A5B00]">
                  <ShieldAlert className="h-5 w-5" />
                </div>
                <div>
                  <div className="flex items-center gap-2">
                    <h3 className="text-[15px] font-semibold text-[#1D1D1F]">
                      Out-of-KB 置信度门控已拦截（防止无依据幻觉生成）
                    </h3>
                    <Badge tone="amber">True Negative Guard</Badge>
                    <span className="tabular-nums text-[11px] text-[#86868B]">{result.elapsed_ms} ms</span>
                  </div>
                  <p className="mt-1.5 text-[13px] leading-relaxed text-[#515154]">
                    {result.knowledge_pack.unmatched_reason}
                  </p>
                  {result.knowledge_pack.confidence && (
                    <div className="mt-3 flex flex-wrap gap-2">
                      <Badge tone="neutral">
                        最相近候选：{result.knowledge_pack.confidence.closest_candidate || "无"}
                      </Badge>
                      <Badge tone="neutral">
                        Vector 得分：{result.knowledge_pack.confidence.max_vector_score.toFixed(4)}
                      </Badge>
                      <Badge tone="neutral">
                        BM25 得分：{result.knowledge_pack.confidence.max_bm25_score.toFixed(2)}
                      </Badge>
                      <Badge tone="amber">
                        直接实体命中：{result.knowledge_pack.confidence.direct_entity_mention ? "是" : "否"}
                      </Badge>
                    </div>
                  )}
                </div>
              </div>

              <button
                type="button"
                onClick={() => onNavigateIngest(query)}
                className="inline-flex items-center gap-1.5 rounded-[8px] bg-[#1D1D1F] px-3.5 py-2 text-[12px] font-medium text-white hover:bg-[#3A3A3C]"
              >
                前往知识库一键入库
                <ArrowRight className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        </Panel>
      )}

      {/* Matched Plan & Evidence Workbench */}
      {result && result.matched && result.plan && (
        <div className="space-y-5">
          {/* Top summary bar */}
          <Panel>
            <div className="flex flex-wrap items-center justify-between gap-4 px-5 py-4">
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone="green">
                    <ShieldCheck className="h-3 w-3" />
                    知识库强校验命中
                  </Badge>
                  <h3 className="text-[17px] font-semibold tracking-[-0.01em] text-[#1D1D1F]">
                    {result.plan.target_artifact.name_zh}
                  </h3>
                  <span className="text-[12px] text-[#6E6E73]">
                    {result.plan.target_artifact.dynasty} · {result.plan.target_artifact.museum}
                  </span>
                </div>
                <div className="flex flex-wrap items-center gap-3 text-[12px] text-[#6E6E73] tabular-nums">
                  <span>模式：{result.plan.mode}</span>
                  <span>·</span>
                  <span>镜头数：{result.plan.shots.length} 镜</span>
                  <span>·</span>
                  <span>
                    总时长：{result.plan.shots.reduce((a, s) => a + (s.duration_sec || 0), 0).toFixed(1)}s
                  </span>
                  <span>·</span>
                  <span>耗时：{result.elapsed_ms} ms</span>
                  {result.knowledge_pack.confidence && (
                    <>
                      <span>·</span>
                      <span>
                        BM25={result.knowledge_pack.confidence.max_bm25_score.toFixed(1)} / Vec=
                        {result.knowledge_pack.confidence.max_vector_score.toFixed(3)}
                      </span>
                    </>
                  )}
                </div>
              </div>

              {result.reference_image_urls && result.reference_image_urls.length > 0 && (
                <div className="flex items-center gap-2">
                  <span className="text-[11px] font-medium text-[#6E6E73]">真品参考图锚点</span>
                  <div className="flex gap-1.5">
                    {result.reference_image_urls.slice(0, 3).map((url) => (
                      <img
                        key={url}
                        src={url}
                        alt={result.plan?.target_artifact.name_zh}
                        className="h-11 w-11 rounded-[6px] border border-[#D2D2D7] object-cover bg-[#F5F5F7]"
                      />
                    ))}
                  </div>
                </div>
              )}
            </div>
          </Panel>

          {/* Main 2-column grid */}
          <div className="grid grid-cols-1 gap-5 xl:grid-cols-12">
            {/* Left: RAG Evidence & Fact/Inference Boundary */}
            <div className="space-y-5 xl:col-span-5">
              <Panel>
                <PanelHeader
                  title="RAG 证据切片与溯源"
                  subtitle={`共召回 ${result.knowledge_pack.evidence_chunks.length} 条权威知识分块`}
                />
                <div className="divide-y divide-[#EFEFF4]">
                  {result.knowledge_pack.evidence_chunks.map((ch) => {
                    const isOpen = expandedChunk === ch.chunk_id;
                    return (
                      <div key={ch.chunk_id} className="px-4 py-3">
                        <button
                          type="button"
                          onClick={() => setExpandedChunk(isOpen ? null : ch.chunk_id)}
                          className="flex w-full items-start justify-between gap-2 text-left"
                        >
                          <div className="min-w-0">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <code className="text-[11px] font-semibold text-[#005BB5]">{ch.chunk_id}</code>
                              <Badge tone="neutral">{ch.chunk_type}</Badge>
                            </div>
                            <p className={`mt-1 text-[12px] text-[#515154] ${isOpen ? "whitespace-pre-wrap" : "line-clamp-2"}`}>
                              {ch.text}
                            </p>
                          </div>
                          <div className="shrink-0 text-right tabular-nums text-[11px] text-[#86868B]">
                            <div>RRF {ch.score.toFixed(4)}</div>
                            <div>B:{ch.bm25_score.toFixed(1)}</div>
                          </div>
                        </button>
                      </div>
                    );
                  })}
                </div>
              </Panel>

              {/* Fact vs Inference Boundary */}
              {result.plan.fact_vs_inference_audit && (
                <Panel>
                  <PanelHeader
                    title="事实 vs 合理演绎边界审计"
                    subtitle="显式区分可溯源考古史实与影视化视觉演绎"
                  />
                  <div className="p-4 space-y-3 text-[12px]">
                    <div>
                      <div className="mb-1.5 flex items-center gap-1.5 font-semibold text-[#146C3B]">
                        <ShieldCheck className="h-3.5 w-3.5" />
                        已核验史实（Verified Facts）
                      </div>
                      <ul className="space-y-1 pl-4 list-disc text-[#3A3A3C]">
                        {result.plan.fact_vs_inference_audit.verified_facts.map((f, i) => (
                          <li key={i}>{f}</li>
                        ))}
                      </ul>
                    </div>
                    <div className="border-t border-[#EFEFF4] pt-3">
                      <div className="mb-1.5 flex items-center gap-1.5 font-semibold text-[#9A5B00]">
                        <BookOpen className="h-3.5 w-3.5" />
                        合理演绎边界（Reasonable Dramatization）
                      </div>
                      <ul className="space-y-1 pl-4 list-disc text-[#515154]">
                        {result.plan.fact_vs_inference_audit.reasonable_dramatization.map((d, i) => (
                          <li key={i}>{d}</li>
                        ))}
                      </ul>
                    </div>
                  </div>
                </Panel>
              )}

              {/* Anachronism & Visual Guard */}
              <Panel>
                <PanelHeader
                  title="防错与时代防穿帮约束"
                  subtitle="编译期自动转译为纯正向英文提示词，避免 CausVid 否定词反向激活"
                />
                <div className="p-4 space-y-3 text-[12px]">
                  <div>
                    <div className="font-medium text-[#1D1D1F] mb-1">Global Positive Visual Anchor (EN)</div>
                    <div className="rounded-[8px] border border-[#E5E5EA] bg-[#FBFBFD] p-2.5 font-mono text-[11px] leading-relaxed text-[#3A3A3C]">
                      {result.plan.global_constraints.visual_anchor_en}
                    </div>
                  </div>
                  {result.plan.global_constraints.anachronism_warnings.length > 0 && (
                    <div>
                      <div className="font-medium text-[#B42318] mb-1">时代穿帮红线</div>
                      <ul className="space-y-1 pl-4 list-disc text-[#515154]">
                        {result.plan.global_constraints.anachronism_warnings.map((w, i) => (
                          <li key={i}>{w}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              </Panel>
            </div>

            {/* Right: Multi-shot Timeline + KV-Cache Router + Execution Console */}
            <div className="space-y-5 xl:col-span-7">
              <Panel>
                <PanelHeader
                  title="多镜头分镜时间轴与 KV-Cache 路由策略"
                  subtitle="每镜均经过 Positive-Only 编译净化与跨场景 KV-Cache 边界判定"
                  action={<Badge tone="blue">CausVid v2 Manifest</Badge>}
                />
                <div className="divide-y divide-[#EFEFF4]">
                  {result.plan.shots.map((shot) => {
                    const cites = shot.verified_source_ids || shot.evidence_source_ids || [];
                    return (
                      <div key={shot.shot_id} className="p-4 space-y-2.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="tabular-nums inline-flex h-6 w-6 items-center justify-center rounded-[6px] bg-[#1D1D1F] text-[11px] font-semibold text-white">
                              {shot.shot_id}
                            </span>
                            <span className="text-[13px] font-semibold text-[#1D1D1F]">{shot.shot_role}</span>
                            <Badge tone="neutral">{transitionLabel(shot.transition_type)}</Badge>
                            <Badge tone={kvTone(shot.kv_cache_policy)}>
                              <Layers className="h-3 w-3" />
                              {shot.kv_cache_policy}
                            </Badge>
                          </div>
                          <div className="tabular-nums text-[11px] text-[#6E6E73]">
                            {shot.chunk_count} chunks · {shot.duration_sec}s
                          </div>
                        </div>

                        <p className="text-[13px] text-[#1D1D1F] leading-relaxed">{shot.scene_summary_zh}</p>

                        <div className="rounded-[8px] border border-[#E5E5EA] bg-[#FBFBFD] p-3">
                          <div className="mb-1 flex items-center justify-between text-[11px] text-[#86868B]">
                            <span>Positive-Only Compiled Prompt (EN)</span>
                            {shot.reference_image_rel && (
                              <Badge tone="green">I2V 参考图：{shot.reference_image_rel}</Badge>
                            )}
                          </div>
                          <p className="font-mono text-[11.5px] leading-relaxed text-[#3A3A3C]">
                            {shot.shot_prompt_en}
                          </p>
                        </div>

                        <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#6E6E73]">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span>运镜/动作：</span>
                            <span className="text-[#3A3A3C]">{shot.primary_motion_en}</span>
                          </div>
                          {cites.length > 0 && (
                            <div className="flex items-center gap-1">
                              <span>溯源：</span>
                              {cites.map((c) => (
                                <code
                                  key={c}
                                  className="rounded bg-[#F2F2F7] px-1.5 py-0.5 text-[10px] text-[#005BB5]"
                                >
                                  {c}
                                </code>
                              ))}
                            </div>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </Panel>

              {/* Export & Remote GPU Execution */}
              <Panel>
                <PanelHeader
                  title="CausVid 协议导出与远程 3090 调度"
                  subtitle="调用原生 run_demo.py 执行 SSH 远程渲染或 Dry-Run 预检，不复制任何引擎逻辑"
                />
                <div className="p-4 space-y-3">
                  {result.exported && Object.keys(result.exported).length > 0 && (
                    <div className="flex flex-wrap gap-2 text-[11px]">
                      {Object.entries(result.exported).map(([k, v]) => (
                        <div
                          key={k}
                          className="rounded-[6px] border border-[#E5E5EA] bg-[#FBFBFD] px-2.5 py-1 text-[#515154]"
                        >
                          <span className="font-medium text-[#1D1D1F]">{k}: </span>
                          <code className="text-[#005BB5]">{v}</code>
                        </div>
                      ))}
                    </div>
                  )}

                  {result.cli_command && (
                    <div className="flex items-center justify-between gap-2 rounded-[8px] border border-[#D2D2D7] bg-[#1C1C1E] px-3.5 py-2.5 font-mono text-[11.5px] text-[#E5E5EA]">
                      <div className="flex items-center gap-2 overflow-x-auto">
                        <Terminal className="h-3.5 w-3.5 shrink-0 text-[#86868B]" />
                        <code className="whitespace-nowrap">{result.cli_command}</code>
                      </div>
                      <button
                        type="button"
                        onClick={handleCopyCommand}
                        className="inline-flex shrink-0 items-center gap-1 rounded-[5px] bg-[#2C2C2E] px-2 py-1 text-[11px] text-white hover:bg-[#3A3A3C]"
                      >
                        {copiedCmd ? <Check className="h-3 w-3 text-[#34C759]" /> : <Copy className="h-3 w-3" />}
                        {copiedCmd ? "已复制" : "复制"}
                      </button>
                    </div>
                  )}

                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      disabled={demoBusy}
                      onClick={() => triggerRunDemo(true)}
                      className="inline-flex items-center gap-1.5 rounded-[8px] border border-[#D2D2D7] bg-white px-3.5 py-2 text-[12px] font-medium text-[#1D1D1F] hover:bg-[#F5F5F7] disabled:opacity-50"
                    >
                      <RefreshCw className="h-3.5 w-3.5" />
                      预检调度命令 (Dry-Run)
                    </button>
                    <button
                      type="button"
                      disabled={demoBusy}
                      onClick={() => triggerRunDemo(false)}
                      className="inline-flex items-center gap-1.5 rounded-[8px] bg-[#1D1D1F] px-3.5 py-2 text-[12px] font-medium text-white hover:bg-[#3A3A3C] disabled:opacity-50"
                    >
                      <Play className="h-3.5 w-3.5" />
                      提交至 server3090-6 生成视频
                    </button>
                  </div>

                  {demoTask && <TaskLogCard task={demoTask} onPoll={pollDemoTask} />}
                </div>
              </Panel>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
