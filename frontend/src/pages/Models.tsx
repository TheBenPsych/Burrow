import { AutopilotNotes } from "../components/Autopilot";
import { ReactNode, useCallback, useEffect, useState } from "react";
import { MemorySlider, useMemoryLimitChange } from "../components/MemorySlider";
import { Download, HubRepo, HubResult, InstalledModel, ModelUpdate, SystemInfo, api, fmtBytes, fmtGB, fmtNum } from "../api";
import { ImageBrowse, ImageInstalled } from "./ImageModels";
import { IconBox, IconChat, IconCheck, IconDownload, IconGauge, IconHeart, IconImage, IconLayers, IconWand, IconPause, IconPlay, IconRefresh, IconStar, IconTrash, IconX } from "../components/icons";
import { GlyphSvg } from "../components/glyphs";
import { Modal } from "../components/Modal";
import { FirstTime } from "../tutorials";
import { ErrorNote } from "../components/CopyForClaude";
import { ChatPicks } from "../components/ChatPicks";
import { CivitaiKeyBox } from "../components/CivitaiKey";
import { SetupGallery } from "../components/SetupGallery";
import { ToolModels } from "../components/ToolModels";

const QUICK = ["uncensored", "abliterated", "roleplay", "story", "Qwen", "Gemma", "Mistral"];

type Tab = "installed" | "images" | "setups" | "get" | "get-image" | "tools";
const TABS: Tab[] = ["installed", "images", "setups", "get", "get-image", "tools"];

// v1.1.0 (Ben): one place to get every kind of model. Recommended setups come first, then searching for chat and
// picture models, then everything else Burrow's tools use; "My models" holds what is installed (chat and pictures).
export function ModelsPage({ sys, refreshSys, section, go }: {
  sys: SystemInfo | null; refreshSys: () => void; section: string | null; go: (page: string, id?: string) => void;
}) {
  const asked = (TABS.includes(section as Tab) ? section : null) as Tab | null;
  const [imageReload, setImageReload] = useState(0);
  const [dls, setDls] = useState<Download[]>([]);
  const [installed, setInstalled] = useState<InstalledModel[] | null>(null);
  const tab: Tab = asked ?? (installed && installed.length === 0 ? "setups" : "installed");
  const setTab = (t: Tab) => go("models", t === "installed" ? undefined : t);

  const loadInstalled = useCallback(() => api.models().then(setInstalled).catch(() => setInstalled([])), []);
  useEffect(() => { loadInstalled(); }, [loadInstalled]);

  // Poll downloads while any are running.
  useEffect(() => {
    let alive = true;
    let doneCount = -1;
    let lastKey = "";
    const tick = async () => {
      try {
        const d = await api.downloads();
        if (!alive) return;
        const key = JSON.stringify(d);
        if (key !== lastKey) { lastKey = key; setDls(d); }  // v0.37.1: only redraw the page when something changed
        const done = d.filter((x) => x.state === "done").length;
        if (doneCount >= 0 && done !== doneCount) { loadInstalled(); setImageReload((n) => n + 1); }
        doneCount = done;
      } catch { /* ignore */ }
    };
    tick();
    const t = setInterval(() => { if (!document.hidden) tick(); }, 1000);
    const shown = () => { if (!document.hidden) tick(); };
    document.addEventListener("visibilitychange", shown);
    return () => { alive = false; clearInterval(t); document.removeEventListener("visibilitychange", shown); };
  }, [loadInstalled]);

  const started = () => api.downloads().then(setDls);
  const mine = tab === "installed" || tab === "images";
  const NAV: { id: Tab; label: string; icon: ReactNode; hint: string; on?: boolean }[] = [
    { id: "setups", label: "Recommended", icon: <IconWand />, hint: "Ready-made setups that fit your PC" },
    { id: "get", label: "Chat models", icon: <IconChat />, hint: "Search Hugging Face for chat models" },
    { id: "get-image", label: "Picture models", icon: <IconImage />, hint: "Search Civitai and Hugging Face for picture models and LoRAs" },
    { id: "tools", label: "Video, voice & more", icon: <IconLayers />, hint: "Video, voices, music, picture tools, 3D and helpers" },
    { id: "installed", label: "My models", icon: <IconBox />, hint: "What you have installed", on: mine },
  ];

  return (
    <>
      <div className="topbar models-top"><h1>Models</h1>
        <button className="btn ghost" onClick={() => go("compare")} title="Send one message to two models and pick the better reply">Compare two models</button>
        <button className="btn ghost" onClick={() => go("modeltest")} title="Ready-made coding, reasoning and writing tests on several models, with speed and memory numbers">Test models</button></div>
      <div className="page models-page">
        <div className="models-wrap">
          <FirstTime id="memory" />
          <AutopilotNotes />
          <nav className="models-nav" aria-label="Models">
            {NAV.map((n) => (
              <button key={n.id} className={(n.on ?? tab === n.id) ? "on" : ""} aria-current={(n.on ?? tab === n.id) ? "page" : undefined}
                onClick={() => setTab(n.id)} title={n.hint}>
                {n.icon}<span>{n.label}</span>
                {n.id === "installed" && installed ? <span className="n">{installed.length}</span> : null}
              </button>))}
          </nav>
          <Downloads dls={dls} onChange={started} />
          {(tab === "setups" || tab === "get") && <MemorySlider />}
          {mine && <div className="seg models-sub" role="tablist" aria-label="Which models">
            <button role="tab" aria-selected={tab === "installed"} className={tab === "installed" ? "on" : ""} onClick={() => setTab("installed")}>
              Chat models {installed ? `(${installed.length})` : ""}</button>
            <button role="tab" aria-selected={tab === "images"} className={tab === "images" ? "on" : ""} onClick={() => setTab("images")}>Picture models and LoRAs</button>
            <button role="tab" aria-selected={false} onClick={() => setTab("tools")}>Video, voice & more</button>
          </div>}
          {tab === "setups" && <SetupGallery go={go} onStarted={started} />}
          {tab === "installed" && <Installed models={installed} sys={sys} reload={loadInstalled} refreshSys={refreshSys} onGet={() => setTab("setups")}
            onStarted={started} />}
          {tab === "get" && <Browse sys={sys} go={go} onStarted={started} />}
          {tab === "images" && <ImageInstalled reloadKey={imageReload} onGet={() => setTab("get-image")} onStarted={started} />}
          {tab === "get-image" && <ImageBrowse onStarted={started} />}
          {tab === "tools" && <ToolModels go={go} onStarted={started} reloadKey={imageReload} />}
        </div>
      </div>
    </>
  );
}

function Downloads({ dls, onChange }: { dls: Download[]; onChange: () => void }) {
  if (!dls.length) return null;
  const live = dls.filter((d) => d.state === "queued" || d.state === "downloading").length;
  const paused = dls.filter((d) => d.state === "paused").length;
  return (
    <div className="list models-dls" style={{ marginBottom: 20 }}>
      <div className="models-dls-head">Downloads</div>
      {(live > 1 || paused > 1 || (live > 0 && paused > 0)) && (
        <div className="row" style={{ justifyContent: "flex-end", gap: 6 }}>
          {live > 0 && <button className="btn small ghost" onClick={() => api.pauseAll().then(onChange)}><IconPause /> Pause all</button>}
          {paused > 0 && <button className="btn small ghost" onClick={() => api.resumeAll().then(onChange)}><IconPlay /> Resume all</button>}
        </div>)}
      {dls.map((d) => {
        const pct = d.total ? Math.min(100, (d.downloaded / d.total) * 100) : 0;
        const active = d.state === "queued" || d.state === "downloading";
        const left = d.speed > 0 && d.total > d.downloaded ? (d.total - d.downloaded) / d.speed : 0;
        return (
          <div key={d.id} className="item">
            <div className="grow">
              <div className="row"><span className="title grow">{d.name}</span>
                <span className="sub">
                  {d.state === "downloading" && `${fmtBytes(d.downloaded)} of ${fmtBytes(d.total)} · ${fmtBytes(d.speed)}/s${left ? ` · ${fmtLeft(left)} left` : ""}`}
                  {d.state === "queued" && (d.position && d.position > 1 ? `Waiting · #${d.position} in line` : "Starting next…")}
                  {d.state === "paused" && `Paused · ${fmtBytes(d.total)}`}
                  {d.state === "done" && <><IconCheck className="ico" /> Installed</>}
                  {d.state === "cancelled" && "Cancelled"}
                  {d.state === "error" && "Failed"}
                </span></div>
              {(active || d.state === "paused") && <div className={"progress" + (d.state === "paused" ? " paused" : "")} style={{ marginTop: 8 }}><div style={{ width: `${pct}%` }} /></div>}
              {d.error && <ErrorNote style={{ marginTop: 8 }}>{d.error}</ErrorNote>}
              {d.error?.includes("Civitai refused") && d.id === dls.find((x) => x.error?.includes("Civitai refused"))?.id &&
                <CivitaiKeyBox button="Save key and try again" onSaved={() => onChange()} />}
            </div>
            <div className="dl-actions">
              {active && <>
                <button className="btn small" title="Stop for now. Nothing downloaded so far is lost." onClick={() => api.pauseDownload(d.id).then(onChange)}><IconPause /> Pause</button>
                <button className="btn small ghost" onClick={() => api.cancelDownload(d.id).then(onChange)}>Cancel</button></>}
              {d.state === "paused" && <button className="btn small primary" onClick={() => api.resumeDownload(d.id).then(onChange)}><IconPlay /> Resume</button>}
              {(d.state === "error" || d.state === "cancelled") &&
                <button className="btn small" onClick={() => api.retryDownload(d.id).then(onChange)}>Try again</button>}
              {!active && <button className="icon-btn" title="Hide" onClick={() => api.clearDownload(d.id).then(onChange)}><IconX /></button>}
            </div>
          </div>
        );
      })}
      {dls.some((d) => d.state === "cancelled" || d.state === "error" || d.state === "paused") &&
        <div className="hint">Paused and stopped downloads keep their progress: press Resume or Try again to carry on where they stopped.
          Unfinished pieces you no longer want can be removed in Settings → Disk cleanup.</div>}
    </div>
  );
}

function fmtLeft(s: number): string {
  if (s < 60) return `${Math.ceil(s)}s`;
  if (s < 3600) return `${Math.ceil(s / 60)} min`;
  return `${Math.floor(s / 3600)} h ${Math.round((s % 3600) / 60)} min`;
}

/** Favourites first, then the order they came in. */
export function sortModels<T extends { meta?: { favorite?: boolean } }>(list: T[]): T[] {
  return [...list].sort((a, b) => Number(!!b.meta?.favorite) - Number(!!a.meta?.favorite));
}

function FitBadge({ fit, text, need }: { fit: string; text: string; need: number }) {
  return <span className={"badge " + fit} title={text}>
    {fit === "fits" ? <IconCheck className="ico" /> : fit === "too_big" ? <IconX className="ico" /> : <GlyphSvg name={fit === "tight" ? "bolt" : "help"} />} {fmtGB(need)} VRAM</span>;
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
    return <div className="empty"><div className="big"><GlyphSvg name="box" /></div>No models yet.
      <div style={{ marginTop: 14 }}><button className="btn primary" onClick={onGet}>Find a chat model</button></div></div>;
  }
  const check = async () => {
    setChecking(true);
    try { setUpdates(await api.updates()); } catch (e) { setErr((e as Error).message); } finally { setChecking(false); }
  };
  const star = async (m: InstalledModel) => { await api.favorite(m.id, !m.meta?.favorite); reload(); };
  const speedTest = async (m: InstalledModel) => {
    setBusy("speed:" + m.id); setErr("");
    try { await api.modelSpeed(m.id); } catch (e) { setErr((e as Error).message); } finally { setBusy(""); reload(); }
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
      {err && <ErrorNote>{err}</ErrorNote>}
      <div className="list">
        {sortModels(models).map((m) => {
          const loaded = sys?.llm.model_id === m.id && sys.llm.state === "ready";
          const upd = updates?.[m.id];
          const sp = m.meta?.speed;
          return (
            <div className="item" key={m.id}>
              <button className={"icon-btn fav-btn" + (m.meta?.favorite ? " on" : "")} onClick={() => star(m)}
                title={m.meta?.favorite ? "Favourite (shown first). Click to remove." : "Mark as a favourite: it goes to the top of every model list"}
                aria-label="Favourite"><IconStar /></button>
              <div className="grow">
                <div className="title">{m.name}</div>
                <div className="sub">{m.repo === "local" ? "Added by hand" : m.repo} · {fmtBytes(m.size_bytes)}
                  {m.info.context_length ? ` · up to ${Math.round(m.info.context_length / 1024)}k memory` : ""}</div>
                {m.unsupported && <div className="sub" style={{ color: "var(--bad)" }}>Won't run in Burrow. {m.unsupported_text} You can delete this one.</div>}
              </div>
              {sp && <span className="badge speed-badge" title={`${sp.rating}. A token is about three quarters of a word. First word after ${sp.first_s}s. Tested ${new Date(sp.tested_at * 1000).toLocaleDateString()}${sp.ctx ? ` with ${sp.ctx / 1024}k memory` : ""}.`}>
                {sp.tok_s} tok/s</span>}
              {loaded && <button className="btn small ghost" disabled={!!busy} onClick={() => speedTest(m)}
                title="Time a short reply to see how fast this model writes on your PC">
                {busy === "speed:" + m.id ? <><span className="spinner" /> Testing…</> : <><IconGauge /> {sp ? "Test again" : "Speed test"}</>}</button>}
              {m.unsupported ? <span className="badge too_big" title={m.unsupported_text}>Won't run in Burrow</span>
                : <FitBadge fit={m.fit} text={m.fit_text} need={m.need_mb} />}
              {upd?.update && <>
                <span className={"badge " + (upd.fit || "accent")} title="A newer version of this file is on Hugging Face">
                  Update available{upd.need_mb ? ` · ${fmtGB(upd.need_mb)} VRAM` : ""}{upd.fit === "too_big" ? " · too big now" : ""}</span>
                <button className="btn small primary" disabled={!!busy} onClick={async () => {
                  setErr(""); try { await api.updateChatModel(m.id); onStarted(); reload(); refreshSys(); } catch (e) { setErr((e as Error).message); }
                }}>Update</button></>}
              {upd && !upd.update && !upd.error && <span className="badge">Up to date</span>}
              {m.can_see ? <span className="badge" title="This model can look at pictures you attach in chat">Can see pictures</span>
                : m.repo !== "local" && <button className="btn small ghost" disabled={!!busy} title="Download this model's picture reader (if its page has one) so you can show it pictures in chat"
                  onClick={async () => {
                    setBusy("see:" + m.id); setErr("");
                    try { const r = await api.addVision(m.id); if (r.job) onStarted(); reload(); } catch (e) { setErr((e as Error).message); } finally { setBusy(""); }
                  }}>{busy === "see:" + m.id ? <><span className="spinner" /> Checking…</> : <><IconImage /> Add picture reading</>}</button>}
              {loaded ? <span className="badge fits"><span className="dot" />Loaded</span>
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

function Browse({ sys, go, onStarted }: { sys: SystemInfo | null; go: (page: string, id?: string) => void; onStarted: () => void }) {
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
      <ChatPicks go={go} onStarted={onStarted} />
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
      {err && <ErrorNote>{err}</ErrorNote>}
      {results === null ? <div className="muted"><span className="spinner" /> Searching…</div>
        : results.length === 0 && !err ? <div className="empty">Nothing found. Try another word.</div>
          : (
            <div className="list">
              {results.map((r) => (
                <div key={r.repo} className="item clickable" onClick={() => setOpen(r.repo)}>
                  <div className="grow">
                    <div className="title">{r.name}</div>
                    <div className="sub">by {r.author}{r.updated ? ` · updated ${new Date(r.updated).toLocaleDateString()}` : ""}</div>
                    {r.unsupported && <div className="sub" style={{ color: "var(--bad)" }}>Won't run in Burrow. {r.unsupported_text}</div>}
                  </div>
                  {r.unsupported && <span className="badge too_big" title={r.unsupported_text}>Won't run in Burrow</span>}
                  {r.gated && <span className="badge tight" title="Its makers ask you to sign in to Hugging Face and accept their terms before downloading. Open it for the steps.">Needs sign-in</span>}
                  <span className="sub row" style={{ gap: 4 }}><IconDownload className="ico" />{fmtNum(r.downloads)}</span>
                  <span className="sub row" style={{ gap: 4 }}><IconHeart className="ico" />{fmtNum(r.likes)}</span>
                </div>
              ))}
            </div>
          )}
      {open && <RepoModal repo={open} go={go} onClose={() => setOpen(null)} onStarted={() => { onStarted(); setOpen(null); }} />}
    </div>
  );
}

function RepoModal({ repo, go, onClose, onStarted }: {
  repo: string; go: (page: string, id?: string) => void; onClose: () => void; onStarted: () => void;
}) {
  const [data, setData] = useState<HubRepo | null>(null);
  const [hasToken, setHasToken] = useState<boolean | null>(null);
  useEffect(() => { api.settings().then((x) => setHasToken(!!x.hf_token_set)).catch(() => setHasToken(null)); }, []);
  const locked = !!data?.gated && hasToken === false;  // v0.83.9: a gated model can't download without a token
  const [err, setErr] = useState("");
  const [withEyes, setWithEyes] = useState(true);
  useEffect(() => { api.hubRepo(repo).then(setData).catch((e) => setErr(e.message)); }, [repo]);
  useMemoryLimitChange(() => { api.hubRepo(repo).then(setData).catch((e) => setErr(e.message)); });
  const get = async (f: HubRepo["files"][number]) => {
    setErr("");
    try { await api.download(repo, f, withEyes ? data?.vision : null); onStarted(); } catch (e) { setErr((e as Error).message); }
  };
  return (
    <Modal title={repo.split("/")[1] ?? repo} onClose={onClose}>
      <div className="stack">
        <div className="row wrap" style={{ gap: 6 }}>
          <a href={`https://huggingface.co/${repo}`} target="_blank" rel="noreferrer" className="ext-link">View on Hugging Face <GlyphSvg name="external" /></a>
          {data?.license && <span className="badge">License: {data.license}</span>}
          {data?.gated && <span className="badge tight" title="The people who made this model ask everyone to sign in to Hugging Face and accept their terms before downloading.">
            Needs a free Hugging Face sign-in</span>}
        </div>
        <div className="hint">Each file is the same model at a different quality: higher is smarter but needs more memory.
          {" "}<IconStar className="ico inline filled" /> marks the best quality that fits on your graphics card. <b>Uses RAM</b> marks
          the best quality that still runs well with part of it in your normal RAM (smarter, a little slower).
          {" "}The coloured number is the part on your graphics card; <b>in RAM</b> is the part in your normal RAM.</div>
        {data?.gpu_name && <div className="muted" style={{ fontSize: 13 }}>Worked out for your PC: {data.gpu_name}{data.gpu_total_mb ? ` (${fmtGB(data.gpu_total_mb)})` : ""}
          {data.ram_total_mb ? ` and ${fmtGB(data.ram_total_mb)} of normal RAM` : ""}.</div>}
        {data?.gated && (hasToken === false ? (
          <div className="notice warn">
            <b>This one needs a free Hugging Face account before it can download.</b> Its makers ask everyone to sign in and
            accept their terms first. Do this once:
            <ol style={{ margin: "6px 0 6px 18px", padding: 0 }}>
              <li>Click <b>View on Hugging Face</b> above. Sign in (or make a free account), then click the button that agrees to
                the terms and asks for access.</li>
              <li>Open <a href="https://huggingface.co/settings/tokens" target="_blank" rel="noreferrer">huggingface.co/settings/tokens</a>,
                click <b>Create new token</b>, choose <b>Read</b>, and copy it.</li>
              <li>Click the button below, paste the token into <b>Hugging Face token</b>, and press <b>Save</b>. Then open this model again.</li>
            </ol>
            <button className="btn small" onClick={() => { onClose(); go("settings", "privacy"); }}>Open Settings</button>
            {" "}Or pick a different model: most don't need this.
          </div>
        ) : hasToken && (
          <div className="hint">This model asks for a Hugging Face sign-in. Burrow uses your saved token. If the download is refused,
            open its page and make sure you clicked to accept its terms.</div>
        ))}
        {err && <ErrorNote>{err}</ErrorNote>}
        {!data && !err && <div className="muted"><span className="spinner" /> Loading files…</div>}
        {data && data.files.length === 0 && <div className="notice">No .gguf chat model files in this repo.</div>}
        {data?.unsupported && <div className="notice bad"><b>This one won't run in Burrow.</b> {data.unsupported_text}</div>}
        {data?.vision && (
          <label className="toggle"><input type="checkbox" checked={withEyes} onChange={(e) => setWithEyes(e.target.checked)} />
            Also get picture reading ({fmtBytes(data.vision.size_bytes)}), so you can show this model pictures in chat</label>)}
        <div className="list">
          {data?.files.map((f) => (
            <div className="item" key={f.key} style={{ padding: "10px 12px" }}>
              <span className="quant" title={f.files[0]}>{f.quant === "GGUF" ? "Unlabeled" : f.quant}</span>
              {f.recommended && <span className="file-flag" title="Best pick for your GPU"><IconStar className="ico filled" /></span>}
              {f.ram_recommended && <span className="badge accent" title={`Best quality that runs well using your normal RAM too${f.ram_mb ? ` (about ${fmtGB(f.ram_mb)} goes in RAM)` : ""}`}>Uses RAM</span>}
              <div className="grow sub">{f.variant && <b>{f.variant} · </b>}{fmtBytes(f.size_bytes)}{f.parts > 1 ? ` · ${f.parts} parts` : ""}
                {!!f.ram_mb && <span title="The part of the model that sits in your normal RAM while it runs"> · {fmtGB(f.ram_mb)} in RAM
                  {data?.ram_total_mb ? ` (you have ${fmtGB(data.ram_total_mb)})` : ""}</span>}
                {!f.ram_mb && !!f.ram_need_mb && <span style={{ color: "var(--bad)" }} title="It could run with part of it in normal RAM, but this PC doesn't have enough RAM for that (Burrow keeps 8 GB for Windows and your browser)">
                  {" "}· needs {fmtGB(f.ram_need_mb)} in RAM{data?.ram_total_mb ? `, you have ${fmtGB(data.ram_total_mb)}` : ""}</span>}
                {(f.lazy_bytes ?? 0) > 512 * 1024 * 1024 && <span title="A big word table this model keeps on your drive and reads a little at a time. It never goes on the graphics card.">
                  {" "}· {fmtBytes(f.lazy_bytes!)} stays on the drive</span>}</div>
              {f.unsupported ? <span className="badge too_big" title={f.unsupported_text}>Won't run</span>
                : <FitBadge fit={f.fit} text={f.fit_text} need={f.need_mb} />}
              {f.installed ? <span className="badge fits">Installed</span>
                : f.unsupported ? <button className="btn small" disabled title={f.unsupported_text}><IconDownload /> Download</button>
                : <button className={"btn small" + (f.recommended || f.ram_recommended ? " primary" : "")} onClick={() => get(f)}
                  disabled={locked}
                  title={locked ? "Sign in to Hugging Face first: see the steps above." : f.fit === "too_big" ? "Too big to run fully on your GPU. It would be slow." : "Download"}>
                  <IconDownload /> Download</button>}
            </div>
          ))}
        </div>
      </div>
    </Modal>
  );
}
