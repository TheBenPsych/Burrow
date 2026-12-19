// v1.1.0: Models → Recommended. Every recommended setup as a tile (what it does, the models in it, the download
// size and whether it fits), a filter by kind, and a big details window with one-click install. Replaces the old
// one-long-column "Recommended setups" page, which now opens here.
import { ReactNode, useCallback, useEffect, useMemo, useState } from "react";
import { InstantChoice } from "./RecommendedSetup";
import { MODE_TEXT, RecInstallResult, RecOverview, RecPick, RecProject, RecSetup, SLOT_LABEL, recApi } from "../recommend";
import { api } from "../api";
import { Glyph } from "./glyphs";
import { IconChat, IconCheck, IconChevronRight, IconChip, IconDownload, IconImage, IconRefresh, IconSpark, IconVideo, IconX } from "./icons";
import { ErrorNote } from "./CopyForClaude";
import { useMemoryLimitChange } from "./MemorySlider";
import { Modal } from "./Modal";
import { ChatPicks } from "./ChatPicks";
import { CivitaiKeyBox } from "./CivitaiKey";
import "../setups.css";

type Filter = "all" | "chat" | "pictures" | "video" | "coding";
const FILTERS: { id: Filter; label: string }[] = [
  { id: "all", label: "Everything" }, { id: "chat", label: "Chat & stories" }, { id: "pictures", label: "Pictures" },
  { id: "video", label: "Video" }, { id: "coding", label: "Coding" },
];
const KIND_OF: Record<string, Filter> = {
  allround: "chat", story: "chat", anime: "pictures", realistic: "pictures", pictures: "pictures", video: "video", coding: "coding",
};
const MODE_SHORT: Record<RecSetup["mode"], string> = {
  swap: "Takes turns on the card", together: "Runs all at once", chat_only: "Chat only", image_only: "Pictures only",
  video_only: "Video",
};
const FIT_WORDS: Record<string, string> = { fits: "Fits your card", tight: "Fits (just)", too_big: "Too big for this card" };

export function roleIcon(p: RecPick): ReactNode {
  if (p.role === "chat") return <IconChat className="ico" />;
  if (p.role === "image") return <IconImage className="ico" />;
  if (p.role === "lora") return <IconSpark className="ico" />;
  return <IconVideo className="ico" />;
}

function setupFit(s: RecSetup): string {
  const real = s.picks.filter((p) => !p.soon);
  if (real.some((p) => p.fit === "too_big")) return "too_big";
  if (real.some((p) => p.fit === "tight")) return "tight";
  return real.length ? "fits" : "unknown";
}

export function SetupGallery({ go, onStarted }: { go: (page: string, id?: string) => void; onStarted: () => void }) {
  const [data, setData] = useState<RecOverview | null>(null);
  const [tier, setTier] = useState<string | undefined>(undefined);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [filter, setFilter] = useState<Filter>("all");
  const [open, setOpen] = useState<string | null>(null);
  const [started, setStarted] = useState<Record<string, boolean>>({});
  const [note, setNote] = useState<{ label: string; r: RecInstallResult } | null>(null);

  const load = useCallback((o: { uncensored?: boolean; tier?: string; refresh?: boolean } = {}) => {
    setBusy(true);
    return recApi.overview(o).then((d) => { setData(d); setErr(""); }).catch((e) => setErr((e as Error).message)).finally(() => setBusy(false));
  }, []);
  useEffect(() => { load(); }, [load]);
  const reload = () => load({ uncensored: data?.uncensored, tier });
  useMemoryLimitChange(() => { setTier(undefined); load({ uncensored: data?.uncensored }); });  // 2026-12-19: the slider can change the card's tier

  const setUncensored = async (v: boolean) => { await recApi.setUncensored(v).catch(() => {}); load({ uncensored: v, tier }); };
  const pickTier = (t: string) => { setTier(t); load({ uncensored: data?.uncensored, tier: t }); };

  const projects = useMemo(() => (data?.projects || []).filter((p) => p.setup), [data]);
  const shown = projects.filter((p) => filter === "all" || KIND_OF[p.id] === filter);
  const featured = filter === "all" ? shown.find((p) => p.default) : undefined;
  const rest = shown.filter((p) => p !== featured);
  const counts = useMemo(() => {
    const c: Record<string, number> = { all: projects.length };
    for (const p of projects) c[KIND_OF[p.id] || "all"] = (c[KIND_OF[p.id] || "all"] || 0) + (KIND_OF[p.id] ? 1 : 0);
    return c;
  }, [projects]);
  const openProject = projects.find((p) => p.id === open) || null;
  const installedCount = projects.filter((p) => p.setup?.ready).length;

  if (!data) return err ? <ErrorNote>{err}</ErrorNote> : <div className="empty"><span className="spinner" /> Loading the picks for your PC…</div>;
  const tierInfo = data.tiers.find((t) => t.id === data.tier);

  return (
    <div className="sg">
      <div className="sg-hero">
        <div className="sg-hero-text">
          <div className="sg-eyebrow"><IconChip className="ico" /> {data.detected_tier ? data.gpu_name : "Graphics card not found"}</div>
          <h2>What do you want to make?</h2>
          <p>Pick a setup and Burrow downloads the best models for {data.detected_tier ? "your graphics card" : "the card size you choose"},
            with the right settings. {installedCount > 0 && <b>{installedCount} of {projects.length} installed. </b>}
            The picks are checked against new releases every day (last change {data.updated}).</p>
        </div>
        <div className="sg-hero-controls">
          <div className="seg" role="radiogroup" aria-label="Censorship">
            <button role="radio" aria-checked={!data.uncensored} className={!data.uncensored ? "on" : ""} onClick={() => setUncensored(false)}
              title="Models with the usual safety rules">Standard</button>
            <button role="radio" aria-checked={data.uncensored} className={data.uncensored ? "on" : ""} onClick={() => setUncensored(true)}
              title="Models with the refusals removed, for adult stories and pictures">Uncensored</button>
          </div>
          <label className="sg-tier">
            <span>Card memory</span>
            <select value={data.tier} onChange={(e) => pickTier(e.target.value)}>
              {data.tiers.map((t) => <option key={t.id} value={t.id}>{t.label}{t.id === data.detected_tier ? " (your card)" : ""}</option>)}
            </select>
          </label>
          <button className="btn small ghost" disabled={busy} onClick={() => load({ uncensored: data.uncensored, tier, refresh: true })}
            title="Get the newest list from GitHub now"><IconRefresh className="ico" /> {busy ? "Checking…" : "Check for newer picks"}</button>
        </div>
      </div>
      {data.tier !== data.detected_tier && tierInfo && <div className="notice">Showing picks for {tierInfo.label} cards ({tierInfo.examples}).
        {data.detected_tier && <> <button className="linkish" onClick={() => pickTier(data.detected_tier!)}>Back to your card</button></>}</div>}
      {data.error && <div className="hint">{data.error}</div>}
      {err && <ErrorNote>{err}</ErrorNote>}
      {note && <div className={"notice sg-started" + (note.r.results.some((x) => x.state === "error") ? " warn" : "")}>
        <div className="row" style={{ alignItems: "flex-start" }}>
          <div className="grow">
            <b>{note.label}:</b> {note.r.results.filter((x) => x.state === "started").length > 0
              ? "downloading now. Progress is in Downloads at the top of this page." : "everything was already downloaded."}
            {note.r.results.map((x) => (
              <div key={x.slot} className="hint">
                {x.state === "started" && <><IconDownload className="ico" /> {x.name}</>}
                {x.state === "installed" && <><IconCheck className="ico" /> {x.name}: already downloaded</>}
                {x.state === "error" && <><IconX className="ico" /> {x.name}: {x.error}</>}
              </div>))}
          </div>
          <button className="icon-btn" title="Hide" onClick={() => setNote(null)}><IconX /></button>
        </div>
      </div>}
      {data.newer.length > 0 && <div className="notice warn">Better models are now recommended for: {data.newer.map((n) => n.label).join(", ")}.
        Press Get it to download them. Your old models stay until you delete them in My models.
        {/* v1.2.3 (Ben: "a quick way to press yes"): one press per setup, no hunting for its Install button */}
        <div className="row" style={{ marginTop: 8, flexWrap: "wrap" }}>
          {data.newer.map((n) => <button key={n.id} className="btn small primary" disabled={!!started["new:" + n.id]} onClick={async () => {
            setErr("");
            try { await recApi.install(n.id); setStarted((s) => ({ ...s, ["new:" + n.id]: true })); onStarted(); reload(); }
            catch (e) { setErr((e as Error).message); }
          }}>{started["new:" + n.id] ? `Getting ${n.label}…` : `Get it: ${n.label}`}</button>)}
        </div></div>}

      <div className="sg-filters" role="tablist" aria-label="Show setups for">
        {FILTERS.filter((f) => f.id === "all" || counts[f.id]).map((f) => (
          <button key={f.id} role="tab" aria-selected={filter === f.id} className={"chip" + (filter === f.id ? " on" : "")}
            onClick={() => setFilter(f.id)}>{f.label}<span className="n">{counts[f.id] || 0}</span></button>))}
      </div>

      {featured && <SetupTile project={featured} featured started={!!started[featured.id]} onOpen={() => setOpen(featured.id)} />}
      <div className="sg-grid">
        {rest.map((p) => <SetupTile key={p.id} project={p} started={!!started[p.id]}
          onOpen={() => (p.setup!.picks.some((x) => !x.soon) ? setOpen(p.id) : go("models", "tools"))} />)}
      </div>

      <div className="sg-section">
        <div className="sg-section-head">
          <h3>Just one chat model</h3>
          <span className="hint">The best single chat models for your card, fastest first, then bigger ones that borrow some normal RAM.</span>
        </div>
        <ChatPicks go={go} onStarted={onStarted} external={data} />
      </div>

      {openProject && <SetupDetail project={openProject} onClose={() => setOpen(null)}
        onInstalled={(r) => {
          onStarted(); reload();
          if (!r?.results) return;
          setStarted((s) => ({ ...s, [openProject.id]: true }));
          // v1.2.2 (Ben): once the downloads start, close the window and show them at the top of the page
          if (r.results.some((x) => x.state === "started" || x.state === "installed")) {
            setNote({ label: openProject.label, r }); setOpen(null);
            document.querySelector(".models-page")?.scrollTo({ top: 0, behavior: "smooth" });
          }
        }} />}
    </div>
  );
}

function SetupTile({ project, featured, started, onOpen }: { project: RecProject; featured?: boolean; started: boolean; onOpen: () => void }) {
  const s = project.setup!;
  const fitNow = setupFit(s);
  const parts = s.picks.filter((p) => !p.soon);
  return (
    <button type="button" className={"sg-tile" + (featured ? " featured" : "") + (s.ready ? " ready" : "")} onClick={onOpen}>
      <div className="sg-tile-top">
        <span className="sg-ico" aria-hidden><Glyph v={project.icon} fallback="sparkles" /></span>
        <div className="sg-tile-badges">
          {featured && <span className="badge accent">Start here</span>}
          {s.variant === "uncensored" && <span className="badge">Uncensored</span>}
          {s.ready ? <span className="badge fits"><IconCheck className="ico" /> Installed</span>
            : started ? <span className="badge accent"><IconDownload className="ico" /> Downloading</span>
              : fitNow !== "unknown" && <span className={"badge " + fitNow}>{FIT_WORDS[fitNow]}</span>}
        </div>
      </div>
      <div className="sg-tile-body">
        <h3>{project.label}</h3>
        <p className="sg-about">{featured && s.summary ? s.summary : project.about}</p>
        <ul className="sg-parts">
          {parts.map((p) => (
            <li key={p.slot + p.key} className={p.installed ? "have" : ""}>
              <span className="sg-part-ico">{roleIcon(p)}</span>
              <span className="sg-part-name">{p.name}</span>
              <span className="sg-part-size">{p.installed ? <IconCheck className="ico" /> : `${p.size_gb.toFixed(1)} GB`}</span>
            </li>))}
          {parts.length === 0 && <li className="soon"><IconVideo className="ico" /> Video models are in Video, voice & more</li>}
        </ul>
      </div>
      <div className="sg-foot">
        <span>{[s.ready ? "Everything downloaded" : s.download_gb ? `${s.download_gb.toFixed(1)} GB to download` : "",
          MODE_SHORT[s.mode]].filter(Boolean).join(" · ")}</span>
        <span className="sg-go">{parts.length ? "See setup" : "Open"} <IconChevronRight className="ico" /></span>
      </div>
    </button>
  );
}

function SetupDetail({ project, onClose, onInstalled }: { project: RecProject; onClose: () => void; onInstalled: (r: RecInstallResult | null) => void }) {
  const s = project.setup!;
  const [busy, setBusy] = useState(false);
  const [applySettings, setApplySettings] = useState(true);
  const [result, setResult] = useState<RecInstallResult | null>(null);
  const [err, setErr] = useState("");
  const [getting, setGetting] = useState("");
  const [gotten, setGotten] = useState<Record<string, string>>({});
  const real = s.picks.filter((p) => !p.soon);
  const tooBig = real.some((p) => p.fit === "too_big");
  const [keyStep, setKeyStep] = useState(!!s.needs_civitai_key);  // v1.2.3: ask for the Civitai key first

  const install = async () => {
    setBusy(true); setErr(""); setResult(null);
    try { const r = await recApi.install(s.id, applySettings); setResult(r); onInstalled(r); } catch (e) { setErr((e as Error).message); }
    setBusy(false);
  };
  const getAlt = async (p: RecPick) => {
    setGetting(p.key); setErr("");
    try {
      if (p.civitai_model) { await api.downloadCivitaiModel(p.civitai_model); setGotten((g) => ({ ...g, [p.key]: "Downloading." })); }
      else {
        const r = await recApi.getModel(p.key);
        setGotten((g) => ({ ...g, [p.key]: r.state === "installed" ? "Already downloaded." : "Downloading." }));
      }
      onInstalled(null);
    } catch (e) { setErr((e as Error).message); }
    setGetting("");
  };

  return (
    <Modal title={project.label} onClose={onClose} wide>
      <div className="sgd">
        <div className="sgd-head">
          <span className="sg-ico big" aria-hidden><Glyph v={project.icon} fallback="sparkles" /></span>
          <div className="grow">
            <div className="row wrap" style={{ gap: 6 }}>
              {project.default && <span className="badge accent">Start here</span>}
              {s.variant === "uncensored" && <span className="badge">Uncensored</span>}
              {s.ready && <span className="badge fits"><IconCheck className="ico" /> Installed</span>}
              <span className="badge">{MODE_SHORT[s.mode]}</span>
            </div>
            <p className="sgd-about">{project.about}</p>
          </div>
        </div>
        {s.summary && <p className="sgd-summary">{s.summary}</p>}
        {keyStep && !s.ready && !result && <CivitaiKeyBox button="Save key and install"
          intro={`${real.filter((p) => p.source === "civitai" && !p.installed).map((p) => p.name).join(" and ")} comes from Civitai, which needs a free account key`}
          onSaved={() => { setKeyStep(false); install(); }} onSkip={() => setKeyStep(false)} />}

        <h4>What you get</h4>
        <div className="sgd-picks">
          {s.picks.map((p) => <PickCard key={p.slot + p.key} p={p} own={!!s.own_card} label={SLOT_LABEL[p.slot]} />)}
        </div>

        <HowItRuns s={s} />
        {s.instant && <InstantChoice s={s.instant} onInstalled={(r) => onInstalled(r)} />}

        {!!s.alternatives?.length && <>
          <h4>Other strong picks for this</h4>
          <div className="sgd-picks">
            {s.alternatives.map((p) => (
              <PickCard key={"alt" + p.key} p={p} own={!!s.own_card} label={SLOT_LABEL[p.slot]}
                action={p.installed ? null : (p.civitai_model || (p.slot === "chat" && p.fit !== "too_big")) &&
                  <button className="btn small" disabled={getting === p.key} onClick={() => getAlt(p)}>
                    <IconDownload /> {getting === p.key ? "Starting…" : gotten[p.key] || "Get just this"}</button>} />))}
          </div>
        </>}

        {(s.chat.ctx || s.image.style || s.tips.length > 0) && <>
          <h4>Settings and tips</h4>
          <div className="sgd-settings">
            {s.chat.ctx && <span className="sgd-chip"><b>{Math.round(s.chat.ctx / 1024)}k</b> memory</span>}
            {s.chat.temperature !== undefined && <span className="sgd-chip"><b>{s.chat.temperature}</b> creativity</span>}
            {s.image.style && <span className="sgd-chip"><b>{s.image.style}</b> picture style</span>}
          </div>
          {s.tips.length > 0 && <ul className="setup-tips">{s.tips.map((t) => <li key={t}>{t}</li>)}</ul>}
        </>}

        {err && <ErrorNote>{err}</ErrorNote>}
        {result && (
          <div className={"notice" + (result.results.some((r) => r.state === "error") ? " warn" : "")}>
            {result.results.map((r) => (
              <div key={r.slot}>
                {r.state === "started" && <><IconDownload className="ico" /> {r.name}: downloading. Progress shows at the top of the Models page.</>}
                {r.state === "installed" && <><IconCheck className="ico" /> {r.name}: already downloaded.</>}
                {r.state === "soon" && `${r.name}: coming soon.`}
                {r.state === "error" && <><IconX className="ico" /> {r.name}: {r.error}</>}
              </div>))}
          </div>)}

        <div className="sgd-bar">
          <div className="grow">
            <div className="sgd-total">{s.ready ? "Everything is downloaded" : `${s.download_gb.toFixed(1)} GB to download`}</div>
            {s.chat.ctx && !s.ready && <label className="toggle hint">
              <input type="checkbox" checked={applySettings} onChange={(e) => setApplySettings(e.target.checked)} />
              Also use the recommended chat settings</label>}
            {tooBig && <div className="hint" style={{ color: "var(--bad)" }}>Part of this setup is too big for your graphics card.</div>}
            {keyStep && !s.ready && !result && <div className="hint">Add your Civitai key at the top of this window to install.</div>}
          </div>
          <button className="btn ghost" onClick={onClose}>Close</button>
          {real.length > 0 && !s.ready && !keyStep && <button className="btn primary" disabled={busy || tooBig || !!result} onClick={install}>
            <IconDownload /> {busy ? "Starting…" : result ? "Started" : "Install this setup"}</button>}
        </div>
      </div>
    </Modal>
  );
}

function PickCard({ p, own, label, action }: { p: RecPick; own: boolean; label: string; action?: ReactNode }) {
  const fitText = FIT_WORDS[p.fit] ? (own ? FIT_WORDS[p.fit] : FIT_WORDS[p.fit].replace("your card", "this size").replace("this card", "this size")) : "";
  return (
    <div className={"sgd-pick" + (p.installed ? " have" : "")}>
      <div className="sgd-pick-top">
        <span className="sg-part-ico">{roleIcon(p)}</span>
        <span className="sgd-pick-lbl">{label}</span>
        <span className="grow" />
        {p.installed ? <span className="badge fits"><IconCheck className="ico" /> Downloaded</span>
          : fitText && <span className={"badge " + p.fit}>{fitText}</span>}
      </div>
      <a className="sgd-pick-name" href={p.link || undefined} target="_blank" rel="noreferrer">{p.name}</a>
      <div className="sgd-pick-meta">
        {p.quant && <span title="Size option (quantization)">{p.quant}</span>}
        {!p.soon && <span>{p.size_gb.toFixed(1)} GB</span>}
        {p.card_gb ? <span>about {p.card_gb.toFixed(0)} GB on the card</span> : null}
        {p.trained_fit !== undefined && <span className={p.trained_fit > 0 ? "ok" : "no"}>
          {p.trained_fit > 0 ? "Works with your trained looks" : "Your trained looks won't show"}</span>}
      </div>
      <p className="sgd-pick-why">{p.why}</p>
      {action && <div className="sgd-pick-act">{action}</div>}
    </div>
  );
}

/** A small picture of how the setup shares the graphics card. */
function HowItRuns({ s }: { s: RecSetup }) {
  const roles = s.picks.filter((p) => !p.soon && p.role !== "lora");
  if (roles.length < 2 && s.mode !== "video_only") return <p className="hint sgd-mode">{MODE_TEXT[s.mode]}</p>;
  return (
    <div className="sgd-flow">
      <div className="sgd-flow-steps">
        {roles.map((p, i) => (
          <span key={p.slot + p.key} className="sgd-flow-step">
            {i > 0 && <span className="sgd-flow-arrow" aria-hidden>{s.mode === "together" ? "+" : "⇄"}</span>}
            <span className="sgd-flow-box">{roleIcon(p)} {SLOT_LABEL[p.slot]}</span>
          </span>))}
      </div>
      <p className="hint">{MODE_TEXT[s.mode]}</p>
    </div>
  );
}
