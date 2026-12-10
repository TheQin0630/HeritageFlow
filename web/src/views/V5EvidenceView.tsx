import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Database, Headphones, Image as ImageIcon, RefreshCw, ShieldCheck } from "lucide-react";
import { api } from "../api";
import { Badge } from "../components/UiPrimitives";

const ARTIFACT_LABELS: Record<string, string> = {
  tang_gilt_silver_ewer: "唐代鎏金舞马衔杯纹银壶",
  tang_sancai_camel_musicians: "唐三彩载乐骆驼俑（陕历博 8 人版）",
  qin_kneeling_archer: "秦始皇陵跪射武士俑",
};

export const V5EvidenceView: React.FC = () => {
  const [data, setData] = useState<Record<string, any> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.getV5Overview();
      setData(res);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "加载 V5 证据总览失败");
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
        正在加载 Neo4j 多模态证据图谱与 V5 核验状态…
      </div>
    );
  }

  if (error) {
    return (
      <div className="rounded-[14px] border border-[#F9C6C6] bg-[#FDECEC] p-5 text-[13.5px] text-[#B42318]">
        加载 V5 面板失败：{error}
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
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-[14px] border border-[#D2D2D7] bg-white px-5 py-4">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-[17px] font-semibold tracking-[-0.01em] text-[#1D1D1F]">
              V5 多模态证据图谱、区域约束与核验工作台
            </h2>
            <Badge tone={neo4j.connected ? "green" : "red"}>
              {neo4j.connected ? "Neo4j 实时在线" : "Neo4j 未连接"}
            </Badge>
          </div>
          <p className="mt-1 text-[13px] text-[#6E6E73]">
            知识库（Neo4j 多跳证据）→ 多模态（区域特写图 + 实测音轨时间轴）→ 多镜头（身份一致 + 人工/VLM 校准）
          </p>
        </div>
        <button
          type="button"
          onClick={load}
          className="inline-flex items-center gap-1.5 rounded-[8px] border border-[#D2D2D7] bg-white px-3.5 py-1.5 text-[12.5px] font-medium text-[#1D1D1F] transition hover:bg-[#F5F5F7]"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          刷新 V5 实态
        </button>
      </div>

      {/* 1. Neo4j Graph Metrics + Live 3-Shot Evidence Paths */}
      <section className="rounded-[14px] border border-[#D2D2D7] bg-white p-5 space-y-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2 text-[15px] font-semibold text-[#1D1D1F]">
            <Database className="h-4 w-4 text-[#0071E3]" />
            <span>1. Neo4j 实时多模态图谱统计</span>
          </div>
          <span className="font-mono text-[12px] text-[#86868B]">http://127.0.0.1:7474</span>
        </div>

        {neo4j.connected ? (
          <>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-8">
              {[
                ["文物 Artifact", counts.artifacts],
                ["部位 Part", counts.parts],
                ["纹饰 Motif", counts.motifs],
                ["事实 Claim", counts.claims],
                ["区域 Region", counts.regions],
                ["原图 Visual", counts.visual_assets],
                ["音频 Audio", counts.audio_assets],
                ["来源 Source", counts.sources],
              ].map(([label, val]) => (
                <div key={String(label)} className="rounded-[10px] border border-[#E5E5EA] bg-[#FAFAFC] px-3 py-2.5">
                  <div className="text-[11.5px] text-[#6E6E73]">{label}</div>
                  <div className="mt-1 font-mono text-[20px] font-semibold text-[#1D1D1F]">{val ?? 0}</div>
                </div>
              ))}
            </div>

            {plan?.shots && (
              <div className="space-y-2.5 pt-2">
                <div className="text-[13px] font-medium text-[#1D1D1F]">
                  银壶 V5 三镜头实时取证结果（由 Neo4j 动态驱动 `target_region_id`）：
                </div>
                <div className="grid gap-3 md:grid-cols-3">
                  {plan.shots.map((s: Record<string, any>) => (
                    <div key={s.shot_id} className="rounded-[10px] border border-[#E5E5EA] bg-[#FAFAFC] p-3.5 space-y-2">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[13px] font-semibold text-[#1D1D1F]">
                          Shot {s.shot_id} · {s.shot_role}
                        </span>
                        <Badge tone={s.evidence_status === "ready" ? "green" : "amber"}>{s.evidence_status}</Badge>
                      </div>
                      <div className="text-[12px] text-[#6E6E73]">
                        绑定视觉区域：<code className="rounded bg-white px-1.5 py-0.5 font-mono text-[#0071E3]">{s.target_region_id}</code>
                      </div>
                      <div className="text-[12px] text-[#424245] line-clamp-3">{s.narration_zh}</div>
                      <div className="rounded-[6px] bg-white p-2 font-mono text-[10.5px] text-[#6E6E73] space-y-1 max-h-24 overflow-y-auto">
                        {(s.evidence_bundles?.[0]?.graph_path || []).map((gp: string, idx: number) => (
                          <div key={idx} className="break-all">
                            {gp}
                          </div>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </>
        ) : (
          <div className="rounded-[10px] border border-[#F9C6C6] bg-[#FDECEC] p-3 text-[13px] text-[#B42318]">
            Neo4j 未连接（{neo4j.error || "请运行 neo4j start"}）；系统严格拒绝静默回退。
          </div>
        )}
      </section>

      {/* 2. Multi-Artifact Region Visual Evidence Gallery */}
      <section className="rounded-[14px] border border-[#D2D2D7] bg-white p-5 space-y-4">
        <div className="flex items-center gap-2 text-[15px] font-semibold text-[#1D1D1F]">
          <ImageIcon className="h-4 w-4 text-[#0071E3]" />
          <span>2. 跨文物区域视觉证据资产（3 件核心文物 · 全部经目视核验与 SHA-256 绑定）</span>
        </div>
        <div className="space-y-4">
          {registries.map((reg) => (
            <div key={reg.artifact_id} className="space-y-2">
              <div className="text-[13px] font-semibold text-[#1D1D1F]">
                {ARTIFACT_LABELS[reg.artifact_id] || reg.artifact_id}{" "}
                <span className="font-mono text-[11.5px] font-normal text-[#86868B]">({reg.artifact_id})</span>
              </div>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {reg.regions.map((r) => (
                  <div key={r.region_id} className="overflow-hidden rounded-[10px] border border-[#E5E5EA] bg-[#FAFAFC]">
                    {r.image_url ? (
                      <img src={r.image_url} alt={r.region_id} className="h-44 w-full bg-[#2B2C28] object-contain" />
                    ) : (
                      <div className="flex h-44 items-center justify-center bg-[#F5F5F7] text-[12px] text-[#86868B]">
                        尚未生成派生裁剪图
                      </div>
                    )}
                    <div className="p-3 space-y-1">
                      <div className="flex items-center justify-between gap-2">
                        <code className="font-mono text-[12px] font-semibold text-[#1D1D1F]">{r.region_id}</code>
                        <Badge tone="neutral">{r.view_type}</Badge>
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

      {/* 3. T8 Audio-Visual Demo & Timeline */}
      {avDemo && (
        <section className="rounded-[14px] border border-[#D2D2D7] bg-white p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-[15px] font-semibold text-[#1D1D1F]">
              <Headphones className="h-4 w-4 text-[#0071E3]" />
              <span>3. T8 视听对齐合成实测（银壶 V2 有声版 · 严格零截断校验）</span>
            </div>
            <Badge tone={avDemo.video_url ? "green" : "amber"}>{avDemo.mux_status}</Badge>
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
                      <td className="py-2 pr-3 font-mono font-medium">Shot {s.shot_id}</td>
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

      {/* 4. T9/T10 Video Audit & VLM Calibration */}
      <section className="rounded-[14px] border border-[#D2D2D7] bg-white p-5 space-y-4">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-[15px] font-semibold text-[#1D1D1F]">
            <ShieldCheck className="h-4 w-4 text-[#0071E3]" />
            <span>4. T9/T10 非参考帧人工核验与 VLM 自动校准</span>
          </div>
          <Badge tone={vlmCal ? "green" : "amber"}>
            {vlmCal ? `VLM 实测已校准 (${vlmCal.model || "VLM"})` : "VLM 实测待运行"}
          </Badge>
        </div>

        {humanSummary && (
          <div className="grid gap-3 md:grid-cols-3">
            {Object.entries(humanSummary).map(([group, stats]: [string, any]) => (
              <div key={group} className="rounded-[10px] border border-[#E5E5EA] bg-[#FAFAFC] p-3.5 space-y-1.5">
                <div className="font-mono text-[12.5px] font-semibold text-[#1D1D1F]">{group}</div>
                <div className="text-[22px] font-semibold text-[#1D1D1F]">
                  {((stats.strict_pass_rate ?? 0) * 100).toFixed(1)}%{" "}
                  <span className="text-[12px] font-normal text-[#6E6E73]">
                    ({stats.pass_cells}/{stats.total_cells} 严格通过)
                  </span>
                </div>
                <div className="flex gap-3 text-[12px] text-[#6E6E73]">
                  <span>Partial: {stats.partial_cells}</span>
                  <span>Fail: {stats.fail_cells}</span>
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
              实证结论：仅给单张抽帧图而不给真品对照图时，VLM 能拦住 V0 欧式茶壶/糖罐级严重幻觉，但易误放行 V1 巨马畸变等细部失真，印证了“人工校准 + 真品锚定 VLM 核验”的必要性。
            </div>
          </div>
        )}
      </section>
    </div>
  );
};
