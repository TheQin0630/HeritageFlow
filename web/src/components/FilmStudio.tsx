import { useEffect, useRef, useState } from "react";
import { History, Play, RefreshCw } from "lucide-react";
import { api } from "../api";
import type { BackgroundTask, RenderedFilmItem, FilmCatalogResponse } from "../types";
import { Panel } from "./UiPrimitives";

function ShotInputs({film, index}:{film:RenderedFilmItem, index:number}) {
  const shot = film.shots[index];
  const input = shot?.inputs;
  if (!input?.input_kind) return <p className="text-sm text-slate-500">此镜无输入记录</p>;
  const photo = input.input_kind === "photo";
  return <section className="space-y-3 rounded-xl border border-slate-200 bg-slate-50 p-4 text-sm">
    <h4 className="font-semibold">第 {index+1} 镜 · {photo ? "真品图运镜" : input.model || "导入视频"}</h4>
    <p>{shot.line}</p>
    {input.reference_url ? <a className="block" href={input.reference_url} target="_blank" rel="noreferrer">
      <img className="max-h-64 w-full rounded-lg bg-slate-950 object-contain" loading="lazy"
        src={input.reference_url} alt={shot.label+"参考图"}/>
      <span className="mt-1 block break-all text-xs text-blue-700">{photo?"真品原图":"模型输入图"} · {input.reference_url.split("/").pop()} ↗</span>
    </a> : <p>未找到对应参考图</p>}
    {photo ? <>
      <p>本镜未调用视频模型，无扩散提示词。</p>
      <p className="text-xs text-slate-600">{input.motion} · 取景中心与宽度（x, y, w）<br/>
        {input.start?.join(", ")} → {input.end?.join(", ")}</p>
    </> : <>
      <div className="flex flex-wrap gap-1.5">{Object.entries(input.params || {}).map(([k,v])=>
        <span className="rounded border bg-white px-2 py-1 font-mono text-xs" key={k}>{k} {v}</span>)}</div>
      <h5 className="font-semibold">正向提示词</h5>
      <p className="whitespace-pre-wrap break-words leading-6">{input.prompt || "该视频未附提示词记录"}</p>
      {input.negative && <><h5 className="font-semibold">负向提示词</h5>
        <p className="whitespace-pre-wrap break-words text-slate-600">{input.negative}</p></>}
    </>}
  </section>
}

function FilmPlayer({activeFilm,compact=false}:{activeFilm:RenderedFilmItem,compact?:boolean}) {
  return (
          <div className={compact ? "space-y-4" : "grid gap-5 lg:grid-cols-12"}>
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
                  画面 · {visualLabel(activeFilm)}
                </span>
                {activeFilm.planner_provider && (
                  <span className="rounded-full bg-[#f2f2f7] px-2.5 py-0.5 text-[11px] text-[#3a3a3c]">
                    规划 · {activeFilm.planner_provider}
                  </span>
                )}
                {activeFilm.evidence_mode && (
                  <span className="rounded-full bg-blue-50 px-2.5 py-0.5 text-[11px] text-blue-800">
                    {activeFilm.evidence_mode === "region_grounded" ? "知识门控 · 多视角证据" : "消融基线 · 单主图"}
                  </span>
                )}
                {typeof activeFilm.av_alignment_metrics?.evidence_coverage_ratio === "number" && (
                  <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-[11px] text-emerald-800">
                    证据覆盖 {(activeFilm.av_alignment_metrics.evidence_coverage_ratio * 100).toFixed(1)}% · 错视角{" "}
                    {activeFilm.av_alignment_metrics.wrong_view_or_object_count ?? 0}
                  </span>
                )}
              </div>

              {activeFilm.user_prompt && (
                <p className="rounded-lg bg-slate-50 px-3 py-1.5 text-xs text-slate-600">
                  <span className="font-medium text-slate-800">提示词：</span>
                  {activeFilm.user_prompt}
                </p>
              )}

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
                <details className="space-y-1.5">
                  <summary className="cursor-pointer text-sm text-blue-700">查看全部分镜旁白</summary>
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
                </details>
              )}
            </div>
          </div>
  );
}

const field = "min-w-0 max-w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-800";
const secondary = field + " hover:bg-slate-50";

function visualLabel(f: RenderedFilmItem) {
  if (f.visual_mode === "photo" || f.visual_mode === "authentic_photo") return "真品图运镜";
  const names = new Set(f.shots.flatMap(s => s.inputs?.model ? [s.inputs.model] : []));
  const fallback = f.video_engine === "wan" ? "Wan2.2 TI2V-5B"
    : f.video_engine === "vace" ? "Wan2.1-VACE-1.3B (R2V)"
    : f.video_engine === "causvid" ? "CausVid 1.3B"
    : f.video_engine === "gemini" ? "Google Gemini Omni 1.2 Flash"
    : f.video_engine === "seedance" ? "Seedance"
    : f.video_engine || "模型未记录";
  const models = names.size ? [...names].join(" + ") : fallback;
  return f.visual_mode === "hybrid" ? models + " + 真品图运镜" : models;
}

function filmLabel(f: RenderedFilmItem) {
  const abc = f.film_id.match(/_abc_([A-E])_.*_film_(\d{8})$/);
  if (abc) return abc[1]+" 组 · "+f.name+" · "+visualLabel(f)+" · "+abc[2];
  const date = f.film_id.match(/_film_(\d{4})(\d\d)(\d\d)_(\d\d)(\d\d)(\d\d)/);
  const time = date ? `${date[1]}-${date[2]}-${date[3]} ${date[4]}:${date[5]}:${date[6]}` : f.film_id;
  return [f.name, visualLabel(f), time, f.duration && f.duration.toFixed(1)+" 秒"].filter(Boolean).join(" · ");
}

function useCatalog() {
  const [data,setData] = useState<FilmCatalogResponse>();
  const [error,setError] = useState("");
  const [version,setVersion] = useState(0);
  useEffect(()=>{
    let active=true;
    api.listFilms().then(result=>{
      if(active) { setData(result); setError(""); }
    }).catch(err=>{ if(active) setError(String(err)); });
    return ()=>{active=false};
  },[version]);
  return {data,error,refresh:()=>setVersion(v=>v+1)};
}

export function FilmLibrary({history=false}:{history?:boolean}) {
  const {data,error,refresh}=useCatalog();
  const [left,setLeft]=useState("");
  const [right,setRight]=useState("");
  const [shotIndex,setShotIndex]=useState(0);
  const [compare,setCompare]=useState(false);
  const films=data?.films ?? [];
  const first=films.find(f=>f.film_id===left) ?? films[0];
  const others=films.filter(f=>f!==first);
  const second=others.find(f=>f.film_id===right) ?? others[0];
  const dual=compare && !!second;
  const columns=dual?[first,second]:[first];
  const count=Math.max(0,...columns.map(f=>f?.shots.length || 0));
  const index=Math.min(shotIndex,count-1);
  return <Panel className="space-y-5 p-5">
    <div className="flex flex-wrap items-center gap-3">
      <h2 className="mr-auto text-lg font-semibold">{history?"成片历史":"成片库"} {data && <span className="text-sm text-slate-500"> / {films.length} 部</span>}</h2>
      {!history && second && <button className={secondary} aria-pressed={dual} onClick={()=>setCompare(!dual)}>{dual?"返回单片":"并排对比"}</button>}
      <button aria-label="刷新成片库" className={secondary} onClick={refresh}><RefreshCw size={16}/></button>
    </div>
    {error && <p role="alert">{error}</p>}
    {!first && !error && <p>{data?"暂时没有已完成的短片。":"正在读取成片…"}</p>}
    <div className={dual?"grid gap-6 lg:grid-cols-2":""}>
      {columns.map((film,i)=>film && <section key={i} className="min-w-0 space-y-4">
        <select aria-label={i?"对比成片":"选择历史成片"} className={field+" w-full"} value={film.film_id}
          onChange={e=>(i?setRight:setLeft)(e.target.value)}>
          {(i?others:films).map(f=><option key={f.film_id} value={f.film_id}>{filmLabel(f)}</option>)}
        </select>
        <FilmPlayer activeFilm={film} compact={dual}/>
      </section>)}
    </div>
    {count>0 && <div className="space-y-4 border-t pt-5">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="mr-auto font-semibold">逐镜提示词与参考图</h3>
        {Array.from({length:count},(_,i)=><button key={i} aria-pressed={index===i}
          className={field+" aria-pressed:bg-blue-600 aria-pressed:text-white"}
          onClick={()=>setShotIndex(i)}>第 {i+1} 镜</button>)}
      </div>
      <div className={dual?"grid gap-6 lg:grid-cols-2":""}>
        {columns.map((film,i)=>film && <ShotInputs key={i} film={film} index={index}/>)}
      </div>
    </div>}
  </Panel>
}

export function FilmStudio({task,onSubmit}:{task:BackgroundTask|null,onSubmit:(task:BackgroundTask)=>void}) {
  const {data,error,refresh}=useCatalog();
  const [query,setQuery]=useState("");
  const [planner,setPlanner]=useState<"auto"|"llm"|"offline"|"static">("auto");
  const [mode,setMode]=useState<"photo"|"model"|"hybrid"|"wan"|"vace"|"causvid"|"seedance"|"gemini">("photo");
  const importing = mode==="model" || mode==="hybrid";
  const engine = mode==="wan" || mode==="vace" || mode==="causvid" || mode==="seedance" || mode==="gemini" ? mode : undefined;
  const cloudEngine = engine==="seedance" || engine==="gemini";
  const [dir,setDir]=useState("");
  const [duration,setDuration]=useState(20);
  const [history,setHistory]=useState(false);
  const [sending,setSending]=useState(false);
  const [message,setMessage]=useState("");
  const [current,setCurrent]=useState(task);
  const terminal=useRef<HTMLPreElement>(null);
  useEffect(()=>{
    const el=terminal.current;
    if(el) el.scrollTop=el.scrollHeight;
  },[current?.task_id,current?.log_count,current?.logs?.at(-1)]);
  const [retry,setRetry]=useState(0);
  useEffect(()=>{
    if(!task) return;
    let active=true;
    let timer:number|undefined;
    async function poll(id:string) {
      try {
        const result=await api.getTask(id);
        if(!active) return;
        setMessage("");
        setCurrent(result);
        if(["queued","running"].includes(result.status)) timer=window.setTimeout(()=>poll(id),2000);
        if(result.status==="succeeded") refresh();
      } catch {
        if(active) {
          setMessage("暂时无法读取任务状态，正在重试。");
          timer=window.setTimeout(()=>poll(id),5000);
        }
      }
    }
    setCurrent(task);
    void poll(task.task_id);
    return ()=>{active=false; window.clearTimeout(timer)};
  },[task,retry]);

  const busy=sending || current?.status==="running" || current?.status==="queued";
  // run_film prints its unique output directory. Never substitute the newest catalog entry.
  const output=current?.logs?.map(line=>line.trim().split("/").pop()).find(id=>id && /_film_\d{8}_\d{6}_\d+$/.test(id));
  const film=data?.films.find(f=>f.film_id===output);
  const fixed=planner==="static";
  async function generate() {
    setSending(true);
    setMessage("");
    try {
      const created=await api.generateFilm({
        artifact:fixed?"tang_gilt_silver_ewer":query.trim(), planner,
        video_engine:engine, visual_mode:importing ? mode : engine ? "model" : "photo",
        shot_clips_dir:importing?dir:undefined,
        target_duration:duration,tts_engine:"auto",subtitle_mode:"ass"
      });
      setCurrent(created);
      onSubmit(created);
      setHistory(false);
    } catch(err) { setMessage(String(err)); }
    finally { setSending(false); }
  }

  return <div className="space-y-4">
    <Panel className="space-y-5 p-5 sm:p-7">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-xl font-semibold tracking-tight">制作文物短片</h2>
        <button className={secondary+" flex items-center gap-2"} aria-expanded={history} onClick={()=>setHistory(!history)}>
          <History size={16}/>{history?"收起历史":"成片历史"}
        </button>
      </div>
      <textarea aria-label="文物与讲解需求" rows={3} className="w-full resize-y rounded-xl border border-slate-200 bg-slate-50 p-4 text-base leading-7 focus:bg-white focus:outline-blue-500"
        placeholder="输入文物名称和想讲的细节，例如：介绍唐代银壶，重点展示舞马口中的酒杯。"
        value={fixed?"鎏金舞马衔杯纹银壶 · 固定四镜脚本":query} disabled={fixed}
        onChange={e=>setQuery(e.target.value)}/>
      <div className="flex flex-wrap items-center gap-2 text-sm text-slate-500">示例
        {data?.featured_artifacts.map(a=><button key={a.artifact_id} className="rounded-full bg-blue-50 px-3 py-1.5 text-xs text-blue-800 hover:bg-blue-100"
          onClick={()=>{setQuery(a.sample_query);if(fixed)setPlanner("auto");setDir("");}}>{a.name_zh}</button>)}
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        <label className="grid min-w-0 gap-2 text-xs text-slate-500">分镜规划
          <select className={field} value={planner} onChange={e=>setPlanner(e.target.value as typeof planner)}>
            <option value="auto">自动 · 优先 DeepSeek</option><option value="llm">仅 DeepSeek</option>
            <option value="offline">离线规则</option><option value="static">银壶固定基准</option>
          </select>
        </label>
        <label className="grid min-w-0 gap-2 text-xs text-slate-500">视频模型与运镜
          <select className={field} value={mode} onChange={e=>{setMode(e.target.value as typeof mode);setDir("");}}>
            <optgroup label="仅运镜">
              <option value="photo">真品图运镜 · 本地</option>
            </optgroup>
            <optgroup label="本地模型 · 实验室 3090">
              <option value="wan">Wan2.2 TI2V-5B（主力推荐） · 3090</option>
              <option value="vace">Wan2.1-VACE-1.3B（R2V多图对照） · 3090</option>
              <option value="causvid">CausVid 1.3B（速度基线） · 3090</option>
            </optgroup>
            <optgroup label="商业模型 · 云端 API">
              <option value="gemini">Google Gemini Omni 1.2 Flash · 云端</option>
              <option value="seedance">Seedance · 火山方舟</option>
            </optgroup>
            <optgroup label="导入已有素材">
              <option value="model">导入全部镜头</option>
              <option value="hybrid">导入镜头 + 真品运镜</option>
            </optgroup>
          </select>
        </label>
        <label className="grid min-w-0 gap-2 text-xs text-slate-500">目标时长
          <select className={field} disabled={fixed} value={duration} onChange={e=>setDuration(Number(e.target.value))}>
            {[15,20,25,30,35].map(n=><option key={n} value={n}>{fixed?"随固定脚本":n+" 秒"}</option>)}
          </select>
        </label>
      </div>
      {!importing && <p className="text-sm leading-6 text-slate-600">
        {engine==="gemini" ? <>将逐镜上传文物参考图与分镜提示词到 Google Gemini（默认 gemini-omni-1.2-flash，720p），按 Google AI Studio API 用量计费。请在 HeritageFlow/.env 配置 GEMINI_API_KEY（已配置 VLM_API_KEY 时可自动复用）。</> : engine==="seedance" ? <>将逐镜向火山方舟发送文物参考图和分镜提示词，按云端用量计费。取消本地任务不会停止已提交的云端镜头。首次使用请在 HeritageFlow/.env 填写 ARK_API_KEY。</> : engine ? <>将向实验室 3090 上传逐镜参考图和提示词，生成后自动回收、配音与剪辑。
          {engine==="wan"?"Wan2.2 每镜 49 帧，首帧硬锚定保真度最高。":engine==="vace"?"Wan2.1-VACE-1.3B 支持双参考图（全局+局部），用于开源 R2V 对照。":"CausVid 每镜约 5 秒。"}
          无空闲显卡时任务会报错。</> : "使用真品照片推拉、平移和光影变化，无需远端显卡。"}
      </p>}
      {importing && <div className="space-y-2 text-xs text-slate-500">
        <select aria-label="镜头目录" className={field+" w-full"} value={dir} onChange={e=>setDir(e.target.value)}>
          <option value="">选择已生成的镜头目录</option>
          {data?.shot_clip_dirs.map(d=><option key={d.rel_path} disabled={mode==="model" && d.clip_count<4} value={d.rel_path}>{d.rel_path} · {d.clip_count} 镜</option>)}
        </select>
        <p>请核对文物和镜头顺序。{mode==="model"?"需要四段完整视频。":"缺少的镜头将使用真品图。"} 这里不会启动视频模型。</p>
        <button className="text-blue-700" onClick={refresh}>刷新目录</button>
      </div>}
      <div className="flex flex-wrap items-center justify-between gap-4 border-t border-slate-100 pt-5">
        <p className="text-sm text-slate-500">中文旁白 · 同步字幕 · 配乐 · 1080p</p>
        <button className="flex items-center gap-2 rounded-xl bg-blue-600 px-6 py-3 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
          disabled={busy || (!fixed&&!query.trim()) || (importing&&!dir)} onClick={generate}>
          <Play size={15} fill="currentColor"/>{busy?"任务处理中…":cloudEngine?"提交云端生成":engine?"提交远端生成":"生成有声短片"}
        </button>
      </div>
      {(error||message) && <p role="alert" className="text-sm text-red-700">{error||message} {error && <button onClick={refresh}>重新加载</button>}</p>}
    </Panel>
    {current && !sending && <Panel className="space-y-4 p-5">
      <h3 className="font-semibold" aria-live="polite">本次生成 · {current.status==="succeeded"?"已完成":current.status==="queued"?"排队中":current.status==="running"?"正在合成":"未完成"}</h3>
      <div className="overflow-hidden rounded-xl bg-zinc-950 text-zinc-100">
        <div className="flex flex-wrap justify-between gap-2 border-b border-white/10 px-4 py-3 text-xs">
          <span>运行终端 · {current.title}</span>
          <span className="font-mono text-zinc-400">#{current.task_id} {current.pid ? "PID "+current.pid : ""} {current.return_code != null ? "退出码 "+current.return_code : ""}</span>
        </div>
        <pre ref={terminal} role="log" aria-label="短片进程日志" className="max-h-80 min-h-28 overflow-auto whitespace-pre-wrap break-all p-4 font-mono text-xs leading-5">{current.logs?.join("\n") || "等待进程输出…"}</pre>
      </div>
      {current.status==="succeeded" ? film ? <FilmPlayer activeFilm={film}/> :
        <p className="text-sm">正在核对本次结果。若未显示，请打开成片历史或 <button className="text-blue-600" onClick={()=>setRetry(n=>n+1)}>重新匹配</button>。</p>
        : <p className="text-sm text-slate-600">{busy?"完成后将在这里显示视频。":"请查看上方终端日志。"}</p>}
    </Panel>}
    {history && <FilmLibrary history/>}
  </div>
}
