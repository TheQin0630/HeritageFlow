import { useEffect, useState } from "react";
import { ChevronDown, Network } from "lucide-react";
import { api, type CatalogGraph } from "../api";
import type { ArtifactSummary } from "../types";

type Props = { detail: ArtifactSummary; expanded?: boolean; onSelect: (id: string) => void };

export function CatalogGraphView({ detail, onSelect, expanded = false }: Props) {
  const [graph, setGraph] = useState<CatalogGraph>();
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [dynasty, showDynasty] = useState(expanded);
  const [museum, showMuseum] = useState(expanded);

  useEffect(() => {
    let active = true;
    setError("");
    api.getGraph(detail.artifact_id)
      .then(data => { if (active) setGraph(data); })
      .catch(err => { if (active) setError(err.message); });
    return () => { active = false; };
  }, [detail.artifact_id, retry]);

  if (!graph) return (
    <div role="status" className="rounded-xl bg-slate-50 p-4 text-sm text-slate-600">
      {error || "正在读取 Neo4j 关系图…"}
      {error && <button className="ml-3 text-blue-700" onClick={() => setRetry(retry + 1)}>重试</button>}
    </div>
  );

  const eraPeers = dynasty ? graph.same_dynasty : [];
  const museumPeers = museum ? graph.same_museum : [];
  const eraIds = new Set(eraPeers.map(item => item.artifact_id));
  const museumIds = new Set(museumPeers.map(item => item.artifact_id));
  const columns = [
    eraPeers.filter(item => !museumIds.has(item.artifact_id)),
    eraPeers.filter(item => museumIds.has(item.artifact_id)),
    museumPeers.filter(item => !eraIds.has(item.artifact_id)),
  ];
  const hubs = [
    { label: "朝代", name: graph.dynasty, count: graph.same_dynasty.length,
      open: dynasty, toggle: showDynasty, color: "border-blue-200 bg-blue-50 text-blue-800" },
    { label: "馆藏", name: graph.museum, count: graph.same_museum.length,
      open: museum, toggle: showMuseum, color: "border-emerald-200 bg-emerald-50 text-emerald-800" },
  ];

  return (
    <section aria-label="Neo4j 文物关系图" className="@container rounded-xl border border-slate-200">
      <div className="flex items-center gap-2 border-b border-slate-100 px-4 py-3">
        <Network size={16} className="text-blue-600" />
        <strong>文物关系图</strong>
        <span className="text-xs text-slate-500">Neo4j</span>
        <button className="ml-auto text-xs text-blue-700" onClick={() => {
          const expand = !(dynasty && museum);
          showDynasty(expand);
          showMuseum(expand);
        }}>{dynasty && museum ? "收起关联" : "展开全部"}</button>
      </div>
      <div className="grid @min-[740px]:grid-cols-[1fr_260px]">
        <div className="overflow-x-auto bg-slate-50/70">
          <div className="min-w-[480px] px-3 py-5 text-center text-[13px]">
            <div className="grid grid-cols-3 items-end">
              {hubs.map((hub, index) => (
                <button key={hub.label} aria-expanded={hub.open}
                  onClick={() => hub.toggle(!hub.open)}
                  className={`row-start-1 rounded-xl border px-2 py-3 hover:shadow-sm ${hub.color} ${index ? "col-start-3" : "col-start-1"}`}>
                  <span className="block font-semibold">{hub.name}</span>
                  <span className="mt-1 flex items-center justify-center gap-1 text-xs">
                    {hub.label} · {hub.count} 件关联
                    <ChevronDown size={14} className={hub.open ? "rotate-180" : ""} />
                  </span>
                </button>
              ))}
              <div className="col-start-2 row-start-1 flex items-end">
                <span className="mb-8 h-px w-[8%] bg-blue-300" />
                <div className="flex-1 rounded-xl bg-slate-800 px-2 py-3 font-medium text-white shadow-sm">
                  {detail.reference_image_urls[0] && <img className="mx-auto mb-2 h-14 w-14 rounded-lg object-cover"
                    src={detail.reference_image_urls[0]} alt="" />}
                  {detail.name_zh}
                </div>
                <span className="mb-8 h-px w-[8%] bg-emerald-400" />
              </div>
            </div>
            {(dynasty || museum) && <>
              <svg viewBox="0 0 600 40" preserveAspectRatio="none" aria-hidden="true" className="h-9 w-full" fill="none" strokeWidth="1.5">
                {!!columns[0].length && <path d="M100 0V40" stroke="#86b8ed" />}
                {!!columns[1].length && <>
                  <path d="M100 0Q100 20 200 20T300 40" stroke="#86b8ed" />
                  <path d="M500 0Q500 20 400 20T300 40" stroke="#46b897" />
                </>}
                {!!columns[2].length && <path d="M500 0V40" stroke="#46b897" />}
              </svg>
              <div className="grid grid-cols-3 items-start gap-2">
                {columns.map((peers, index) => (
                  <div key={index} className="space-y-1.5">
                    {!!peers.length && <div className="text-xs text-slate-500">
                      {["同朝代", "同朝同馆", "同馆藏"][index]} · {peers.length}
                    </div>}
                    {peers.map(peer => (
                      <button key={peer.artifact_id} onClick={() => onSelect(peer.artifact_id)}
                        className="block w-full rounded-lg border border-slate-200 bg-white px-2 py-2 hover:border-blue-400 hover:text-blue-700">
                        {peer.name_zh}
                      </button>
                    ))}
                    {index !== 1 && hubs[index / 2].open && !hubs[index / 2].count &&
                      <span className="text-xs text-slate-500">暂无其他文物</span>}
                  </div>
                ))}
              </div>
            </>}
          </div>
        </div>
        <aside className="max-h-96 overflow-auto border-t border-slate-200 p-4 text-[13px] @min-[740px]:border-l @min-[740px]:border-t-0">
          <strong>部位与纹饰证据</strong>
          {!graph.evidence.length && <p className="mt-2 text-slate-500">暂无部位级标注</p>}
          {graph.evidence.map(item => (
            <details key={item.target} className="mt-2 border-t border-slate-100 pt-2">
              <summary className="cursor-pointer font-medium">{item.name}</summary>
              <div className="ml-1 mt-2 space-y-3 border-l border-blue-200 pl-3">
                {item.images.map(url => <a key={url} href={url} target="_blank" rel="noreferrer">
                  <img src={url} alt={item.name} className="max-h-40 rounded-lg" />
                </a>)}
                {item.claims.map((claim, i) => (
                  <div key={i} className="text-slate-700">
                    <p>{claim.claim_text_zh}</p>
                    {/^https?:\/\//i.test(claim.url || "") ?
                      <a className="text-xs text-blue-700" href={claim.url} target="_blank" rel="noreferrer">{claim.title} ↗</a> :
                      <span className="text-xs text-slate-500">{claim.title}</span>}
                  </div>
                ))}
              </div>
            </details>
          ))}
        </aside>
      </div>
    </section>
  );
}
