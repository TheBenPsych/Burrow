// v1.1.0: Models → Video, voice & more. Every model Burrow uses besides chat and picture models (video, voices,
// music and sound, picture tools, 3D, small helpers), each with its size, fit, state and the page that uses it.
import { ReactNode, useCallback, useEffect, useState } from "react";
import { ExtraItem, Extras, extrasApi } from "../recommend";
import { fmtGB } from "../api";
import { IconBox, IconCheck, IconChevronRight, IconDownload, IconImage, IconMusic, IconVideo, IconWand } from "./icons";
import { ErrorNote } from "./CopyForClaude";
import "../setups.css";

const GROUP_ICON: Record<string, ReactNode> = {
  video: <IconVideo className="ico" />, sound: <IconMusic className="ico" />, edit: <IconImage className="ico" />,
  "3d": <IconBox className="ico" />, helpers: <IconWand className="ico" />,
};
const FIT_WORDS: Record<string, string> = { fits: "Fits your card", tight: "Fits (just)", too_big: "Too big for your card", cpu: "Runs on the processor" };

export function ToolModels({ go, onStarted, reloadKey }: { go: (page: string, id?: string) => void; onStarted: () => void; reloadKey: number }) {
  const [data, setData] = useState<Extras | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState("");
  const [group, setGroup] = useState("all");
  const [onlyMine, setOnlyMine] = useState(false);

  const load = useCallback(() => extrasApi.list().then((d) => { setData(d); setErr(""); }).catch((e) => setErr((e as Error).message)), []);
  useEffect(() => { load(); }, [load, reloadKey]);
  // Keep progress moving while something downloads.
  useEffect(() => {
    if (!data?.items.some((i) => i.downloading)) return;
    const t = setInterval(() => { if (!document.hidden) load(); }, 2500);
    return () => clearInterval(t);
  }, [data, load]);

  const get = async (i: ExtraItem) => {
    setBusy(i.id); setErr("");
    try { const r = await extrasApi.install(i.id); setData((d) => d && { ...d, items: r.items }); onStarted(); }
    catch (e) { setErr((e as Error).message); }
    setBusy("");
  };

  if (!data) return err ? <ErrorNote>{err}</ErrorNote> : <div className="empty"><span className="spinner" /> Loading…</div>;
  const groups = data.groups.filter((g) => data.items.some((i) => i.group === g.id));
  const visible = (g: string) => data.items.filter((i) => i.group === g && (!onlyMine || i.ready || i.downloading));

  return (
    <div className="tm">
      <div className="tm-intro">
        <p>Besides chat and picture models, Burrow's tools use these. Each tool also offers its own models when you first open it,
          so you only need this page to get things ahead of time or see what you have.
          {" "}<b>{data.installed} of {data.total}</b> installed.</p>
        <label className="toggle hint"><input type="checkbox" checked={onlyMine} onChange={(e) => setOnlyMine(e.target.checked)} /> Only show what I have</label>
      </div>
      <div className="sg-filters" role="tablist" aria-label="Show">
        <button role="tab" aria-selected={group === "all"} className={"chip" + (group === "all" ? " on" : "")} onClick={() => setGroup("all")}>
          Everything<span className="n">{data.items.length}</span></button>
        {groups.map((g) => (
          <button key={g.id} role="tab" aria-selected={group === g.id} className={"chip" + (group === g.id ? " on" : "")} onClick={() => setGroup(g.id)}>
            {GROUP_ICON[g.id]} {g.label}<span className="n">{data.items.filter((i) => i.group === g.id).length}</span></button>))}
      </div>
      {err && <ErrorNote>{err}</ErrorNote>}
      {groups.filter((g) => group === "all" || group === g.id).map((g) => {
        const list = visible(g.id);
        if (!list.length) return null;
        return (
          <section key={g.id} className="sg-section">
            <div className="sg-section-head"><h3>{GROUP_ICON[g.id]} {g.label}</h3><span className="hint">{g.about}</span></div>
            <div className="tm-grid">
              {list.map((i) => <ToolCard key={i.id} i={i} busy={busy === i.id} onGet={() => get(i)}
                onOpen={() => go(i.page, i.page_section)} />)}
            </div>
          </section>);
      })}
    </div>
  );
}

function ToolCard({ i, busy, onGet, onOpen }: { i: ExtraItem; busy: boolean; onGet: () => void; onOpen: () => void }) {
  const pct = i.progress !== null && i.progress !== undefined ? Math.round(i.progress * 100) : null;
  return (
    <div className={"tm-card" + (i.ready ? " ready" : "")}>
      <div className="tm-card-top">
        <h4>{i.label}</h4>
        {i.recommended && !i.ready && <span className="badge accent">Best pick</span>}
      </div>
      <p className="tm-about">{i.about}</p>
      <div className="tm-meta">
        {i.size_mb > 0 && <span>{fmtGB(i.size_mb)}</span>}
        {FIT_WORDS[i.fit] && <span className={"badge " + (i.fit === "cpu" ? "" : i.fit)}>{FIT_WORDS[i.fit]}</span>}
        {i.gated && <span className="badge tight" title="Its makers ask for a free Hugging Face sign-in first">Needs sign-in</span>}
      </div>
      {i.downloading && <div className="tm-progress">
        <div className="progress"><div style={{ width: `${pct ?? 5}%` }} /></div>
        <span className="hint">{i.status || "Downloading"}{pct !== null ? ` · ${pct}%` : ""}</span></div>}
      {i.error && <ErrorNote>{i.error}</ErrorNote>}
      {i.needs && !i.ready && <div className="hint">{i.needs}</div>}
      <div className="tm-foot">
        {i.ready ? <span className="badge fits"><IconCheck className="ico" /> Installed</span>
          : i.auto ? <span className="hint">Downloads by itself when needed</span>
            : i.downloading ? <span className="hint">Downloading…</span>
              : <button className="btn small primary" disabled={busy || i.fit === "too_big" || !!i.needs} onClick={onGet}
                title={i.fit === "too_big" ? "Too big for your graphics card" : "Download it now"}>
                <IconDownload /> {busy ? "Starting…" : `Get it${i.missing_mb ? ` (${fmtGB(i.missing_mb)})` : ""}`}</button>}
        <span className="grow" />
        <button className="linkish tm-open" onClick={onOpen}>Open {i.page_label} <IconChevronRight className="ico" /></button>
      </div>
    </div>
  );
}
