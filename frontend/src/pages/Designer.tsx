import { useCallback, useEffect, useState } from "react";
import { req } from "../api";
import { ErrorNote } from "../components/CopyForClaude";
import { IconDownload, IconRefresh, IconSend, IconStop, IconTrash } from "../components/icons";
import { PixelEditor } from "../components/PixelTools";
import { toast } from "../components/Toast";

// v0.87.0 Pixel Designer: Minecraft textures, 3D block models and buildings, designed by talking. The picture model
// makes a first draft, the chat model edits the real pixels / boxes / blocks and checks its own work.

type Kind = "texture" | "model" | "build";
type AnyKind = Kind | "sheet";
type Step = { text: string; state: string; at: number };
type Design = {
  id: string; kind: AnyKind; what: string; name: string; mode: string; size: number; tex_kind: "item" | "block";
  state: string; status: string; error: string; say: string; drafts: string[]; updated?: number; created: number;
  sees?: boolean; plan?: { verdict: string; notes: string[] }; skin?: string | null; working: boolean; can_undo: boolean;
  log?: Step[]; history?: string[]; grid?: (number[] | null)[][]; elements?: unknown[]; count?: number;
  children?: string[]; ideas?: { title: string; look: string }[]; parent?: string;
};
type Part = { ok: boolean; name: string; reason?: string; need_mb?: number; ram_mb?: number; sees?: boolean; lora?: { name: string } | null };
type Check = {
  verdict: "both" | "chat" | "none"; together: boolean; notes: string[];
  suggest: { key: string; name: string; gb: number; why: string }[];
  chat: Part; image: Part; gpu: { total_mb: number; budget_mb: number; name: string };
  ram: { total_mb: number; usable_mb: number; need_mb: number; ok: boolean };
};

const KIND_LABEL: Record<AnyKind, string> = { texture: "Texture", model: "3D block model", build: "Building", sheet: "Design sheet" };
const EXAMPLES: Record<Kind, string> = {
  texture: "a ruby sword with a gold handle",
  model: "a wooden chair with a red cushion",
  build: "a cozy spruce cabin with a stone chimney",
};
const VERSIONS = ["1.20.1", "1.20.4", "1.21.1", "1.21.4", "1.21.5", "1.21.8", "1.21.10", "1.21.11", "26.1"];
const gb = (mb?: number) => `${((mb || 0) / 1024).toFixed(1)} GB`;

export function DesignerPage({ id, go }: { id?: string | null; go: (page: string, id?: string) => void }) {
  const [list, setList] = useState<Design[]>([]);
  const reload = useCallback(() => { req<Design[]>("GET", "/api/designer").then(setList).catch(() => {}); }, []);
  useEffect(() => { reload(); }, [reload]);
  const live = list.some((d) => d.working);
  useEffect(() => {
    if (!live) return;
    const t = setInterval(reload, 2000);
    return () => clearInterval(t);
  }, [live, reload]);
  return (
    <>
      <div className="topbar"><h1>Pixel Designer</h1></div>
      <div className="page narrow">
        <p className="muted" style={{ marginTop: 0 }}>Design Minecraft textures, 3D block models and whole buildings by describing them. Your
          picture model draws a first draft, then your chat model edits the real pixels, boxes or blocks and checks its own work.
          Ask for changes in plain words, like "make the handle darker".</p>
        {id ? <DesignView key={id} id={id} go={go} onChanged={reload} all={list} />
          : <>
            <MemoryCard />
            <NewForm onStarted={(d) => { reload(); go("designer", d.id); }} />
            <h3 style={{ marginTop: 22 }}>Your designs</h3>
            {list.length === 0 && <p className="muted">Nothing here yet.</p>}
            <div className="designer-grid">
              {list.map((d) => (
                <button key={d.id} className="card designer-tile" onClick={() => go("designer", d.id)} title={d.what}>
                  <img src={`/api/designer/${d.id}/preview.png?size=192&v=${d.updated || 0}`} alt="" />
                  <b>{d.name}</b>
                  <small className="muted">{KIND_LABEL[d.kind]} · {d.working ? d.status || "Working…" : d.state === "error" ? "Stopped" : "Ready"}</small>
                </button>
              ))}
            </div>
          </>}
      </div>
    </>
  );
}

/** The memory check: can this PC run the chat model and the picture model? Plus what to download. */
export function MemoryCard({ compact = false }: { compact?: boolean }) {
  const [c, setC] = useState<Check | null>(null);
  const [err, setErr] = useState("");
  const [getting, setGetting] = useState("");
  const load = useCallback(() => {
    setErr("");
    req<Check>("GET", "/api/designer/check").then(setC).catch((e) => setErr((e as Error).message));
  }, []);
  useEffect(() => { load(); }, [load]);
  const get = async (key: string, name: string) => {
    setGetting(key);
    try {
      const r = await req<{ state: string; name?: string }>("POST", `/api/designer/get/${key}`);
      toast(r.state === "installed" ? `${name} is already installed.` : `Downloading ${r.name || name}. You can watch it in Models.`);
      setTimeout(load, 1500);
    } catch (e) { toast((e as Error).message); } finally { setGetting(""); }
  };
  if (err) return <ErrorNote>{err}</ErrorNote>;
  if (!c) return <div className="card" style={{ padding: 14 }}><span className="spinner" /> Checking what your PC can run…</div>;
  const badge = c.verdict === "both" ? ["good", "Both models: ready"] : c.verdict === "chat" ? ["warn", "Chat model only"] : ["bad", "Can't start yet"];
  return (
    <div className="card" style={{ padding: 14, marginBottom: 14 }}>
      <div className="row" style={{ gap: 10, alignItems: "center", flexWrap: "wrap" }}>
        <b>Memory check</b>
        <span className={`pill ${badge[0]}`}>{badge[1]}</span>
        <button className="btn small ghost" onClick={load} title="Check again"><IconRefresh /></button>
      </div>
      {!compact && <div className="hint" style={{ marginTop: 6 }}>
        {c.gpu.total_mb ? <>Graphics card {c.gpu.name ? `(${c.gpu.name}) ` : ""}{gb(c.gpu.budget_mb)} free for Burrow</> : "Burrow can't see a graphics card"} · RAM {gb(c.ram.usable_mb)} to spare
        {c.ram.need_mb ? `, ${gb(c.ram.need_mb)} needed to swap` : ""}
      </div>}
      <ul style={{ margin: "8px 0 0", paddingLeft: 18 }}>
        <li>Chat model: <b>{c.chat.name || "none"}</b>{c.chat.ok ? (c.chat.sees ? " (can see pictures, so it looks at its work)" : " (can't see pictures, checks a text view)") : ` · ${c.chat.reason || "won't fit"}`}</li>
        <li>Picture model: <b>{c.image.name || "none"}</b>{c.image.ok ? (c.image.lora ? ` with ${c.image.lora.name}` : "") : ` · ${c.image.reason || "won't fit"}`}</li>
        {c.notes.map((n, i) => <li key={i}>{n}</li>)}
      </ul>
      {c.suggest.length > 0 && <div style={{ marginTop: 10 }}>
        <div className="hint">Suggested for your PC:</div>
        {c.suggest.map((s) => (
          <div key={s.key} className="row" style={{ gap: 10, alignItems: "center", marginTop: 6, flexWrap: "wrap" }}>
            <button className="btn small" disabled={getting === s.key} onClick={() => get(s.key, s.name)}>
              <IconDownload /> {getting === s.key ? "Starting…" : `Get ${s.name}`}</button>
            <span className="hint">{s.why}{s.gb ? ` (about ${s.gb} GB)` : ""}</span>
          </div>
        ))}
      </div>}
    </div>
  );
}

function NewForm({ onStarted }: { onStarted: (d: Design) => void }) {
  const [kind, setKind] = useState<Kind>("texture");
  const [what, setWhat] = useState("");
  const [texKind, setTexKind] = useState<"item" | "block">("item");
  const [size, setSize] = useState(16);
  const [mode, setMode] = useState("auto");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const start = async () => {
    setBusy(true); setErr("");
    try { onStarted(await req<Design>("POST", "/api/designer", { kind, what, tex_kind: texKind, size, mode })); setWhat(""); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <div className="card" style={{ padding: 14 }}>
      <div className="seg" style={{ maxWidth: 480, marginBottom: 10 }}>
        {(["texture", "model", "build"] as Kind[]).map((k) => <button key={k} className={kind === k ? "on" : ""} onClick={() => setKind(k)}>{KIND_LABEL[k]}</button>)}
      </div>
      <label className="field"><span>Describe it</span>
        <input type="text" value={what} onChange={(e) => setWhat(e.target.value)} placeholder={EXAMPLES[kind]}
          onKeyDown={(e) => { if (e.key === "Enter" && what.trim().length > 1) start(); }} /></label>
      <div className="row" style={{ gap: 12, marginTop: 8, flexWrap: "wrap" }}>
        {kind === "texture" && <>
          <label className="field" style={{ margin: 0, minWidth: 160 }}><span>Type</span>
            <select value={texKind} onChange={(e) => setTexKind(e.target.value as "item" | "block")}>
              <option value="item">Item (sword, food, gem…)</option><option value="block">Block (tiles seamlessly)</option>
            </select></label>
          <label className="field" style={{ margin: 0, minWidth: 160 }}><span>Size</span>
            <select value={size} onChange={(e) => setSize(Number(e.target.value))}>
              <option value={16}>16 × 16 (normal)</option><option value={32}>32 × 32 (more detail)</option>
            </select></label>
        </>}
        <label className="field" style={{ margin: 0, minWidth: 220 }}><span>Models</span>
          <select value={mode} onChange={(e) => setMode(e.target.value)}>
            <option value="auto">Automatic (both when your PC can)</option>
            <option value="both">Picture model draft + chat model</option>
            <option value="chat">Chat model only</option>
          </select></label>
      </div>
      {err && <ErrorNote>{err}</ErrorNote>}
      <div className="row" style={{ marginTop: 10, gap: 10, alignItems: "center" }}>
        <button className="btn primary" disabled={busy || what.trim().length < 2} onClick={start}>{busy ? <><span className="spinner" /> Starting…</> : "Design it"}</button>
        <span className="hint">{kind === "build" ? "You get a data pack: stand in your world and type one command." : kind === "model" ? "You get mod files or a resource pack." : "You get a PNG, or send it to Game art for your mod."}</span>
      </div>
    </div>
  );
}

function DesignView({ id, go, onChanged, all }: { id: string; go: (page: string, id?: string) => void; onChanged: () => void; all: Design[] }) {
  const [d, setD] = useState<Design | null>(null);
  const [err, setErr] = useState("");
  const [say, setSay] = useState("");
  const [turn, setTurn] = useState(0);
  const [editing, setEditing] = useState(false);
  const [version, setVersion] = useState("1.21.11");
  const [ns, setNs] = useState("mymod");
  const [replace, setReplace] = useState("");
  const load = useCallback(() => {
    req<Design>("GET", `/api/designer/${id}`).then((x) => { setD(x); setErr(""); }).catch((e) => setErr((e as Error).message));
  }, [id]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!d?.working && d?.state !== "queued") return;
    const t = setInterval(load, 1500);
    return () => clearInterval(t);
  }, [d?.working, d?.state, load]);
  const act = async (fn: () => Promise<unknown>) => {
    try { await fn(); load(); onChanged(); } catch (e) { toast((e as Error).message); }
  };
  if (err) return <><button className="btn ghost" onClick={() => go("designer")}>← All designs</button><ErrorNote>{err}</ErrorNote></>;
  if (!d) return <div><span className="spinner" /> Loading…</div>;
  if (d.kind === "sheet") return <SheetView d={d} go={go} act={act} />;
  const v = d.updated || 0;
  const send = () => { const t = say.trim(); if (!t) return; setSay(""); act(() => req("POST", `/api/designer/${id}/say`, { text: t })); };
  const textures = all.filter((x) => x.kind === "texture");
  const exportUrl = `/api/designer/${id}/export?version=${version}` + (d.kind === "model" ? `&ns=${encodeURIComponent(ns)}&replace=${encodeURIComponent(replace)}` : "");
  return (
    <div>
      <div className="row" style={{ gap: 10, alignItems: "center", marginBottom: 10, flexWrap: "wrap" }}>
        <button className="btn ghost" onClick={() => go("designer", d.parent || undefined)}>{d.parent ? "← Design sheet" : "← All designs"}</button>
        <h2 style={{ margin: 0 }}>{d.name}</h2>
        <span className="pill">{KIND_LABEL[d.kind]}{d.kind === "texture" ? ` · ${d.size}×${d.size} ${d.tex_kind}` : ""}</span>
      </div>
      <div className="designer-main">
        <div className="card designer-stage">
          <img className="designer-preview" src={`/api/designer/${id}/preview.png?turn=${turn}&v=${v}`} alt="Preview" />
          {d.kind !== "texture" && <div className="row" style={{ gap: 6, justifyContent: "center", marginTop: 6 }}>
            <button className="btn small" onClick={() => setTurn((t) => (t + 3) % 4)}>⟲ Turn</button>
            <button className="btn small" onClick={() => setTurn((t) => (t + 1) % 4)}>Turn ⟳</button>
          </div>}
          {d.kind === "texture" && d.tex_kind === "block" && <div style={{ marginTop: 8 }}>
            <div className="hint">The block from a corner (top, side and bottom):</div>
            <img className="designer-tiled" src={`/api/designer/${id}/cube.png?size=256&v=${v}`} alt="Block from a corner" />
            <div className="hint">Tiled 3 × 3 (seams show here):</div>
            <img className="designer-tiled" src={`/api/designer/${id}/tiled.png?v=${v}`} alt="Tiled" />
          </div>}
          {d.drafts.length > 0 && <div style={{ marginTop: 8 }}>
            <div className="hint">{d.kind === "texture" ? "Picture model drafts:" : "Reference picture:"}</div>
            <div className="row" style={{ gap: 6 }}>{d.drafts.map((f) => <img key={f} className="designer-draft" src={`/api/designer/${id}/draft/${f}`} alt={f} />)}</div>
          </div>}
        </div>
        <div className="designer-side">
          {d.say && <div className="card" style={{ padding: 10 }}><b>Designer:</b> {d.say}</div>}
          {d.error && <ErrorNote>{d.error}</ErrorNote>}
          <ol className="steps designer-steps">
            {(d.log || []).slice(-10).map((s, i) => <li key={i} className={s.state}>{s.state === "running" && d.working && i === Math.min((d.log || []).length, 10) - 1 ? <span className="spinner" /> : null} {s.text}</li>)}
          </ol>
          <div className="row" style={{ gap: 6, marginTop: 8 }}>
            <input type="text" style={{ flex: 1 }} value={say} disabled={d.working} onChange={(e) => setSay(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter") send(); }} placeholder={d.working ? "Working…" : "Ask for a change: make the handle darker"} />
            <button className="btn primary" disabled={d.working || !say.trim()} onClick={send} title="Send"><IconSend /></button>
          </div>
          <div className="row" style={{ gap: 6, marginTop: 10, flexWrap: "wrap" }}>
            {d.working && <button className="btn" onClick={() => act(() => req("POST", `/api/designer/${id}/stop`))}><IconStop /> Stop</button>}
            <button className="btn" disabled={d.working || !d.can_undo} onClick={() => act(() => req("POST", `/api/designer/${id}/undo`))}>Undo</button>
            {d.kind === "texture" && <button className="btn" disabled={d.working} onClick={() => setEditing(true)}>Edit pixels</button>}
            {d.kind === "texture" && <button className="btn" disabled={d.working} onClick={() => act(async () => {
              await req("POST", `/api/designer/${id}/to-gameart`);
              toast("Sent to Game art.", { action: { label: "Open", run: () => go("gameart") } });
            })}>Send to Game art</button>}
            <button className="btn ghost" onClick={() => act(async () => { await req("DELETE", `/api/designer/${id}`); go("designer"); })} title="Delete"><IconTrash /></button>
          </div>
          <div className="card" style={{ padding: 10, marginTop: 10 }}>
            <b>Download</b>
            {d.kind === "model" && <div className="row" style={{ gap: 8, marginTop: 6, flexWrap: "wrap" }}>
              <label className="field" style={{ margin: 0, minWidth: 130 }}><span>Mod id</span>
                <input type="text" value={ns} onChange={(e) => setNs(e.target.value)} /></label>
              <label className="field" style={{ margin: 0, minWidth: 200 }}><span>Or replace a Minecraft block</span>
                <input type="text" value={replace} onChange={(e) => setReplace(e.target.value)} placeholder="oak_planks (optional)" /></label>
              <label className="field" style={{ margin: 0, minWidth: 200 }}><span>Wears a texture</span>
                <select value={d.skin || ""} onChange={(e) => act(() => req("POST", `/api/designer/${id}/skin`, { texture_id: e.target.value }))}>
                  <option value="">Just colours</option>
                  {textures.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
                </select></label>
            </div>}
            {d.kind !== "texture" && <label className="field" style={{ marginTop: 6, maxWidth: 220 }}><span>Minecraft version</span>
              <select value={version} onChange={(e) => setVersion(e.target.value)}>{VERSIONS.map((x) => <option key={x}>{x}</option>)}</select></label>}
            <div className="row" style={{ gap: 6, marginTop: 8, flexWrap: "wrap" }}>
              {d.kind === "texture" ? <>
                <a className="btn" href={`/api/designer/${id}/export`}><IconDownload /> PNG</a>
                <a className="btn" href={`/api/designer/${id}/export?scale=16`}><IconDownload /> Big preview PNG</a>
              </> : <a className="btn" href={exportUrl}><IconDownload /> {d.kind === "build" ? "Data pack" : replace ? "Resource pack" : "Mod files"}</a>}
            </div>
            {d.kind === "build" && <p className="hint" style={{ marginBottom: 0 }}>Put the ZIP in your world's datapacks folder, type /reload, stand where it should go
              and type the /function command from the README inside the ZIP.</p>}
          </div>
        </div>
      </div>
      {editing && <PixelEditor src={`/api/designer/${id}/export?v=${v}`} onClose={() => setEditing(false)}
        save={async (png) => { await req("POST", `/api/designer/${id}/pixels`, { png }); setEditing(false); load(); }} />}
    </div>
  );
}

/** A design sheet: several versions of one thing side by side; open any of them to keep working on it. */
function SheetView({ d, go, act }: { d: Design; go: (page: string, id?: string) => void; act: (fn: () => Promise<unknown>) => void }) {
  const [kids, setKids] = useState<Design[]>([]);
  const kidsKey = (d.children || []).join(",") + (d.updated || 0);
  useEffect(() => {
    Promise.all((d.children || []).map((c) => req<Design>("GET", `/api/designer/${c}`).catch(() => null)))
      .then((x) => setKids(x.filter(Boolean) as Design[]));
  }, [kidsKey]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div>
      <div className="row" style={{ gap: 10, alignItems: "center", marginBottom: 10, flexWrap: "wrap" }}>
        <button className="btn ghost" onClick={() => go("designer")}>← All designs</button>
        <h2 style={{ margin: 0 }}>{d.name}</h2>
        <span className="pill">Design sheet · {d.count} versions</span>
      </div>
      <div className="card designer-stage">
        <img className="design-card-img" style={{ maxHeight: "none" }} src={`/api/designer/${d.id}/preview.png?v=${d.updated || 0}`} alt="Design sheet" />
        <div className="row" style={{ gap: 6, marginTop: 8, flexWrap: "wrap" }}>
          <a className="btn" href={`/api/designer/${d.id}/preview.png?v=${d.updated || 0}`} download={`${d.name} design sheet.png`}><IconDownload /> Sheet PNG</a>
          {d.working && <button className="btn" onClick={() => act(() => req("POST", `/api/designer/${d.id}/stop`))}><IconStop /> Stop</button>}
          <button className="btn ghost" onClick={() => act(async () => { await req("DELETE", `/api/designer/${d.id}`); go("designer"); })} title="Delete"><IconTrash /></button>
        </div>
      </div>
      {d.error && <ErrorNote>{d.error}</ErrorNote>}
      <ol className="steps designer-steps">{(d.log || []).slice(-8).map((s, i) => <li key={i} className={s.state}>{s.text}</li>)}</ol>
      <h3>Versions</h3>
      <p className="hint">Open one to change it in plain words, edit its pixels, or put it in your mod.</p>
      <div className="designer-grid">
        {kids.map((k, i) => (
          <button key={k.id} className="card designer-tile" onClick={() => go("designer", k.id)} title={d.ideas?.[i]?.look || k.what}>
            <img src={`/api/designer/${k.id}/preview.png?size=192&v=${k.updated || 0}`} alt="" />
            <b>{i + 1}. {(k.name || "").split(": ").slice(-1)[0]}</b>
            <small className="muted">{k.state === "done" ? "Ready" : k.state === "error" ? "Stopped" : "Working…"}</small>
          </button>
        ))}
      </div>
    </div>
  );
}
