import React, { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Database,
  ExternalLink,
  FilePlus2,
  Layers,
  Loader2,
  Play,
  RefreshCw,
  Search,
  ShieldCheck,
} from "lucide-react";
import { api } from "../api";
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
  StagingItem,
} from "../types";

type SubTab = "browse" | "ingest" | "batch";

export function KnowledgeBaseView({
  overview,
  prefillIngestName,
  onClearPrefill,
  onKbMutated,
}: {
  overview: OverviewData | null;
  prefillIngestName: string;
  onClearPrefill: () => void;
  onKbMutated: () => void;
}) {
  const [subTab, setSubTab] = useState<SubTab>("browse");
  const [items, setItems] = useState<ArtifactSummary[]>([]);
  const [listLoading, setListLoading] = useState(false);
  const [searchQ, setSearchQ] = useState("");
  const [dynastyFilter, setDynastyFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<ArtifactDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [rebuilding, setRebuilding] = useState(false);

  // Single ingest form state
  const [formName, setFormName] = useState("");
  const [formDynasty, setFormDynasty] = useState("");
  const [formCategory, setFormCategory] = useState("");
  const [formMuseum, setFormMuseum] = useState("");
  const [formUrl, setFormUrl] = useState("");
  const [formText, setFormText] = useState("");
  const [ingestBusy, setIngestBusy] = useState(false);
  const [ingestMessage, setIngestMessage] = useState<{ ok: boolean; text: string } | null>(null);

  // Batch staging state
  const [staging, setStaging] = useState<StagingItem[]>([]);
  const [selectedBatchIds, setSelectedBatchIds] = useState<string[]>([]);
  const [batchLimit, setBatchLimit] = useState(5);
  const [batchWorkers, setBatchWorkers] = useState(3);
  const [batchTask, setBatchTask] = useState<BackgroundTask | null>(null);
  const [batchBusy, setBatchBusy] = useState(false);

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
      });
      setItems(res.items);
      if (res.items.length > 0 && (!selectedId || !res.items.some((x) => x.artifact_id === selectedId))) {
        setSelectedId(res.items[0].artifact_id);
      }
    } finally {
      setListLoading(false);
    }
  }, [searchQ, dynastyFilter, categoryFilter, selectedId]);

  useEffect(() => {
    loadList();
  }, [loadList]);

  useEffect(() => {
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
    } finally {
      setBatchBusy(false);
    }
  };

  const toggleBatchId = (id: string) => {
    setSelectedBatchIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  return (
    <div className="space-y-5">
      {/* KPI row */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
        <MetricTile
          label="核心文物档案"
          value={overview?.num_artifacts ?? 0}
          hint={`Gold ${overview?.tiers.gold ?? 0} · Silver ${overview?.tiers.silver ?? 0}`}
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
          label="待扩建 Tier-2 候选"
          value={overview?.staging_manifest.pending ?? 0}
          hint={`OOK 隔离保护 ${overview?.ook_holdout_count ?? 8} 件`}
          tone="amber"
        />
      </div>

      {/* Sub-navigation bar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex rounded-[9px] border border-[#E5E5EA] bg-[#EBEBF0]/70 p-1">
          {[
            { id: "browse" as SubTab, label: "馆藏与轻图谱浏览", icon: Database },
            { id: "ingest" as SubTab, label: "单件权威文本入库", icon: FilePlus2 },
            {
              id: "batch" as SubTab,
              label: `Tier-2 批量扩建 (${overview?.staging_manifest.pending ?? 48})`,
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
                className={`inline-flex items-center gap-1.5 rounded-[7px] px-3.5 py-1.5 text-[12px] font-medium transition ${
                  active
                    ? "bg-white text-[#1D1D1F] shadow-[0_1px_2px_rgba(0,0,0,0.06)]"
                    : "text-[#515154] hover:text-[#1D1D1F]"
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {tab.label}
              </button>
            );
          })}
        </div>

        <button
          type="button"
          onClick={handleRebuildIndex}
          disabled={rebuilding}
          className="inline-flex items-center gap-1.5 rounded-[8px] border border-[#D2D2D7] bg-white px-3 py-1.5 text-[12px] font-medium text-[#1D1D1F] hover:bg-[#F5F5F7] disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${rebuilding ? "animate-spin" : ""}`} />
          重建混合检索与图谱索引
        </button>
      </div>

      {/* SUBTAB 1: BROWSE & KG */}
      {subTab === "browse" && (
        <div className="grid grid-cols-1 gap-5 xl:grid-cols-12">
          {/* Left filterable list */}
          <Panel className="xl:col-span-5 flex flex-col">
            <div className="border-b border-[#EFEFF4] p-3.5 space-y-2.5">
              <div className="relative">
                <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#86868B]" />
                <input
                  type="text"
                  value={searchQ}
                  onChange={(e) => setSearchQ(e.target.value)}
                  placeholder="搜索文物名称、ID、博物馆或别名..."
                  className="w-full rounded-[7px] border border-[#D2D2D7] bg-[#FBFBFD] py-1.5 pl-8 pr-3 text-[12px] text-[#1D1D1F] focus:border-[#0071E3] focus:bg-white"
                />
              </div>
              <div className="grid grid-cols-2 gap-2">
                <select
                  aria-label="按朝代筛选"
                  value={dynastyFilter}
                  onChange={(e) => setDynastyFilter(e.target.value)}
                  className="rounded-[7px] border border-[#D2D2D7] bg-white px-2.5 py-1.5 text-[12px] text-[#1D1D1F]"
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
                  className="rounded-[7px] border border-[#D2D2D7] bg-white px-2.5 py-1.5 text-[12px] text-[#1D1D1F]"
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

            <div className="max-h-[680px] overflow-y-auto divide-y divide-[#EFEFF4]">
              {listLoading && (
                <div className="flex items-center justify-center py-10 text-[12px] text-[#86868B]">
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  加载馆藏列表...
                </div>
              )}
              {!listLoading && items.length === 0 && (
                <div className="py-10 text-center text-[12px] text-[#86868B]">无匹配文物记录</div>
              )}
              {items.map((item) => {
                const selected = item.artifact_id === selectedId;
                return (
                  <button
                    key={item.artifact_id}
                    type="button"
                    onClick={() => setSelectedId(item.artifact_id)}
                    className={`flex w-full items-start justify-between gap-3 px-4 py-3 text-left transition ${
                      selected ? "bg-[#EBF4FF]/70" : "hover:bg-[#FBFBFD]"
                    }`}
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5">
                        <span className="truncate text-[13px] font-semibold text-[#1D1D1F]">
                          {item.name_zh}
                        </span>
                        <Badge tone={item.kb_tier === "gold" ? "green" : "neutral"}>
                          {item.kb_tier.toUpperCase()}
                        </Badge>
                      </div>
                      <div className="mt-0.5 truncate text-[11px] text-[#6E6E73]">
                        {item.dynasty_norm} · {item.category_norm} · {item.collection_museum}
                      </div>
                      <div className="mt-1 flex items-center gap-2 text-[10.5px] text-[#86868B] tabular-nums">
                        <span>{item.passages_count} 证据</span>
                        <span>·</span>
                        <span>{item.shots_count} 分镜</span>
                        <span>·</span>
                        <span>{item.kg_triples_count} 三元组</span>
                        {item.has_local_reference && (
                          <Badge tone="blue" className="text-[10px]">
                            真品图
                          </Badge>
                        )}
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
              <Panel className="p-10 flex items-center justify-center text-[13px] text-[#6E6E73]">
                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                正在加载文物档案与轻量知识图谱...
              </Panel>
            )}

            {!detailLoading && !detail && (
              <EmptyState
                icon={<Database className="h-5 w-5" />}
                title="选择左侧文物查看完整结构化档案"
                description="支持检视外观视觉约束、防穿帮禁忌、轻量知识图谱三元组、真品参考图及权威馆藏来源。"
              />
            )}

            {!detailLoading && detail && (
              <>
                <Panel>
                  <PanelHeader
                    title={detail.name_zh}
                    subtitle={`${detail.name_en} · ${detail.record.metadata.date_range} · ${detail.collection_museum}`}
                    action={
                      <div className="flex items-center gap-1.5">
                        <Badge tone={detail.kb_tier === "gold" ? "green" : "blue"}>
                          {detail.kb_tier.toUpperCase()}
                        </Badge>
                        <Badge tone="neutral">{detail.dynasty_norm}</Badge>
                        <Badge tone="neutral">{detail.category_norm}</Badge>
                      </div>
                    }
                  />
                  <div className="p-5 space-y-4 text-[12.5px]">
                    {detail.reference_image_urls.length > 0 && (
                      <div>
                        <div className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-[#86868B]">
                          真品参考图（用于 CausVid 首尾帧重锚）
                        </div>
                        <div className="flex flex-wrap gap-2.5">
                          {detail.reference_image_urls.map((u) => (
                            <a key={u} href={u} target="_blank" rel="noreferrer">
                              <img
                                src={u}
                                alt={detail.name_zh}
                                className="h-24 w-24 rounded-[8px] border border-[#D2D2D7] object-cover hover:opacity-90"
                              />
                            </a>
                          ))}
                        </div>
                      </div>
                    )}

                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                      <div className="rounded-[8px] border border-[#EFEFF4] bg-[#FBFBFD] p-3">
                        <div className="text-[11px] font-medium text-[#86868B]">尺寸规格</div>
                        <div className="mt-1 text-[#1D1D1F]">{detail.record.visual_spec.dimensions}</div>
                      </div>
                      <div className="rounded-[8px] border border-[#EFEFF4] bg-[#FBFBFD] p-3">
                        <div className="text-[11px] font-medium text-[#86868B]">出土地点</div>
                        <div className="mt-1 text-[#1D1D1F]">{detail.record.metadata.excavation_site}</div>
                      </div>
                    </div>

                    <div>
                      <div className="text-[11px] font-semibold text-[#6E6E73] mb-1">材质与器型结构</div>
                      <p className="leading-relaxed text-[#3A3A3C]">
                        {detail.record.visual_spec.material_and_craft}；{detail.record.visual_spec.shape_structure}
                      </p>
                    </div>

                    <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                      <div className="rounded-[8px] border border-[#F9C6C6] bg-[#FDECEC]/40 p-3">
                        <div className="text-[11px] font-semibold text-[#B42318] mb-1.5">视觉防错禁忌</div>
                        <ul className="space-y-1 pl-4 list-disc text-[12px] text-[#3A3A3C]">
                          {detail.record.visual_spec.negative_constraints.map((c, i) => (
                            <li key={i}>{c}</li>
                          ))}
                        </ul>
                      </div>
                      <div className="rounded-[8px] border border-[#F8DFB0] bg-[#FEF6E7]/50 p-3">
                        <div className="text-[11px] font-semibold text-[#9A5B00] mb-1.5">时代穿帮红线</div>
                        <ul className="space-y-1 pl-4 list-disc text-[12px] text-[#3A3A3C]">
                          {detail.record.historical_context.anachronism_warnings.map((w, i) => (
                            <li key={i}>{w}</li>
                          ))}
                        </ul>
                      </div>
                    </div>

                    {/* Authoritative sources */}
                    <div className="border-t border-[#EFEFF4] pt-3">
                      <div className="text-[11px] font-semibold text-[#6E6E73] mb-1.5">权威出处溯源</div>
                      <div className="flex flex-wrap gap-2">
                        {detail.record.metadata.sources.map((s) => (
                          <div
                            key={s.source_id}
                            className="inline-flex items-center gap-1.5 rounded-[6px] border border-[#E5E5EA] bg-[#FBFBFD] px-2.5 py-1 text-[11px]"
                          >
                            <code className="text-[#005BB5]">{s.source_id}</code>
                            <span className="text-[#1D1D1F]">{s.institution_or_author}《{s.title}》</span>
                            {s.url && (
                              <a
                                href={s.url}
                                target="_blank"
                                rel="noreferrer"
                                className="text-[#0071E3] hover:underline"
                                title={s.url}
                              >
                                <ExternalLink className="h-3 w-3" />
                              </a>
                            )}
                          </div>
                        ))}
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
              </>
            )}
          </div>
        </div>
      )}

      {/* SUBTAB 2: SINGLE ARTIFACT INGEST */}
      {subTab === "ingest" && (
        <Panel>
          <PanelHeader
            title="单件权威文本结构化入库"
            subtitle="直连 src/kb/batch_ingest.py：自动执行 OOK 防污染守卫 → DeepSeek 结构化抽取 → JSON Schema 校验 → 索引热重载"
          />
          <div className="p-5 space-y-4">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <label className="mb-1 block text-[12px] font-medium text-[#3A3A3C]">文物中文标准名称 *</label>
                <input
                  value={formName}
                  onChange={(e) => setFormName(e.target.value)}
                  placeholder="例：汝窑天青釉弦纹樽"
                  className="w-full rounded-[8px] border border-[#D2D2D7] bg-[#FBFBFD] px-3 py-2 text-[13px] focus:border-[#0071E3] focus:bg-white"
                />
              </div>
              <div>
                <label className="mb-1 block text-[12px] font-medium text-[#3A3A3C]">朝代</label>
                <input
                  value={formDynasty}
                  onChange={(e) => setFormDynasty(e.target.value)}
                  placeholder="例：北宋"
                  className="w-full rounded-[8px] border border-[#D2D2D7] bg-[#FBFBFD] px-3 py-2 text-[13px] focus:border-[#0071E3] focus:bg-white"
                />
              </div>
              <div>
                <label className="mb-1 block text-[12px] font-medium text-[#3A3A3C]">品类</label>
                <input
                  value={formCategory}
                  onChange={(e) => setFormCategory(e.target.value)}
                  placeholder="例：陶瓷器"
                  className="w-full rounded-[8px] border border-[#D2D2D7] bg-[#FBFBFD] px-3 py-2 text-[13px] focus:border-[#0071E3] focus:bg-white"
                />
              </div>
              <div>
                <label className="mb-1 block text-[12px] font-medium text-[#3A3A3C]">收藏博物馆</label>
                <input
                  value={formMuseum}
                  onChange={(e) => setFormMuseum(e.target.value)}
                  placeholder="例：故宫博物院"
                  className="w-full rounded-[8px] border border-[#D2D2D7] bg-[#FBFBFD] px-3 py-2 text-[13px] focus:border-[#0071E3] focus:bg-white"
                />
              </div>
            </div>

            <div>
              <label className="mb-1 block text-[12px] font-medium text-[#3A3A3C]">权威来源详情页 URL（可选）</label>
              <input
                value={formUrl}
                onChange={(e) => setFormUrl(e.target.value)}
                placeholder="https://digicol.dpm.org.cn/..."
                className="w-full rounded-[8px] border border-[#D2D2D7] bg-[#FBFBFD] px-3 py-2 text-[13px] focus:border-[#0071E3] focus:bg-white"
              />
            </div>

            <div>
              <label className="mb-1 block text-[12px] font-medium text-[#3A3A3C]">
                博物馆官网 / 考古报告权威原文 *
              </label>
              <textarea
                rows={5}
                value={formText}
                onChange={(e) => setFormText(e.target.value)}
                placeholder="粘贴来自故宫数字文物库、国家博物馆或省级博物馆官网的官方介绍文本（含时代、尺寸、器型纹饰、历史背景）..."
                className="w-full rounded-[8px] border border-[#D2D2D7] bg-[#FBFBFD] px-3 py-2 text-[13px] leading-relaxed focus:border-[#0071E3] focus:bg-white"
              />
            </div>

            {ingestMessage && (
              <div
                className={`flex items-start gap-2 rounded-[8px] border px-4 py-3 text-[12.5px] ${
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

            <div className="flex flex-wrap items-center gap-2.5">
              <button
                type="button"
                disabled={ingestBusy || !formName.trim() || !formText.trim()}
                onClick={() => handleSingleIngest(true)}
                className="inline-flex items-center gap-1.5 rounded-[8px] border border-[#D2D2D7] bg-white px-4 py-2 text-[12.5px] font-medium text-[#1D1D1F] hover:bg-[#F5F5F7] disabled:opacity-50"
              >
                {ingestBusy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                Dry-Run 校验预览
              </button>
              <button
                type="button"
                disabled={ingestBusy || !formName.trim() || !formText.trim()}
                onClick={() => handleSingleIngest(false)}
                className="inline-flex items-center gap-1.5 rounded-[8px] bg-[#0071E3] px-4 py-2 text-[12.5px] font-medium text-white hover:bg-[#0060C2] disabled:opacity-50"
              >
                {ingestBusy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <ShieldCheck className="h-4 w-4" />}
                正式入库并重建索引
              </button>
            </div>
          </div>
        </Panel>
      )}

      {/* SUBTAB 3: TIER-2 48-ARTIFACT BATCH EXPANSION */}
      {subTab === "batch" && (
        <div className="space-y-4">
          <Panel>
            <PanelHeader
              title="Tier-2 48 件精选国宝批量扩建流水线"
              subtitle="后台直接执行 python3 -m src.kb.batch_ingest，支持断点续传、并发抽取、OOK 隔离保护与实时日志回传"
              action={
                <div className="flex flex-wrap items-center gap-2">
                  <select
                    aria-label="本次入库数量"
                    value={batchLimit}
                    onChange={(e) => setBatchLimit(Number(e.target.value))}
                    disabled={selectedBatchIds.length > 0}
                    className="rounded-[7px] border border-[#D2D2D7] bg-white px-2.5 py-1.5 text-[12px]"
                  >
                    <option value={2}>试跑 2 件</option>
                    <option value={5}>批量 5 件</option>
                    <option value={10}>批量 10 件</option>
                    <option value={48}>全部 48 件</option>
                  </select>
                  <select
                    aria-label="并发线程数"
                    value={batchWorkers}
                    onChange={(e) => setBatchWorkers(Number(e.target.value))}
                    className="rounded-[7px] border border-[#D2D2D7] bg-white px-2.5 py-1.5 text-[12px]"
                  >
                    <option value={2}>2 并发</option>
                    <option value={3}>3 并发</option>
                    <option value={4}>4 并发</option>
                  </select>
                  <button
                    type="button"
                    disabled={batchBusy}
                    onClick={() => startBatch(true)}
                    className="rounded-[7px] border border-[#D2D2D7] bg-white px-3 py-1.5 text-[12px] font-medium text-[#1D1D1F] hover:bg-[#F5F5F7]"
                  >
                    Dry-Run
                  </button>
                  <button
                    type="button"
                    disabled={batchBusy}
                    onClick={() => startBatch(false)}
                    className="inline-flex items-center gap-1.5 rounded-[7px] bg-[#0071E3] px-3.5 py-1.5 text-[12px] font-medium text-white hover:bg-[#0060C2]"
                  >
                    <Play className="h-3.5 w-3.5" />
                    {selectedBatchIds.length > 0
                      ? `入库已选 (${selectedBatchIds.length})`
                      : `启动批量入库 (${batchLimit} 件)`}
                  </button>
                </div>
              }
            />
            <div className="p-4 space-y-4">
              {batchTask && <TaskLogCard task={batchTask} onPoll={pollBatchTask} />}

              <div className="overflow-x-auto rounded-[8px] border border-[#E5E5EA]">
                <table className="w-full text-left text-[12px]">
                  <thead className="border-b border-[#E5E5EA] bg-[#F5F5F7] text-[#515154]">
                    <tr>
                      <th className="w-10 px-3 py-2.5">选</th>
                      <th className="px-3 py-2.5 font-medium">文物名称</th>
                      <th className="px-3 py-2.5 font-medium">朝代</th>
                      <th className="px-3 py-2.5 font-medium">品类</th>
                      <th className="px-3 py-2.5 font-medium">收藏机构</th>
                      <th className="px-3 py-2.5 font-medium">状态</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#EFEFF4] bg-white">
                    {staging.map((st) => (
                      <tr key={st.artifact_id} className="hover:bg-[#FBFBFD]">
                        <td className="px-3 py-2">
                          <input
                            type="checkbox"
                            disabled={st.ingested}
                            checked={selectedBatchIds.includes(st.artifact_id)}
                            onChange={() => toggleBatchId(st.artifact_id)}
                            className="h-3.5 w-3.5 rounded border-[#D2D2D7]"
                          />
                        </td>
                        <td className="px-3 py-2">
                          <div className="font-medium text-[#1D1D1F]">{st.name_zh}</div>
                          <code className="text-[10.5px] text-[#86868B]">{st.artifact_id}</code>
                        </td>
                        <td className="px-3 py-2 text-[#515154]">{st.dynasty}</td>
                        <td className="px-3 py-2">
                          <Badge tone="neutral">{st.category}</Badge>
                        </td>
                        <td className="px-3 py-2 text-[#515154]">{st.collection_museum}</td>
                        <td className="px-3 py-2">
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
