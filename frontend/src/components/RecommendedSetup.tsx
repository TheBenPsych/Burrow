// A recommended setup card with one-click install. Used on the Setups page and when starting a new project.
import { useEffect, useState } from "react";
import { MODE_TEXT, RecInstallResult, RecOverview, RecProject, SLOT_LABEL, recApi } from "../recommend";
import "../setups.css";
import { ErrorNote } from "./CopyForClaude";
import { api } from "../api";
import { Glyph } from "./glyphs";
import { IconCheck, IconDownload, IconX } from "./icons";

const FIT_TEXT: Record<string, string> = {
  fits: "Fits your card", tight: "Fits (just)", too_big: "Too big for your card", unknown: "", soon: "Coming in Stage 5",
};

export function SetupCard({ project, onInstalled, startHere = false }: {
  project: RecProject; onInstalled?: (r: RecInstallResult) => void; startHere?: boolean;
}) {
  const s = project.setup;
  const [busy, setBusy] = useState(false);
  const [applySettings, setApplySettings] = useState(true);
  const [result, setResult] = useState<RecInstallResult | null>(null);
  const [err, setErr] = useState("");
  const [getting, setGetting] = useState("");
  const [gotten, setGotten] = useState<Record<string, string>>({});
  if (!s) return null;
  const real = s.picks.filter((p) => !p.soon);
  const tooBig = real.some((p) => p.fit === "too_big");

  const install = async () => {
    setBusy(true); setErr(""); setResult(null);
    try {
      const r = await recApi.install(s.id, applySettings);
      setResult(r);
      onInstalled?.(r);
    } catch (e: any) { setErr(e.message); }
    setBusy(false);
  };

  const getAlt = async (key: string) => {  // v0.55.0: one chat model from "Other strong picks"
    setGetting(key); setErr("");
    try {
      const r = await recApi.getModel(key);
      setGotten((g) => ({ ...g, [key]: r.state === "installed" ? "Already downloaded." : "Downloading. Watch it on the Models page." }));
      onInstalled?.({} as RecInstallResult);
    } catch (e: any) { setErr(e.message); }
    setGetting("");
  };

  return (
    <div className={"card setup-card" + (startHere ? " start-here" : "")}>
      <div className="setup-head">
        <span className="setup-icon" aria-hidden><Glyph v={project.icon} fallback="sparkles" /></span>
        <div className="grow">
          <h2>{project.label}
            {startHere && <span className="badge accent">Start here</span>}
            {s.variant === "uncensored" && <span className="badge">Uncensored</span>}
            {s.ready && <span className="badge fits">Installed</span>}
          </h2>
          <div className="hint">{project.about}</div>
        </div>
      </div>
      {s.summary && <p className="setup-summary">{s.summary}</p>}
      <div className="setup-picks">
        {s.picks.map((p) => (
          <div key={p.slot + p.key} className="setup-pick">
            <div className="lbl">{SLOT_LABEL[p.slot]}</div>
            <div className="row wrap" style={{ gap: 8 }}>
              <a className="pick-name" href={p.link || undefined} target="_blank" rel="noreferrer">{p.name}</a>
              {p.quant && <span className="badge" title="Size option (quantization)">{p.quant}</span>}
              {!p.soon && <span className="badge">{p.size_gb.toFixed(1)} GB</span>}
              {FIT_TEXT[p.fit] && <span className={"badge " + p.fit}>
                {s.own_card || p.fit === "soon" ? FIT_TEXT[p.fit] : FIT_TEXT[p.fit].replace("your card", "this size")}</span>}
              {p.installed && <span className="badge fits"><IconCheck className="ico" /> Downloaded</span>}
              {p.trained_fit !== undefined && (p.trained_fit > 0
                ? <span className="badge fits" title="Your trained character looks work on this model">Fits your trained looks</span>
                : <span className="badge too_big" title="Your trained character looks were made on a different family of models">Your trained looks won't show here</span>)}
            </div>
            <div className="sub">{p.why}</div>
          </div>
        ))}
      </div>
      {!!s.alternatives?.length && <div className="setup-picks">
        <div className="lbl">Other strong picks for this</div>
        {s.alternatives.map((p) => (
          <div key={"alt" + p.key} className="setup-pick">
            <div className="row wrap" style={{ gap: 8 }}>
              <a className="pick-name" href={p.link || undefined} target="_blank" rel="noreferrer">{p.name}</a>
              {p.slot === "chat" && p.quant && <span className="badge" title="Size option (quantization)">{p.quant}</span>}
              <span className="badge">{p.size_gb.toFixed(1)} GB</span>
              {p.slot === "chat" && FIT_TEXT[p.fit] && <span className={"badge " + p.fit}>{FIT_TEXT[p.fit]}</span>}
              {p.trained_fit !== undefined && (p.trained_fit > 0
                ? <span className="badge fits">Fits your trained looks</span>
                : <span className="badge too_big">Your trained looks won't show here</span>)}
              {p.installed ? <span className="badge fits"><IconCheck className="ico" /> Downloaded</span>
                : p.civitai_model ? <button className="btn small" onClick={() => api.downloadCivitaiModel(p.civitai_model!)
                  .then(() => onInstalled?.({} as RecInstallResult)).catch((e) => setErr((e as Error).message))}><IconDownload /> Get</button>
                : p.slot === "chat" && p.fit !== "too_big" && <button className="btn small" disabled={getting === p.key}
                  onClick={() => getAlt(p.key)}><IconDownload /> {getting === p.key ? "Starting…" : "Get"}</button>}
            </div>
            <div className="sub">{p.why}</div>
            {gotten[p.key] && <div className="hint"><IconDownload className="ico" /> {gotten[p.key]}</div>}
          </div>
        ))}
      </div>}
      <div className="hint setup-mode">{MODE_TEXT[s.mode]}</div>
      {s.instant && <InstantChoice s={s.instant} onInstalled={onInstalled} />}
      {s.chat.ctx && <div className="hint">Recommended settings: memory (context) {s.chat.ctx.toLocaleString()} tokens
        {s.chat.temperature !== undefined && <>, creativity (temperature) {s.chat.temperature}</>}.</div>}
      {s.tips.length > 0 && <ul className="setup-tips">{s.tips.map((t) => <li key={t}>{t}</li>)}</ul>}
      {real.length > 0 && !s.ready && (
        <div className="row wrap setup-actions">
          <button className="btn primary" disabled={busy || tooBig} onClick={install}>
            {busy ? "Starting…" : `Install this setup${s.download_gb ? ` (${s.download_gb.toFixed(1)} GB)` : ""}`}</button>
          {s.chat.ctx && <label className="toggle hint">
            <input type="checkbox" checked={applySettings} onChange={(e) => setApplySettings(e.target.checked)} />
            Also use the recommended chat settings</label>}
        </div>
      )}
      {err && <ErrorNote>{err}</ErrorNote>}
      {result && (
        <div className={"notice" + (result.results.some((r) => r.state === "error") ? " warn" : "")}>
          {result.results.map((r) => (
            <div key={r.slot}>
              {r.state === "started" && <><IconDownload className="ico" /> {r.name}: downloading. Watch it on the Models page.</>}
              {r.state === "installed" && <><IconCheck className="ico" /> {r.name}: already downloaded.</>}
              {r.state === "soon" && `${r.name}: arrives with video in Stage 5.`}
              {r.state === "error" && <><IconX className="ico" /> {r.name}: {r.error}</>}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

/** A compact picker for the new-project dialog: choose a kind of project, see its setup, install it. */
export function RecommendedSetup({ defaultProject = "allround" }: { defaultProject?: string }) {
  const [data, setData] = useState<RecOverview | null>(null);
  const [pick, setPick] = useState(defaultProject);
  const [open, setOpen] = useState(false);
  useEffect(() => { recApi.overview().then(setData).catch(() => {}); }, []);
  if (!data) return null;
  const project = data.projects.find((p) => p.id === pick) || data.projects[0];
  return (
    <div className="rec-inline">
      <label className="toggle">
        <input type="checkbox" checked={open} onChange={(e) => setOpen(e.target.checked)} />
        Use a recommended setup (picks the best models for your graphics card)</label>
      {open && <>
        <div className="row wrap" style={{ gap: 6, margin: "10px 0" }}>
          {data.projects.filter((p) => !p.soon).map((p) => (
            <button key={p.id} type="button" className={"btn small" + (p.id === project.id ? " primary" : " ghost")}
              onClick={() => setPick(p.id)}><Glyph v={p.icon} fallback="sparkles" /> {p.label}</button>
          ))}
        </div>
        <SetupCard project={project} />
      </>}
    </div>
  );
}

/** v1.2.1 (batch 27, 6) the "instant pictures" choice beside a story setup: smaller writer, no swaps. */
export function InstantChoice({ s, onInstalled }: { s: NonNullable<RecProject["setup"]>; onInstalled?: (r: RecInstallResult) => void }) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const tooBig = s.picks.some((p) => p.fit === "too_big");
  if (!open) return <button className="btn ghost small" style={{ marginTop: 8 }} onClick={() => setOpen(true)}>
    Or: instant pictures (no waiting for swaps)…</button>;
  return (
    <div className="setup-picks" style={{ marginTop: 8 }}>
      <div className="lbl">Instant pictures option {s.applied && <span className="badge fits">In use</span>}</div>
      <p className="hint">{s.summary}</p>
      {s.picks.map((p) => (
        <div key={"inst" + p.slot + p.key} className="row wrap" style={{ gap: 8 }}>
          <span className="lbl">{SLOT_LABEL[p.slot]}</span><span className="pick-name">{p.name}</span>
          <span className="badge">{p.size_gb.toFixed(1)} GB</span>
          {p.installed && <span className="badge fits"><IconCheck className="ico" /> Downloaded</span>}
        </div>))}
      <div className="hint">{MODE_TEXT[s.mode]}</div>
      {!s.applied && <button className="btn small" disabled={busy || tooBig} style={{ marginTop: 6 }} onClick={async () => {
        setBusy(true); setErr("");
        try { const r = await recApi.install(s.id, true); setMsg(s.download_gb ? "Downloading. Watch it on the Models page." : "Set up."); onInstalled?.(r); }
        catch (e) { setErr((e as Error).message); }
        setBusy(false);
      }}>{busy ? "Starting…" : `Use instant pictures${s.download_gb ? ` (${s.download_gb.toFixed(1)} GB)` : ""}`}</button>}
      {msg && <div className="hint">{msg}</div>}
      {err && <ErrorNote>{err}</ErrorNote>}
    </div>
  );
}
