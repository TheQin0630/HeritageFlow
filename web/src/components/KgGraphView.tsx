import React, { useState } from "react";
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
  similar_to: { zh: "对照器物", color: "#48484A", bg: "#F2F2F7" },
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
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);
  const visible = triples.slice(0, 8);
  if (visible.length === 0) {
    return (
      <div className="rounded-[10px] border border-dashed border-[#D2D2D7] bg-[#FBFBFD] py-8 text-center text-[13.5px] text-[#6E6E73]">
        暂无知识图谱三元组
      </div>
    );
  }

  const width = 760;
  const height = 360;
  const cx = width / 2;
  const cy = height / 2;
  const rx = 268;
  const ry = 132;

  return (
    <div className="space-y-3.5">
      <div className="soft-scroll overflow-x-auto rounded-[12px] border border-[#E5E5EA] bg-[#FBFBFD] p-3">
        <svg
          viewBox={`0 0 ${width} ${height}`}
          className="h-[320px] w-full min-w-[600px]"
          role="img"
          aria-label={`${artifactName} 轻量知识图谱`}
        >
          <ellipse
            cx={cx}
            cy={cy}
            rx={rx}
            ry={ry}
            fill="none"
            stroke="#E5E5EA"
            strokeDasharray="4 4"
            strokeWidth="1.2"
          />

          {visible.map((t, i) => {
            const angle = (Math.PI * 2 * i) / visible.length - Math.PI / 2;
            const nx = cx + rx * Math.cos(angle);
            const ny = cy + ry * Math.sin(angle);
            const mx = (cx + nx) / 2;
            const my = (cy + ny) / 2;
            const isHovered = hoverIdx === i;
            const meta = RELATION_LABEL[t.relation] || {
              zh: t.relation,
              color: "#48484A",
              bg: "#F2F2F7",
            };

            return (
              <g
                key={`${t.relation}-${i}`}
                onMouseEnter={() => setHoverIdx(i)}
                onMouseLeave={() => setHoverIdx(null)}
                className="cursor-pointer transition-opacity duration-150"
                style={{ opacity: hoverIdx !== null && !isHovered ? 0.55 : 1 }}
              >
                <line
                  x1={cx}
                  y1={cy}
                  x2={nx}
                  y2={ny}
                  stroke={isHovered ? "#0071E3" : "#D2D2D7"}
                  strokeWidth={isHovered ? "2" : "1.3"}
                />
                <rect
                  x={mx - 34}
                  y={my - 11}
                  width="68"
                  height="22"
                  rx="6"
                  fill={meta.bg}
                  stroke={isHovered ? meta.color : "#E5E5EA"}
                  strokeWidth="0.9"
                />
                <text
                  x={mx}
                  y={my + 4}
                  textAnchor="middle"
                  fontSize="11.5"
                  fontWeight="600"
                  fill={meta.color}
                >
                  {meta.zh}
                </text>

                <rect
                  x={nx - 88}
                  y={ny - 18}
                  width="176"
                  height="36"
                  rx="8"
                  fill="#FFFFFF"
                  stroke={isHovered ? "#0071E3" : "#D2D2D7"}
                  strokeWidth={isHovered ? "1.6" : "1.1"}
                />
                <text
                  x={nx}
                  y={ny + 4.5}
                  textAnchor="middle"
                  fontSize="12.5"
                  fontWeight="500"
                  fill="#1D1D1F"
                >
                  {truncate(t.object, 12)}
                </text>
              </g>
            );
          })}

          {/* Center artifact node */}
          <rect
            x={cx - 98}
            y={cy - 26}
            width="196"
            height="52"
            rx="12"
            fill="#0071E3"
          />
          <text
            x={cx}
            y={cy + 5}
            textAnchor="middle"
            fontSize="14.5"
            fontWeight="600"
            fill="#FFFFFF"
          >
            {truncate(artifactName, 11)}
          </text>
        </svg>
      </div>

      {/* Full readable triple list */}
      <div className="divide-y divide-[#EFEFF4] rounded-[10px] border border-[#E5E5EA] bg-white">
        {triples.map((t, idx) => {
          const meta = RELATION_LABEL[t.relation] || { zh: t.relation, color: "#48484A", bg: "#F2F2F7" };
          const highlighted = hoverIdx === idx;
          return (
            <div
              key={idx}
              onMouseEnter={() => setHoverIdx(idx)}
              onMouseLeave={() => setHoverIdx(null)}
              className={`flex flex-wrap items-baseline gap-2.5 px-3.5 py-2.5 text-[13.5px] transition-colors duration-150 ${
                highlighted ? "bg-[#EBF4FF]/60" : "hover:bg-[#FBFBFD]"
              }`}
            >
              <span
                className="inline-flex shrink-0 rounded-[6px] px-2 py-0.5 text-[12px] font-medium"
                style={{ backgroundColor: meta.bg, color: meta.color }}
              >
                {meta.zh}
              </span>
              <span className="flex-1 text-[#1D1D1F] leading-relaxed">{t.object}</span>
              {t.evidence_source_id && (
                <code className="text-[11.5px] text-[#6E6E73]">{t.evidence_source_id}</code>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
