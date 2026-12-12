import React, { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  ArrowUpCircle,
  BookOpen,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Database,
  ExternalLink,
  FilePlus2,
  Layers,
  Loader2,
  Play,
  RefreshCw,
  Search,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { api } from "../api";
import { CatalogGraphView } from "../components/CatalogGraphView";
import { KgGraphView } from "../components/KgGraphView";
import {
  Badge,
  EmptyState,
  MetricTile,
  Panel,
  PanelHeader,
  TaskLogCard,
} from "../components/UiPrimitives";
import type {
  ArtifactDetail,
  ArtifactSummary,
  BackgroundTask,
  OverviewData,
  PromoteResponse,
  StagingItem,
  Tier3Detail,
  Tier3ListResponse,
} from "../types";

type SubTab = "browse" | "tier3" | "ingest" | "batch";

const DATASET_LABELS: Record<string, string> = {
  npm_opendata: "故宫 Open Data",
  ciqi_vqa: "CiQi-VQA 陶瓷库",
};

function formatTierLabel(tier: string): string {
  if (tier === "gold") return "Tier-1 · Gold";
  if (tier === "silver") return "Tier-2 · Silver";
  return "Tier-3 · Bronze";
}

export function KnowledgeBaseView({
  overview,
  prefillIngestName,
  onClearPrefill,
  onKbMutated,
  onTaskSubmitted,
}: {
  overview: OverviewData | null;
  prefillIngestName: string;
  onClearPrefill: () => void;
  onKbMutated: () => void;
  onTaskSubmitted?: (task: BackgroundTask) => void;
}) {
  const [subTab, setSubTab] = useState<SubTab>("browse");
  const [items, setItems] = useState<ArtifactSummary[]>([]);
  const [listLoading, setListLoading] = useState(false);
  const [searchQ, setSearchQ] = useState("");
  const [dynastyFilter, setDynastyFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [tierFilter, setTierFilter] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<ArtifactDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [rebuilding, setRebuilding] = useState(false);

  // Tier-2 -> Tier-1 promotion state
  const [promotingToGold, setPromotingToGold] = useState(false);
  const [goldPromoteNotice, setGoldPromoteNotice] = useState<PromoteResponse | null>(null);

  // Tier-3 reference corpus state
  const [t3Data, setT3Data] = useState<Tier3ListResponse | null>(null);
  const [t3Loading, setT3Loading] = useState(false);
  const [t3Error, setT3Error] = useState<string | null>(null);
  const [t3Query, setT3Query] = useState("");
  const [t3Source, setT3Source] = useState("");
  const [t3Dynasty, setT3Dynasty] = useState("");
  const [t3Category, setT3Category] = useState("");
  const [t3Page, setT3Page] = useState(1);
  const [selectedT3Id, setSelectedT3Id] = useState<string | null>(null);
  const [t3Detail, setT3Detail] = useState<Tier3Detail | null>(null);
  const [t3DetailLoading, setT3DetailLoading] = useState(false);
  const [t3UseLlm, setT3UseLlm] = useState(true);
  const [t3Promoting, setT3Promoting] = useState(false);
  const [t3PromoteNotice, setT3PromoteNotice] = useState<PromoteResponse | null>(null);

  // Single ingest form state
  const [formName, setFormName] = useState("");
  const [formDynasty, setFormDynasty] = useState("");
  const [formCategory, setFormCategory] = useState("");
  const [formMuseum, setFormMuseum] = useState("");
  const [formUrl, setFormUrl] = useState("");
  const [formText, setFormText] = useState("");
  const [ingestBusy, setIngestBusy] = useState(false);
  const [ingestMessage, setIngestMessage] = useState<{ ok: boolean; text: string } | null>(null);

  // Batch staging state (dynamic, no hardcoded 48)
  const [staging, setStaging] = useState<StagingItem[]>([]);
  const [selectedBatchIds, setSelectedBatchIds] = useState<string[]>([]);
  const [batchLimit, setBatchLimit] = useState(5);
  const [batchWorkers, setBatchWorkers] = useState(3);
  const [batchTask, setBatchTask] = useState<BackgroundTask | null>(null);
  const [batchBusy, setBatchBusy] = useState(false);

  useEffect(() => {
    if (overview && !overview.llm_ready) {
      setT3UseLlm(false);
    }
  }, [overview]);

  useEffect(() => {
    if (prefillIngestName) {
      setSubTab("ingest");
      setFormName(prefillIngestName);
      onClearPrefill();
    }
  }, [prefillIngestName, onClearPrefill]);

  const loadList = useCallback(async () => {
    setListLoading(true);
    try {
      const res = await api.listArtifacts({
        q: searchQ,
        dynasty: dynastyFilter,
        category: categoryFilter,
        tier: tierFilter,
      });
      setItems(res.items);
      if (res.items.length > 0 && (!selectedId || !res.items.some((x) => x.artifact_id === selectedId))) {
        setSelectedId(res.items[0].artifact_id);
      }
    } finally {
      setListLoading(false);
    }
  }, [searchQ, dynastyFilter, categoryFilter, tierFilter, selectedId]);

  useEffect(() => {
    loadList();
  }, [loadList]);

  useEffect(() => {
    setGoldPromoteNotice(null);
    if (!selectedId) {
      setDetail(null);
      return;
    }
    let alive = true;
    setDetailLoading(true);
    api
      .getArtifact(selectedId)
      .then((d) => {
        if (alive) setDetail(d);
      })
      .finally(() => {
        if (alive) setDetailLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [selectedId]);

  const loadTier3 = useCallback(async () => {
    setT3Loading(true);
    setT3Error(null);
    try {
      const res = await api.listTier3({
        q: t3Query,
        source: t3Source,
        dynasty: t3Dynasty,
        category: t3Category,
        page: t3Page,
        page_size: 20,
      });
      if (!res || !Array.isArray(res.items)) {
        throw new Error("后端未返回有效的 Tier-3 列表（请确认已重启最新版本的 python3 -m src.api.server）");
      }
      setT3Data(res);
      if (res.items.length > 0 && (!selectedT3Id || !res.items.some((x) => x.artifact_id === selectedT3Id))) {
        setSelectedT3Id(res.items[0].artifact_id);
      } else if (res.items.length === 0) {
        setSelectedT3Id(null);
      }
    } catch (err) {
      setT3Error(err instanceof Error ? err.message : String(err));
      setT3Data(null);
    } finally {
      setT3Loading(false);
    }
  }, [t3Query, t3Source, t3Dynasty, t3Category, t3Page, selectedT3Id]);

  useEffect(() => {
    if (subTab === "tier3") {
      loadTier3();
    }
  }, [subTab, loadTier3]);

  useEffect(() => {
    setT3PromoteNotice(null);
    if (!selectedT3Id || subTab !== "tier3") {
      setT3Detail(null);
      return;
    }
    let alive = true;
    setT3DetailLoading(true);
    api
      .getTier3Detail(selectedT3Id)
      .then((d) => {
        if (alive) setT3Detail(d);
      })
      .finally(() => {
        if (alive) setT3DetailLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [selectedT3Id, subTab]);

  const loadStaging = useCallback(async () => {
    try {
      const res = await api.listStaging();
      setStaging(res.items);
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    if (subTab === "batch") loadStaging();
  }, [subTab, loadStaging]);

  const handleRebuildIndex = async () => {
    setRebuilding(true);
    try {
      await api.rebuildIndex();
      onKbMutated();
      await loadList();
    } finally {
      setRebuilding(false);
    }
  };

  const handlePromoteToGold = async (artifactId: string, force = false) => {
    setPromotingToGold(true);
    setGoldPromoteNotice(null);
    try {
      const res = await api.promoteArtifact({
        direction: "tier2_to_tier1",
        artifact_id: artifactId,
        force,
      });
      setGoldPromoteNotice(res);
      if (res.status === "promoted") {
        onKbMutated();
        await loadList();
        const fresh = await api.getArtifact(artifactId);
        setDetail(fresh);
      }
    } catch (err) {
      setGoldPromoteNotice({
        status: "failed",
        error: err instanceof Error ? err.message : String(err),
      });
    } finally {
      setPromotingToGold(false);
    }
  };

  const handlePromoteTier3ToTier2 = async (bronzeId: string) => {
    setT3Promoting(true);
    setT3PromoteNotice(null);
    try {
      const res = await api.promoteArtifact({
        direction: "tier3_to_tier2",
        artifact_id: bronzeId,
        use_llm: t3UseLlm,
      });
      setT3PromoteNotice(res);
      if (res.status === "promoted" || res.status === "already_promoted") {
        onKbMutated();
        await Promise.all([loadList(), loadTier3()]);
        const fresh = await api.getTier3Detail(bronzeId);
        setT3Detail(fresh);
      }
    } catch (err) {
      setT3PromoteNotice({
        status: "failed",
        error: err instanceof Error ? err.message : String(err),
      });
    } finally {
      setT3Promoting(false);
    }
  };

  const jumpToCoreArtifact = (artifactId: string) => {
    setSearchQ("");
    setDynastyFilter("");
    setCategoryFilter("");
    setTierFilter("");
    setSelectedId(artifactId);
    setSubTab("browse");
  };

  const handleSingleIngest = async (dryRun: boolean) => {
    setIngestBusy(true);
    setIngestMessage(null);
    try {
      const res = await api.ingestSingle({
        name_zh: formName,
        dynasty: formDynasty,
        category: formCategory,
        collection_museum: formMuseum,
        source_url: formUrl,
        source_text: formText,
        dry_run: dryRun,
      });
      setIngestMessage({
        ok: true,
        text: dryRun
          ? `Dry-Run 校验通过：artifact_id=${String(res.artifact_id)}（${String(res.dynasty_norm)} / ${String(res.category_norm)}，三元组 ${String(res.kg_triples)} 条）`
          : `已正式入库并重建索引：${String(res.name_zh)} (${String(res.artifact_id)})`,
      });
      if (!dryRun) {
        onKbMutated();
        await loadList();
      }
    } catch (err) {
      setIngestMessage({ ok: false, text: err instanceof Error ? err.message : String(err) });
    } finally {
      setIngestBusy(false);
    }
  };

  const pollBatchTask = useCallback(
    async (taskId: string) => {
      try {
        const updated = await api.getTask(taskId);
        setBatchTask(updated);
        if (updated.status === "succeeded") {
          onKbMutated();
          loadList();
          loadStaging();
        }
      } catch {
        // ignore
      }
    },
    [loadList, loadStaging, onKbMutated]
  );

  const startBatch = async (dryRun: boolean) => {
    setBatchBusy(true);
    try {
      const task = await api.startBatchIngest({
        limit: selectedBatchIds.length > 0 ? 0 : batchLimit,
        workers: batchWorkers,
        dry_run: dryRun,
        only_ids: selectedBatchIds.length > 0 ? selectedBatchIds : undefined,
      });
      setBatchTask(task);
      onTaskSubmitted?.(task);
    } finally {
      setBatchBusy(false);
    }
  };

  const toggleBatchId = (id: string) => {
    setSelectedBatchIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const stagingTotal = staging.length || overview?.staging_manifest.total || 0;
  const stagingPending = staging.length > 0
    ? staging.filter((s) => !s.ingested).length
    : (overview?.staging_manifest.pending ?? 0);
  const tier3Total = overview?.tier3_corpus?.total ?? t3Data?.corpus_total ?? 0;

  return (
    <div className="space-y-5">
      {/* KPI row */}
      <div className="grid grid-cols-2 gap-3.5 sm:grid-cols-3 lg:grid-cols-5">
        <MetricTile
          label="核心文物档案"
          value={overview?.num_artifacts ?? 0}
          hint={`Tier-1 Gold ${overview?.tiers.gold ?? 0} · Tier-2 Silver ${overview?.tiers.silver ?? 0}`}
          tone="blue"
        />
        <MetricTile
          label="多维度检索分块"
          value={overview?.num_chunks ?? 0}
          hint="visual / context / narrative / passages"
        />
        <MetricTile
          label="轻量 KG 三元组"
          value={overview?.num_kg_triples ?? 0}
          hint="JSON + SQLite 零运维图谱"
          tone="green"
        />
        <MetricTile
          label="本地真品参考图"
          value={`${overview?.local_ref_images_count ?? 0}/${overview?.num_artifacts ?? 0}`}
          hint="用于 CausVid 首尾帧重锚"
        />
        <MetricTile
          label="Tier-3 扩展资料库"
          value={tier3Total.toLocaleString()}
          hint={`仅检索参考 · 可升 Tier-2 · OOK 保护 ${overview?.ook_holdout_count ?? 8} 件`}
          tone="amber"
        />
      </div>

      {/* Sub-navigation bar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex flex-wrap rounded-[10px] border border-[#E5E5EA] bg-[#EBEBF0]/70 p-1">
          {[
            { id: "browse" as SubTab, label: "核心馆藏与轻图谱", icon: Database },
            {
              id: "tier3" as SubTab,
              label: `Tier-3 扩展资料库 (${tier3Total.toLocaleString()})`,
              icon: BookOpen,
            },
            { id: "ingest" as SubTab, label: "单件权威文本入库", icon: FilePlus2 },
            {
              id: "batch" as SubTab,
              label: `批量清单扩建 (${stagingPending})`,
              icon: Layers,
            },
          ].map((tab) => {
            const Icon = tab.icon;
            const active = subTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setSubTab(tab.id)}
                className={`inline-flex items-center gap-1.5 rounded-[8px] px-3.5 py-2 text-[13.5px] font-medium transition-all duration-180 active:scale-[0.98] ${
                  active
                    ? "bg-white text-[#1D1D1F] shadow-[0_1px_3px_rgba(0,0,0,0.08)]"
                    : "text-[#48484A] hover:text-[#1D1D1F]"
                }`}
              >
                <Icon className="h-4 w-4" />
                {tab.label}
              </button>
            );
          })}
        </div>

        <button
          type="button"
          onClick={handleRebuildIndex}
          disabled={rebuilding}
          className="inline-flex items-center gap-1.5 rounded-[9px] border border-[#D2D2D7] bg-white px-3.5 py-2 text-[13px] font-medium text-[#1D1D1F] transition hover:bg-[#F5F5F7] active:scale-[0.98] disabled:opacity-50"
        >
          <RefreshCw className={`h-4 w-4 ${rebuilding ? "animate-spin" : ""}`} />
          重建混合检索与图谱索引
        </button>
      </div>

      {/* SUBTAB 1: CORE KB BROWSE & TIER-2 -> TIER-1 PROMOTION */}
      {subTab === "browse" && (
        <div className="animate-view-enter grid grid-cols-1 items-start gap-5 xl:grid-cols-12">
          <Panel className="xl:col-span-5 xl:sticky xl:top-[76px] xl:h-[calc(100vh-100px)] flex flex-col overflow-hidden">
            <div className="shrink-0 border-b border-[#EFEFF4] p-4 space-y-3 bg-white">
              <div className="flex items-center justify-between text-[13px]">
                <span className="font-semibold text-[#1D1D1F]">核心馆藏目录（Tier-1 / Tier-2）</span>
                <span className="tabular-nums text-[12.5px] text-[#6E6E73]">
                  显示 {items.length} / {overview?.num_artifacts ?? items.length} 件
                </span>
              </div>
              <div className="relative">
                <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#86868B]" />
                <input
                  type="text"
                  value={searchQ}
                  onChange={(e) => setSearchQ(e.target.value)}
                  placeholder="搜索文物名称、ID、博物馆或别名..."
                  className="w-full rounded-[8px] border border-[#D2D2D7] bg-[#FBFBFD] py-2 pl-9 pr-3 text-[13.5px] text-[#1D1D1F] transition focus:border-[#0071E3] focus:bg-white"
                />
              </div>
              <div className="grid grid-cols-3 gap-2">
                <select
                  aria-label="按层级筛选"
                  value={tierFilter}
                  onChange={(e) => setTierFilter(e.target.value)}
                  className="rounded-[8px] border border-[#D2D2D7] bg-white px-2.5 py-2 text-[12.5px] text-[#1D1D1F]"
                >
                  <option value="">全部层级</option>
                  <option value="gold">Tier-1 Gold ({overview?.tiers.gold ?? 0})</option>
                  <option value="silver">Tier-2 Silver ({overview?.tiers.silver ?? 0})</option>
                </select>
                <select
                  aria-label="按朝代筛选"
                  value={dynastyFilter}
                  onChange={(e) => setDynastyFilter(e.target.value)}
                  className="rounded-[8px] border border-[#D2D2D7] bg-white px-2.5 py-2 text-[12.5px] text-[#1D1D1F]"
                >
                  <option value="">全部朝代</option>
                  {Object.keys(overview?.dynasties || {}).map((d) => (
                    <option key={d} value={d}>
                      {d} ({overview?.dynasties[d]})
                    </option>
                  ))}
                </select>
                <select
                  aria-label="按品类筛选"
                  value={categoryFilter}
                  onChange={(e) => setCategoryFilter(e.target.value)}
                  className="rounded-[8px] border border-[#D2D2D7] bg-white px-2.5 py-2 text-[12.5px] text-[#1D1D1F]"
                >
                  <option value="">全部品类</option>
                  {Object.keys(overview?.categories || {}).map((c) => (
                    <option key={c} value={c}>
                      {c} ({overview?.categories[c]})
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="soft-scroll flex-1 max-h-[540px] xl:max-h-none overflow-y-auto overscroll-contain divide-y divide-[#EFEFF4]">
              {listLoading && (
                <div className="flex items-center justify-center py-12 text-[13.5px] text-[#6E6E73]">
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  加载馆藏列表...
                </div>
              )}
              {!listLoading && items.length === 0 && (
                <div className="py-12 text-center text-[13.5px] text-[#6E6E73]">无匹配文物记录</div>
              )}
              {items.map((item) => {
                const selected = item.artifact_id === selectedId;
                return (
                  <button
                    key={item.artifact_id}
                    type="button"
                    onClick={() => setSelectedId(item.artifact_id)}
                    className={`relative flex w-full items-start justify-between gap-3 px-4 py-3.5 text-left transition-all duration-150 ${
                      selected
                        ? "bg-[#EBF4FF]/80 before:absolute before:inset-y-1.5 before:left-0 before:w-[3px] before:rounded-r before:bg-[#0071E3]"
                        : "hover:bg-[#FBFBFD]"
                    }`}
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="truncate text-[14.5px] font-semibold text-[#1D1D1F]">
                          {item.name_zh}
                        </span>
                        <Badge tone={item.kb_tier === "gold" ? "green" : "neutral"}>
                          {formatTierLabel(item.kb_tier)}
                        </Badge>
                      </div>
                      <div className="mt-1 truncate text-[12.5px] text-[#515154]">
                        {item.dynasty_norm} · {item.category_norm} · {item.collection_museum}
                      </div>
                      <div className="mt-1.5 flex flex-wrap items-center gap-2 text-[12px] text-[#6E6E73] tabular-nums">
                        <span>{item.passages_count} 证据</span>
                        <span>·</span>
                        <span>{item.shots_count} 分镜</span>
                        <span>·</span>
                        <span>{item.kg_triples_count} 三元组</span>
                        {item.has_local_reference && <Badge tone="blue">真品图</Badge>}
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>
          </Panel>

          {/* Right Detail & Lightweight KG */}
          <div className="xl:col-span-7 space-y-5">
            {detailLoading && (
              <Panel className="p-12 flex items-center justify-center text-[14px] text-[#6E6E73]">
                <Loader2 className="mr-2 h-4.5 w-4.5 animate-spin" />
                正在加载文物档案与轻量知识图谱...
              </Panel>
            )}

            {!detailLoading && !detail && (
              <EmptyState
                icon={<Database className="h-6 w-6" />}
                title="选择左侧文物查看完整结构化档案"
                description="支持检视外观视觉约束、防穿帮禁忌、轻量知识图谱三元组、真品参考图，以及将 Tier-2 文物晋升为 Tier-1 Gold。"
              />
            )}

            {!detailLoading && detail && (
              <div key={detail.artifact_id} className="animate-panel-enter space-y-5">
                <Panel>
                  <PanelHeader
                    title={detail.name_zh}
                    subtitle={`${detail.name_en} · ${detail.record.metadata.date_range} · ${detail.collection_museum}`}
                    action={
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge tone={detail.kb_tier === "gold" ? "green" : "blue"}>
                          {formatTierLabel(detail.kb_tier)}
                        </Badge>
                        {detail.kb_tier === "silver" && (
                          <button
                            type="button"
                            disabled={promotingToGold}
                            onClick={() => handlePromoteToGold(detail.artifact_id, false)}
                            className="inline-flex items-center gap-1.5 rounded-[8px] bg-[#0071E3] px-3 py-1.5 text-[12.5px] font-medium text-white transition hover:bg-[#0060C2] active:scale-[0.98] disabled:opacity-50"
                          >
                            {promotingToGold ? (
                              <Loader2 className="h-3.5 w-3.5 animate-spin" />
                            ) : (
                              <ArrowUpCircle className="h-3.5 w-3.5" />
                            )}
                            升级为 Tier-1 (Gold)
                          </button>
                        )}
                      </div>
                    }
                  />
                  <div className="p-5 space-y-4 text-[14px]">
                    {goldPromoteNotice && (
                      <div
                        className={`rounded-[9px] border px-4 py-3 text-[13px] ${
                          goldPromoteNotice.status === "promoted" || goldPromoteNotice.status === "already_gold"
                            ? "border-[#C2E9D1] bg-[#EAF7EF] text-[#146C3B]"
                            : goldPromoteNotice.status === "needs_confirmation"
                            ? "border-[#F8DFB0] bg-[#FEF6E7] text-[#9A5B00]"
                            : "border-[#F9C6C6] bg-[#FDECEC] text-[#B42318]"
                        }`}
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span>{goldPromoteNotice.message || goldPromoteNotice.error}</span>
                          {goldPromoteNotice.status === "needs_confirmation" && (
                            <button
                              type="button"
                              disabled={promotingToGold}
                              onClick={() => handlePromoteToGold(detail.artifact_id, true)}
                              className="rounded-[7px] bg-[#9A5B00] px-3 py-1 text-[12px] font-medium text-white hover:opacity-90"
                            >
                              仍要强制升级为 Gold
                            </button>
                          )}
                        </div>
                      </div>
                    )}

                    <CatalogGraphView detail={detail} onSelect={jumpToCoreArtifact} />

                    {detail.reference_image_urls.length > 0 && (
                      <div>
                        <div className="mb-2 text-[12.5px] font-semibold text-[#6E6E73]">
                          真品参考图（用于 CausVid 首尾帧重锚）
                        </div>
                        <div className="flex flex-wrap gap-3">
                          {detail.reference_image_urls.map((u) => (
                            <a key={u} href={u} target="_blank" rel="noreferrer">
                              <img
                                src={u}
                                alt={detail.name_zh}
                                className="h-28 w-28 rounded-[10px] border border-[#D2D2D7] object-cover transition hover:scale-[1.03]"
                              />
                            </a>
                          ))}
                        </div>
                      </div>
                    )}

                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                      <div className="rounded-[10px] border border-[#EFEFF4] bg-[#FBFBFD] p-3.5">
                        <div className="text-[12px] font-medium text-[#6E6E73]">尺寸规格</div>
                        <div className="mt-1 text-[14px] text-[#1D1D1F] leading-snug">
                          {detail.record.visual_spec.dimensions}
                        </div>
                      </div>
                      <div className="rounded-[10px] border border-[#EFEFF4] bg-[#FBFBFD] p-3.5">
                        <div className="text-[12px] font-medium text-[#6E6E73]">出土地点</div>
                        <div className="mt-1 text-[14px] text-[#1D1D1F] leading-snug">
                          {detail.record.metadata.excavation_site}
                        </div>
                      </div>
                    </div>

                    <div>
                      <div className="text-[13px] font-semibold text-[#48484A] mb-1.5">材质与器型结构</div>
                      <p className="leading-relaxed text-[#2C2C2E]">
                        {detail.record.visual_spec.material_and_craft}；{detail.record.visual_spec.shape_structure}
                      </p>
                    </div>

                    <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2">
                      <div className="rounded-[10px] border border-[#F9C6C6] bg-[#FDECEC]/45 p-3.5">
                        <div className="text-[13px] font-semibold text-[#B42318] mb-2">视觉防错禁忌</div>
                        <ul className="space-y-1.5 pl-4 list-disc text-[13.5px] leading-relaxed text-[#2C2C2E]">
                          {detail.record.visual_spec.negative_constraints.map((c, i) => (
                            <li key={i}>{c}</li>
                          ))}
                        </ul>
                      </div>
                      <div className="rounded-[10px] border border-[#F8DFB0] bg-[#FEF6E7]/55 p-3.5">
                        <div className="text-[13px] font-semibold text-[#9A5B00] mb-2">时代穿帮红线</div>
                        <ul className="space-y-1.5 pl-4 list-disc text-[13.5px] leading-relaxed text-[#2C2C2E]">
                          {detail.record.historical_context.anachronism_warnings.map((w, i) => (
                            <li key={i}>{w}</li>
                          ))}
                        </ul>
                      </div>
                    </div>

                    {/* Authoritative sources */}
                    <div className="border-t border-[#EFEFF4] pt-4">
                      <div className="text-[13px] font-semibold text-[#48484A] mb-2">权威出处溯源</div>
                      <div className="flex flex-wrap gap-2">
                        {detail.record.metadata.sources.map((s) => {
                          const targetUrl = s.resolved_url || s.url || "";
                          const isSearch = s.url_kind === "museum_search";
                          return (
                            <div
                              key={s.source_id}
                              className="inline-flex items-center gap-2 rounded-[8px] border border-[#E5E5EA] bg-[#FBFBFD] px-3 py-1.5 text-[12.5px]"
                            >
                              <code className="font-medium text-[#005BB5]">{s.source_id}</code>
                              <span className="text-[#1D1D1F]">
                                {s.institution_or_author}《{s.title}》
                              </span>
                              {targetUrl && (
                                <a
                                  href={targetUrl}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="inline-flex shrink-0 items-center gap-1 rounded-[6px] bg-[#EBF4FF] px-2 py-0.5 text-[11.5px] font-medium text-[#0060C2] transition hover:bg-[#DCEBFF]"
                                  title={targetUrl}
                                >
                                  {isSearch ? "权威检索" : "详情页"}
                                  <ExternalLink className="h-3 w-3" />
                                </a>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  </div>
                </Panel>

                {/* Lightweight KG visualization */}
                <Panel>
                  <PanelHeader
                    title="轻量知识图谱（Entity-Relation Triples）"
                    subtitle="无需 Neo4j，直接由 JSON Schema 驱动，服务 LLM 叙事规划与论文图谱统计"
                    action={<Badge tone="blue">{detail.kg_triples.length} 条三元组</Badge>}
                  />
                  <div className="p-4">
                    <KgGraphView artifactName={detail.name_zh} triples={detail.kg_triples} />
                  </div>
                </Panel>
              </div>
            )}
          </div>
        </div>
      )}

      {/* SUBTAB 2: TIER-3 EXTENDED REFERENCE CORPUS (3,000+) */}
      {subTab === "tier3" && (
        <div className="animate-view-enter space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-[10px] border border-[#D8E7FA] bg-[#F2F7FF] px-4 py-3 text-[13px] text-[#1D3E6E]">
            <div className="flex items-center gap-2">
              <BookOpen className="h-4 w-4 shrink-0 text-[#0071E3]" />
              <span>
                <strong>Tier-3 扩展资料库定位：</strong>
                存放 3,000 条公开博物馆编目语料（<code>data/corpus_extended/*.jsonl</code>），仅用于大语料 RAG 检索与消融压测，
                <strong>不直接开展视频生成</strong>。选中任意藏品后可一键升级至 <strong>Tier-2 (Silver)</strong>，升级后即可进入核心库参与视频生成与进一步晋升 Tier-1 (Gold)。
              </span>
            </div>
            <Badge tone="blue">已晋升 Tier-2：{t3Data?.promoted_total ?? overview?.tier3_corpus?.promoted ?? 0} 件</Badge>
          </div>

          <div className="grid grid-cols-1 items-start gap-5 xl:grid-cols-12">
            {/* Left paginated list */}
            <Panel className="xl:col-span-5 xl:sticky xl:top-[76px] xl:h-[calc(100vh-140px)] flex flex-col overflow-hidden">
              <div className="shrink-0 border-b border-[#EFEFF4] p-4 space-y-3 bg-white">
                <div className="flex items-center justify-between text-[13px]">
                  <span className="font-semibold text-[#1D1D1F]">Tier-3 资料库检索</span>
                  <span className="tabular-nums text-[12.5px] text-[#6E6E73]">
                    命中 {(t3Data?.total ?? 0).toLocaleString()} / {(t3Data?.corpus_total ?? tier3Total).toLocaleString()} 条
                  </span>
                </div>
                <div className="relative">
                  <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#86868B]" />
                  <input
                    type="text"
                    value={t3Query}
                    onChange={(e) => {
                      setT3Query(e.target.value);
                      setT3Page(1);
                    }}
                    placeholder="搜索品名、材质、作者、窑口或文物编号..."
                    className="w-full rounded-[8px] border border-[#D2D2D7] bg-[#FBFBFD] py-2 pl-9 pr-3 text-[13.5px] text-[#1D1D1F] transition focus:border-[#0071E3] focus:bg-white"
                  />
                </div>
                <div className="grid grid-cols-3 gap-2">
                  <select
                    aria-label="按数据源筛选"
                    value={t3Source}
                    onChange={(e) => {
                      setT3Source(e.target.value);
                      setT3Page(1);
                    }}
                    className="rounded-[8px] border border-[#D2D2D7] bg-white px-2.5 py-2 text-[12.5px] text-[#1D1D1F]"
                  >
                    <option value="">全部来源</option>
                    {Object.entries(t3Data?.sources || overview?.tier3_corpus?.sources || {}).map(([k, v]) => (
                      <option key={k} value={k}>
                        {DATASET_LABELS[k] || k} ({v})
                      </option>
                    ))}
                  </select>
                  <select
                    aria-label="按朝代筛选"
                    value={t3Dynasty}
                    onChange={(e) => {
                      setT3Dynasty(e.target.value);
                      setT3Page(1);
                    }}
                    className="rounded-[8px] border border-[#D2D2D7] bg-white px-2.5 py-2 text-[12.5px] text-[#1D1D1F]"
                  >
                    <option value="">全部朝代</option>
                    {Object.entries(t3Data?.dynasties || {}).map(([d, cnt]) => (
                      <option key={d} value={d}>
                        {d} ({cnt})
                      </option>
                    ))}
                  </select>
                  <select
                    aria-label="按品类筛选"
                    value={t3Category}
                    onChange={(e) => {
                      setT3Category(e.target.value);
                      setT3Page(1);
                    }}
                    className="rounded-[8px] border border-[#D2D2D7] bg-white px-2.5 py-2 text-[12.5px] text-[#1D1D1F]"
                  >
                    <option value="">全部品类</option>
                    {Object.entries(t3Data?.categories || {}).map(([c, cnt]) => (
                      <option key={c} value={c}>
                        {c} ({cnt})
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="soft-scroll flex-1 max-h-[520px] xl:max-h-none overflow-y-auto overscroll-contain divide-y divide-[#EFEFF4]">
                {t3Loading && (
                  <div className="flex items-center justify-center py-12 text-[13.5px] text-[#6E6E73]">
                    <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                    加载 Tier-3 资料库...
                  </div>
                )}
                {!t3Loading && t3Error && (
                  <div className="p-4 text-[13px] text-[#B42318] bg-[#FDECEC] m-3 rounded-[8px] border border-[#F9C6C6]">
                    {t3Error}
                  </div>
                )}
                {!t3Loading && !t3Error && (t3Data?.items?.length ?? 0) === 0 && (
                  <div className="py-12 text-center text-[13.5px] text-[#6E6E73]">无匹配资料记录</div>
                )}
                {(t3Data?.items ?? []).map((item) => {
                  const selected = item.artifact_id === selectedT3Id;
                  return (
                    <button
                      key={item.artifact_id}
                      type="button"
                      onClick={() => setSelectedT3Id(item.artifact_id)}
                      className={`relative flex w-full items-start justify-between gap-3 px-4 py-3 text-left transition-all duration-150 ${
                        selected
                          ? "bg-[#EBF4FF]/80 before:absolute before:inset-y-1.5 before:left-0 before:w-[3px] before:rounded-r before:bg-[#0071E3]"
                          : "hover:bg-[#FBFBFD]"
                      }`}
                    >
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="truncate text-[14px] font-semibold text-[#1D1D1F]">
                            {item.name_zh}
                          </span>
                          {item.promoted ? (
                            <Badge tone="green">已升 Tier-2</Badge>
                          ) : (
                            <Badge tone="amber">Tier-3</Badge>
                          )}
                        </div>
                        <div className="mt-1 truncate text-[12px] text-[#515154]">
                          {item.dynasty_norm} · {item.category_norm} · {DATASET_LABELS[item.source_dataset] || item.source_dataset}
                        </div>
                        <p className="mt-1 line-clamp-2 text-[12px] leading-relaxed text-[#6E6E73]">
                          {item.summary}
                        </p>
                      </div>
                    </button>
                  );
                })}
              </div>

              {/* Pagination bar */}
              <div className="shrink-0 flex items-center justify-between border-t border-[#EFEFF4] bg-[#FBFBFD] px-4 py-2.5 text-[12.5px] text-[#48484A]">
                <span className="tabular-nums">
                  第 {t3Data?.page ?? 1} / {t3Data?.total_pages ?? 1} 页
                </span>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    disabled={(t3Data?.page ?? 1) <= 1 || t3Loading}
                    onClick={() => setT3Page((p) => Math.max(1, p - 1))}
                    className="inline-flex items-center gap-1 rounded-[7px] border border-[#D2D2D7] bg-white px-2.5 py-1 text-[12px] font-medium text-[#1D1D1F] hover:bg-[#F5F5F7] disabled:opacity-40"
                  >
                    <ChevronLeft className="h-3.5 w-3.5" />
                    上一页
                  </button>
                  <button
                    type="button"
                    disabled={(t3Data?.page ?? 1) >= (t3Data?.total_pages ?? 1) || t3Loading}
                    onClick={() => setT3Page((p) => p + 1)}
                    className="inline-flex items-center gap-1 rounded-[7px] border border-[#D2D2D7] bg-white px-2.5 py-1 text-[12px] font-medium text-[#1D1D1F] hover:bg-[#F5F5F7] disabled:opacity-40"
                  >
                    下一页
                    <ChevronRight className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            </Panel>

            {/* Right Tier-3 Detail & Promote to Tier-2 */}
            <div className="xl:col-span-7 space-y-4">
              {t3DetailLoading && (
                <Panel className="p-12 flex items-center justify-center text-[14px] text-[#6E6E73]">
                  <Loader2 className="mr-2 h-4.5 w-4.5 animate-spin" />
                  加载资料详情...
                </Panel>
              )}

              {!t3DetailLoading && !t3Detail && (
                <EmptyState
                  icon={<BookOpen className="h-6 w-6" />}
                  title="选择左侧 Tier-3 资料查看编目详情"
                  description="Tier-3 资料库包含 3,000 条公开博物馆编目数据，支持一键升级至 Tier-2 (Silver) 核心知识库。"
                />
              )}

              {!t3DetailLoading && t3Detail && (
                <Panel key={t3Detail.artifact_id} className="animate-panel-enter">
                  <PanelHeader
                    title={t3Detail.record.metadata.name_zh}
                    subtitle={`${t3Detail.artifact_id} · ${t3Detail.record.metadata.dynasty} · ${t3Detail.source_file}`}
                    action={
                      <div className="flex flex-wrap items-center gap-2">
                        {t3Detail.promoted && t3Detail.promoted_artifact_id ? (
                          <button
                            type="button"
                            onClick={() => jumpToCoreArtifact(t3Detail.promoted_artifact_id!)}
                            className="inline-flex items-center gap-1.5 rounded-[8px] border border-[#C2E9D1] bg-[#EAF7EF] px-3 py-1.5 text-[12.5px] font-medium text-[#146C3B] hover:opacity-90"
                          >
                            已升级至 Tier-2 · 前往核心馆藏
                            <ArrowRight className="h-3.5 w-3.5" />
                          </button>
                        ) : (
                          <button
                            type="button"
                            disabled={t3Promoting || t3Detail.ook_collisions.length > 0}
                            onClick={() => handlePromoteTier3ToTier2(t3Detail.artifact_id)}
                            className="inline-flex items-center gap-1.5 rounded-[8px] bg-[#0071E3] px-3.5 py-1.5 text-[12.5px] font-medium text-white transition hover:bg-[#0060C2] active:scale-[0.98] disabled:opacity-50"
                          >
                            {t3Promoting ? (
                              <Loader2 className="h-3.5 w-3.5 animate-spin" />
                            ) : (
                              <ArrowUpCircle className="h-3.5 w-3.5" />
                            )}
                            升级至 Tier-2 (Silver)
                          </button>
                        )}
                      </div>
                    }
                  />

                  <div className="p-5 space-y-4 text-[14px]">
                    {!t3Detail.promoted && (
                      <div className="flex flex-wrap items-center justify-between gap-3 rounded-[9px] border border-[#E5E5EA] bg-[#FBFBFD] px-3.5 py-2.5 text-[13px]">
                        <label className="inline-flex items-center gap-2 text-[#2C2C2E] cursor-pointer">
                          <input
                            type="checkbox"
                            checked={t3UseLlm}
                            disabled={!overview?.llm_ready}
                            onChange={(e) => setT3UseLlm(e.target.checked)}
                            className="h-4 w-4 rounded border-[#D2D2D7]"
                          />
                          <Sparkles className="h-3.5 w-3.5 text-[#0071E3]" />
                          <span>使用 LLM 精编分镜与英文视觉锚点（推荐；取消勾选则极速直接结构化入库）</span>
                        </label>
                        {!overview?.llm_ready && (
                          <span className="text-[12px] text-[#9A5B00]">未检测到 LLM Key，将使用快速结构化升级</span>
                        )}
                      </div>
                    )}

                    {t3Detail.ook_collisions.length > 0 && (
                      <div className="flex items-start gap-2 rounded-[9px] border border-[#F9C6C6] bg-[#FDECEC] px-4 py-3 text-[13px] text-[#B42318]">
                        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                        <div>
                          <strong>OOK 评测集防污染保护已触发：</strong>
                          {t3Detail.ook_collisions.join("；")}（禁止升级至核心库，以保证 OOK 评测公正性）
                        </div>
                      </div>
                    )}

                    {t3PromoteNotice && (
                      <div
                        className={`flex flex-wrap items-center justify-between gap-2 rounded-[9px] border px-4 py-3 text-[13px] ${
                          t3PromoteNotice.status === "promoted" || t3PromoteNotice.status === "already_promoted"
                            ? "border-[#C2E9D1] bg-[#EAF7EF] text-[#146C3B]"
                            : "border-[#F9C6C6] bg-[#FDECEC] text-[#B42318]"
                        }`}
                      >
                        <span>{t3PromoteNotice.message || t3PromoteNotice.error}</span>
                        {t3PromoteNotice.artifact_id && (
                          <button
                            type="button"
                            onClick={() => jumpToCoreArtifact(t3PromoteNotice.artifact_id!)}
                            className="inline-flex items-center gap-1 rounded-[7px] bg-[#146C3B] px-3 py-1 text-[12px] font-medium text-white"
                          >
                            前往核心馆藏查看
                            <ArrowRight className="h-3 w-3" />
                          </button>
                        )}
                      </div>
                    )}

                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                      <div className="rounded-[10px] border border-[#EFEFF4] bg-[#FBFBFD] p-3.5">
                        <div className="text-[12px] font-medium text-[#6E6E73]">尺寸 / 规格</div>
                        <div className="mt-1 text-[13.5px] text-[#1D1D1F]">
                          {t3Detail.record.visual_spec.dimensions || "未标注"}
                        </div>
                      </div>
                      <div className="rounded-[10px] border border-[#EFEFF4] bg-[#FBFBFD] p-3.5">
                        <div className="text-[12px] font-medium text-[#6E6E73]">材质与工艺</div>
                        <div className="mt-1 text-[13.5px] text-[#1D1D1F]">
                          {t3Detail.record.visual_spec.material_and_craft || "未标注"}
                        </div>
                      </div>
                    </div>

                    <div>
                      <div className="text-[13px] font-semibold text-[#48484A] mb-1.5">公开馆藏编目原文</div>
                      <div className="space-y-2">
                        {(t3Detail.record.source_passages || []).map((p) => (
                          <div
                            key={p.passage_id}
                            className="rounded-[10px] border border-[#EFEFF4] bg-[#FBFBFD] p-3.5 text-[13.5px] leading-relaxed text-[#2C2C2E] whitespace-pre-wrap"
                          >
                            {p.content}
                          </div>
                        ))}
                      </div>
                    </div>

                    {t3Detail.record.metadata.sources?.length > 0 && (
                      <div className="border-t border-[#EFEFF4] pt-3">
                        <div className="text-[13px] font-semibold text-[#48484A] mb-2">数据来源</div>
                        <div className="flex flex-wrap gap-2">
                          {t3Detail.record.metadata.sources.map((s) => {
                            const targetUrl = s.resolved_url || s.url || "";
                            const isSearch = s.url_kind === "museum_search";
                            return (
                              <div
                                key={s.source_id}
                                className="inline-flex items-center gap-2 rounded-[8px] border border-[#E5E5EA] bg-[#FBFBFD] px-3 py-1.5 text-[12.5px]"
                              >
                                <code className="font-medium text-[#005BB5]">{s.source_id}</code>
                                <span className="text-[#1D1D1F]">{s.institution_or_author}</span>
                                {targetUrl && (
                                  <a
                                    href={targetUrl}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="inline-flex shrink-0 items-center gap-1 rounded-[6px] bg-[#EBF4FF] px-2 py-0.5 text-[11.5px] font-medium text-[#0060C2] transition hover:bg-[#DCEBFF]"
                                    title={targetUrl}
                                  >
                                    {isSearch ? "权威检索" : "详情页"}
                                    <ExternalLink className="h-3 w-3" />
                                  </a>
                                )}
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    )}
                  </div>
                </Panel>
              )}
            </div>
          </div>
        </div>
      )}

      {/* SUBTAB 3: SINGLE ARTIFACT INGEST */}
      {subTab === "ingest" && (
        <Panel className="animate-view-enter">
          <PanelHeader
            title="单件权威文本结构化入库"
            subtitle="直连 src/kb/batch_ingest.py：自动执行 OOK 防污染守卫 → DeepSeek 结构化抽取 → JSON Schema 校验 → 索引热重载"
          />
          <div className="p-5 space-y-4">
            <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <label className="mb-1.5 block text-[13px] font-medium text-[#2C2C2E]">文物中文标准名称 *</label>
                <input
                  value={formName}
                  onChange={(e) => setFormName(e.target.value)}
                  placeholder="例：汝窑天青釉弦纹樽"
                  className="w-full rounded-[9px] border border-[#D2D2D7] bg-[#FBFBFD] px-3.5 py-2.5 text-[14px] focus:border-[#0071E3] focus:bg-white"
                />
              </div>
              <div>
                <label className="mb-1.5 block text-[13px] font-medium text-[#2C2C2E]">朝代</label>
                <input
                  value={formDynasty}
                  onChange={(e) => setFormDynasty(e.target.value)}
                  placeholder="例：北宋"
                  className="w-full rounded-[9px] border border-[#D2D2D7] bg-[#FBFBFD] px-3.5 py-2.5 text-[14px] focus:border-[#0071E3] focus:bg-white"
                />
              </div>
              <div>
                <label className="mb-1.5 block text-[13px] font-medium text-[#2C2C2E]">品类</label>
                <input
                  value={formCategory}
                  onChange={(e) => setFormCategory(e.target.value)}
                  placeholder="例：陶瓷器"
                  className="w-full rounded-[9px] border border-[#D2D2D7] bg-[#FBFBFD] px-3.5 py-2.5 text-[14px] focus:border-[#0071E3] focus:bg-white"
                />
              </div>
              <div>
                <label className="mb-1.5 block text-[13px] font-medium text-[#2C2C2E]">收藏博物馆</label>
                <input
                  value={formMuseum}
                  onChange={(e) => setFormMuseum(e.target.value)}
                  placeholder="例：故宫博物院"
                  className="w-full rounded-[9px] border border-[#D2D2D7] bg-[#FBFBFD] px-3.5 py-2.5 text-[14px] focus:border-[#0071E3] focus:bg-white"
                />
              </div>
            </div>

            <div>
              <label className="mb-1.5 block text-[13px] font-medium text-[#2C2C2E]">权威来源详情页 URL（可选）</label>
              <input
                value={formUrl}
                onChange={(e) => setFormUrl(e.target.value)}
                placeholder="https://digicol.dpm.org.cn/..."
                className="w-full rounded-[9px] border border-[#D2D2D7] bg-[#FBFBFD] px-3.5 py-2.5 text-[14px] focus:border-[#0071E3] focus:bg-white"
              />
            </div>

            <div>
              <label className="mb-1.5 block text-[13px] font-medium text-[#2C2C2E]">
                博物馆官网 / 考古报告权威原文 *
              </label>
              <textarea
                rows={6}
                value={formText}
                onChange={(e) => setFormText(e.target.value)}
                placeholder="粘贴来自故宫数字文物库、国家博物馆或省级博物馆官网的官方介绍文本（含时代、尺寸、器型纹饰、历史背景）..."
                className="soft-scroll w-full rounded-[9px] border border-[#D2D2D7] bg-[#FBFBFD] px-3.5 py-2.5 text-[14px] leading-relaxed focus:border-[#0071E3] focus:bg-white"
              />
            </div>

            {ingestMessage && (
              <div
                className={`animate-panel-enter flex items-start gap-2.5 rounded-[9px] border px-4 py-3 text-[13.5px] ${
                  ingestMessage.ok
                    ? "border-[#C2E9D1] bg-[#EAF7EF] text-[#146C3B]"
                    : "border-[#F9C6C6] bg-[#FDECEC] text-[#B42318]"
                }`}
              >
                {ingestMessage.ok ? (
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
                ) : (
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                )}
                <span>{ingestMessage.text}</span>
              </div>
            )}

            <div className="flex flex-wrap items-center gap-3">
              <button
                type="button"
                disabled={ingestBusy || !formName.trim() || !formText.trim()}
                onClick={() => handleSingleIngest(true)}
                className="inline-flex items-center gap-1.5 rounded-[9px] border border-[#D2D2D7] bg-white px-4 py-2.5 text-[13.5px] font-medium text-[#1D1D1F] transition hover:bg-[#F5F5F7] active:scale-[0.98] disabled:opacity-50"
              >
                {ingestBusy && <Loader2 className="h-4 w-4 animate-spin" />}
                Dry-Run 校验预览
              </button>
              <button
                type="button"
                disabled={ingestBusy || !formName.trim() || !formText.trim()}
                onClick={() => handleSingleIngest(false)}
                className="inline-flex items-center gap-1.5 rounded-[9px] bg-[#0071E3] px-5 py-2.5 text-[13.5px] font-medium text-white transition hover:bg-[#0060C2] active:scale-[0.98] disabled:opacity-50"
              >
                {ingestBusy ? <Loader2 className="h-4 w-4 animate-spin" /> : <ShieldCheck className="h-4 w-4" />}
                正式入库并重建索引
              </button>
            </div>
          </div>
        </Panel>
      )}

      {/* SUBTAB 4: DYNAMIC BATCH MANIFEST EXPANSION (NO HARDCODED 48) */}
      {subTab === "batch" && (
        <div className="animate-view-enter space-y-4">
          <Panel>
            <PanelHeader
              title={`批量清单扩建流水线（共 ${stagingTotal} 件 · 待入库 ${stagingPending} 件）`}
              subtitle={`清单文件：${overview?.staging_manifest.path || "data/ingest/manifests/"} · 后台执行 python3 -m src.kb.batch_ingest，支持断点续传与 OOK 隔离`}
              action={
                <div className="flex flex-wrap items-center gap-2">
                  <select
                    aria-label="本次入库数量"
                    value={batchLimit}
                    onChange={(e) => setBatchLimit(Number(e.target.value))}
                    disabled={selectedBatchIds.length > 0 || stagingPending === 0}
                    className="rounded-[8px] border border-[#D2D2D7] bg-white px-3 py-2 text-[13px] disabled:opacity-50"
                  >
                    <option value={2}>试跑 2 件</option>
                    <option value={5}>批量 5 件</option>
                    <option value={10}>批量 10 件</option>
                    <option value={0}>全部待入库 ({stagingPending} 件)</option>
                  </select>
                  <select
                    aria-label="并发线程数"
                    value={batchWorkers}
                    onChange={(e) => setBatchWorkers(Number(e.target.value))}
                    disabled={stagingPending === 0}
                    className="rounded-[8px] border border-[#D2D2D7] bg-white px-3 py-2 text-[13px] disabled:opacity-50"
                  >
                    <option value={2}>2 并发</option>
                    <option value={3}>3 并发</option>
                    <option value={4}>4 并发</option>
                  </select>
                  <button
                    type="button"
                    disabled={batchBusy || stagingPending === 0}
                    onClick={() => startBatch(true)}
                    className="rounded-[8px] border border-[#D2D2D7] bg-white px-3.5 py-2 text-[13px] font-medium text-[#1D1D1F] transition hover:bg-[#F5F5F7] active:scale-[0.98] disabled:opacity-50"
                  >
                    Dry-Run
                  </button>
                  <button
                    type="button"
                    disabled={batchBusy || stagingPending === 0}
                    onClick={() => startBatch(false)}
                    className="inline-flex items-center gap-1.5 rounded-[8px] bg-[#0071E3] px-4 py-2 text-[13px] font-medium text-white transition hover:bg-[#0060C2] active:scale-[0.98] disabled:opacity-50"
                  >
                    <Play className="h-3.5 w-3.5" />
                    {selectedBatchIds.length > 0
                      ? `入库已选 (${selectedBatchIds.length})`
                      : batchLimit === 0
                      ? `入库全部待处理 (${stagingPending} 件)`
                      : `启动批量入库 (${Math.min(batchLimit, stagingPending)} 件)`}
                  </button>
                </div>
              }
            />
            <div className="p-4 space-y-4">
              {stagingPending === 0 && (
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-[9px] border border-[#C2E9D1] bg-[#EAF7EF] px-4 py-3 text-[13px] text-[#146C3B]">
                  <span>
                    当前清单中的 {stagingTotal} 件候选文物已全部入库。如需继续扩充核心馆藏，可前往
                    <strong>「Tier-3 扩展资料库」</strong>挑选升级，或使用<strong>「单件权威文本入库」</strong>。
                  </span>
                  <button
                    type="button"
                    onClick={() => setSubTab("tier3")}
                    className="inline-flex items-center gap-1 rounded-[7px] bg-[#146C3B] px-3 py-1.5 text-[12px] font-medium text-white hover:opacity-90"
                  >
                    浏览 Tier-3 资料库
                    <ArrowRight className="h-3.5 w-3.5" />
                  </button>
                </div>
              )}

              {batchTask && <TaskLogCard task={batchTask} onPoll={pollBatchTask} />}

              <div className="overflow-x-auto rounded-[10px] border border-[#E5E5EA]">
                <table className="w-full text-left text-[13.5px]">
                  <thead className="border-b border-[#E5E5EA] bg-[#F5F5F7] text-[#48484A]">
                    <tr>
                      <th className="w-10 px-3.5 py-3">选</th>
                      <th className="px-3.5 py-3 font-medium">文物名称</th>
                      <th className="px-3.5 py-3 font-medium">朝代</th>
                      <th className="px-3.5 py-3 font-medium">品类</th>
                      <th className="px-3.5 py-3 font-medium">收藏机构</th>
                      <th className="px-3.5 py-3 font-medium">状态</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#EFEFF4] bg-white">
                    {staging.map((st) => (
                      <tr key={st.artifact_id} className="transition-colors hover:bg-[#FBFBFD]">
                        <td className="px-3.5 py-2.5">
                          <input
                            type="checkbox"
                            disabled={st.ingested}
                            checked={selectedBatchIds.includes(st.artifact_id)}
                            onChange={() => toggleBatchId(st.artifact_id)}
                            className="h-4 w-4 rounded border-[#D2D2D7]"
                          />
                        </td>
                        <td className="px-3.5 py-2.5">
                          <div className="font-medium text-[#1D1D1F]">{st.name_zh}</div>
                          <code className="text-[12px] text-[#6E6E73]">{st.artifact_id}</code>
                        </td>
                        <td className="px-3.5 py-2.5 text-[#48484A]">{st.dynasty}</td>
                        <td className="px-3.5 py-2.5">
                          <Badge tone="neutral">{st.category}</Badge>
                        </td>
                        <td className="px-3.5 py-2.5 text-[#48484A]">{st.collection_museum}</td>
                        <td className="px-3.5 py-2.5">
                          <Badge tone={st.ingested ? "green" : "amber"}>
                            {st.ingested ? "已入库" : "待入库"}
                          </Badge>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </Panel>
        </div>
      )}
    </div>
  );
}
