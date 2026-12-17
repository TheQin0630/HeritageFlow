import { FilmStudio, FilmLibrary } from "./components/FilmStudio";
import React, { useCallback, useEffect, useRef, useState } from "react";
import { BarChart3, Database, Film, RefreshCw, Network, Sparkles } from "lucide-react";
import { api } from "./api";
import { TaskQueueBar } from "./components/TaskQueueBar";
import { Badge } from "./components/UiPrimitives";
import type { BackgroundTask, OverviewData, TaskQueueSummary } from "./types";
import { EvaluationView } from "./views/EvaluationView";
import { KnowledgeBaseView } from "./views/KnowledgeBaseView";
import { StudioView } from "./views/StudioView";
import { V5EvidenceView } from "./views/V5EvidenceView";

type NavKey = "studio" | "v5" | "kb" | "eval";

class ViewErrorBoundary extends React.Component<
  { children: React.ReactNode; resetKey: string },
  { error: Error | null }
> {
  constructor(props: { children: React.ReactNode; resetKey: string }) {
    super(props);
    this.state = { error: null };
  }

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidUpdate(prevProps: { resetKey: string }) {
    if (prevProps.resetKey !== this.props.resetKey && this.state.error) {
      this.setState({ error: null });
    }
  }

  render() {
    if (this.state.error) {
      return (
        <div className="rounded-[12px] border border-[#F9C6C6] bg-[#FDECEC] p-6 text-[#B42318] space-y-2">
          <div className="text-[15px] font-semibold">页面渲染异常（已拦截，避免白屏）</div>
          <div className="font-mono text-[12.5px]">{this.state.error.message}</div>
          <button
            type="button"
            onClick={() => this.setState({ error: null })}
            className="mt-2 rounded-[8px] bg-[#B42318] px-3.5 py-1.5 text-[12.5px] font-medium text-white"
          >
            重试渲染
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}

const NAV_ITEMS: Array<{
  key: NavKey;
  label: string;
  subtitle: string;
  icon: React.ComponentType<{ className?: string }>;
}> = [
  {
    key: "studio",
    label: "视频创作工作台",
    subtitle: "有声短片 · 分镜调试",
    icon: Sparkles,
  },
  {
    key: "v5",
    label: "Neo4j 知识图谱",
    subtitle: "文物关系 · 区域证据 · 视频核验",
    icon: Network,
  },
  {
    key: "kb",
    label: "文物档案与入库",
    subtitle: "档案检索 · 资料扩建",
    icon: Database,
  },
  {
    key: "eval",
    label: "评测与视频对比",
    subtitle: "成片库 · 对比 · 消融实验",
    icon: BarChart3,
  },
];

const EMPTY_TASK_SUMMARY: TaskQueueSummary = {
  running: 0,
  queued: 0,
  succeeded: 0,
  failed: 0,
  cancelled: 0,
  interrupted: 0,
  total: 0,
};

export default function App() {
  const [debug, setDebug] = useState(false);
  const [metrics, setMetrics] = useState(false);
  const [filmTask, setFilmTask] = useState<BackgroundTask | null>(null);
  const [activeNav, setActiveNav] = useState<NavKey>("studio");
  const [overview, setOverview] = useState<OverviewData | null>(null);
  const [apiError, setApiError] = useState<string | null>(null);
  const [prefillIngestName, setPrefillIngestName] = useState("");
  const [syncing, setSyncing] = useState(false);

  // Global persistent task queue state (survives tab switches, refreshes & transient network errors)
  const [tasks, setTasks] = useState<BackgroundTask[]>([]);
  const [taskSummary, setTaskSummary] = useState<TaskQueueSummary>(EMPTY_TASK_SUMMARY);
  const [queueReconnecting, setQueueReconnecting] = useState(false);
  const [queueExpanded, setQueueExpanded] = useState(false);
  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(null);
  const prevRunningRef = useRef<number>(0);

  const fetchOverview = useCallback(async () => {
    setSyncing(true);
    try {
      const data = await api.getOverview();
      setOverview(data);
      setApiError(null);
    } catch (err) {
      setApiError(err instanceof Error ? err.message : "无法连接到 HeritageFlow API (127.0.0.1:8000)");
    } finally {
      window.setTimeout(() => setSyncing(false), 220);
    }
  }, []);

  const fetchTasks = useCallback(async () => {
    try {
      const res = await api.listTasks(60);
      setTasks(res.tasks);
      setTaskSummary(res.summary);
      setQueueReconnecting(false);
      // If a running task just completed, refresh overview metrics automatically
      if (prevRunningRef.current > 0 && res.summary.running < prevRunningRef.current) {
        fetchOverview();
      }
      prevRunningRef.current = res.summary.running;
    } catch {
      setQueueReconnecting(true);
    }
  }, [fetchOverview]);

  useEffect(() => {
    fetchOverview();
    fetchTasks();
  }, [fetchOverview, fetchTasks]);

  // Adaptive background polling: 2.5s when tasks are running/queued, 12s when idle
  useEffect(() => {
    const hasActive = taskSummary.running > 0 || taskSummary.queued > 0;
    const intervalMs = hasActive ? 2500 : 12000;
    const timer = window.setInterval(() => {
      fetchTasks();
    }, intervalMs);
    return () => window.clearInterval(timer);
  }, [taskSummary.running, taskSummary.queued, fetchTasks]);

  const handleTaskSubmitted = useCallback(
    (task: BackgroundTask) => {
      setSelectedTaskId(task.task_id);
      setQueueExpanded(true);
      fetchTasks();
    },
    [fetchTasks]
  );

  const handleTasksChanged = useCallback(
    (focusTaskId?: string) => {
      if (focusTaskId) setSelectedTaskId(focusTaskId);
      fetchTasks();
    },
    [fetchTasks]
  );

  const handleNavigateIngest = (queryText: string) => {
    setPrefillIngestName(queryText);
    setActiveNav("kb");
  };

  return (
    <div className="min-h-screen bg-[#F5F5F7] text-[#1D1D1F] flex flex-col lg:flex-row">
      {/* Sticky full-viewport Sidebar — never scrolls into blank whitespace */}
      <aside className="w-full lg:sticky lg:top-0 lg:h-screen lg:w-[260px] lg:shrink-0 border-b lg:border-b-0 lg:border-r border-[#E5E5EA] bg-white/95 backdrop-blur-md flex flex-col z-20">
        <div className="flex items-center justify-between lg:block px-5 py-4 border-b border-[#EFEFF4]">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-[10px] bg-[#0071E3] text-white shadow-xs">
              <Film className="h-4.5 w-4.5" />
            </div>
            <div>
              <h1 className="text-[16px] font-semibold tracking-[-0.02em] text-[#1D1D1F]">
                HeritageFlow
              </h1>
              <p className="text-[12px] text-[#6E6E73]">文物叙事视频科研台</p>
            </div>
          </div>

          <button
            type="button"
            onClick={fetchOverview}
            className="lg:hidden inline-flex items-center gap-1.5 rounded-[7px] border border-[#D2D2D7] px-2.5 py-1.5 text-[12px] text-[#3A3A3C] transition active:scale-95"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${syncing ? "animate-spin" : ""}`} />
            刷新
          </button>
        </div>

        <nav
          aria-label="主导航"
          className="flex lg:flex-col gap-1.5 overflow-x-auto p-3.5 lg:flex-1 lg:overflow-y-auto soft-scroll"
        >
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = activeNav === item.key;
            return (
              <button
                key={item.key}
                type="button"
                onClick={() => {
                  setActiveNav(item.key);
                  window.scrollTo({ top: 0, behavior: "smooth" });
                }}
                className={`group relative flex shrink-0 items-center gap-3 rounded-[10px] px-3.5 py-2.5 text-left transition-all duration-180 active:scale-[0.985] ${
                  active
                    ? "bg-[#EBF4FF] text-[#005BB5] shadow-[inset_0_0_0_1px_#C7E0FF]"
                    : "text-[#3A3A3C] hover:bg-[#F5F5F7]"
                }`}
              >
                <Icon
                  className={`h-4.5 w-4.5 shrink-0 transition-colors ${
                    active ? "text-[#0071E3]" : "text-[#6E6E73] group-hover:text-[#1D1D1F]"
                  }`}
                />
                <div>
                  <div className="text-[14px] font-semibold leading-snug">{item.label}</div>
                  <div className="hidden lg:block mt-0.5 text-[12px] text-[#6E6E73]">
                    {item.subtitle}
                  </div>
                </div>
              </button>
            );
          })}
        </nav>

        {/* Pinned Live System Status Footer */}
        <div className="hidden lg:block border-t border-[#EFEFF4] p-4 space-y-3 bg-[#FBFBFD]/70">
          <div className="flex items-center justify-between text-[12.5px]">
            <span className="font-medium text-[#6E6E73]">后端直连状态</span>
            <Badge tone={apiError ? "red" : "green"}>{apiError ? "离线" : "已连接"}</Badge>
          </div>
          {overview && (
            <div className="grid grid-cols-2 gap-2 rounded-[10px] border border-[#E5E5EA] bg-white p-3 text-[12px] tabular-nums">
              <div>
                <div className="text-[#6E6E73]">馆藏档案</div>
                <div className="mt-0.5 text-[14px] font-semibold text-[#1D1D1F]">
                  {overview.num_artifacts} 件
                </div>
              </div>
              <div>
                <div className="text-[#6E6E73]">KG 三元组</div>
                <div className="mt-0.5 text-[14px] font-semibold text-[#1D1D1F]">
                  {overview.num_kg_triples} 条
                </div>
              </div>
              <div>
                <div className="text-[#6E6E73]">消融实验</div>
                <div className="mt-0.5 text-[14px] font-semibold text-[#1D1D1F]">
                  {overview.video_experiments_count} 组
                </div>
              </div>
              <div>
                <div className="text-[#6E6E73]">OOK 保护</div>
                <div className="mt-0.5 text-[14px] font-semibold text-[#146C3B]">
                  {overview.ook_holdout_count} 件
                </div>
              </div>
            </div>
          )}
        </div>
      </aside>

      {/* Main Content Workspace */}
      <div className="flex-1 min-w-0 flex flex-col">
        <div className="sticky top-0 z-10">
          <header className="flex flex-wrap items-center justify-between gap-3 border-b border-[#E5E5EA] bg-white/95 px-6 py-3.5 backdrop-blur-md">
            <div>
              <div className="text-[17px] font-semibold tracking-[-0.015em] text-[#1D1D1F]">
                {NAV_ITEMS.find((n) => n.key === activeNav)?.label}
              </div>
              <div className="text-[12.5px] text-[#6E6E73]">
                知识增强的文物叙事视频生成算法设计与实现
              </div>
            </div>
            <div className="flex items-center gap-2.5">
              {overview && (
                <Badge tone="neutral">
                  {overview.num_artifacts} 件文物 · {overview.num_chunks} 条知识片段
                </Badge>
              )}
              <button
                type="button"
                onClick={() => {
                  fetchOverview();
                  fetchTasks();
                }}
                className="hidden lg:inline-flex items-center gap-1.5 rounded-[8px] border border-[#D2D2D7] bg-white px-3 py-1.5 text-[12.5px] font-medium text-[#1D1D1F] transition hover:bg-[#F5F5F7] active:scale-[0.98]"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${syncing ? "animate-spin" : ""}`} />
                同步状态
              </button>
            </div>
          </header>

          {/* Persistent Global Top Task Queue & Traceable Audit Bar */}
          <TaskQueueBar
            tasks={tasks}
            summary={taskSummary}
            reconnecting={queueReconnecting}
            expanded={queueExpanded}
            onToggleExpanded={() => setQueueExpanded((v) => !v)}
            selectedTaskId={selectedTaskId}
            onSelectTaskId={setSelectedTaskId}
            onRefresh={fetchTasks}
            onTasksChanged={handleTasksChanged}
          />
        </div>

        <main className="mx-auto w-full max-w-[1460px] flex-1 p-5 lg:p-6">
          {apiError && (
            <div className="animate-panel-enter mb-5 rounded-[10px] border border-[#F9C6C6] bg-[#FDECEC] px-4 py-3 text-[13.5px] text-[#B42318]">
              无法连接到后端服务：{apiError}。请确认已运行{" "}
              <code className="rounded bg-white/80 px-1.5 py-0.5 font-mono text-[12.5px]">
                python3 -m src.api.server
              </code>
            </div>
          )}

          <div key={activeNav} className="animate-view-enter">
            <ViewErrorBoundary resetKey={activeNav}>
              {activeNav === "studio" && (
                <div className="space-y-4">
                <SwitchBar labels={["生成短片","分镜调试"]} second={debug} change={setDebug} />
                {debug ? <StudioView
                  overview={overview}
                  onNavigateIngest={handleNavigateIngest}
                  onTaskSubmitted={handleTaskSubmitted}
                /> : <FilmStudio task={filmTask} onSubmit={task => {
                  setFilmTask(task);
                  setSelectedTaskId(task.task_id);
                  fetchTasks();
                }} />}
                </div>
              )}
              {activeNav === "v5" && <V5EvidenceView />}
              {activeNav === "kb" && (
                <KnowledgeBaseView
                  overview={overview}
                  prefillIngestName={prefillIngestName}
                  onClearPrefill={() => setPrefillIngestName("")}
                  onKbMutated={fetchOverview}
                  onTaskSubmitted={handleTaskSubmitted}
                />
              )}
              {activeNav === "eval" && <div className="space-y-4">
                <SwitchBar labels={["成片与对比","消融实验与指标"]} second={metrics} change={setMetrics} />
                {metrics ? <EvaluationView /> : <FilmLibrary />}
              </div>}
            </ViewErrorBoundary>
          </div>
        </main>
      </div>
    </div>
  );
}

function SwitchBar({labels,second,change}: {labels:string[],second:boolean,change:(v:boolean)=>void}) {
  return <div className="inline-flex rounded-xl bg-[#e7e9ee] p-1">
    {labels.map((label,i) => <button key={label} aria-pressed={second===!!i}
      className="rounded-lg px-4 py-2 text-sm text-slate-600 aria-pressed:bg-white aria-pressed:text-slate-950 aria-pressed:shadow-sm"
      onClick={()=>change(!!i)}>{label}</button>)}
  </div>
}
