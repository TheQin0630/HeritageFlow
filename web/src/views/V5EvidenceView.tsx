import React, { useCallback, useEffect, useState } from "react";
import { Database, ExternalLink, Film, Headphones, Image as ImageIcon, RefreshCw } from "lucide-react";
import { api } from "../api";
import { Badge } from "../components/UiPrimitives";
import { CatalogGraphView } from "../components/CatalogGraphView";
import type { ArtifactSummary } from "../types";

const REGION_NAMES: Record<string, string> = {
  archer_back_full: "跪射俑背面",
  archer_armor_pigment_shoe_crop: "甲带、彩绘与鞋底",
  archer_face_bun_crop: "面部与发髻",
  ewer_full_clean: "银壶全貌",
  ewer_belly_dancing_horse_crop: "壶腹舞马衔杯纹",
  camel_full_clean: "骆驼俑全貌",
  camel_musicians_platform_crop: "驼背乐舞平台",
  bells_panorama_three_tier_rack: "三层八组 65 件编钟全貌",
  bells_single_yongzhong_overview: "单件下层合瓦形甬钟",
  bells_zhenggu_strike_zone: "正鼓部（正面敲击区）",
  bells_cegu_strike_zone: "侧鼓部（侧面敲击区与错金铭文）",
  bells_warrior_pillar_and_beam: "青铜武士立柱与彩绘横梁",
  han_s1_listening_full: "第一段 · 听乐全段",
  han_s1_pipa_player_crop: "第一段 · 琵琶女与听众",
  han_s2_dancing_full: "第二段 · 观舞全段",
  han_s2_han_drumming_crop: "第二段 · 韩熙载击羯鼓",
  han_s2_wangwushan_dance_crop: "第二段 · 王屋山六幺舞",
  han_s3_resting_full: "第三段 · 暂歇全段",
  han_s4_flutes_full: "第四段 · 清吹全段",
  han_s4_five_musicians_crop: "第四段 · 五乐伎合奏",
  han_s5_farewell_full: "第五段 · 散宴全段",
};

const ROLE_LABELS: Record<string, string> = {
  bgm: "传统配乐 BGM",
  timbre_sample: "器乐音色样本",
  narration: "合成旁白",
  expert_speech: "真人专家/馆展讲解语音",
  museum_documentary: "馆展/考古实拍视频",
  expert_talk: "考古学者讲解视频",
  artifact_footage: "文物实拍视频",
  artifact_audio_visual_guide: "真品图解说导览视频",
  local_academic_video: "本机科研专用视频",
  audition_reference: "试听参考",
  two_tone_comparison: "双音对比",
};

function formatDuration(sec?: number | null): string {
  if (sec == null || Number.isNaN(sec)) return "无本地音频";
  if (sec < 60) return `${sec.toFixed(1)}s`;
  const m = Math.floor(sec / 60);
  const s = Math.round(sec % 60);
  return `${m}:${String(s).padStart(2, "0")}`;
}

export const V5EvidenceView: React.FC = () => {
  const [data, setData] = useState<Record<string, any> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [catalog, setCatalog] = useState<ArtifactSummary[]>([]);
  const [trail, setTrail] = useState(["warring_states_zenghouyi_bells"]);
  const [tab, setTab] = useState<"关系探索" | "区域图像" | "视听资料库">("关系探索");
  const [audioFilter, setAudioFilter] = useState<"all" | "expert_speech" | "bgm" | "timbre_sample" | "narration" | "reference">("all");
  const [regionQuery, setRegionQuery] = useState("");
  const [mediaQuery, setMediaQuery] = useState("");
  const current = catalog.find(item => item.artifact_id === trail[trail.length - 1]) ?? catalog[0];

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [res, list] = await Promise.all([api.getV5Overview(), api.listArtifacts()]);
      setCatalog(list.items);
      setData(res);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "加载图谱失败");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  if (loading && !data) {
    return (
      <div className="rounded-[14px] border border-[#D2D2D7] bg-white p-8 text-center text-[13.5px] text-[#6E6E73]">
        正在加载文物图谱与多模态证据…
      </div>
    );
  }

  if (error) {
    return (
      <div className="rounded-[14px] border border-[#F9C6C6] bg-[#FDECEC] p-5 text-[13.5px] text-[#B42318]">
        图谱加载失败
        <button className="ml-3 underline" onClick={load}>重新加载</button>
      </div>
    );
  }

  const neo4j = data?.neo4j || {};
  const counts = neo4j.counts || {};
  const artifactLabels: Record<string, string> = data?.artifact_labels || {};
  const registries: Array<{ artifact_id: string; regions: Array<Record<string, any>> }> = data?.region_registries || [];
  const audioAssets: Array<Record<string, any>> = data?.audio_assets || [];
  const audioReferences: Array<Record<string, any>> = data?.audio_reference_records || [];
  const videoAssets: Array<Record<string, any>> = data?.video_assets || [];
  const videoReferences: Array<Record<string, any>> = data?.video_reference_records || [];

  const rq = regionQuery.trim().toLowerCase();
  const visibleRegistries = rq
    ? registries.filter(reg => {
        const label = (artifactLabels[reg.artifact_id] || "").toLowerCase();
        return label.includes(rq) || reg.artifact_id.toLowerCase().includes(rq);
      })
    : registries;

  const mq = mediaQuery.trim().toLowerCase();
  const matchMediaQuery = (item: Record<string, any>) => {
    if (!mq) return true;
    const boundIds: string[] = [
      ...(item.artifact_id ? [item.artifact_id] : []),
      ...(Array.isArray(item.suitable_artifacts) ? item.suitable_artifacts : []),
    ];
    const hay = [
      item.title || "",
      item.audio_id || "",
      item.video_id || "",
      item.text_zh || "",
      ...boundIds.map(id => `${id} ${artifactLabels[id] || ""}`),
    ]
      .join(" ")
      .toLowerCase();
    return hay.includes(mq);
  };

  const visibleVideos = videoAssets.filter(matchMediaQuery);
  const visibleVideoRefs = videoReferences.filter(matchMediaQuery);
  const visiblePlayableAudio =
    audioFilter === "reference"
      ? []
      : audioAssets.filter(item => (audioFilter === "all" || item.role === audioFilter) && matchMediaQuery(item));
  const visibleReferenceAudio =
    audioFilter === "all" || audioFilter === "reference" ? audioReferences.filter(matchMediaQuery) : [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-3">
        <div className="flex rounded-xl border border-slate-200 bg-white p-1">
          {(["关系探索", "区域图像", "视听资料库"] as const).map(name => (
            <button
              key={name}
              aria-pressed={tab === name}
              onClick={() => setTab(name)}
              className={`rounded-lg px-3 py-2 text-sm font-medium ${
                tab === name ? "bg-blue-600 text-white" : "text-slate-600 hover:bg-slate-100"
              }`}
            >
              {name}
            </button>
          ))}
        </div>
        <div className="ml-auto flex items-center gap-3">
          <Badge tone={neo4j.connected ? "green" : "red"}>{neo4j.connected ? "Neo4j 在线" : "Neo4j 未连接"}</Badge>
          <button disabled={loading} onClick={load} className="flex items-center gap-1 text-sm text-blue-700">
            <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />刷新
          </button>
        </div>
      </div>

      {tab === "关系探索" && (
        <>
          <section className="space-y-4 rounded-[14px] border border-[#D2D2D7] bg-white p-5">
            <div className="flex flex-wrap items-center gap-3">
              <label htmlFor="graph-center" className="text-sm font-semibold">中心文物</label>
              <select
                id="graph-center"
                value={current?.artifact_id}
                disabled={!catalog.length}
                onChange={event => setTrail([...trail, event.target.value])}
                className="max-w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm"
              >
                {catalog.map(item => (
                  <option key={item.artifact_id} value={item.artifact_id}>
                    {item.name_zh}
                  </option>
                ))}
              </select>
              {trail.length > 1 && (
                <button className="text-sm text-blue-700" onClick={() => setTrail(trail.slice(0, -1))}>
                  返回上一件
                </button>
              )}
              <span className="ml-auto text-xs text-slate-500">
                {current?.dynasty} · {current?.collection_museum}
              </span>
            </div>
            {current && !loading && neo4j.connected && (
              <CatalogGraphView
                key={current.artifact_id}
                detail={current}
                expanded
                onSelect={id => setTrail([...trail, id])}
              />
            )}
            {!current && <p>暂无可浏览的文物档案</p>}
          </section>

          <section className="rounded-[14px] border border-[#D2D2D7] bg-white p-5 space-y-4">
            <div className="flex items-center gap-2 text-[15px] font-semibold text-[#1D1D1F]">
              <Database className="h-4 w-4 text-[#0071E3]" />
              <span>Neo4j 全量多模态图谱统计</span>
            </div>

            {neo4j.connected ? (
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-5">
                {[
                  ["文物", counts.artifacts],
                  ["朝代与时期", counts.dynasties],
                  ["馆藏机构", counts.museums],
                  ["部位", counts.parts],
                  ["纹饰特征", counts.motifs],
                  ["权威事实", counts.claims],
                  ["标注区域", counts.regions],
                  ["真品原图", counts.visual_assets],
                  ["视频资料", counts.video_assets],
                  ["音频资产", counts.audio_assets],
                  ["文献来源", counts.sources],
                ].map(([label, val]) => (
                  <div key={String(label)} className="rounded-[10px] border border-[#E5E5EA] bg-[#FAFAFC] px-3 py-2.5">
                    <div className="text-[11.5px] text-[#6E6E73]">{label}</div>
                    <div className="mt-1 font-mono text-[20px] font-semibold text-[#1D1D1F]">{val ?? 0}</div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="rounded-[10px] border border-[#F9C6C6] bg-[#FDECEC] p-3 text-[13px] text-[#B42318]">
                无法读取关系图，请启动 Neo4j 后刷新。区域图像与音频库仍可查看。
              </div>
            )}

            {visibleVideoRefs.length > 0 && (
              <div className="space-y-2.5 pt-2 border-t border-slate-100">
                <div className="text-[13px] font-semibold text-[#1D1D1F]">
                  大陆官方视频与馆藏参考入口（版权受限 · 点击外链观看）
                </div>
                <div className="grid gap-3 md:grid-cols-2">
                  {visibleVideoRefs.map(item => (
                    <div
                      key={item.video_id}
                      className="rounded-[12px] border border-blue-100 bg-blue-50/40 p-3.5 space-y-1.5"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="text-[13px] font-semibold text-[#1D1D1F]">{item.title}</div>
                        <Badge tone="neutral">{item.status_label_zh || "官方参考"}</Badge>
                      </div>
                      <div className="text-[11.5px] text-[#424245]">{item.historical_boundary_note}</div>
                      <div className="flex flex-wrap items-center gap-2 pt-1 text-[11.5px]">
                        {item.artifact_id && (
                          <button
                            onClick={() => {
                              setTrail([...trail, item.artifact_id]);
                              setTab("关系探索");
                            }}
                            className="rounded-md border border-blue-200 bg-white px-2 py-0.5 text-[11px] text-blue-700 hover:bg-blue-50"
                          >
                            {artifactLabels[item.artifact_id] || item.artifact_id}
                          </button>
                        )}
                        {item.source_url && (
                          <a
                            href={item.source_url}
                            target="_blank"
                            rel="noreferrer"
                            className="ml-auto inline-flex items-center gap-1 text-blue-700 hover:underline"
                          >
                            官方页 <ExternalLink className="h-3 w-3" />
                          </a>
                        )}
                        {item.cctv_search_url && (
                          <a
                            href={item.cctv_search_url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 text-blue-700 hover:underline"
                          >
                            央视专题 <ExternalLink className="h-3 w-3" />
                          </a>
                        )}
                        {item.bilibili_search_url && (
                          <a
                            href={item.bilibili_search_url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 text-blue-700 hover:underline"
                          >
                            B站讲解 <ExternalLink className="h-3 w-3" />
                          </a>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </section>
        </>
      )}

      {tab === "区域图像" && (
        <section className="rounded-[14px] border border-[#D2D2D7] bg-white p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2 text-[15px] font-semibold text-[#1D1D1F]">
              <ImageIcon className="h-4 w-4 text-[#0071E3]" />
              <span>区域参考图库 · {visibleRegistries.length}/{registries.length} 件文物</span>
            </div>
            <input
              type="search"
              value={regionQuery}
              onChange={e => setRegionQuery(e.target.value)}
              placeholder="按文物名称筛选（如：曾侯乙、银壶、何尊…）"
              className="w-64 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs focus:border-blue-500 focus:bg-white focus:outline-none"
            />
          </div>
          <div className="space-y-5">
            {visibleRegistries.map(reg => (
              <div key={reg.artifact_id} className="space-y-2.5">
                <div className="text-[13.5px] font-semibold text-[#1D1D1F]">
                  {artifactLabels[reg.artifact_id] || reg.artifact_id}{" "}
                  <button
                    className="ml-2 text-xs font-normal text-blue-700 hover:underline"
                    onClick={() => {
                      setTrail([...trail, reg.artifact_id]);
                      setTab("关系探索");
                    }}
                  >
                    查看关系图
                  </button>
                </div>
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                  {reg.regions.map(r => (
                    <div key={r.region_id} className="overflow-hidden rounded-[10px] border border-[#E5E5EA] bg-[#FAFAFC]">
                      {r.image_url ? (
                        <img
                          src={r.image_url}
                          alt={REGION_NAMES[r.region_id] ?? r.region_id}
                          className="h-44 w-full bg-[#1B1916] object-contain"
                        />
                      ) : (
                        <div className="flex h-44 items-center justify-center bg-[#F5F5F7] text-[12px] text-[#86868B]">
                          尚未生成派生裁剪图
                        </div>
                      )}
                      <div className="p-3 space-y-1">
                        <div className="flex items-center justify-between gap-2">
                          <code className="font-mono text-[12px] font-semibold text-[#1D1D1F]">
                            {REGION_NAMES[r.region_id] ?? r.region_id}
                          </code>
                          <Badge tone="neutral">{r.view_type === "full_artifact" ? "全貌" : "局部特写"}</Badge>
                        </div>
                        <div className="text-[11.5px] text-[#6E6E73]">{r.notes}</div>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {tab === "视听资料库" && (
        <div className="space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-[14px] border border-[#D2D2D7] bg-white px-5 py-3">
            <span className="text-[13px] font-medium text-[#1D1D1F]">
              全量视听检索（{visibleVideos.length} 条视频 · {visiblePlayableAudio.length} 条可播音频 · {visibleReferenceAudio.length} 条边界登记）
            </span>
            <input
              type="search"
              value={mediaQuery}
              onChange={e => setMediaQuery(e.target.value)}
              placeholder="按文物/乐器/关键词筛选（如：编钟、何尊、古琴、云冈…）"
              className="w-72 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs focus:border-blue-500 focus:bg-white focus:outline-none"
            />
          </div>

          <section className="rounded-[14px] border border-[#D2D2D7] bg-white p-5 space-y-4">
            <div className="flex items-center gap-2 text-[15px] font-semibold text-[#1D1D1F]">
              <Film className="h-4 w-4 text-[#0071E3]" />
              <span>文物实拍与讲解视频库 · {visibleVideos.length} 条本地实拍 + {visibleVideoRefs.length} 条大陆官方参考入口</span>
            </div>
            {visibleVideos.length === 0 ? (
              <div className="text-[13px] text-[#6E6E73]">暂无匹配的本地视频资料</div>
            ) : (
              <div className="grid gap-4 md:grid-cols-2">
                {visibleVideos.map(item => (
                  <div
                    key={item.video_id}
                    className="overflow-hidden rounded-[12px] border border-[#E5E5EA] bg-[#FAFAFC] flex flex-col"
                  >
                    {item.video_url ? (
                      <video
                        controls
                        preload="metadata"
                        src={item.video_url}
                        className="h-56 w-full bg-black object-contain"
                      />
                    ) : (
                      <div className="flex h-56 items-center justify-center bg-slate-100 text-xs text-slate-500">
                        视频文件暂不可访问
                      </div>
                    )}
                    <div className="p-4 space-y-2 flex-1 flex flex-col">
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <div className="text-[13.5px] font-semibold text-[#1D1D1F]">{item.title}</div>
                          <div className="mt-0.5 text-[11.5px] text-[#6E6E73]">
                            {ROLE_LABELS[item.role] || item.role} · 时长 <span className="font-mono">{formatDuration(item.duration_sec)}</span> · 许可 {item.license}
                          </div>
                        </div>
                        <Badge
                          tone={
                            item.scope === "local_academic_only"
                              ? "amber"
                              : item.role === "artifact_audio_visual_guide"
                                ? "neutral"
                                : "green"
                          }
                        >
                          {item.scope === "local_academic_only"
                            ? "本机科研专用"
                            : item.role === "artifact_audio_visual_guide"
                              ? "真品图导览"
                              : "实拍视频"}
                        </Badge>
                      </div>
                      {item.historical_boundary_note && (
                        <div className="text-[11.5px] text-[#6E6E73]">说明：{item.historical_boundary_note}</div>
                      )}
                      <div className="flex flex-wrap items-center gap-1.5 pt-1 mt-auto">
                        {item.artifact_id && (
                          <button
                            onClick={() => {
                              setTrail([...trail, item.artifact_id]);
                              setTab("关系探索");
                            }}
                            className="rounded-md border border-blue-200 bg-blue-50 px-2 py-0.5 text-[11px] text-blue-700 hover:bg-blue-100"
                          >
                            {artifactLabels[item.artifact_id] || item.artifact_id}
                          </button>
                        )}
                        {item.source_url && (
                          <a
                            href={item.source_url}
                            target="_blank"
                            rel="noreferrer"
                            className="ml-auto inline-flex items-center gap-1 text-[11.5px] text-blue-700 hover:underline"
                          >
                            Wikimedia 来源 <ExternalLink className="h-3 w-3" />
                          </a>
                        )}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}

            {visibleVideoRefs.length > 0 && (
              <div className="space-y-2.5 pt-2 border-t border-slate-100">
                <div className="text-[13px] font-semibold text-[#1D1D1F]">
                  大陆官方视频与馆藏参考入口（版权受限 · 点击外链观看）
                </div>
                <div className="grid gap-3 md:grid-cols-2">
                  {visibleVideoRefs.map(item => (
                    <div
                      key={item.video_id}
                      className="rounded-[12px] border border-blue-100 bg-blue-50/40 p-3.5 space-y-1.5"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="text-[13px] font-semibold text-[#1D1D1F]">{item.title}</div>
                        <Badge tone="neutral">{item.status_label_zh || "官方参考"}</Badge>
                      </div>
                      <div className="text-[11.5px] text-[#424245]">{item.historical_boundary_note}</div>
                      <div className="flex flex-wrap items-center gap-2 pt-1 text-[11.5px]">
                        {item.artifact_id && (
                          <button
                            onClick={() => {
                              setTrail([...trail, item.artifact_id]);
                              setTab("关系探索");
                            }}
                            className="rounded-md border border-blue-200 bg-white px-2 py-0.5 text-[11px] text-blue-700 hover:bg-blue-50"
                          >
                            {artifactLabels[item.artifact_id] || item.artifact_id}
                          </button>
                        )}
                        {item.source_url && (
                          <a
                            href={item.source_url}
                            target="_blank"
                            rel="noreferrer"
                            className="ml-auto inline-flex items-center gap-1 text-blue-700 hover:underline"
                          >
                            官方页 <ExternalLink className="h-3 w-3" />
                          </a>
                        )}
                        {item.cctv_search_url && (
                          <a
                            href={item.cctv_search_url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 text-blue-700 hover:underline"
                          >
                            央视专题 <ExternalLink className="h-3 w-3" />
                          </a>
                        )}
                        {item.bilibili_search_url && (
                          <a
                            href={item.bilibili_search_url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 text-blue-700 hover:underline"
                          >
                            B站讲解 <ExternalLink className="h-3 w-3" />
                          </a>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </section>

          <section className="rounded-[14px] border border-[#D2D2D7] bg-white p-5 space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2 text-[15px] font-semibold text-[#1D1D1F]">
                <Headphones className="h-4 w-4 text-[#0071E3]" />
                <span>文物音频数据库 · {audioAssets.length} 条本地可播放音频 + {audioReferences.length} 条边界登记</span>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {(
                  [
                    ["all", "全部"],
                    ["expert_speech", "真人讲解语音"],
                    ["bgm", "传统配乐 BGM"],
                    ["timbre_sample", "器乐音色"],
                    ["narration", "合成旁白"],
                    ["reference", "试听参考与待核"],
                  ] as const
                ).map(([key, label]) => (
                <button
                  key={key}
                  onClick={() => setAudioFilter(key)}
                  className={`rounded-lg border px-2.5 py-1 text-xs font-medium ${
                    audioFilter === key
                      ? "border-blue-600 bg-blue-600 text-white"
                      : "border-slate-200 bg-slate-50 text-slate-600 hover:bg-slate-100"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          {visiblePlayableAudio.length > 0 && (
            <div className="grid gap-3 md:grid-cols-2">
              {visiblePlayableAudio.map(item => {
                const boundIds: string[] = [
                  ...(item.artifact_id ? [item.artifact_id] : []),
                  ...(Array.isArray(item.suitable_artifacts) ? item.suitable_artifacts : []),
                ];
                return (
                  <div
                    key={item.audio_id}
                    className="rounded-[12px] border border-[#E5E5EA] bg-[#FAFAFC] p-4 space-y-2.5"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="text-[13.5px] font-semibold text-[#1D1D1F]">
                          {item.title || item.audio_id}
                        </div>
                        <div className="mt-0.5 text-[11.5px] text-[#6E6E73]">
                          {ROLE_LABELS[item.role] || item.role} · 时长 <span className="font-mono">{formatDuration(item.duration_sec)}</span> · 许可 {item.license}
                        </div>
                      </div>
                      <Badge tone="green">可播放</Badge>
                    </div>

                    {item.audio_url ? (
                      <audio controls preload="none" src={item.audio_url} className="h-9 w-full" />
                    ) : (
                      <div className="rounded bg-slate-100 px-2.5 py-1.5 text-xs text-slate-500">音频文件暂不可访问</div>
                    )}

                    {item.text_zh && (
                      <div className="rounded-lg bg-white px-3 py-2 text-[12px] text-[#424245]">
                        旁白文案：{item.text_zh}
                      </div>
                    )}

                    {item.historical_boundary_note && (
                      <div className="text-[11.5px] text-[#6E6E73]">边界说明：{item.historical_boundary_note}</div>
                    )}

                    <div className="flex flex-wrap items-center gap-1.5 pt-1">
                      {boundIds.map(aid => (
                        <button
                          key={aid}
                          onClick={() => {
                            setTrail([...trail, aid]);
                            setTab("关系探索");
                          }}
                          className="rounded-md border border-blue-200 bg-blue-50 px-2 py-0.5 text-[11px] text-blue-700 hover:bg-blue-100"
                        >
                          {artifactLabels[aid] || aid}
                        </button>
                      ))}
                      {(item.source_url || item.source_basis_url) && (
                        <a
                          href={item.source_url || item.source_basis_url}
                          target="_blank"
                          rel="noreferrer"
                          className="ml-auto inline-flex items-center gap-1 text-[11.5px] text-blue-700 hover:underline"
                        >
                          来源 <ExternalLink className="h-3 w-3" />
                        </a>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {visibleReferenceAudio.length > 0 && (
            <div className="space-y-2.5">
              <div className="text-[13px] font-semibold text-[#1D1D1F]">证据边界登记（试听参考 / 音频待核）</div>
              <div className="grid gap-3 md:grid-cols-2">
                {visibleReferenceAudio.map(item => (
                  <div
                    key={item.audio_id}
                    className="rounded-[12px] border border-amber-200 bg-amber-50/50 p-4 space-y-2"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="text-[13.5px] font-semibold text-[#1D1D1F]">{item.title}</div>
                      <Badge tone="amber">{item.status_label_zh || item.audio_status}</Badge>
                    </div>
                    <div className="text-[12px] text-[#424245]">{item.historical_boundary_note}</div>
                    <div className="flex flex-wrap items-center gap-2 pt-1 text-[11.5px] text-[#6E6E73]">
                      {item.artifact_id && (
                        <button
                          onClick={() => {
                            setTrail([...trail, item.artifact_id]);
                            setTab("关系探索");
                          }}
                          className="rounded-md border border-blue-200 bg-white px-2 py-0.5 text-[11px] text-blue-700 hover:bg-blue-50"
                        >
                          {artifactLabels[item.artifact_id] || item.artifact_id}
                        </button>
                      )}
                      <span>许可：{item.license}</span>
                      {item.source_url && (
                        <a
                          href={item.source_url}
                          target="_blank"
                          rel="noreferrer"
                          className="ml-auto inline-flex items-center gap-1 text-blue-700 hover:underline"
                        >
                          原报道试听入口 <ExternalLink className="h-3 w-3" />
                        </a>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>
        </div>
      )}
    </div>
  );
};
