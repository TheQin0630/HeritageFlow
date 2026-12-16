import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  BookOpen,
  Check,
  ChevronDown,
  Copy,
  Film,
  Layers,
  Loader2,
  Maximize2,
  Play,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Terminal,
  X,
} from "lucide-react";
import { EwerFilm } from "../components/EwerFilm";
import { api } from "../api";
import { Badge, EmptyState, Panel, PanelHeader, TaskLogCard } from "../components/UiPrimitives";
import type { ArtifactSummary, BackgroundTask, OverviewData, PlanResponse } from "../types";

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
    label: "汝窑天青釉弦纹樽",
    query: "北宋汝窑天青釉弦纹樽仿汉代青铜樽形制、淡天青釉开片与宋代宫廷雅致叙事",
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

const CONSTRAINT_SNIPPETS = [
  "重点突出文物真实材质、器型比例与局部纹饰细节",
  "安排从博物馆静态特写到历史生活场景再回归文物的四镜闭环",
  "严格遵循时代服饰与建筑风貌，避免跨朝代穿帮元素",
  "采用柔和纪录片布光与缓慢推拉运镜，突出历史质感",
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
    continuous: "连续演进",
    in_scene_evolution: "同景演进",
    return_to_artifact: "回归文物",
  };
  return map[t] || t;
}

export function StudioView({
  overview,
  onNavigateIngest,
  onTaskSubmitted,
}: {
  overview: OverviewData | null;
  onNavigateIngest: (prefillName: string) => void;
  onTaskSubmitted?: (task: BackgroundTask) => void;
}) {
  const [query, setQuery] = useState(SAMPLE_QUERIES[0].query);
  const [retrievalMode, setRetrievalMode] = useState<"hybrid" | "bm25" | "dense">("hybrid");
  const [plannerMode, setPlannerMode] = useState<"offline" | "llm">("llm");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<PlanResponse | null>(null);
  const [copiedCmd, setCopiedCmd] = useState(false);
  const [expandedChunk, setExpandedChunk] = useState<string | null>(null);
  const [demoTask, setDemoTask] = useState<BackgroundTask | null>(null);
  const [demoBusy, setDemoBusy] = useState(false);
  const [demoRunMode, setDemoRunMode] = useState<"ours" | "ablation" | "no_ref" | "no_routing" | "no_rag">("ours");

  // Secondary composer modal state
  const [composerOpen, setComposerOpen] = useState(false);
  const [artifactOptions, setArtifactOptions] = useState<ArtifactSummary[]>([]);
  const [pickerFilter, setPickerFilter] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  // Auto-grow main textarea so long queries always wrap cleanly without horizontal clipping
  useLayoutEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(Math.max(el.scrollHeight, 56), 196)}px`;
  }, [query]);

  // Load artifact catalog for the secondary composer modal
  useEffect(() => {
    if (!composerOpen || artifactOptions.length > 0) return;
    api
      .listArtifacts()
      .then((res) => setArtifactOptions(res.items))
      .catch(() => {});
  }, [composerOpen, artifactOptions.length]);

  // Close modal with Esc
  useEffect(() => {
    if (!composerOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setComposerOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [composerOpen]);

  const runPlan = async (customQuery?: string) => {
    const q = (customQuery ?? query).trim();
    if (!q) return;
    setLoading(true);
    setError(null);
    setComposerOpen(false);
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
        routing_mode: demoRunMode,
        dry_run: dryRun,
      });
      setDemoTask(task);
      onTaskSubmitted?.(task);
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

  const filteredPickerArtifacts = artifactOptions.filter((a) => {
    const kw = pickerFilter.trim().toLowerCase();
    if (!kw) return true;
    return `${a.name_zh} ${a.dynasty_norm} ${a.category_norm} ${a.collection_museum}`
      .toLowerCase()
      .includes(kw);
  });

  return (
    <div className="space-y-5">
      {/* Query & Auto-Wrapping Composer Panel */}
      <Panel>
        <PanelHeader
          title="知识增强叙事规划与生成工作台"
          subtitle="直连 src/kb/retriever.py + src/planner/planner.py + run_demo.py，实时执行混合检索、OOK 门控拒识与 CausVid 正向路由编译"
          action={
            <Badge tone={overview?.llm_ready ? "green" : "amber"}>
              {overview?.llm_ready ? `LLM 已就绪 (${overview.llm_model})` : "未检测 LLM Key（支持离线规划）"}
            </Badge>
          }
        />
        <div className="p-5 space-y-4">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              runPlan();
            }}
            className="space-y-3"
          >
            {/* Full-width auto-wrapping textarea */}
            <div className="relative rounded-[11px] border border-[#D2D2D7] bg-[#FBFBFD] transition-all duration-180 focus-within:border-[#0071E3] focus-within:bg-white focus-within:shadow-[0_0_0_3px_rgba(0,113,227,0.12)]">
              <Search className="pointer-events-none absolute left-3.5 top-3.5 h-4.5 w-4.5 text-[#86868B]" />
              <textarea
                ref={textareaRef}
                rows={2}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => {
                  if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
                    e.preventDefault();
                    runPlan();
                  }
                }}
                placeholder="输入文物名称、历史典故或详细多镜头叙事诉求（支持自动换行，Cmd/Ctrl + Enter 快速提交）..."
                className="soft-scroll block w-full resize-none bg-transparent py-3 pl-11 pr-28 text-[14.5px] leading-relaxed text-[#1D1D1F] placeholder:text-[#86868B] focus:outline-none"
              />
              <button
                type="button"
                onClick={() => setComposerOpen(true)}
                className="absolute right-2.5 top-2.5 inline-flex items-center gap-1 rounded-[7px] border border-[#E5E5EA] bg-white px-2.5 py-1.5 text-[12px] font-medium text-[#3A3A3C] shadow-2xs transition hover:border-[#D2D2D7] hover:bg-[#F5F5F7] active:scale-[0.97]"
                title="打开二级高级编写窗口，支持长文本编辑与 60 件馆藏快速选品"
              >
                <Maximize2 className="h-3.5 w-3.5 text-[#0071E3]" />
                高级编写
              </button>
            </div>

            {/* Clean action bar below textarea */}
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-2.5">
                <label className="inline-flex items-center gap-1.5 text-[12.5px] text-[#6E6E73]">
                  <span>检索策略</span>
                  <select
                    aria-label="检索策略"
                    value={retrievalMode}
                    onChange={(e) => setRetrievalMode(e.target.value as "hybrid" | "bm25" | "dense")}
                    className="rounded-[8px] border border-[#D2D2D7] bg-white px-3 py-1.5 text-[13px] font-medium text-[#1D1D1F] transition hover:border-[#AEAEB2]"
                  >
                    <option value="hybrid">Hybrid RRF（推荐）</option>
                    <option value="bm25">BM25 词法检索</option>
                    <option value="dense">Dense 语义向量</option>
                  </select>
                </label>

                <label className="inline-flex items-center gap-1.5 text-[12.5px] text-[#6E6E73]">
                  <span>规划引擎</span>
                  <select
                    aria-label="规划引擎"
                    value={plannerMode}
                    onChange={(e) => setPlannerMode(e.target.value as "offline" | "llm")}
                    className="rounded-[8px] border border-[#D2D2D7] bg-white px-3 py-1.5 text-[13px] font-medium text-[#1D1D1F] transition hover:border-[#AEAEB2]"
                  >
                    <option value="llm" disabled={overview ? !overview.llm_ready : false}>
                      DeepSeek 实时动态规划 (LLM · 默认)
                    </option>
                    <option value="offline">离线确定性编译 (0 延迟)</option>
                  </select>
                </label>
              </div>

              <div className="flex items-center gap-2.5">
                <span className="hidden sm:inline text-[12px] text-[#86868B]">⌘ / Ctrl + Enter 提交</span>
                <button
                  type="submit"
                  disabled={loading || !query.trim()}
                  className="inline-flex items-center gap-2 rounded-[9px] bg-[#0071E3] px-5 py-2.5 text-[14px] font-medium text-white shadow-xs transition-all duration-150 hover:bg-[#0060C2] active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
                  {loading ? "检索编译中..." : "检索并编译分镜"}
                </button>
              </div>
            </div>
          </form>

          {/* Sample prompt chips */}
          <div className="flex flex-wrap items-center gap-2 pt-1 border-t border-[#F2F2F7]">
            <span className="text-[12.5px] font-medium text-[#6E6E73]">快捷测试：</span>
            {SAMPLE_QUERIES.map((sample) => (
              <button
                key={sample.label}
                type="button"
                onClick={() => {
                  setQuery(sample.query);
                  runPlan(sample.query);
                }}
                className={`rounded-[7px] border px-3 py-1.5 text-[12.5px] font-medium transition-all duration-150 active:scale-[0.97] ${
                  sample.kind === "ook"
                    ? "border-[#F8DFB0] bg-[#FEF6E7] text-[#9A5B00] hover:bg-[#FDECC8]"
                    : "border-[#E5E5EA] bg-[#F5F5F7] text-[#2C2C2E] hover:border-[#D2D2D7] hover:bg-[#EBEBF0]"
                }`}
              >
                {sample.label}
              </button>
            ))}
          </div>

          {error && (
            <div className="animate-panel-enter flex items-start gap-2.5 rounded-[10px] border border-[#F9C6C6] bg-[#FDECEC] px-4 py-3 text-[13.5px] text-[#B42318]">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}
        </div>
      </Panel>

      {!result && !loading && <EwerFilm onTaskSubmitted={onTaskSubmitted} />}

      {/* Initial empty state */}
      {!result && !loading && (
        <EmptyState
          icon={<Film className="h-6 w-6" />}
          title="输入文物查询，启动知识增强多镜头叙事编译"
          description="系统将实时调用 src/kb/retriever.py 执行混合检索与库外拒识门控，再经由 src/planner/planner.py 编译为纯正向 CausVid 分镜协议与 KV-Cache 路由策略。"
          action={
            <button
              type="button"
              onClick={() => setComposerOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-[8px] border border-[#D2D2D7] bg-white px-4 py-2 text-[13px] font-medium text-[#1D1D1F] transition hover:bg-[#F5F5F7] active:scale-[0.98]"
            >
              <Maximize2 className="h-3.5 w-3.5 text-[#0071E3]" />
              打开二级编写器，从 60 件馆藏中点选测试
            </button>
          }
        />
      )}

      {/* Out-of-KB Rejection Gate Panel */}
      {result && !result.matched && (
        <Panel key={`ook-${result.knowledge_pack.query}`} className="animate-panel-enter border-[#F8DFB0]">
          <div className="p-5">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div className="flex items-start gap-3.5">
                <div className="mt-0.5 flex h-10 w-10 shrink-0 items-center justify-center rounded-[10px] bg-[#FEF6E7] text-[#9A5B00]">
                  <ShieldAlert className="h-5 w-5" />
                </div>
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-[16px] font-semibold text-[#1D1D1F]">
                      Out-of-KB 置信度门控已拦截（防止无依据幻觉生成）
                    </h3>
                    <Badge tone="amber">True Negative Guard</Badge>
                    <span className="tabular-nums text-[12.5px] text-[#6E6E73]">{result.elapsed_ms} ms</span>
                  </div>
                  <p className="mt-2 text-[14px] leading-relaxed text-[#48484A]">
                    {result.knowledge_pack.unmatched_reason}
                  </p>
                  {result.knowledge_pack.confidence && (
                    <div className="mt-3.5 flex flex-wrap gap-2">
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
                className="inline-flex items-center gap-1.5 rounded-[9px] bg-[#1D1D1F] px-4 py-2.5 text-[13px] font-medium text-white transition hover:bg-[#3A3A3C] active:scale-[0.98]"
              >
                前往知识库一键入库
                <ArrowRight className="h-4 w-4" />
              </button>
            </div>
          </div>
        </Panel>
      )}

      {/* Matched Plan & Evidence Workbench */}
      {result && result.matched && result.plan && (
        <div key={result.plan.target_artifact.artifact_id + result.elapsed_ms} className="animate-panel-enter space-y-5">
          {/* Top summary bar */}
          <Panel>
            <div className="flex flex-wrap items-center justify-between gap-4 px-5 py-4">
              <div className="space-y-1.5">
                <div className="flex flex-wrap items-center gap-2.5">
                  <Badge tone="green">
                    <ShieldCheck className="h-3.5 w-3.5" />
                    知识库强校验命中
                  </Badge>
                  <h3 className="text-[19px] font-semibold tracking-[-0.015em] text-[#1D1D1F]">
                    {result.plan.target_artifact.name_zh}
                  </h3>
                  <span className="text-[13.5px] text-[#6E6E73]">
                    {result.plan.target_artifact.dynasty} · {result.plan.target_artifact.museum}
                  </span>
                </div>
                <div className="flex flex-wrap items-center gap-3 text-[13px] text-[#6E6E73] tabular-nums">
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
                <div className="flex items-center gap-2.5">
                  <span className="text-[12.5px] font-medium text-[#6E6E73]">真品参考图锚点</span>
                  <div className="flex gap-2">
                    {result.reference_image_urls.slice(0, 3).map((url) => (
                      <a key={url} href={url} target="_blank" rel="noreferrer">
                        <img
                          src={url}
                          alt={result.plan?.target_artifact.name_zh}
                          className="h-13 w-13 rounded-[8px] border border-[#D2D2D7] object-cover bg-[#F5F5F7] transition hover:scale-105"
                        />
                      </a>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </Panel>

          {/* Row 1: Balanced 50/50 Knowledge Grounding Cards (no lopsided blank half) */}
          <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
            {/* Left: RAG Evidence Chunks */}
            <Panel className="flex flex-col">
              <PanelHeader
                title="RAG 证据切片与溯源"
                subtitle={`共召回 ${result.knowledge_pack.evidence_chunks.length} 条权威知识分块（点击展开完整原文）`}
              />
              <div className="soft-scroll max-h-[460px] flex-1 overflow-y-auto divide-y divide-[#EFEFF4]">
                {result.knowledge_pack.evidence_chunks.map((ch) => {
                  const isOpen = expandedChunk === ch.chunk_id;
                  return (
                    <div key={ch.chunk_id} className="px-4 py-3.5 transition-colors hover:bg-[#FBFBFD]">
                      <button
                        type="button"
                        onClick={() => setExpandedChunk(isOpen ? null : ch.chunk_id)}
                        className="flex w-full items-start justify-between gap-3 text-left"
                      >
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <code className="text-[12px] font-semibold text-[#005BB5]">{ch.chunk_id}</code>
                            <Badge tone="neutral">{ch.chunk_type}</Badge>
                          </div>
                          <p
                            className={`mt-1.5 text-[13.5px] leading-relaxed text-[#48484A] ${
                              isOpen ? "whitespace-pre-wrap" : "line-clamp-2"
                            }`}
                          >
                            {ch.text}
                          </p>
                        </div>
                        <div className="shrink-0 flex flex-col items-end gap-1 text-right tabular-nums text-[12px] text-[#6E6E73]">
                          <span className="font-medium text-[#1D1D1F]">RRF {ch.score.toFixed(4)}</span>
                          <span>BM25 {ch.bm25_score.toFixed(1)}</span>
                          <ChevronDown
                            className={`h-4 w-4 text-[#86868B] transition-transform duration-200 ${
                              isOpen ? "rotate-180" : ""
                            }`}
                          />
                        </div>
                      </button>
                    </div>
                  );
                })}
              </div>
            </Panel>

            {/* Right: Unified Fact/Inference + Visual & Anachronism Guard Card */}
            <Panel className="flex flex-col">
              <PanelHeader
                title="事实边界与防穿帮视觉约束"
                subtitle="显式区分可溯源史实与合理演绎，并在编译期转译为纯正向英文锚点"
              />
              <div className="soft-scroll max-h-[460px] flex-1 overflow-y-auto p-5 space-y-4 text-[13.5px]">
                {result.plan.fact_vs_inference_audit && (
                  <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
                    <div className="rounded-[10px] border border-[#C2E9D1] bg-[#EAF7EF]/35 p-3.5">
                      <div className="mb-1.5 flex items-center gap-1.5 font-semibold text-[#146C3B]">
                        <ShieldCheck className="h-4 w-4" />
                        已核验史实
                      </div>
                      <ul className="space-y-1 pl-4 list-disc leading-relaxed text-[#2C2C2E]">
                        {result.plan.fact_vs_inference_audit.verified_facts.map((f, i) => (
                          <li key={i}>{f}</li>
                        ))}
                      </ul>
                    </div>
                    <div className="rounded-[10px] border border-[#F8DFB0] bg-[#FEF6E7]/45 p-3.5">
                      <div className="mb-1.5 flex items-center gap-1.5 font-semibold text-[#9A5B00]">
                        <BookOpen className="h-4 w-4" />
                        合理演绎边界
                      </div>
                      <ul className="space-y-1 pl-4 list-disc leading-relaxed text-[#48484A]">
                        {result.plan.fact_vs_inference_audit.reasonable_dramatization.map((d, i) => (
                          <li key={i}>{d}</li>
                        ))}
                      </ul>
                    </div>
                  </div>
                )}

                <div>
                  <div className="font-semibold text-[#1D1D1F] mb-1.5">Global Positive Visual Anchor (EN)</div>
                  <div className="rounded-[9px] border border-[#E5E5EA] bg-[#FBFBFD] p-3 font-mono text-[12.5px] leading-relaxed text-[#2C2C2E]">
                    {result.plan.global_constraints.visual_anchor_en}
                  </div>
                </div>

                {result.plan.global_constraints.anachronism_warnings.length > 0 && (
                  <div className="rounded-[10px] border border-[#F9C6C6] bg-[#FDECEC]/35 p-3.5">
                    <div className="font-semibold text-[#B42318] mb-1.5">时代穿帮红线</div>
                    <ul className="space-y-1 pl-4 list-disc leading-relaxed text-[#48484A]">
                      {result.plan.global_constraints.anachronism_warnings.map((w, i) => (
                        <li key={i}>{w}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            </Panel>
          </div>

          {/* Row 2: Full-width Multi-shot Timeline & KV-Cache Routing */}
          <Panel>
            <PanelHeader
              title="多镜头分镜时间轴与 KV-Cache 路由策略"
              subtitle="每镜均经过 Positive-Only 编译净化与跨场景 KV-Cache 边界判定"
              action={<Badge tone="blue">CausVid 生成清单 · {result.plan.shots.length} 镜</Badge>}
            />
            <div className="divide-y divide-[#EFEFF4]">
              {result.plan.shots.map((shot) => {
                const cites = shot.verified_source_ids || shot.evidence_source_ids || [];
                return (
                  <div key={shot.shot_id} className="p-5 space-y-3 transition-colors hover:bg-[#FBFBFD]/70">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="tabular-nums inline-flex h-7 w-7 items-center justify-center rounded-[7px] bg-[#1D1D1F] text-[13px] font-semibold text-white">
                          {shot.shot_id}
                        </span>
                        <span className="text-[15px] font-semibold text-[#1D1D1F]">{shot.shot_role}</span>
                        <Badge tone="neutral">{transitionLabel(shot.transition_type)}</Badge>
                        <Badge tone={kvTone(shot.kv_cache_policy)}>
                          <Layers className="h-3.5 w-3.5" />
                          {shot.kv_cache_policy}
                        </Badge>
                        {(shot.reference_image || shot.reference_image_rel) && (
                          <Badge tone="green">
                            I2V 参考图：{shot.reference_image || shot.reference_image_rel}
                            {shot.reference_fit ? ` (${shot.reference_fit})` : ""}
                          </Badge>
                        )}
                      </div>
                      <div className="tabular-nums text-[12.5px] font-medium text-[#6E6E73]">
                        {shot.chunk_count} chunks · {shot.duration_sec}s
                      </div>
                    </div>

                    <div className="grid grid-cols-1 gap-3.5 lg:grid-cols-12">
                      <div className="lg:col-span-5 space-y-2">
                        <p className="text-[14.5px] text-[#1D1D1F] leading-relaxed">{shot.scene_summary_zh}</p>
                        <div className="text-[12.5px] text-[#6E6E73]">
                          <span className="font-medium">运镜/动作：</span>
                          <span className="text-[#2C2C2E]">{shot.primary_motion_en}</span>
                        </div>
                        {cites.length > 0 && (
                          <div className="flex flex-wrap items-center gap-1.5 text-[12px] text-[#6E6E73]">
                            <span>溯源：</span>
                            {cites.map((c) => (
                              <code
                                key={c}
                                className="rounded bg-[#EBF4FF] px-2 py-0.5 text-[11.5px] font-medium text-[#005BB5]"
                              >
                                {c}
                              </code>
                            ))}
                          </div>
                        )}
                      </div>

                      <div className="lg:col-span-7 rounded-[10px] border border-[#E5E5EA] bg-[#FBFBFD] p-3.5">
                        <div className="mb-1 text-[12px] font-medium text-[#6E6E73]">
                          Positive-Only Compiled Prompt (EN)
                        </div>
                        <p className="font-mono text-[12.5px] leading-relaxed text-[#2C2C2E]">
                          {shot.shot_prompt_en}
                        </p>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </Panel>

          {/* Row 3: Full-width Export & Remote 3090 Execution Console */}
          <Panel>
            <PanelHeader
              title="CausVid 协议导出与远程 3090 调度"
              subtitle="直连原生 run_demo.py 执行 SSH 远程渲染或 Dry-Run 预检，完整参数与实时终端日志全宽展示"
              action={
                <label className="inline-flex items-center gap-2 text-[12.5px] text-[#6E6E73]">
                  <span>实验预设</span>
                  <select
                    aria-label="运行预设模式"
                    value={demoRunMode}
                    onChange={(e) =>
                      setDemoRunMode(
                        e.target.value as "ours" | "ablation" | "no_ref" | "no_routing" | "no_rag"
                      )
                    }
                    className="rounded-[8px] border border-[#D2D2D7] bg-white px-3 py-1.5 text-[13px] font-medium text-[#1D1D1F]"
                  >
                    <option value="ours">完整方案 ours（约 2 分钟）</option>
                    <option value="ablation">四路消融 ablation（约 8 分钟）</option>
                    <option value="no_ref">无参考图 no_ref</option>
                    <option value="no_routing">无路由 no_routing</option>
                    <option value="no_rag">基线 no_rag</option>
                  </select>
                </label>
              }
            />
            <div className="p-5 space-y-4">
              {result.exported && Object.keys(result.exported).length > 0 && (
                <div className="flex flex-wrap gap-2.5 text-[12.5px]">
                  {Object.entries(result.exported).map(([k, v]) => (
                    <div
                      key={k}
                      className="rounded-[7px] border border-[#E5E5EA] bg-[#FBFBFD] px-3 py-1.5 text-[#48484A]"
                    >
                      <span className="font-medium text-[#1D1D1F]">{k}: </span>
                      <code className="text-[#005BB5]">{v}</code>
                    </div>
                  ))}
                </div>
              )}

              {result.cli_command && (
                <div className="flex items-center justify-between gap-2 rounded-[10px] border border-[#D2D2D7] bg-[#1C1C1E] px-4 py-3 font-mono text-[13px] text-[#E5E5EA]">
                  <div className="flex items-center gap-2 overflow-x-auto">
                    <Terminal className="h-4 w-4 shrink-0 text-[#86868B]" />
                    <code className="whitespace-nowrap">{result.cli_command}</code>
                  </div>
                  <button
                    type="button"
                    onClick={handleCopyCommand}
                    className="inline-flex shrink-0 items-center gap-1.5 rounded-[6px] bg-[#2C2C2E] px-3 py-1.5 text-[12px] text-white transition hover:bg-[#3A3A3C] active:scale-95"
                  >
                    {copiedCmd ? <Check className="h-3.5 w-3.5 text-[#34C759]" /> : <Copy className="h-3.5 w-3.5" />}
                    {copiedCmd ? "已复制" : "复制"}
                  </button>
                </div>
              )}

              <div className="flex flex-wrap items-center gap-3">
                <button
                  type="button"
                  disabled={demoBusy}
                  onClick={() => triggerRunDemo(true)}
                  className="inline-flex items-center gap-1.5 rounded-[9px] border border-[#D2D2D7] bg-white px-4 py-2.5 text-[13.5px] font-medium text-[#1D1D1F] transition hover:bg-[#F5F5F7] active:scale-[0.98] disabled:opacity-50"
                >
                  <RefreshCw className="h-4 w-4" />
                  预检调度命令 (Dry-Run)
                </button>
                <button
                  type="button"
                  disabled={demoBusy}
                  onClick={() => triggerRunDemo(false)}
                  className="inline-flex items-center gap-1.5 rounded-[9px] bg-[#1D1D1F] px-4 py-2.5 text-[13.5px] font-medium text-white transition hover:bg-[#3A3A3C] active:scale-[0.98] disabled:opacity-50"
                >
                  <Play className="h-4 w-4" />
                  提交至 server3090-6 生成视频
                </button>
              </div>

              {demoTask && <TaskLogCard task={demoTask} onPoll={pollDemoTask} />}
            </div>
          </Panel>
        </div>
      )}

      {/* Secondary Modal: Full Narrative Query Composer */}
      {composerOpen && (
        <div
          className="animate-backdrop-in fixed inset-0 z-50 flex items-center justify-center bg-[#1D1D1F]/35 p-4 backdrop-blur-[3px]"
          onClick={(e) => {
            if (e.target === e.currentTarget) setComposerOpen(false);
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label="高级叙事查询编写器"
            className="animate-modal-in flex max-h-[88vh] w-full max-w-4xl flex-col overflow-hidden rounded-[16px] border border-[#D2D2D7] bg-white shadow-[0_24px_64px_rgba(0,0,0,0.18)]"
          >
            <div className="flex items-center justify-between border-b border-[#EFEFF4] px-6 py-4">
              <div>
                <h3 className="text-[17px] font-semibold text-[#1D1D1F]">高级叙事查询编写器</h3>
                <p className="mt-0.5 text-[13px] text-[#6E6E73]">
                  舒适编辑长篇多镜头需求，或从全部 {artifactOptions.length || overview?.num_artifacts || 60} 件馆藏中点选目标文物
                </p>
              </div>
              <button
                type="button"
                onClick={() => setComposerOpen(false)}
                className="rounded-[8px] p-2 text-[#6E6E73] transition hover:bg-[#F5F5F7] hover:text-[#1D1D1F]"
                aria-label="关闭编写器"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="soft-scroll flex-1 overflow-y-auto p-6 space-y-5">
              <div>
                <div className="mb-2 flex items-center justify-between">
                  <label className="text-[13.5px] font-semibold text-[#1D1D1F]">完整叙事请求文本</label>
                  <span className="tabular-nums text-[12px] text-[#86868B]">{query.length} 字</span>
                </div>
                <textarea
                  rows={5}
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="详细描述目标文物、期望呈现的器型与纹饰重点、历史场景与运镜节奏..."
                  className="soft-scroll w-full rounded-[11px] border border-[#D2D2D7] bg-[#FBFBFD] p-4 text-[15px] leading-relaxed text-[#1D1D1F] focus:border-[#0071E3] focus:bg-white"
                />
              </div>

              <div>
                <div className="mb-2 text-[13px] font-semibold text-[#48484A]">一键追加叙事与防穿帮要求</div>
                <div className="flex flex-wrap gap-2">
                  {CONSTRAINT_SNIPPETS.map((sn) => (
                    <button
                      key={sn}
                      type="button"
                      onClick={() =>
                        setQuery((prev) =>
                          prev.includes(sn) ? prev : `${prev.trim()}${prev.trim() ? "，" : ""}${sn}`
                        )
                      }
                      className="rounded-[8px] border border-[#E5E5EA] bg-[#F5F5F7] px-3 py-1.5 text-[12.5px] text-[#2C2C2E] transition hover:border-[#0071E3] hover:bg-[#EBF4FF] hover:text-[#005BB5] active:scale-[0.98]"
                    >
                      + {sn}
                    </button>
                  ))}
                </div>
              </div>

              <div className="border-t border-[#EFEFF4] pt-4">
                <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
                  <span className="text-[13.5px] font-semibold text-[#1D1D1F]">
                    从馆藏知识库快速点选文物（共 {filteredPickerArtifacts.length} 件）
                  </span>
                  <div className="relative w-full sm:w-64">
                    <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#86868B]" />
                    <input
                      type="text"
                      value={pickerFilter}
                      onChange={(e) => setPickerFilter(e.target.value)}
                      placeholder="筛选朝代 / 品类 / 名称..."
                      className="w-full rounded-[8px] border border-[#D2D2D7] bg-[#FBFBFD] py-1.5 pl-8 pr-3 text-[13px] focus:border-[#0071E3] focus:bg-white"
                    />
                  </div>
                </div>
                <div className="soft-scroll grid max-h-56 grid-cols-1 gap-2 overflow-y-auto pr-1 sm:grid-cols-2 lg:grid-cols-3">
                  {filteredPickerArtifacts.map((a) => (
                    <button
                      key={a.artifact_id}
                      type="button"
                      onClick={() =>
                        setQuery(
                          `请为${a.dynasty_norm}${a.name_zh}（现藏${a.collection_museum}）设计多镜头历史叙事视频规划，重点展现真实材质纹饰与典型历史场景`
                        )
                      }
                      className="rounded-[9px] border border-[#E5E5EA] bg-[#FBFBFD] px-3 py-2.5 text-left transition hover:border-[#0071E3] hover:bg-[#EBF4FF]/60 active:scale-[0.985]"
                    >
                      <div className="truncate text-[13.5px] font-semibold text-[#1D1D1F]">{a.name_zh}</div>
                      <div className="mt-0.5 truncate text-[12px] text-[#6E6E73]">
                        {a.dynasty_norm} · {a.category_norm} · {a.collection_museum}
                      </div>
                    </button>
                  ))}
                </div>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#EFEFF4] bg-[#FBFBFD] px-6 py-3.5">
              <button
                type="button"
                onClick={() => setQuery("")}
                className="rounded-[8px] px-3 py-2 text-[13px] font-medium text-[#6E6E73] transition hover:bg-[#EFEFF4] hover:text-[#1D1D1F]"
              >
                清空文本
              </button>
              <div className="flex items-center gap-2.5">
                <button
                  type="button"
                  onClick={() => setComposerOpen(false)}
                  className="rounded-[8px] border border-[#D2D2D7] bg-white px-4 py-2 text-[13.5px] font-medium text-[#1D1D1F] transition hover:bg-[#F5F5F7]"
                >
                  仅保留文本
                </button>
                <button
                  type="button"
                  disabled={loading || !query.trim()}
                  onClick={() => runPlan()}
                  className="inline-flex items-center gap-1.5 rounded-[8px] bg-[#0071E3] px-5 py-2 text-[13.5px] font-medium text-white transition hover:bg-[#0060C2] active:scale-[0.98] disabled:opacity-50"
                >
                  <Sparkles className="h-4 w-4" />
                  立即检索并编译分镜
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
