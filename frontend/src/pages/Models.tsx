import { useCallback, useEffect, useState } from "react";
import { Download, HubRepo, HubResult, InstalledModel, ModelUpdate, SystemInfo, api, fmtBytes, fmtGB, fmtNum } from "../api";
import { ImageBrowse, ImageInstalled } from "./ImageModels";
import { IconDownload, IconHeart, IconRefresh, IconTrash, IconX } from "../components/icons";
import { Modal } from "../components/Modal";

const QUICK = ["uncensored", "abliterated", "roleplay", "story", "Qwen", "Gemma", "Mistral"];

type Tab = "installed" | "get" | "images" | "get-image";

export function ModelsPage({ sys, refreshSys, section, go }: {
  sys: SystemInfo | null; refreshSys: () => void; section: string | null; go: (page: string, id?: string) => void;
}) {
  const tab: Tab = (["get", "images", "get-image"].includes(section || "") ? section : "installed") as Tab;
  const setTab = (t: Tab) => go("models", t === "installed" ? undefined : t);
  const [imageReload, setImageReload] = useState(0);
  const [dls, setDls] = useState<Download[]>([]);
  const [installed, setInstalled] = useState<InstalledModel[] | null>(null);

  const loadInstalled = useCallback(() => api.models().then(setInstalled).catch(() => setInstalled([])), []);
  useEffect(() => { loadInstalled(); }, [loadInstalled]);

  // Poll downloads while any are running.
  useEffect(() => {
    let alive = true;
    let doneCount = -1;
    const tick = async () => {
      try {
        const d = await api.downloads();
        if (!alive) return;
        setDls(d);
        const done = d.filter((x) => x.state === "done").length;
        if (doneCount >= 0 && done !== doneCount) { loadInstalled(); setImageReload((n) => n + 1); }
        doneCount = done;
      } catch { /* ignore */ }
    };
    tick();
    const t = setInterval(tick, 1000);
    return () => { alive = false; clearInterval(t); };
  }, [loadInstalled]);

  useEffect(() => {
    if (installed && installed.length === 0 && tab === "installed") setTab("get");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [installed?.length]);

  return (
    <>
      <div className="topbar"><h1>Models</h1></div>
      <div className="page narrow">
        <div>
          <Downloads dls={dls} onChange={() => api.downloads().then(setDls)} />
          <div className="tabs">
            <button className={tab === "installed" ? "on" : ""} onClick={() => setTab("installed")}>
              My chat models {installed ? `(${installed.length})` : ""}</button>
            <button className={tab === "get" ? "on" : ""} onClick={() => setTab("get")}>Get chat models</button>
            <button className={tab === "images" ? "on" : ""} onClick={() => setTab("images")}>My image models</button>
            <button className={tab === "get-image" ? "on" : ""} onClick={() => setTab("get-image")}>Get image models</button>
          </div>
          {tab === "installed" && <Installed models={installed} sys={sys} reload={loadInstalled} refreshSys={refreshSys} onGet={() => setTab("get")}
            onStarted={() => api.downloads().then(setDls)} />}
          {tab === "get" && <Browse sys={sys} onStarted={() => api.downloads().then(setDls)} />}
          {tab === "images" && <ImageInstalled reloadKey={imageReload} onGet={() => setTab("get-image")} onStarted={() => api.downloads().then(setDls)} />}
          {tab === "get-image" && <ImageBrowse onStarted={() => api.downloads().then(setDls)} />}
        </div>
      </div>
    </>
  );
}

function Downloads({ dls, onChange }: { dls: Download[]; onChange: () => void }) {
  if (!dls.length) return null;
  return (
    <div className="list" style={{ marginBottom: 20 }}>
      {dls.map((d) => {
        const pct = d.total ? Math.min(100, (d.downloaded / d.total) * 100) : 0;
        const active = d.state === "queued" || d.state === "downloading";
        return (
          <div key={d.id} className="item">
            <div className="grow">
              <div className="row"><span className="title grow">{d.name}</span>
                <span className="sub">
                  {d.state === "downloading" && `${fmtBytes(d.downloaded)} of ${fmtBytes(d.total)} · ${fmtBytes(d.speed)}/s`}
                  {d.state === "queued" && "Waiting…"}
                  {d.state === "done" && "✓ Installed"}
                  {d.state === "cancelled" && "Cancelled"}
                  {d.state === "error" && "Failed"}
                </span></div>
              {active && <div className="progress" style={{ marginTop: 8 }}><div style={{ width: `${pct}%` }} /></div>}
              {d.error && <div className="notice bad" style={{ marginTop: 8 }}>{d.error}</div>}
            </div>
            {active
              ? <button className="btn small" onClick={() => api.cancelDownload(d.id).then(onChange)}>Cancel</button>
              : <>
                {(d.state === "error" || d.state === "cancelled") &&
                  <button className="btn small" onClick={() => api.retryDownload(d.id).then(onChange)}>Try again</button>}
                <button className="icon-btn" title="Hide" onClick={() => api.clearDownload(d.id).then(onChange)}><IconX /></button>
              </>}
          </div>
        );
      })}
      {dls.some((d) => d.state === "cancelled" || d.state === "error") &&
        <div className="hint">Stopped downloads keep their progress: press Try again to carry on where they stopped.</div>}
    </div>
  );
}

function FitBadge({ fit, text, need }: { fit: string; text: string; need: number }) {
  return <span className={"badge " + fit} title={text}>
    {fit === "fits" ? "✓" : fit === "tight" ? "!" : fit === "too_big" ? "✕" : "?"} {fmtGB(need)} VRAM</span>;
}

function Installed({ models, sys, reload, refreshSys, onGet, onStarted }: {
  models: InstalledModel[] | null; sys: SystemInfo | null; reload: () => void; refreshSys: () => void; onGet: () => void;
  onStarted: () => void;
}) {
  const [updates, setUpdates] = useState<Record<string, ModelUpdate> | null>(null);
  const [checking, setChecking] = useState(false);
  const [confirm, setConfirm] = useState<InstalledModel | null>(null);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");

  if (!models) return <div className="muted">Loading…</div>;
  if (!models.length) {
    return <div className="empty"><div className="big">📦</div>No models yet.
      <div style={{ marginTop: 14 }}><button className="btn primary" onClick={onGet}>Find a chat model</button></div></div>;
  }
  const check = async () => {
    setChecking(true);
    try { setUpdates(await api.updates()); } catch (e) { setErr((e as Error).message); } finally { setChecking(false); }
  };
  const load = async (m: InstalledModel) => {
    setBusy(m.id); setErr("");
    try { await api.load(m.id, sys?.llm.ctx || 8192); } catch (e) { setErr((e as Error).message); }
    finally { setBusy(""); refreshSys(); reload(); }
  };
  return (
    <div className="stack">
      <div className="row wrap">
        <span className="hint grow">VRAM shown is an estimate for 8k memory. Green fits your GPU, yellow is tight, red is too big.</span>
        <button className="btn small" onClick={() => api.scanModels().then(reload)} title="Pick up .gguf files you copied in yourself">Rescan folder</button>
        <button className="btn small" onClick={check} disabled={checking}><IconRefresh /> {checking ? "Checking…" : "Check for updates"}</button>
      </div>
      {err && <div className="notice bad">{err}</div>}
      <div className="list">
        {models.map((m) => {
          const loaded = sys?.llm.model_id === m.id && sys.llm.state === "ready";
          const upd = updates?.[m.id];
          return (
            <div className="item" key={m.id}>
              <div className="grow">
                <div className="title">{m.name}</div>
                <div className="sub">{m.repo === "local" ? "Added by hand" : m.repo} · {fmtBytes(m.size_bytes)}
                  {m.info.context_length ? ` · up to ${Math.round(m.info.context_length / 1024)}k memory` : ""}</div>
              </div>
              <FitBadge fit={m.fit} text={m.fit_text} need={m.need_mb} />
              {upd?.update && <>
                <span className={"badge " + (upd.fit || "accent")} title="A newer version of this file is on Hugging Face">
                  Update available{upd.need_mb ? ` · ${fmtGB(upd.need_mb)} VRAM` : ""}{upd.fit === "too_big" ? " · too big now" : ""}</span>
                <button className="btn small primary" disabled={!!busy} onClick={async () => {
                  setErr(""); try { await api.updateChatModel(m.id); onStarted(); reload(); refreshSys(); } catch (e) { setErr((e as Error).message); }
                }}>Update</button></>}
              {upd && !upd.update && !upd.error && <span className="badge">Up to date</span>}
              {loaded ? <span className="badge fits">● Loaded</span>
                : <button className="btn small" disabled={!!busy} onClick={() => load(m)}>{busy === m.id ? <><span className="spinner" /> Loading…</> : "Load"}</button>}
              <button className="icon-btn" title="Delete" onClick={() => setConfirm(m)}><IconTrash /></button>
            </div>
          );
        })}
      </div>
      {confirm && (
        <Modal title="Delete this model?" onClose={() => setConfirm(null)}>
          <p className="muted">{confirm.name} ({fmtBytes(confirm.size_bytes)}) will be removed from your disk. You can download it again later.</p>
          <div className="row" style={{ justifyContent: "flex-end" }}>
            <button className="btn ghost" onClick={() => setConfirm(null)}>Keep it</button>
            <button className="btn danger" onClick={async () => { await api.deleteModel(confirm.id); setConfirm(null); reload(); refreshSys(); }}>Delete</button>
          </div>
        </Modal>
      )}
    </div>
  );
}

function Browse({ sys, onStarted }: { sys: SystemInfo | null; onStarted: () => void }) {
  const [q, setQ] = useState("");
  const [sort, setSort] = useState("trending");
  const [results, setResults] = useState<HubResult[] | null>(null);
  const [err, setErr] = useState("");
  const [open, setOpen] = useState<string | null>(null);

  const search = useCallback(async (query: string, s: string) => {
    setErr(""); setResults(null);
    try { setResults(await api.hubSearch(query, s)); } catch (e) { setErr((e as Error).message); setResults([]); }
  }, []);
  useEffect(() => { search("", "trending"); }, [search]);

  return (
    <div>
      <form className="search" onSubmit={(e) => { e.preventDefault(); search(q, sort); }}>
        <input type="text" placeholder="Search Hugging Face (e.g. Mistral, Qwen, story, uncensored)" value={q} onChange={(e) => setQ(e.target.value)} />
        <select value={sort} onChange={(e) => { setSort(e.target.value); search(q, e.target.value); }} aria-label="Sort">
          <option value="trending">Trending</option><option value="downloads">Most downloaded</option>
          <option value="likes">Most liked</option><option value="new">Recently updated</option>
        </select>
        <button className="btn primary" type="submit">Search</button>
      </form>
      <div className="row wrap" style={{ marginBottom: 16, gap: 6 }}>
        {QUICK.map((t) => <button key={t} className="btn small ghost" onClick={() => { setQ(t); search(t, sort); }}>{t}</button>)}
      </div>
      {!sys?.gpu.available && <div className="notice warn" style={{ marginBottom: 14 }}>Burrow can't see your GPU, so it can't tell what will fit. {sys?.gpu.reason}</div>}
      {err && <div className="notice bad">{err}</div>}
      {results === null ? <div className="muted"><span className="spinner" /> Searching…</div>
        : results.length === 0 && !err ? <div className="empty">Nothing found. Try another word.</div>
          : (
            <div className="list">
              {results.map((r) => (
                <div key={r.repo} className="item clickable" onClick={() => setOpen(r.repo)}>
                  <div className="grow">
                    <div className="title">{r.name}</div>
                    <div className="sub">by {r.author}{r.updated ? ` · updated ${new Date(r.updated).toLocaleDateString()}` : ""}</div>
                  </div>
                  {r.gated && <span className="badge tight" title="Needs a Hugging Face account and token">Login needed</span>}
                  <span className="sub row" style={{ gap: 4 }}><IconDownload className="ico" />{fmtNum(r.downloads)}</span>
                  <span className="sub row" style={{ gap: 4 }}><IconHeart className="ico" />{fmtNum(r.likes)}</span>
                </div>
              ))}
            </div>
          )}
      {open && <RepoModal repo={open} onClose={() => setOpen(null)} onStarted={() => { onStarted(); setOpen(null); }} />}
    </div>
  );
}

function RepoModal({ repo, onClose, onStarted }: { repo: string; onClose: () => void; onStarted: () => void }) {
  const [data, setData] = useState<HubRepo | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { api.hubRepo(repo).then(setData).catch((e) => setErr(e.message)); }, [repo]);
  const get = async (f: HubRepo["files"][number]) => {
    setErr("");
    try { await api.download(repo, f); onStarted(); } catch (e) { setErr((e as Error).message); }
  };
  return (
    <Modal title={repo.split("/")[1] ?? repo} onClose={onClose}>
      <div className="stack">
        <div className="row wrap" style={{ gap: 6 }}>
          <a href={`https://huggingface.co/${repo}`} target="_blank" rel="noreferrer">View on Hugging Face ↗</a>
          {data?.license && <span className="badge">License: {data.license}</span>}
          {data?.gated && <span className="badge tight">Login needed</span>}
        </div>
        <div className="hint">Each file is the same model at a different quality. Bigger = smarter but uses more VRAM.
          Q4_K_M is the usual sweet spot. ⭐ marks the best pick for your GPU (at 8k memory), and 🖼 means it
          leaves room to run an image model at the same time (for story mode).</div>
        {err && <div className="notice bad">{err}</div>}
        {!data && !err && <div className="muted"><span className="spinner" /> Loading files…</div>}
        {data && data.files.length === 0 && <div className="notice">No .gguf chat model files in this repo.</div>}
        <div className="list">
          {data?.files.map((f) => (
            <div className="item" key={f.key} style={{ padding: "10px 12px" }}>
              <span className="quant">{f.quant}</span>
              {f.recommended && <span title="Best pick for your GPU">⭐</span>}
              {f.room_for_images && <span title="Leaves room for an image model at the same time">🖼</span>}
              <div className="grow sub">{fmtBytes(f.size_bytes)}{f.parts > 1 ? ` · ${f.parts} parts` : ""}</div>
              <FitBadge fit={f.fit} text={f.fit_text} need={f.need_mb} />
              {f.installed ? <span className="badge fits">Installed</span>
                : <button className={"btn small" + (f.recommended ? " primary" : "")} onClick={() => get(f)}
                  title={f.fit === "too_big" ? "Too big to run fully on your GPU. It would be slow." : "Download"}>
                  <IconDownload /> Download</button>}
            </div>
          ))}
        </div>
      </div>
    </Modal>
  );
}
