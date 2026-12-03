import React from "react";
import type { KgTriple } from "../types";

const RELATION_LABEL: Record<string, { zh: string; color: string; bg: string }> = {
  belongs_to_dynasty: { zh: "朝代", color: "#005BB5", bg: "#EBF4FF" },
  excavated_at: { zh: "出土地", color: "#9A5B00", bg: "#FEF6E7" },
  housed_in: { zh: "现藏馆", color: "#146C3B", bg: "#EAF7EF" },
  crafted_with: { zh: "材质工艺", color: "#5E3A8C", bg: "#F4EEFB" },
  depicts_motif: { zh: "核心纹饰", color: "#B42318", bg: "#FDECEC" },
  associated_with_person: { zh: "关联人物", color: "#0F6B7A", bg: "#E7F6F8" },
  associated_with_event: { zh: "历史事件", color: "#8C3B00", bg: "#FDF1E8" },
  set_in_scene: { zh: "典型场景", color: "#3A3A3C", bg: "#F2F2F7" },
  similar_to: { zh: "对照器物", color: "#515154", bg: "#F2F2F7" },
};

function truncate(text: string, maxLen: number) {
  return text.length > maxLen ? text.slice(0, maxLen) + "…" : text;
}

export function KgGraphView({
  artifactName,
  triples,
}: {
  artifactName: string;
  triples: KgTriple[];
}) {
  const visible = triples.slice(0, 8);
  if (visible.length === 0) {
    return (
      <div className="rounded-[8px] border border-dashed border-[#D2D2D7] bg-[#FBFBFD] py-6 text-center text-[12px] text-[#86868B]">
        暂无知识图谱三元组
      </div>
    );
  }

  const width = 640;
  const height = 290;
  const cx = width / 2;
  const cy = height / 2;
  const rx = 225;
  const ry = 104;

  return (
    <div className="space-y-3">
      <div className="overflow-x-auto rounded-[10px] border border-[#E5E5EA] bg-[#FBFBFD] p-2">
        <svg
          viewBox={`0 0 ${width} ${height}`}
          className="h-[260px] w-full min-w-[520px]"
          role="img"
          aria-label={`${artifactName} 轻量知识图谱`}
        >
          {/* Orbit guide */}
          <ellipse
            cx={cx}
            cy={cy}
            rx={rx}
            ry={ry}
            fill="none"
            stroke="#E5E5EA"
            strokeDasharray="3 4"
            strokeWidth="1"
          />

          {visible.map((t, i) => {
            const angle = (Math.PI * 2 * i) / visible.length - Math.PI / 2;
            const nx = cx + rx * Math.cos(angle);
            const ny = cy + ry * Math.sin(angle);
            const mx = (cx + nx) / 2;
            const my = (cy + ny) / 2;
            const meta = RELATION_LABEL[t.relation] || {
              zh: t.relation,
              color: "#515154",
              bg: "#F2F2F7",
            };

            return (
              <g key={`${t.relation}-${i}`}>
                <line
                  x1={cx}
                  y1={cy}
                  x2={nx}
                  y2={ny}
                  stroke="#D2D2D7"
                  strokeWidth="1.25"
                />
                {/* Relation pill on edge */}
                <rect
                  x={mx - 28}
                  y={my - 9}
                  width="56"
                  height="18"
                  rx="5"
                  fill={meta.bg}
                  stroke="#E5E5EA"
                  strokeWidth="0.75"
                />
                <text
                  x={mx}
                  y={my + 3.5}
                  textAnchor="middle"
                  fontSize="9.5"
                  fontWeight="500"
                  fill={meta.color}
                >
                  {meta.zh}
                </text>

                {/* Object node */}
                <rect
                  x={nx - 72}
                  y={ny - 15}
                  width="144"
                  height="30"
                  rx="7"
                  fill="#FFFFFF"
                  stroke="#D2D2D7"
                  strokeWidth="1"
                />
                <text
                  x={nx}
                  y={ny + 4}
                  textAnchor="middle"
                  fontSize="10.5"
                  fill="#1D1D1F"
                >
                  {truncate(t.object, 12)}
                </text>
              </g>
            );
          })}

          {/* Center artifact node */}
          <rect
            x={cx - 82}
            y={cy - 22}
            width="164"
            height="44"
            rx="10"
            fill="#0071E3"
          />
          <text
            x={cx}
            y={cy + 4}
            textAnchor="middle"
            fontSize="12"
            fontWeight="600"
            fill="#FFFFFF"
          >
            {truncate(artifactName, 11)}
          </text>
        </svg>
      </div>

      {/* Compact structured triple list for full readability */}
      <div className="divide-y divide-[#EFEFF4] rounded-[8px] border border-[#E5E5EA] bg-white">
        {triples.map((t, idx) => {
          const meta = RELATION_LABEL[t.relation] || { zh: t.relation, color: "#515154", bg: "#F2F2F7" };
          return (
            <div key={idx} className="flex flex-wrap items-baseline gap-2 px-3 py-2 text-[12px]">
              <span
                className="inline-flex shrink-0 rounded-[5px] px-1.5 py-0.5 text-[11px] font-medium"
                style={{ backgroundColor: meta.bg, color: meta.color }}
              >
                {meta.zh}
              </span>
              <span className="flex-1 text-[#1D1D1F] leading-snug">{t.object}</span>
              {t.evidence_source_id && (
                <code className="text-[10px] text-[#86868B]">{t.evidence_source_id}</code>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
