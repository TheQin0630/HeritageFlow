import React, { useEffect } from "react";
import { CheckCircle2, Loader2, Terminal, XCircle } from "lucide-react";
import type { BackgroundTask } from "../types";

export function Panel({
  children,
  className = "",
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <section
      className={`rounded-[12px] border border-[#E5E5EA] bg-white shadow-[0_1px_2px_rgba(0,0,0,0.03)] ${className}`}
    >
      {children}
    </section>
  );
}

export function PanelHeader({
  title,
  subtitle,
  action,
}: {
  title: string;
  subtitle?: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#EFEFF4] px-5 py-3.5">
      <div className="min-w-0">
        <h2 className="text-[14px] font-semibold tracking-[-0.01em] text-[#1D1D1F]">{title}</h2>
        {subtitle && <p className="mt-0.5 text-[12px] text-[#6E6E73]">{subtitle}</p>}
      </div>
      {action && <div className="flex items-center gap-2">{action}</div>}
    </div>
  );
}

type BadgeTone = "neutral" | "blue" | "green" | "amber" | "red";

const TONE_MAP: Record<BadgeTone, string> = {
  neutral: "bg-[#F2F2F7] text-[#3A3A3C] border-[#E5E5EA]",
  blue: "bg-[#EBF4FF] text-[#005BB5] border-[#C7E0FF]",
  green: "bg-[#EAF7EF] text-[#146C3B] border-[#C2E9D1]",
  amber: "bg-[#FEF6E7] text-[#9A5B00] border-[#F8DFB0]",
  red: "bg-[#FDECEC] text-[#B42318] border-[#F9C6C6]",
};

export function Badge({
  children,
  tone = "neutral",
  className = "",
}: {
  children: React.ReactNode;
  tone?: BadgeTone;
  className?: string;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-[6px] border px-2 py-0.5 text-[11px] font-medium leading-tight ${TONE_MAP[tone]} ${className}`}
    >
      {children}
    </span>
  );
}

export function MetricTile({
  label,
  value,
  hint,
  tone = "neutral",
}: {
  label: string;
  value: string | number;
  hint?: string;
  tone?: BadgeTone;
}) {
  const accent =
    tone === "blue"
      ? "text-[#0071E3]"
      : tone === "green"
        ? "text-[#146C3B]"
        : tone === "amber"
          ? "text-[#9A5B00]"
          : "text-[#1D1D1F]";
  return (
    <div className="rounded-[10px] border border-[#E5E5EA] bg-white px-4 py-3">
      <div className="text-[11px] font-medium tracking-[0.01em] text-[#6E6E73]">{label}</div>
      <div className={`tabular-nums mt-1 text-[22px] font-semibold tracking-[-0.02em] ${accent}`}>
        {value}
      </div>
      {hint && <div className="mt-0.5 truncate text-[11px] text-[#86868B]">{hint}</div>}
    </div>
  );
}

export function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon: React.ReactNode;
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-[12px] border border-dashed border-[#D2D2D7] bg-[#FBFBFD] px-6 py-12 text-center">
      <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-full bg-[#F2F2F7] text-[#6E6E73]">
        {icon}
      </div>
      <div className="text-[14px] font-medium text-[#1D1D1F]">{title}</div>
      <p className="mt-1 max-w-md text-[12px] leading-relaxed text-[#6E6E73]">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function TaskLogCard({
  task,
  onPoll,
}: {
  task: BackgroundTask;
  onPoll: (taskId: string) => void;
}) {
  useEffect(() => {
    if (task.status !== "running") return;
    const timer = window.setInterval(() => onPoll(task.task_id), 1500);
    return () => window.clearInterval(timer);
  }, [task.task_id, task.status, onPoll]);

  return (
    <div className="rounded-[10px] border border-[#D2D2D7] bg-[#FBFBFD] overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E5E5EA] bg-white px-4 py-2.5">
        <div className="flex items-center gap-2 min-w-0">
          {task.status === "running" && <Loader2 className="h-4 w-4 animate-spin text-[#0071E3] shrink-0" />}
          {task.status === "succeeded" && <CheckCircle2 className="h-4 w-4 text-[#146C3B] shrink-0" />}
          {task.status === "failed" && <XCircle className="h-4 w-4 text-[#B42318] shrink-0" />}
          <span className="truncate text-[13px] font-medium text-[#1D1D1F]">{task.title}</span>
          <Badge tone={task.status === "running" ? "blue" : task.status === "succeeded" ? "green" : "red"}>
            {task.status === "running" ? "运行中" : task.status === "succeeded" ? "已完成" : `失败 (code=${task.return_code})`}
          </Badge>
        </div>
        <span className="tabular-nums text-[11px] text-[#86868B]">{task.created_at}</span>
      </div>
      <div className="border-b border-[#E5E5EA] bg-[#F5F5F7] px-4 py-1.5 font-mono text-[11px] text-[#515154] flex items-center gap-1.5 overflow-x-auto">
        <Terminal className="h-3.5 w-3.5 shrink-0 text-[#86868B]" />
        <code className="whitespace-nowrap">{task.cmd}</code>
      </div>
      <pre className="max-h-60 overflow-auto bg-[#1C1C1E] px-4 py-3 font-mono text-[11px] leading-relaxed text-[#E5E5EA]">
        {task.logs.length > 0 ? task.logs.join("\n") : "正在等待子进程输出..."}
      </pre>
    </div>
  );
}
