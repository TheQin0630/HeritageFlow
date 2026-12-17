import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import type {
  BackgroundTask,
  FeaturedFilmArtifact,
  RenderedFilmItem,
  ShotClipDirOption,
} from "../types";
import { Panel } from "./UiPrimitives";

export function EwerFilm({ onTaskSubmitted }: { onTaskSubmitted?: (task: BackgroundTask) => void }) {
  const [films, setFilms] = useState<RenderedFilmItem[]>([]);
  const [featured, setFeatured] = useState<FeaturedFilmArtifact[]>([]);
  const [clipDirs, setClipDirs] = useState<ShotClipDirOption[]>([]);
  const [selectedFilmId, setSelectedFilmId] = useState<string | null>(null);

  const [queryText, setQueryText] = useState(
    "为秦始皇兵马俑跪射俑生成一段20秒的文物介绍视频，突出铠甲细节和鞋底纹理"
  );
  const [planner, setPlanner] = useState<"auto" | "llm" | "offline" | "static">("auto");
  const [visualMode, setVisualMode] = useState<"photo" | "model" | "hybrid">("photo");
  const [shotClipsDir, setShotClipsDir] = useState("");
  const [task, setTask] = useState<BackgroundTask | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  const busy = submitting || task?.status === "queued" || task?.status === "running";

  const activeFilm = useMemo(() => {
    if (!films.length) return null;
    return films.find((f) => f.film_id === selectedFilmId) || films[0];
  }, [films, selectedFilmId]);

  useEffect(() => {
    let active = true;
    let timer: number | undefined;
    async function refresh() {
      try {
        if (task && ["queued", "running"].includes(task.status)) {
          const current = await api.getTask(task.task_id);
          if (active) setTask(current);
          if (current.status === "succeeded") {
            const catalog = await api.listFilms();
            if (active) {
              setFilms(catalog.films);
              setFeatured(catalog.featured_artifacts);
              setClipDirs(catalog.shot_clip_dirs);
              if (catalog.films.length > 0) setSelectedFilmId(catalog.films[0].film_id);
            }
          }
        } else {
          const catalog = await api.listFilms();
          if (active) {
            setFilms(catalog.films);
            setFeatured(catalog.featured_artifacts);
            setClipDirs(catalog.shot_clip_dirs);
            if (!selectedFilmId && catalog.films.length > 0) {
              setSelectedFilmId(catalog.films[0].film_id);
            }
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
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [task]);

  async function handleGenerate() {
    const trimmed = queryText.trim();
    if (!trimmed) {
      setError("请输入文物名称或视频生成需求。");
      return;
    }
    setSubmitting(true);
    setError("");
    try {
      const created = await api.generateFilm({
        artifact: trimmed,
        planner,
        tts_engine: "auto",
        subtitle_mode: "ass",
        target_duration: 20,
        visual_mode: shotClipsDir ? visualMode : "photo",
        shot_clips_dir: shotClipsDir || undefined,
      });
      setTask(created);
      onTaskSubmitted?.(created);
    } catch (err) {
      setError(String(err));
    } finally {
      setSubmitting(false);
    }
  }

  function handleSelectFeatured(item: FeaturedFilmArtifact) {
    setQueryText(item.sample_query);
    if (item.artifact_id === "tang_gilt_silver_ewer") {
      setPlanner("auto");
    }
    const matched = films.find((f) => f.artifact_id === item.artifact_id);
    if (matched) setSelectedFilmId(matched.film_id);
  }

  return (
    <Panel>
      <div className="space-y-5 p-5">
        {/* Header & Architecture Positioning */}
        <div className="flex flex-col gap-1 border-b border-[#e5e5ea] pb-3 sm:flex-row sm:items-baseline sm:justify-between">
          <div>
            <h3 className="text-base font-semibold text-[#1d1d1f]">
              知识增强文物有声微纪录片工坊
            </h3>
            <p className="text-xs text-[#6e6e73]">
              画面源（真品高清 / Wan·CausVid 镜头素材）+ 后期合成引擎（DeepSeek 知识规划 · Gemini 3.8 TTS · ASS/SRT 字幕对齐 · 古琴侧链混音）
            </p>
          </div>
          <span className="text-xs text-[#6e6e73]">
            已成片 {films.length} 部 · 1080P @ 24fps
          </span>
        </div>

        {/* Stage 1 Featured Artifact Chips */}
        {featured.length > 0 && (
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-medium text-[#6e6e73]">核心验证文物：</span>
            {featured.map((item) => {
              const hasRendered = films.some((f) => f.artifact_id === item.artifact_id);
              const isSelected = activeFilm?.artifact_id === item.artifact_id;
              return (
                <button
                  key={item.artifact_id}
                  type="button"
                  onClick={() => handleSelectFeatured(item)}
                  className={`rounded-full border px-3 py-1 text-xs transition ${
                    isSelected
                      ? "border-[#1d1d1f] bg-[#1d1d1f] text-white"
                      : "border-[#d2d2d7] bg-white text-[#1d1d1f] hover:border-[#86868b]"
                  }`}
                >
                  {item.name_zh}
                  {hasRendered ? " · 已成片" : ` · ${item.tag}`}
                </button>
              );
            })}
          </div>
        )}

        {/* Natural-Language Generation Controls */}
        <div className="flex flex-col gap-2.5 rounded-xl border border-[#e5e5ea] bg-[#fafafa] p-3.5">
          <div className="flex flex-col gap-2 md:flex-row">
            <input
              type="text"
              value={queryText}
              onChange={(e) => setQueryText(e.target.value)}
              placeholder="输入任意文物名称与需求，如：为秦始皇兵马俑跪射俑生成一段20秒的文物介绍视频，突出铠甲细节和鞋底纹理"
              className="flex-1 rounded-lg border border-[#d2d2d7] bg-white px-3 py-2 text-sm text-[#1d1d1f] outline-none focus:border-[#1d1d1f]"
            />
            <select
              aria-label="规划模式"
              value={planner}
              onChange={(e) => setPlanner(e.target.value as "auto" | "llm" | "offline" | "static")}
              className="rounded-lg border border-[#d2d2d7] bg-white px-3 py-2 text-xs text-[#1d1d1f]"
            >
              <option value="auto">DeepSeek 知识规划（自动回退）</option>
              <option value="llm">仅 DeepSeek 动态规划</option>
              <option value="offline">离线知识库规则规划</option>
              <option value="static">银壶静态基准（ewer.json）</option>
            </select>
            {clipDirs.length > 0 && (
              <>
                <select
                  aria-label="画面素材源"
                  value={shotClipsDir}
                  onChange={(e) => {
                    const val = e.target.value;
                    setShotClipsDir(val);
                    if (val && visualMode === "photo") setVisualMode("hybrid");
                    if (!val) setVisualMode("photo");
                  }}
                  className="rounded-lg border border-[#d2d2d7] bg-white px-3 py-2 text-xs text-[#1d1d1f]"
                >
                  <option value="">画面源：真品高清实拍</option>
                  {clipDirs.map((d) => (
                    <option key={d.rel_path} value={d.rel_path}>
                      模型素材：{d.label}（{d.clip_count}镜）
                    </option>
                  ))}
                </select>
                {shotClipsDir && (
                  <select
                    aria-label="视觉合成模式"
                    value={visualMode}
                    onChange={(e) => setVisualMode(e.target.value as "photo" | "model" | "hybrid")}
                    className="rounded-lg border border-[#d2d2d7] bg-white px-3 py-2 text-xs text-[#1d1d1f]"
                  >
                    <option value="model">全模型模式（缺镜报错）</option>
                    <option value="hybrid">真品+模型混合模式</option>
                  </select>
                )}
              </>
            )}
            <button
              type="button"
              disabled={busy}
              onClick={handleGenerate}
              className="rounded-lg bg-[#1d1d1f] px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
            >
              {busy
                ? task?.status === "queued"
                  ? "排队中…"
                  : "合成中…"
                : "生成有声短片"}
            </button>
          </div>
          {error && (
            <p role="alert" className="text-xs text-red-700">
              {error}
            </p>
          )}
          {task && ["failed", "cancelled", "interrupted"].includes(task.status) && (
            <p role="alert" className="text-xs text-red-700">
              本次合成未完成，请查看顶部任务队列日志。
            </p>
          )}
        </div>

        {/* Active Film Player & Evidence Breakdown */}
        {activeFilm ? (
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
            <div className="space-y-2 lg:col-span-6">
              <video
                key={activeFilm.url}
                className="aspect-video w-full rounded-xl bg-black"
                controls
                preload="metadata"
                aria-label={`${activeFilm.name}有声短片`}
                src={activeFilm.url}
              />
              <div className="flex flex-wrap items-center gap-3 text-xs text-[#54545b]">
                <a href={activeFilm.url} download className="font-medium text-[#1d1d1f] underline">
                  下载 1080P 成片
                </a>
                {activeFilm.srt_url && (
                  <a href={activeFilm.srt_url} download className="underline">
                    下载 SRT 字幕
                  </a>
                )}
                {activeFilm.sheet_url && (
                  <a href={activeFilm.sheet_url} target="_blank" rel="noreferrer" className="underline">
                    查看逐秒抽帧表
                  </a>
                )}
                {activeFilm.audit && (
                  <span className="ml-auto text-[#6e6e73]">
                    核验：{activeFilm.audit.count}帧 · 黑帧 {activeFilm.audit.black_count} · 重复帧{" "}
                    {activeFilm.audit.duplicate_count}
                  </span>
                )}
              </div>
            </div>

            <div className="space-y-3 lg:col-span-6">
              <div className="flex flex-wrap items-center gap-2">
                <h4 className="text-sm font-semibold text-[#1d1d1f]">
                  {activeFilm.title} · {activeFilm.name}
                </h4>
                <span className="rounded-full bg-[#f2f2f7] px-2.5 py-0.5 text-[11px] text-[#3a3a3c]">
                  {activeFilm.visual_mode === "model" || activeFilm.visual_mode === "model_clips"
                    ? "全模型生成 (B)"
                    : activeFilm.visual_mode === "hybrid"
                      ? "真品+模型混合 (C)"
                      : "真品高清实拍 (A)"}
                </span>
                {activeFilm.planner_provider && (
                  <span className="rounded-full bg-[#f2f2f7] px-2.5 py-0.5 text-[11px] text-[#3a3a3c]">
                    {activeFilm.planner_provider}
                  </span>
                )}
              </div>

              <p className="text-xs text-[#6e6e73]">
                配音：{activeFilm.voice || "未知"}
                {typeof activeFilm.duration === "number"
                  ? ` · ${activeFilm.duration.toFixed(2)}s`
                  : ""}
                {activeFilm.subtitle_mode ? ` · 字幕 ${activeFilm.subtitle_mode.toUpperCase()}` : ""}
                {activeFilm.subtitle_aligner ? ` (${activeFilm.subtitle_aligner})` : ""}
              </p>

              {/* 4-Shot Timeline Cards */}
              {activeFilm.shots.length > 0 && (
                <div className="space-y-1.5">
                  {activeFilm.shots.map((shot) => (
                    <div
                      key={shot.shot_id}
                      className="rounded-lg border border-[#ececf0] bg-[#fcfcfd] px-3 py-2 text-xs"
                    >
                      <div className="flex items-center justify-between gap-2 text-[#6e6e73]">
                        <span className="font-medium text-[#1d1d1f]">
                          Shot {shot.shot_id} · {shot.label}
                        </span>
                        <span>
                          {shot.region_id ? `${shot.region_id} · ` : ""}
                          {shot.duration_sec ? `${shot.duration_sec}s` : ""}
                        </span>
                      </div>
                      <p className="mt-0.5 text-[#3a3a3c]">{shot.line}</p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        ) : (
          <p className="text-sm text-[#6e6e73]">
            尚未生成成片，点击上方按钮即可合成首部知识增强文物有声短片。
          </p>
        )}

        {/* Rendered Film Library Switcher */}
        {films.length > 1 && (
          <div className="border-t border-[#e5e5ea] pt-3">
            <p className="mb-2 text-xs font-medium text-[#6e6e73]">
              已生成成片库（点击切换对比）：
            </p>
            <div className="flex flex-wrap gap-2">
              {films.slice(0, 10).map((f) => {
                const active = activeFilm?.film_id === f.film_id;
                return (
                  <button
                    key={f.film_id}
                    type="button"
                    onClick={() => setSelectedFilmId(f.film_id)}
                    className={`rounded-lg border px-3 py-1.5 text-left text-xs transition ${
                      active
                        ? "border-[#1d1d1f] bg-[#1d1d1f] text-white"
                        : "border-[#e5e5ea] bg-white text-[#1d1d1f] hover:border-[#aeaeb2]"
                    }`}
                  >
                    <div className="font-medium">{f.title}</div>
                    <div className={`text-[11px] ${active ? "text-[#d1d1d6]" : "text-[#6e6e73]"}`}>
                      {typeof f.duration === "number" ? `${f.duration.toFixed(1)}s` : ""} ·{" "}
                      {f.planner_provider || "film"}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>
        )}
      </div>
    </Panel>
  );
}
