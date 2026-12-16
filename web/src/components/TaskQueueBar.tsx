import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Ban,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Copy,
  FileText,
  Film,
  History,
  Layers,
  Loader2,
  RefreshCw,
  RotateCcw,
  Square,
  Terminal,
  WifiOff,
  XCircle,
} from "lucide-react";
import { api } from "../api";
import type { BackgroundTask, TaskQueueSummary, TaskStatus } from "../types";
import { Badge } from "./UiPrimitives";

type FilterKey = "all" | "active" | "succeeded" | "issues";

function statusMeta(status: TaskStatus, queuePos?: number | null): {
  label: string;
  tone: "blue" | "amber" | "green" | "red" | "neutral";
} {
  switch (status) {
    case "running":
      return { label: "运行中", tone: "blue" };
    case "queued":
      return { label: queuePos ? `排队 #${queuePos}` : "排队中", tone: "amber" };
    case "succeeded":
      return { label: "已完成", tone: "green" };
    case "cancelled":
      return { label: "已取消", tone: "neutral" };
    case "interrupted":
      return { label: "已中断", tone: "amber" };
    case "failed":
    default:
      return { label: "失败", tone: "red" };
  }
}

function kindLabel(kind: string): string {
  if (kind === "film") return "有声短片";
  if (kind === "run_demo") return "视频生成";
  if (kind === "batch_ingest") return "批量入库";
  return kind;
}

function formatDuration(sec?: number | null): string {
  if (sec == null || !Number.isFinite(sec)) return "—";
  if (sec < 60) return `${sec.toFixed(1)}s`;
  const m = Math.floor(sec / 60);
  const s = Math.round(sec % 60);
  return `${m}m ${s}s`;
}

function formatShortTime(iso?: string | null): string {
  if (!iso) return "—";
  return iso.replace("T", " ");
}

export function TaskQueueBar({
  tasks,
  summary,
  reconnecting,
  expanded,
  onToggleExpanded,
  selectedTaskId,
  onSelectTaskId,
  onRefresh,
  onTasksChanged,
}: {
  tasks: BackgroundTask[];
  summary: TaskQueueSummary;
  reconnecting: boolean;
  expanded: boolean;
  onToggleExpanded: () => void;
  selectedTaskId: string | null;
  onSelectTaskId: (id: string | null) => void;
  onRefresh: () => void;
  onTasksChanged: (focusTaskId?: string) => void;
}) {
  const [filter, setFilter] = useState<FilterKey>("all");
  const [detailTask, setDetailTask] = useState<BackgroundTask | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [actionBusy, setActionBusy] = useState(false);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const logPreRef = useRef<HTMLPreElement | null>(null);

  const runningTask = tasks.find((t) => t.status === "running") || null;
  const queuedCount = summary.queued;
  const activeCount = summary.running + summary.queued;
  const latestTask = tasks[0] || null;

  const filteredTasks = tasks.filter((t) => {
    if (filter === "active") return t.status === "running" || t.status === "queued";
    if (filter === "succeeded") return t.status === "succeeded";
    if (filter === "issues") return t.status === "failed" || t.status === "cancelled" || t.status === "interrupted";
    return true;
  });

  // Auto-pick a selected task when expanded
  useEffect(() => {
    if (!expanded) return;
    if (filteredTasks.length === 0) {
      return;
    }
    if (!selectedTaskId || !tasks.some((t) => t.task_id === selectedTaskId)) {
      onSelectTaskId(filteredTasks[0].task_id);
    }
  }, [expanded, filteredTasks, selectedTaskId, tasks, onSelectTaskId]);

  const fetchDetail = useCallback(async (tid: string, silent = false) => {
    if (!silent) setDetailLoading(true);
    try {
      const full = await api.getTask(tid);
      setDetailTask(full);
    } catch {
      // keep previous detail on transient network error
    } finally {
      if (!silent) setDetailLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!expanded || !selectedTaskId) return;
    fetchDetail(selectedTaskId, false);
  }, [expanded, selectedTaskId, fetchDetail]);

  // Live stream logs for selected active task
  useEffect(() => {
    if (!expanded || !selectedTaskId) return;
    const summaryItem = tasks.find((t) => t.task_id === selectedTaskId);
    const st = detailTask?.task_id === selectedTaskId ? detailTask.status : summaryItem?.status;
    if (st !== "running" && st !== "queued") return;
    const timer = window.setInterval(() => {
      fetchDetail(selectedTaskId, true);
    }, 2000);
    return () => window.clearInterval(timer);
  }, [expanded, selectedTaskId, detailTask?.task_id, detailTask?.status, tasks, fetchDetail]);

  // Auto-scroll log box when new lines arrive for a running task
  useEffect(() => {
    if (detailTask?.status === "running" && logPreRef.current) {
      logPreRef.current.scrollTop = logPreRef.current.scrollHeight;
    }
  }, [detailTask?.logs.length, detailTask?.status]);

  const handleCancel = async (taskId: string) => {
    setActionBusy(true);
    try {
      const updated = await api.cancelTask(taskId);
      setDetailTask(updated);
      onTasksChanged(taskId);
    } finally {
      setActionBusy(false);
    }
  };

  const handleRetry = async (taskId: string) => {
    setActionBusy(true);
    try {
      const created = await api.retryTask(taskId);
      setDetailTask(created);
      onSelectTaskId(created.task_id);
      onTasksChanged(created.task_id);
    } finally {
      setActionBusy(false);
    }
  };

  const handleCopyCmd = (task: BackgroundTask) => {
    navigator.clipboard?.writeText(task.cmd);
    setCopiedId(task.task_id);
    window.setTimeout(() => setCopiedId(null), 1600);
  };

  const activeDetail =
    detailTask && detailTask.task_id === selectedTaskId
      ? detailTask
      : tasks.find((t) => t.task_id === selectedTaskId) || null;

  return (
    <div className="border-b border-[#E5E5EA] bg-[#FBFBFD]/95 backdrop-blur-md">
      {/* Compact Always-Visible Top Strip */}
      <div className="mx-auto flex w-full max-w-[1460px] flex-wrap items-center justify-between gap-2.5 px-5 py-2 lg:px-6">
        <button
          type="button"
          onClick={onToggleExpanded}
          className="group flex min-w-0 flex-1 items-center gap-2.5 text-left"
        >
          <div
            className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-[7px] ${
              runningTask
                ? "bg-[#EBF4FF] text-[#0071E3]"
                : queuedCount > 0
                ? "bg-[#FEF6E7] text-[#9A5B00]"
                : "bg-[#F2F2F7] text-[#515154]"
            }`}
          >
            {runningTask ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : queuedCount > 0 ? (
              <Clock className="h-3.5 w-3.5" />
            ) : (
              <History className="h-3.5 w-3.5" />
            )}
          </div>

          <div className="flex min-w-0 flex-wrap items-center gap-2 text-[12.5px]">
            <span className="font-semibold text-[#1D1D1F]">任务队列</span>

            {activeCount > 0 ? (
              <>
                <Badge tone="blue">运行中 {summary.running}</Badge>
                {queuedCount > 0 && <Badge tone="amber">排队 {queuedCount}</Badge>}
                {runningTask && (
                  <span className="truncate max-w-[340px] md:max-w-[520px] text-[#3A3A3C]">
                    {runningTask.title}
                    {runningTask.duration_sec != null && (
                      <span className="ml-1.5 tabular-nums text-[#6E6E73]">
                        ({formatDuration(runningTask.duration_sec)})
                      </span>
                    )}
                  </span>
                )}
              </>
            ) : (
              <>
                <Badge tone="neutral">空闲</Badge>
                <span className="truncate max-w-[380px] md:max-w-[560px] text-[#6E6E73]">
                  {latestTask
                    ? `最近执行：${latestTask.title} · ${formatShortTime(latestTask.created_at)}`
                    : "尚无后台视频生成或批量入库任务，提交后自动持久化防丢失"}
                </span>
              </>
            )}
          </div>
        </button>

        <div className="flex items-center gap-2 shrink-0">
          {reconnecting && (
            <Badge tone="amber">
              <WifiOff className="h-3 w-3" />
              网络波动 · 自动重连中
            </Badge>
          )}
          <span className="hidden sm:inline tabular-nums text-[12px] text-[#6E6E73]">
            累计 {summary.total} 条可溯源记录
          </span>
          <button
            type="button"
            onClick={onRefresh}
            className="inline-flex items-center justify-center rounded-[7px] border border-[#E5E5EA] bg-white p-1.5 text-[#515154] transition hover:bg-[#F5F5F7] hover:text-[#1D1D1F]"
            title="立即同步队列状态"
          >
            <RefreshCw className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={onToggleExpanded}
            className="inline-flex items-center gap-1 rounded-[7px] border border-[#D2D2D7] bg-white px-2.5 py-1 text-[12px] font-medium text-[#1D1D1F] transition hover:bg-[#F5F5F7] active:scale-[0.98]"
          >
            {expanded ? "收起队列" : "队列与历史"}
            {expanded ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
          </button>
        </div>
      </div>

      {/* Expanded Queue & Audit History Panel */}
      {expanded && (
        <div className="animate-panel-enter border-t border-[#EFEFF4] bg-[#F5F5F7]/75">
          <div className="mx-auto w-full max-w-[1460px] px-5 py-4 lg:px-6 space-y-3">
            {/* Filter & persistence notice row */}
            <div className="flex flex-wrap items-center justify-between gap-2.5">
              <div className="inline-flex flex-wrap rounded-[8px] border border-[#E5E5EA] bg-white p-0.5 text-[12px]">
                {[
                  { id: "all" as FilterKey, label: `全部 (${summary.total})` },
                  { id: "active" as FilterKey, label: `进行中 (${activeCount})` },
                  { id: "succeeded" as FilterKey, label: `已完成 (${summary.succeeded})` },
                  {
                    id: "issues" as FilterKey,
                    label: `失败/取消 (${summary.failed + summary.cancelled + summary.interrupted})`,
                  },
                ].map((f) => (
                  <button
                    key={f.id}
                    type="button"
                    onClick={() => setFilter(f.id)}
                    className={`rounded-[6px] px-2.5 py-1 font-medium transition ${
                      filter === f.id
                        ? "bg-[#EBF4FF] text-[#005BB5]"
                        : "text-[#515154] hover:text-[#1D1D1F]"
                    }`}
                  >
                    {f.label}
                  </button>
                ))}
              </div>
              <div className="text-[12px] text-[#6E6E73]">
                持久化落盘：<code className="rounded bg-white px-1.5 py-0.5 text-[#3A3A3C]">outputs/task_queue/</code>
                （刷新页面、断网重连均不丢任务；视频任务按 FIFO 顺序排队防 GPU 冲突）
              </div>
            </div>

            {filteredTasks.length === 0 ? (
              <div className="rounded-[12px] border border-dashed border-[#D2D2D7] bg-white py-8 text-center text-[13px] text-[#6E6E73]">
                当前筛选下暂无任务记录
              </div>
            ) : (
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
                {/* Left: Queue & Audit List */}
                <div className="lg:col-span-5 rounded-[12px] border border-[#E5E5EA] bg-white overflow-hidden">
                  <div className="soft-scroll max-h-[340px] overflow-y-auto divide-y divide-[#EFEFF4]">
                    {filteredTasks.map((t) => {
                      const st = statusMeta(t.status, t.queue_position);
                      const isSelected = t.task_id === selectedTaskId;
                      return (
                        <button
                          key={t.task_id}
                          type="button"
                          onClick={() => onSelectTaskId(t.task_id)}
                          className={`relative flex w-full items-start justify-between gap-2.5 px-3.5 py-3 text-left transition ${
                            isSelected
                              ? "bg-[#EBF4FF]/80 before:absolute before:inset-y-1.5 before:left-0 before:w-[3px] before:rounded-r before:bg-[#0071E3]"
                              : "hover:bg-[#FBFBFD]"
                          }`}
                        >
                          <div className="min-w-0 flex-1 space-y-1">
                            <div className="flex flex-wrap items-center gap-1.5">
                              {t.kind === "run_demo" ? (
                                <Film className="h-3.5 w-3.5 shrink-0 text-[#0071E3]" />
                              ) : (
                                <Layers className="h-3.5 w-3.5 shrink-0 text-[#6E6E73]" />
                              )}
                              <span className="truncate text-[13px] font-semibold text-[#1D1D1F]">
                                {t.title}
                              </span>
                            </div>
                            <div className="flex flex-wrap items-center gap-2 text-[11.5px] text-[#6E6E73] tabular-nums">
                              <span>{kindLabel(t.kind)}</span>
                              <span>·</span>
                              <span>提交 {formatShortTime(t.created_at)}</span>
                              {t.duration_sec != null && (
                                <>
                                  <span>·</span>
                                  <span>耗时 {formatDuration(t.duration_sec)}</span>
                                </>
                              )}
                            </div>
                          </div>
                          <div className="shrink-0">
                            <Badge tone={st.tone}>
                              {t.status === "running" && <Loader2 className="h-3 w-3 animate-spin" />}
                              {t.status === "succeeded" && <CheckCircle2 className="h-3 w-3" />}
                              {t.status === "failed" && <XCircle className="h-3 w-3" />}
                              {t.status === "cancelled" && <Ban className="h-3 w-3" />}
                              {t.status === "interrupted" && <AlertTriangle className="h-3 w-3" />}
                              {st.label}
                            </Badge>
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* Right: Selected Task Trace & Live Log */}
                <div className="lg:col-span-7 rounded-[12px] border border-[#E5E5EA] bg-white overflow-hidden flex flex-col">
                  {!activeDetail ? (
                    <div className="flex flex-1 items-center justify-center py-12 text-[13px] text-[#6E6E73]">
                      选择左侧任务查看执行时间线、命令参数与完整日志
                    </div>
                  ) : (
                    <>
                      <div className="flex flex-wrap items-start justify-between gap-2.5 border-b border-[#EFEFF4] px-4 py-3 bg-[#FBFBFD]">
                        <div className="min-w-0 space-y-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="text-[14px] font-semibold text-[#1D1D1F] truncate">
                              {activeDetail.title}
                            </span>
                            <code className="rounded bg-[#F2F2F7] px-1.5 py-0.5 text-[11.5px] text-[#515154]">
                              #{activeDetail.task_id}
                            </code>
                            {activeDetail.retried_from && (
                              <Badge tone="neutral">重试自 #{activeDetail.retried_from}</Badge>
                            )}
                          </div>
                          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[12px] text-[#6E6E73] tabular-nums">
                            <span>提交：{formatShortTime(activeDetail.created_at)}</span>
                            <span>开始：{formatShortTime(activeDetail.started_at)}</span>
                            <span>结束：{formatShortTime(activeDetail.finished_at)}</span>
                            <span>耗时：{formatDuration(activeDetail.duration_sec)}</span>
                            {activeDetail.return_code != null && (
                              <span>退出码：{activeDetail.return_code}</span>
                            )}
                          </div>
                        </div>

                        <div className="flex items-center gap-2 shrink-0">
                          {(activeDetail.status === "running" || activeDetail.status === "queued") ? (
                            <button
                              type="button"
                              disabled={actionBusy}
                              onClick={() => handleCancel(activeDetail.task_id)}
                              className="inline-flex items-center gap-1 rounded-[7px] border border-[#F9C6C6] bg-[#FDECEC] px-2.5 py-1.5 text-[12px] font-medium text-[#B42318] transition hover:bg-[#FADADA] disabled:opacity-50"
                            >
                              <Square className="h-3 w-3" />
                              取消任务
                            </button>
                          ) : (
                            <button
                              type="button"
                              disabled={actionBusy}
                              onClick={() => handleRetry(activeDetail.task_id)}
                              className="inline-flex items-center gap-1 rounded-[7px] bg-[#0071E3] px-2.5 py-1.5 text-[12px] font-medium text-white transition hover:bg-[#0060C2] disabled:opacity-50"
                            >
                              <RotateCcw className="h-3 w-3" />
                              重新入队
                            </button>
                          )}
                        </div>
                      </div>

                      {/* Command & audit metadata */}
                      <div className="border-b border-[#EFEFF4] bg-[#F5F5F7]/70 px-4 py-2 space-y-1.5 text-[12px]">
                        <div className="flex items-center justify-between gap-2">
                          <div className="flex min-w-0 items-center gap-1.5 font-mono text-[#3A3A3C] overflow-x-auto">
                            <Terminal className="h-3.5 w-3.5 shrink-0 text-[#6E6E73]" />
                            <code className="whitespace-nowrap">{activeDetail.cmd}</code>
                          </div>
                          <button
                            type="button"
                            onClick={() => handleCopyCmd(activeDetail)}
                            className="inline-flex shrink-0 items-center gap-1 rounded-[6px] border border-[#D2D2D7] bg-white px-2 py-0.5 text-[11.5px] font-medium text-[#1D1D1F] hover:bg-[#F5F5F7]"
                          >
                            {copiedId === activeDetail.task_id ? (
                              <>
                                <Check className="h-3 w-3 text-[#146C3B]" />
                                已复制
                              </>
                            ) : (
                              <>
                                <Copy className="h-3 w-3" />
                                复制命令
                              </>
                            )}
                          </button>
                        </div>
                        {activeDetail.log_file && (
                          <div className="flex items-center gap-1.5 text-[11.5px] text-[#6E6E73]">
                            <FileText className="h-3 w-3 shrink-0" />
                            <span>审计日志：{activeDetail.log_file}</span>
                            {activeDetail.log_count != null && (
                              <span className="tabular-nums">（共 {activeDetail.log_count} 行）</span>
                            )}
                          </div>
                        )}
                      </div>

                      {/* Log stream */}
                      <pre
                        ref={logPreRef}
                        className="soft-scroll max-h-[210px] min-h-[140px] flex-1 overflow-auto bg-[#1C1C1E] px-4 py-3 font-mono text-[12px] leading-relaxed text-[#E5E5EA]"
                      >
                        {detailLoading && activeDetail.logs.length === 0
                          ? "正在加载持久化日志..."
                          : activeDetail.logs.length > 0
                          ? activeDetail.logs.join("\n")
                          : "暂无日志输出"}
                      </pre>
                    </>
                  )}
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
