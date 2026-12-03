import React, { useCallback, useEffect, useState } from "react";
import { BarChart3, Database, Film, RefreshCw, Sparkles } from "lucide-react";
import { api } from "./api";
import { Badge } from "./components/UiPrimitives";
import type { OverviewData } from "./types";
import { EvaluationView } from "./views/EvaluationView";
import { KnowledgeBaseView } from "./views/KnowledgeBaseView";
import { StudioView } from "./views/StudioView";

type NavKey = "studio" | "kb" | "eval";

const NAV_ITEMS: Array<{ key: NavKey; label: string; subtitle: string; icon: React.ComponentType<{ className?: string }> }> = [
  {
    key: "studio",
    label: "叙事规划工作台",
    subtitle: "检索 · 路由 · 调度",
    icon: Sparkles,
  },
  {
    key: "kb",
    label: "文物知识库与图谱",
    subtitle: "馆藏 · 入库 · 扩建",
    icon: Database,
  },
  {
    key: "eval",
    label: "评测与视频对比",
    subtitle: "四路消融 · 指标审计",
    icon: BarChart3,
  },
];

export default function App() {
  const [activeNav, setActiveNav] = useState<NavKey>("studio");
  const [overview, setOverview] = useState<OverviewData | null>(null);
  const [apiError, setApiError] = useState<string | null>(null);
  const [prefillIngestName, setPrefillIngestName] = useState("");

  const fetchOverview = useCallback(async () => {
    try {
      const data = await api.getOverview();
      setOverview(data);
      setApiError(null);
    } catch (err) {
      setApiError(err instanceof Error ? err.message : "无法连接到 HeritageFlow API (127.0.0.1:8000)");
    }
  }, []);

  useEffect(() => {
    fetchOverview();
  }, [fetchOverview]);

  const handleNavigateIngest = (queryText: string) => {
    setPrefillIngestName(queryText);
    setActiveNav("kb");
  };

  return (
    <div className="min-h-screen bg-[#F5F5F7] text-[#1D1D1F] flex flex-col lg:flex-row">
      {/* Sidebar Navigation */}
      <aside className="w-full lg:w-[244px] lg:shrink-0 border-b lg:border-b-0 lg:border-r border-[#E5E5EA] bg-white/95 backdrop-blur-sm flex flex-col">
        <div className="flex items-center justify-between lg:block px-5 py-4 border-b border-[#EFEFF4]">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-[8px] bg-[#0071E3] text-white">
              <Film className="h-4 w-4" />
            </div>
            <div>
              <h1 className="text-[15px] font-semibold tracking-[-0.02em] text-[#1D1D1F]">
                HeritageFlow
              </h1>
              <p className="text-[11px] text-[#86868B]">文物叙事视频科研台</p>
            </div>
          </div>

          <button
            type="button"
            onClick={fetchOverview}
            className="lg:hidden inline-flex items-center gap-1 rounded-[6px] border border-[#E5E5EA] px-2 py-1 text-[11px] text-[#515154]"
          >
            <RefreshCw className="h-3 w-3" />
            刷新
          </button>
        </div>

        <nav
          aria-label="主导航"
          className="flex lg:flex-col gap-1 overflow-x-auto p-3 lg:flex-1"
        >
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = activeNav === item.key;
            return (
              <button
                key={item.key}
                type="button"
                onClick={() => setActiveNav(item.key)}
                className={`flex shrink-0 items-center gap-2.5 rounded-[9px] px-3 py-2.5 text-left transition ${
                  active
                    ? "bg-[#EBF4FF] text-[#005BB5]"
                    : "text-[#3A3A3C] hover:bg-[#F5F5F7]"
                }`}
              >
                <Icon className={`h-4 w-4 shrink-0 ${active ? "text-[#0071E3]" : "text-[#6E6E73]"}`} />
                <div>
                  <div className="text-[13px] font-medium leading-tight">{item.label}</div>
                  <div className="hidden lg:block mt-0.5 text-[10.5px] text-[#86868B]">
                    {item.subtitle}
                  </div>
                </div>
              </button>
            );
          })}
        </nav>

        {/* Live System Status Footer */}
        <div className="hidden lg:block border-t border-[#EFEFF4] p-4 space-y-2.5 text-[11.5px]">
          <div className="flex items-center justify-between">
            <span className="text-[#6E6E73]">后端直连状态</span>
            <Badge tone={apiError ? "red" : "green"}>{apiError ? "离线" : "src/ 实时同步"}</Badge>
          </div>
          {overview && (
            <div className="grid grid-cols-2 gap-1.5 rounded-[8px] border border-[#EFEFF4] bg-[#FBFBFD] p-2.5 text-[11px] tabular-nums">
              <div>
                <div className="text-[#86868B]">馆藏档案</div>
                <div className="font-semibold text-[#1D1D1F]">{overview.num_artifacts} 件</div>
              </div>
              <div>
                <div className="text-[#86868B]">KG 三元组</div>
                <div className="font-semibold text-[#1D1D1F]">{overview.num_kg_triples} 条</div>
              </div>
              <div>
                <div className="text-[#86868B]">消融实验</div>
                <div className="font-semibold text-[#1D1D1F]">{overview.video_experiments_count} 组</div>
              </div>
              <div>
                <div className="text-[#86868B]">OOK 保护</div>
                <div className="font-semibold text-[#146C3B]">{overview.ook_holdout_count} 件</div>
              </div>
            </div>
          )}
        </div>
      </aside>

      {/* Main Content Workspace */}
      <div className="flex-1 min-w-0 flex flex-col">
        <header className="sticky top-0 z-10 flex flex-wrap items-center justify-between gap-2 border-b border-[#E5E5EA] bg-white/90 px-6 py-3 backdrop-blur-md">
          <div>
            <div className="text-[14px] font-semibold text-[#1D1D1F]">
              {NAV_ITEMS.find((n) => n.key === activeNav)?.label}
            </div>
            <div className="text-[11.5px] text-[#86868B]">
              知识增强的文物叙事视频生成算法设计与实现 · Thin API Adapter over HeritageFlow/src
            </div>
          </div>
          <div className="flex items-center gap-2">
            {overview && (
              <Badge tone="neutral">
                {overview.num_artifacts} 文物 · {overview.num_chunks} Chunks
              </Badge>
            )}
            <button
              type="button"
              onClick={fetchOverview}
              className="hidden lg:inline-flex items-center gap-1 rounded-[7px] border border-[#D2D2D7] bg-white px-2.5 py-1 text-[11.5px] font-medium text-[#3A3A3C] hover:bg-[#F5F5F7]"
            >
              <RefreshCw className="h-3 w-3" />
              同步状态
            </button>
          </div>
        </header>

        <main className="mx-auto w-full max-w-[1440px] flex-1 p-5 lg:p-6">
          {apiError && (
            <div className="mb-5 rounded-[10px] border border-[#F9C6C6] bg-[#FDECEC] px-4 py-3 text-[12.5px] text-[#B42318]">
              无法连接到后端服务：{apiError}。请确认已运行{" "}
              <code className="rounded bg-white/80 px-1.5 py-0.5 font-mono text-[11.5px]">
                python3 -m src.api.server
              </code>
            </div>
          )}

          {activeNav === "studio" && (
            <StudioView overview={overview} onNavigateIngest={handleNavigateIngest} />
          )}
          {activeNav === "kb" && (
            <KnowledgeBaseView
              overview={overview}
              prefillIngestName={prefillIngestName}
              onClearPrefill={() => setPrefillIngestName("")}
              onKbMutated={fetchOverview}
            />
          )}
          {activeNav === "eval" && <EvaluationView />}
        </main>
      </div>
    </div>
  );
}
