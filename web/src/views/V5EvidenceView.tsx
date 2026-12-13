import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Database, Headphones, Image as ImageIcon, RefreshCw, ShieldCheck } from "lucide-react";
import { api } from "../api";
import { Badge } from "../components/UiPrimitives";
import { CatalogGraphView } from "../components/CatalogGraphView";
import type { ArtifactSummary } from "../types";

const GROUP_NAMES: Record<string, string> = {
  V0_text_only: "仅文本描述",
  V1_full_ref_all: "全程使用全貌图",
  V2_region_bound_ref: "特写镜头使用局部图",
};

const REGION_NAMES: Record<string, string> = {
  archer_back_full: "跪射俑背面",
  archer_armor_pigment_shoe_crop: "甲带、彩绘与鞋底",
  archer_face_bun_crop: "面部与发髻",
  ewer_full_clean: "银壶全貌",
  ewer_belly_dancing_horse_crop: "壶腹舞马衔杯纹",
  camel_full_clean: "骆驼俑全貌",
  camel_musicians_platform_crop: "驼背乐舞平台",
};

const ARTIFACT_LABELS: Record<string, string> = {
  tang_gilt_silver_ewer: "唐代鎏金舞马衔杯纹银壶",
  tang_sancai_camel_musicians: "唐三彩载乐骆驼俑（陕历博 8 人版）",
  qin_kneeling_archer: "秦始皇陵跪射武士俑",
};

export const V5EvidenceView: React.FC = () => {
  const [data, setData] = useState<Record<string, any> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [catalog, setCatalog] = useState<ArtifactSummary[]>([]);
  const [trail, setTrail] = useState(["tang_gilt_silver_ewer"]);
  const [tab, setTab] = useState("关系探索");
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
        正在加载文物与证据…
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
  const plan = neo4j.silver_ewer_plan;
  const registries: Array<{ artifact_id: string; regions: Array<Record<string, any>> }> = data?.region_registries || [];
  const avDemo = data?.av_demo;
  const humanSummary = data?.video_audit?.human_summary;
  const vlmCal = data?.video_audit?.vlm_calibration;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-3">
        <div className="flex rounded-xl border border-slate-200 bg-white p-1">
          {["关系探索", "区域图像", "银壶分镜与核验"].map(name => (
            <button key={name} aria-pressed={tab === name} onClick={() => setTab(name)}
              className={`rounded-lg px-3 py-2 text-sm font-medium ${tab === name ? "bg-blue-600 text-white" : "text-slate-600 hover:bg-slate-100"}`}>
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

      {tab === "关系探索" && <>
        <section className="space-y-4 rounded-[14px] border border-[#D2D2D7] bg-white p-5">
          <div className="flex flex-wrap items-center gap-3">
            <label htmlFor="graph-center" className="text-sm font-semibold">中心文物</label>
            <select id="graph-center" value={current?.artifact_id} disabled={!catalog.length}
              onChange={event => setTrail([...trail, event.target.value])}
              className="max-w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm">
              {catalog.map(item => <option key={item.artifact_id} value={item.artifact_id}>{item.name_zh}</option>)}
            </select>
            {trail.length > 1 && <button className="text-sm text-blue-700" onClick={() => setTrail(trail.slice(0, -1))}>返回上一件</button>}
            <span className="ml-auto text-xs text-slate-500">{current?.dynasty} · {current?.collection_museum}</span>
          </div>
          {current && !loading && neo4j.connected && (
            <CatalogGraphView key={current.artifact_id} detail={current} expanded
              onSelect={id => setTrail([...trail, id])} />
          )}
          {!current && <p>暂无可浏览的文物档案</p>}
        </section>

      <section className="rounded-[14px] border border-[#D2D2D7] bg-white p-5 space-y-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2 text-[15px] font-semibold text-[#1D1D1F]">
            <Database className="h-4 w-4 text-[#0071E3]" />
            <span>图谱节点统计</span>
          </div>

        </div>

        {neo4j.connected ? (
          <>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-5">
              {[
                ["文物", counts.artifacts],
                ["朝代与时期", counts.dynasties],
                ["馆藏机构", counts.museums],
                ["部位", counts.parts],
                ["纹饰", counts.motifs],
                ["事实", counts.claims],
                ["区域", counts.regions],
                ["原图", counts.visual_assets],
                ["音频", counts.audio_assets],
                ["来源", counts.sources],
              ].map(([label, val]) => (
                <div key={String(label)} className="rounded-[10px] border border-[#E5E5EA] bg-[#FAFAFC] px-3 py-2.5">
                  <div className="text-[11.5px] text-[#6E6E73]">{label}</div>
                  <div className="mt-1 font-mono text-[20px] font-semibold text-[#1D1D1F]">{val ?? 0}</div>
                </div>
              ))}
            </div>

          </>
        ) : (
          <div className="rounded-[10px] border border-[#F9C6C6] bg-[#FDECEC] p-3 text-[13px] text-[#B42318]">
            无法读取关系图，请启动 Neo4j 后刷新。区域图像与历史核验仍可查看。
          </div>
        )}
      </section>

      </>}
      {tab === "区域图像" && (
      <section className="rounded-[14px] border border-[#D2D2D7] bg-white p-5 space-y-4">
        <div className="flex items-center gap-2 text-[15px] font-semibold text-[#1D1D1F]">
          <ImageIcon className="h-4 w-4 text-[#0071E3]" />
          <span>区域参考图 · {registries.length} 件文物</span>
        </div>
        <div className="space-y-4">
          {registries.map((reg) => (
            <div key={reg.artifact_id} className="space-y-2">
              <div className="text-[13px] font-semibold text-[#1D1D1F]">
                {ARTIFACT_LABELS[reg.artifact_id] || reg.artifact_id}{" "}
                <button className="ml-2 text-xs font-normal text-blue-700" onClick={() => {
                  setTrail([...trail, reg.artifact_id]);
                  setTab("关系探索");
                }}>查看关系图</button>
              </div>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {reg.regions.map((r) => (
                  <div key={r.region_id} className="overflow-hidden rounded-[10px] border border-[#E5E5EA] bg-[#FAFAFC]">
                    {r.image_url ? (
                      <img src={r.image_url} alt={REGION_NAMES[r.region_id] ?? "文物参考图"} className="h-44 w-full bg-[#2B2C28] object-contain" />
                    ) : (
                      <div className="flex h-44 items-center justify-center bg-[#F5F5F7] text-[12px] text-[#86868B]">
                        尚未生成派生裁剪图
                      </div>
                    )}
                    <div className="p-3 space-y-1">
                      <div className="flex items-center justify-between gap-2">
                        <code className="font-mono text-[12px] font-semibold text-[#1D1D1F]">{REGION_NAMES[r.region_id] ?? "文物参考图"}</code>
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
      {tab === "银壶分镜与核验" && <>
        <section className="rounded-[14px] border border-[#D2D2D7] bg-white p-5">
          {!plan?.shots && <p className="text-sm text-slate-600">暂时无法读取银壶分镜证据。</p>}
            {plan?.shots && (
              <div className="space-y-2.5 pt-2">
                <div className="text-[13px] font-medium text-[#1D1D1F]">
                  银壶三镜头取证
                </div>
                <div className="grid gap-3 md:grid-cols-3">
                  {plan.shots.map((s: Record<string, any>) => (
                    <div key={s.shot_id} className="rounded-[10px] border border-[#E5E5EA] bg-[#FAFAFC] p-3.5 space-y-2">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[13px] font-semibold text-[#1D1D1F]">
                          镜头 {s.shot_id} · {["全貌", "舞马纹特写", "全器回顾"][s.shot_id - 1]}
                        </span>
                        <Badge tone={s.evidence_status === "ready" ? "green" : "amber"}>{s.evidence_status === "ready" ? "已就绪" : "待核验"}</Badge>
                      </div>
                      <div className="text-[12px] text-[#6E6E73]">
                        绑定视觉区域：<code className="rounded bg-white px-1.5 py-0.5 font-mono text-[#0071E3]">{REGION_NAMES[s.target_region_id] ?? "未标注"}</code>
                      </div>
                      <div className="text-[12px] text-[#424245] line-clamp-3">{s.narration_zh}</div>
                      <details className="rounded-[6px] bg-white p-2 font-mono text-[10.5px] text-[#6E6E73] space-y-1 max-h-24 overflow-y-auto">
                        <summary className="cursor-pointer text-xs">查看取证路径</summary>
                        {(s.evidence_bundles?.[0]?.graph_path || []).map((gp: string, idx: number) => (
                          <div key={idx} className="break-all">
                            {gp}
                          </div>
                        ))}
                      </details>
                    </div>
                  ))}
                </div>
              </div>
            )}
        </section>
      {avDemo && (
        <section className="rounded-[14px] border border-[#D2D2D7] bg-white p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-[15px] font-semibold text-[#1D1D1F]">
              <Headphones className="h-4 w-4 text-[#0071E3]" />
              <span>银壶有声样片与旁白时间轴</span>
            </div>
            <Badge tone={avDemo.video_url ? "green" : "amber"}>{avDemo.video_url ? "可播放" : "仅音频"}</Badge>
          </div>
          <div className="grid gap-5 lg:grid-cols-5">
            <div className="lg:col-span-2">
              {avDemo.video_url ? (
                <video
                  controls
                  src={avDemo.video_url}
                  className="w-full rounded-[10px] border border-[#E5E5EA] bg-black"
                />
              ) : (
                <div className="flex h-48 items-center justify-center rounded-[10px] border border-[#E5E5EA] bg-[#F5F5F7] text-[12.5px] text-[#6E6E73]">
                  仅产出混音 WAV，未封装 MP4
                </div>
              )}
              <div className="mt-2 text-[11.5px] text-[#6E6E73]">
                总时长 <span className="font-mono">{avDemo.mixed_audio_duration_sec}s</span> · 旁白为本机 TTS 实测（非馆方原声）· BGM 为现代古琴录音
              </div>
            </div>
            <div className="lg:col-span-3 overflow-x-auto">
              <table className="w-full border-collapse text-left text-[12.5px]">
                <thead>
                  <tr className="border-b border-[#E5E5EA] text-[#6E6E73]">
                    <th className="py-2 pr-3">镜头</th>
                    <th className="py-2 pr-3">视频窗口</th>
                    <th className="py-2 pr-3">实测人声</th>
                    <th className="py-2 pr-3">余量</th>
                    <th className="py-2">旁白文案</th>
                  </tr>
                </thead>
                <tbody>
                  {(avDemo.shots || []).map((s: Record<string, any>) => (
                    <tr key={s.shot_id} className="border-b border-[#F2F2F7]">
                      <td className="py-2 pr-3 font-mono font-medium">镜头 {s.shot_id}</td>
                      <td className="py-2 pr-3 font-mono text-[#6E6E73]">
                        {s.shot_start_sec}s – {s.shot_end_sec}s
                      </td>
                      <td className="py-2 pr-3 font-mono text-[#1D1D1F]">{s.measured_narration_duration_sec}s</td>
                      <td className="py-2 pr-3 font-mono text-[#15803D]">+{s.headroom_margin_sec}s</td>
                      <td className="py-2 text-[#424245]">{s.text_zh}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </section>
      )}


      <section className="rounded-[14px] border border-[#D2D2D7] bg-white p-5 space-y-4">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-[15px] font-semibold text-[#1D1D1F]">
            <ShieldCheck className="h-4 w-4 text-[#0071E3]" />
            <span>银壶生成帧人工核验与模型对照</span>
          </div>
          <Badge tone={vlmCal ? "green" : "amber"}>
            {vlmCal ? `VLM 实测已校准 (${vlmCal.model || "VLM"})` : "VLM 实测待运行"}
          </Badge>
        </div>

        {humanSummary && (
          <div className="grid gap-3 md:grid-cols-3">
            {Object.entries(humanSummary).map(([group, stats]: [string, any]) => (
              <div key={group} className="rounded-[10px] border border-[#E5E5EA] bg-[#FAFAFC] p-3.5 space-y-1.5">
                <div className="font-mono text-[12.5px] font-semibold text-[#1D1D1F]">{GROUP_NAMES[group] ?? "其他实验组"}</div>
                <div className="text-[22px] font-semibold text-[#1D1D1F]">
                  {((stats.strict_pass_rate ?? 0) * 100).toFixed(1)}%{" "}
                  <span className="text-[12px] font-normal text-[#6E6E73]">
                    ({stats.pass_cells}/{stats.total_cells} 严格通过)
                  </span>
                </div>
                <div className="flex gap-3 text-[12px] text-[#6E6E73]">
                  <span>部分通过 {stats.partial_cells}</span>
                  <span>未通过 {stats.fail_cells}</span>
                </div>
              </div>
            ))}
          </div>
        )}

        {vlmCal && (
          <div className="rounded-[10px] border border-[#D1FAE5] bg-[#ECFDF5] p-3.5 text-[12.5px] text-[#065F46] space-y-1">
            <div className="font-semibold flex items-center gap-1.5">
              <CheckCircle2 className="h-4 w-4" />
              <span>
                VLM-vs-Human 真实校准结果（模型：{vlmCal.model}）：精确一致率{" "}
                {((vlmCal.comparison?.agreement_rate ?? 0) * 100).toFixed(1)}%（
                {vlmCal.comparison?.exact_match}/{vlmCal.comparison?.compared_items}），
                误放行（False Pass）{vlmCal.comparison?.false_pass_cases?.length ?? 0} 处，误杀（False Fail）
                {vlmCal.comparison?.false_fail_cases?.length ?? 0} 处。
              </span>
            </div>
            <div className="text-[12px] text-[#047857]">
              本次银壶实验仅使用单帧进行模型核验。模型识别出纯文本组的器形错误，也漏判了全貌图组的舞马比例失真。
            </div>
          </div>
        )}
      </section>
      </>}
    </div>
  );
};
