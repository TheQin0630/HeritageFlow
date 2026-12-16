import { useEffect, useState } from "react";
import { api } from "../api";
import type { BackgroundTask } from "../types";
import { Panel } from "./UiPrimitives";

export function EwerFilm({ onTaskSubmitted }: { onTaskSubmitted?: (task: BackgroundTask) => void }) {
  const [url, setUrl] = useState<string | null>(null);
  const [filmMeta, setFilmMeta] = useState<{ voice?: string | null; duration?: number | null } | null>(null);
  const [task, setTask] = useState<BackgroundTask | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const busy = submitting || task?.status === "queued" || task?.status === "running";

  useEffect(() => {
    let active = true;
    let timer: number | undefined;
    async function refresh() {
      try {
        if (task && ["queued", "running"].includes(task.status)) {
          const current = await api.getTask(task.task_id);
          if (active) setTask(current);
        } else {
          const film = await api.getEwerFilm();
          if (active) {
            setUrl(film.url);
            setFilmMeta(film.url ? { voice: film.voice, duration: film.duration } : null);
          }
        }
        if (active) setError("");
      } catch (err) {
        if (active) {
          setError(String(err));
          if (task) timer = window.setTimeout(refresh, 4000);
        }
      }
    }
    if (task && ["queued", "running"].includes(task.status)) timer = window.setTimeout(refresh, 2000);
    else void refresh();
    return () => { active = false; window.clearTimeout(timer); };
  }, [task]);

  async function render() {
    setSubmitting(true);
    setError("");
    try {
      const created = await api.renderEwerFilm();
      setTask(created);
      onTaskSubmitted?.(created);
    } catch (err) {
      setError(String(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Panel>
      <div className="flex flex-col gap-5 p-5 md:flex-row md:items-center">
        {url && <video className="w-full rounded-lg bg-black md:w-2/5" controls preload="metadata"
          aria-label="舞马衔杯有声短片" src={url} />}
        <div className="space-y-3">
          <h3 className="text-base font-semibold">舞马衔杯 · 银壶有声短片</h3>
          <p className="text-sm text-[#54545b]">从提梁、舞马到马嘴间的酒杯，最后看整器。使用馆藏实拍图、中文纪录片旁白（优先 Gemini 3.8 TTS，离线回退 Tingting）与古琴《酒狂》动态闪避混音。</p>
          {filmMeta?.voice && (
            <p className="text-xs text-[#6e6e73]">
              当前成片：{filmMeta.voice}
              {typeof filmMeta.duration === "number" ? ` · ${filmMeta.duration.toFixed(2)}s` : ""}
            </p>
          )}
          <button type="button" disabled={busy} onClick={render}
            className="rounded-lg bg-[#1d1d1f] px-4 py-2 text-sm text-white disabled:opacity-60">
            {busy ? (task?.status === "queued" ? "排队中…" : "合成中…") : url ? "重新合成" : "合成有声短片"}
          </button>
          {url && <a href={url} download className="ml-4 text-sm underline">下载成片</a>}
          {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
          {task && ["failed", "cancelled", "interrupted"].includes(task.status) &&
            <p role="alert" className="text-sm text-red-700">本次合成未完成，请查看任务队列日志。</p>}
        </div>
      </div>
    </Panel>
  );
}
