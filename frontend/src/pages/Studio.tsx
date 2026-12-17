import { useEffect, useRef, useState } from "react";

import { api, GalleryImage, ImageModel, imageUrl, thumbUrl } from "../api";
import { readFileAs } from "../bridges";
import { ErrorNote } from "../components/CopyForClaude";
import { PaintMask } from "../components/PaintMask";
import { Library, MixState, Ops, PrintCheck, studioApi, postDownload, waitJob } from "../studio";

type Go = (page: string, id?: string) => void;
type Tab = "photo" | "library" | "batch" | "sketch" | "mix" | "print";
const TABS: [Tab, string][] = [["photo", "Photo studio"], ["library", "Library and memories"], ["batch", "Batch edits"],
  ["sketch", "Sketch and live draw"], ["mix", "Mix your own model"], ["print", "Print-ready"]];
const err = (e: unknown) => (e as Error).message || "Something went wrong.";

/** v0.67.0 Studio page: photos and pictures. */
export function StudioPage({ id, go }: { id: string | null; go: Go }) {
  const [tab, setTab] = useState<Tab>(() => (TABS.some(([k]) => k === id) ? id as Tab : "photo"));
  return <div className="page calm-page"><div className="calm-inner wide">
    <div className="calm-head"><h1>Studio</h1></div>
    <p className="calm-lead">Fix your own photos, sort your pictures, edit many at once, draw from a sketch, blend models and make
      prints. Your originals are never changed: every edit is a new copy in the gallery.</p>
    <div className="tabs" style={{ flexWrap: "wrap" }}>
      {TABS.map(([k, l]) => <button key={k} className={tab === k ? "on" : ""} onClick={() => { setTab(k); window.location.hash = `#/studio/${k}`; }}>{l}</button>)}
    </div>
    {tab === "photo" && <PhotoStudio />}
    {tab === "library" && <LibraryTab go={go} />}
    {tab === "batch" && <Batch />}
    {tab === "sketch" && <Sketch />}
    {tab === "mix" && <Mix />}
    {tab === "print" && <Print />}
  </div></div>;
}

/** Pick pictures from the gallery (newest first), or bring in photos. */
export function Picker({ many, picked, onPick }: { many?: boolean; picked: string[]; onPick: (ids: string[]) => void }) {
  const [list, setList] = useState<GalleryImage[]>([]);
  const [busy, setBusy] = useState(false);
  const load = () => api.gallery().then(setList).catch(() => {});
  useEffect(() => { load(); }, []);
  const add = async (files: FileList | null) => {
    if (!files?.length) return;
    setBusy(true);
    const made: string[] = [];
    for (const f of [...files].slice(0, 50)) {
      try { made.push((await studioApi.importPhoto(await readFileAs(f, "url"), f.name)).id); } catch { /* skip unreadable */ }
    }
    setBusy(false);
    await load();
    onPick(many ? [...made, ...picked] : made.slice(0, 1));
  };
  const flip = (id: string) => onPick(many ? (picked.includes(id) ? picked.filter((x) => x !== id) : [...picked, id]) : [id]);
  return <div className="card">
    <div className="row" style={{ gap: 8, justifyContent: "space-between" }}>
      <strong>{many ? `Pick pictures (${picked.length})` : "Pick a picture"}</strong>
      <label className="btn small">{busy ? "Adding…" : many ? "Add my photos" : "Add a photo"}
        <input type="file" hidden multiple={many} accept="image/*" onChange={(e) => { add(e.target.files); e.target.value = ""; }} /></label>
    </div>
    <div className="pick-grid">
      {list.slice(0, 120).map((g) => <button key={g.id} className={"pick" + (picked.includes(g.id) ? " on" : "")} onClick={() => flip(g.id)}>
        <img src={thumbUrl(g.id)} alt="" loading="lazy" /></button>)}
    </div>
    {many && list.length > 0 && <div className="row" style={{ gap: 8, marginTop: 6 }}>
      <button className="btn ghost small" onClick={() => onPick(list.slice(0, 120).map((g) => g.id))}>Pick all shown</button>
      <button className="btn ghost small" onClick={() => onPick([])}>Clear</button></div>}
  </div>;
}

const SLIDERS: [keyof Ops, string, number, number][] = [["bright", "Light", -1, 1], ["contrast", "Contrast", -1, 1],
  ["warmth", "Warmth", -1, 1], ["color", "Colour", -1, 1], ["sharpen", "Sharpen", 0, 1], ["denoise", "Clean up grain", 0, 1], ["vignette", "Darker edges", 0, 1]];

function OpsForm({ ops, set, compact }: { ops: Ops; set: (o: Ops) => void; compact?: boolean }) {
  return <div className="stack" style={{ gap: 6 }}>
    <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
      <label className="row small" style={{ gap: 6 }}><input type="checkbox" checked={!!ops.auto} onChange={(e) => set({ ...ops, auto: e.target.checked })} />Auto fix</label>
      <label className="row small" style={{ gap: 6 }}><input type="checkbox" checked={!!ops.restore} onChange={(e) => set({ ...ops, restore: e.target.checked })} />Restore an old photo</label>
      <label className="row small" style={{ gap: 6 }}><input type="checkbox" checked={!!ops.bw} onChange={(e) => set({ ...ops, bw: e.target.checked })} />Black and white</label>
    </div>
    {!compact && SLIDERS.map(([k, l, lo, hi]) => <label key={k} className="slider-row small"><span>{l}</span>
      <input type="range" min={lo} max={hi} step={0.05} value={Number(ops[k] || 0)} onChange={(e) => set({ ...ops, [k]: Number(e.target.value) })} /></label>)}
    <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
      <label className="small">Shape <select value={ops.crop || ""} onChange={(e) => set({ ...ops, crop: e.target.value })}>
        <option value="">as it is</option>{["1:1", "4:5", "3:2", "2:3", "16:9", "9:16", "4:3", "3:4"].map((c) => <option key={c}>{c}</option>)}</select></label>
      <label className="small">Background <select value={ops.background?.startsWith("#") ? "color" : ops.background || ""}
        onChange={(e) => set({ ...ops, background: e.target.value === "color" ? "#ffffff" : e.target.value })}>
        <option value="">keep</option><option value="remove">remove (see-through)</option><option value="blur">blur</option><option value="color">plain colour</option></select></label>
      {ops.background?.startsWith("#") && <input type="color" value={ops.background} onChange={(e) => set({ ...ops, background: e.target.value })} aria-label="Background colour" />}
      {!compact && <button className="btn small" onClick={() => set({ ...ops, turn: ((ops.turn || 0) + 1) % 4 })}>Turn ↻</button>}
      {!compact && <button className="btn small" onClick={() => set({ ...ops, flip: !ops.flip })}>Mirror</button>}
    </div>
  </div>;
}

function PhotoStudio() {
  const [picked, setPicked] = useState<string[]>([]);
  const [ops, setOps] = useState<Ops>({});
  const [prev, setPrev] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState("");
  const [painting, setPainting] = useState(false);
  const [mask, setMask] = useState<string | null>(null);
  const [what, setWhat] = useState("");
  const id = picked[0];
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => {
    if (!id) return;
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(async () => {
      try {
        const r = await fetch(`/api/studio/${id}/preview`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(ops) });
        if (!r.ok) { const j = await r.json().catch(() => ({})); throw new Error(j.detail || "Preview failed"); }
        const u = URL.createObjectURL(await r.blob());
        setPrev((old) => { if (old) URL.revokeObjectURL(old); return u; });
      } catch (e) { setMsg(err(e)); }
    }, 350);
  }, [id, ops]);
  const job = async (label: string, start: () => Promise<{ id: string }>) => {
    setBusy(label); setMsg("");
    try {
      const j = await start();
      const done = await waitJob(j.id, (x) => setBusy(`${label}: ${x.status}`));
      setMsg(done?.state === "done" ? "Done. The new picture is in your gallery (Images page)." : done?.error || "It stopped.");
    } catch (e) { setMsg(err(e)); } finally { setBusy(""); }
  };
  return <div className="stack" style={{ gap: 14 }}>
    <Picker picked={picked} onPick={(p) => { setPicked(p); setOps({}); setPainting(false); }} />
    {id && <div className="card studio-edit">
      <div className="studio-prev">
        {painting ? <PaintMask src={imageUrl(id)} onMask={setMask} /> : prev ? <img src={prev} alt="Preview" /> : <span className="spinner" />}
      </div>
      <div className="studio-side">
        {!painting ? <>
          <OpsForm ops={ops} set={setOps} />
          <div className="row" style={{ gap: 8, flexWrap: "wrap", marginTop: 10 }}>
            <button className="btn primary" disabled={!!busy} onClick={async () => {
              setBusy("Saving…");
              try { await studioApi.fix(id, ops); setMsg("Saved as a new copy in your gallery."); } catch (e) { setMsg(err(e)); } finally { setBusy(""); }
            }}>Save a copy</button>
            <button className="btn" disabled={!!busy} onClick={() => setOps({})}>Reset</button>
          </div>
          <h3 style={{ marginTop: 16 }}>With a picture model (uses the graphics card)</h3>
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
            <button className="btn" disabled={!!busy} onClick={() => job("Redrawing sharper and larger", () => studioApi.redraw(id, 0.3, true))}
              title="Redraws it twice the size, lightly, for sharp detail">Sharper and larger</button>
            <button className="btn" disabled={!!busy} onClick={() => setPainting(true)}>Paint to fix</button>
          </div>
          <h3 style={{ marginTop: 16 }}>Layers</h3>
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
            <button className="btn" disabled={!!busy} onClick={async () => { setBusy("Making layers…"); try { await postDownload(`/api/studio/${id}/layers?fmt=zip`, undefined, "layers.zip"); } catch (e) { setMsg(err(e)); } finally { setBusy(""); } }}>Download layers (PNG + .ora)</button>
            <button className="btn" disabled={!!busy} onClick={async () => { setBusy("Making layers…"); try { await studioApi.layersToGallery(id); setMsg("The front and the background are in your gallery as two pictures."); } catch (e) { setMsg(err(e)); } finally { setBusy(""); } }}>Layers into my gallery</button>
          </div>
          <p className="faint small">The person or thing in front on its own, and the background with the gap filled in. .ora files open with layers in GIMP and Krita.</p>
        </> : <>
          <p className="hint">Paint over the part to fix, then say what should be there (or leave it empty to just clean it up).</p>
          <input type="text" value={what} onChange={(e) => setWhat(e.target.value)} placeholder="blue sky, no person, a smile…" style={{ width: "100%" }} />
          <div className="row" style={{ gap: 8, marginTop: 8 }}>
            <button className="btn primary" disabled={!mask || !!busy} onClick={() => job("Fixing the painted part", () => api.redo(id, { mode: "repaint", mask: mask!, extra: what, fix: "custom", batch: 2 }))}>Fix it</button>
            <button className="btn" onClick={() => setPainting(false)}>Back</button>
          </div>
        </>}
        {busy && <p className="small"><span className="spinner" /> {busy}</p>}
        {msg && <p className="small">{msg}</p>}
      </div>
    </div>}
  </div>;
}

function LibraryTab({ go }: { go: Go }) {
  const [lib, setLib] = useState<Library | null>(null);
  const [view, setView] = useState<{ title: string; ids: string[] } | null>(null);
  const [words, setWords] = useState("");
  const [sel, setSel] = useState<string[]>([]);
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const load = () => studioApi.library().then(setLib).catch((e) => setMsg(err(e)));
  useEffect(() => { load(); }, []);
  const show = async (t: string, q: Parameters<typeof studioApi.find>[0]) => { setSel([]); setView({ title: t, ids: (await studioApi.find(q)).map((f) => f.id) }); };
  if (!lib) return msg ? <ErrorNote>{msg}</ErrorNote> : <span className="spinner" />;
  return <div className="stack" style={{ gap: 14 }}>
    {lib.on_this_day && lib.on_this_day.length > 0 && <div className="card"><h2>On this day</h2>
      <div className="pick-grid">{lib.on_this_day.map((p) => <button key={p.id} className="pick" onClick={() => go("image")} title={`${p.years} year${p.years > 1 ? "s" : ""} ago`}>
        <img src={thumbUrl(p.id)} alt="" /></button>)}</div></div>}
    <div className="card">
      <div className="row" style={{ gap: 8 }}>
        <input type="search" value={words} onChange={(e) => setWords(e.target.value)} placeholder="Find pictures by what's in them: beach, night, cat…" style={{ flex: 1 }}
          onKeyDown={(e) => { if (e.key === "Enter") show(`"${words}"`, { words }); }} aria-label="Search pictures" />
        <button className="btn" onClick={() => show(`"${words}"`, { words })}>Find</button>
      </div>
      <p className="faint small">{lib.total} pictures, {lib.photos} of them your own photos.{lib.unsorted ? ` ${lib.unsorted} not sorted yet.` : " All sorted."}</p>
      {lib.unsorted > 0 && <button className="btn small" disabled={busy} onClick={async () => {
        setBusy(true); setMsg("");
        try { const r = await studioApi.sort(); setLib(r); } catch (e) { setMsg(err(e)); } finally { setBusy(false); }
      }}>{busy ? "Sorting (on the processor)…" : "Sort them now"}</button>}
      {msg && <ErrorNote style={{ marginTop: 8 }}>{msg}</ErrorNote>}
      <h3>Albums that made themselves</h3>
      <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
        {lib.albums.map((a) => <button key={a.name} className="chip" onClick={() => show(a.name, { album: a.name })}>{a.name} <span className="faint">{a.count}</span></button>)}
        {lib.albums.length === 0 && <span className="faint small">Albums appear once pictures are sorted.</span>}
      </div>
      {lib.people.length > 0 && <><h3>Characters</h3><div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
        {lib.people.map((p) => <button key={p.id} className="chip" onClick={() => go("image")}>{p.name} <span className="faint">{p.count}</span></button>)}</div></>}
      <h3>By month</h3>
      <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
        {lib.months.slice(0, 24).map((m) => <button key={m.month} className="chip" onClick={() => show(new Date(m.month + "-01T12:00").toLocaleDateString(undefined, { month: "long", year: "numeric" }), { month: m.month })}>
          {new Date(m.month + "-01T12:00").toLocaleDateString(undefined, { month: "short", year: "numeric" })} <span className="faint">{m.count}</span></button>)}
        {lib.photos > 0 && <button className="chip" onClick={() => show("My photos", { photos: true })}>My photos <span className="faint">{lib.photos}</span></button>}
      </div>
    </div>
    {view && <div className="card">
      <div className="row" style={{ justifyContent: "space-between" }}><h2 style={{ margin: 0 }}>{view.title}</h2><span className="faint small">{view.ids.length} pictures · tick some for a collage</span></div>
      <div className="pick-grid">{view.ids.map((i) => <button key={i} className={"pick" + (sel.includes(i) ? " on" : "")} onClick={() => setSel(sel.includes(i) ? sel.filter((x) => x !== i) : [...sel, i].slice(0, 16))}>
        <img src={thumbUrl(i)} alt="" loading="lazy" /></button>)}</div>
      {sel.length >= 2 && <div className="row" style={{ gap: 8, marginTop: 10 }}>
        <input type="text" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Collage title (optional)" />
        {(["square", "wide", "tall"] as const).map((s) => <button key={s} className="btn" onClick={async () => {
          try { await studioApi.collage(sel, title, s); setMsg(""); setSel([]); setView((v) => v && { ...v, title: v.title + " · collage saved to your gallery" }); } catch (e) { setMsg(err(e)); }
        }}>Make a {s} collage</button>)}
      </div>}
    </div>}
  </div>;
}

function Batch() {
  const [picked, setPicked] = useState<string[]>([]);
  const [ops, setOps] = useState<Ops>({ auto: true });
  const [size, setSize] = useState(0);
  const [fmt, setFmt] = useState("jpg");
  const [label, setLabel] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const run = async (to: "zip" | "gallery") => {
    setBusy(true); setMsg("");
    const o = { ...ops, max_side: size };
    try {
      if (to === "zip") await postDownload("/api/studio/batch", { ids: picked, ops: o, fmt, label, to, name: "pictures" }, "pictures.zip");
      else { const r = await studioApi.batchToGallery(picked, o, label); setMsg(`Made ${r.made.length} new copies in your gallery.`); }
    } catch (e) { setMsg(err(e)); } finally { setBusy(false); }
  };
  return <div className="stack" style={{ gap: 14 }}>
    <Picker many picked={picked} onPick={setPicked} />
    <div className="card">
      <h2>What to do to all of them</h2>
      <OpsForm ops={ops} set={setOps} compact />
      <div className="row" style={{ gap: 8, flexWrap: "wrap", marginTop: 8 }}>
        <label className="small">Size <select value={size} onChange={(e) => setSize(Number(e.target.value))}>
          <option value={0}>as they are</option><option value={1080}>for social media (1080)</option><option value={1920}>for screens (1920)</option><option value={640}>small (640)</option></select></label>
        <label className="small">File type <select value={fmt} onChange={(e) => setFmt(e.target.value)}><option value="jpg">JPG (small)</option><option value="png">PNG (exact)</option><option value="webp">WebP (web)</option></select></label>
        <input type="text" value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Name in the corner (optional)" />
      </div>
      <div className="row" style={{ gap: 8, marginTop: 10 }}>
        <button className="btn primary" disabled={!picked.length || busy} onClick={() => run("zip")}>{busy ? "Working…" : `Download ${picked.length} as a ZIP`}</button>
        <button className="btn" disabled={!picked.length || busy} onClick={() => run("gallery")}>Save copies to my gallery</button>
      </div>
      {msg && <p className="small">{msg}</p>}
    </div>
  </div>;
}

function useModels() {
  const [models, setModels] = useState<ImageModel[]>([]);
  useEffect(() => { api.imageModels().then((m) => setModels(m.filter((x) => x.supported && (x.kind === "checkpoint" || x.kind === "diffusion_model")))).catch(() => {}); }, []);
  return models;
}

function Sketch() {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [color, setColor] = useState("#3a6ea5");
  const [brush, setBrush] = useState(18);
  const [prompt, setPrompt] = useState("");
  const [follow, setFollow] = useState(0.5);
  const [live, setLive] = useState(false);
  const [model, setModel] = useState("");
  const [out, setOut] = useState<string[]>([]);
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState("");
  const models = useModels();
  const drawing = useRef(false);
  const last = useRef<{ x: number; y: number } | null>(null);
  const liveTimer = useRef<number | undefined>(undefined);
  useEffect(() => { const c = canvas.current!; const x = c.getContext("2d")!; x.fillStyle = "#ffffff"; x.fillRect(0, 0, c.width, c.height); }, []);
  const pos = (e: React.PointerEvent) => { const c = canvas.current!; const r = c.getBoundingClientRect(); return { x: (e.clientX - r.left) * c.width / r.width, y: (e.clientY - r.top) * c.height / r.height }; };
  const line = (e: React.PointerEvent) => {
    if (!drawing.current) return;
    const x = canvas.current!.getContext("2d")!; const p = pos(e);
    x.strokeStyle = color; x.lineWidth = brush; x.lineCap = "round"; x.lineJoin = "round";
    x.beginPath(); const l = last.current || p; x.moveTo(l.x, l.y); x.lineTo(p.x, p.y); x.stroke(); last.current = p;
  };
  const go = async (isLive: boolean) => {
    if (!prompt.trim()) { if (!isLive) setMsg("Say what it is first, for example \"a lighthouse on a cliff at sunset\"."); return; }
    setMsg(""); setBusy(isLive ? "Live…" : "Drawing…");
    try {
      const j = await studioApi.sketch(canvas.current!.toDataURL("image/png"), prompt, follow, isLive, model);
      if (j.busy) { setBusy(""); return; }
      const done = await waitJob(j.id, (x) => setBusy((isLive ? "Live: " : "") + x.status));
      if (done?.state === "done") setOut((o) => [...done.images.map((g) => g.id), ...(isLive ? [] : o)].slice(0, 8));
      else if (done?.error) setMsg(done.error);
    } catch (e) { setMsg(err(e)); } finally { setBusy(""); }
  };
  const stopped = () => { drawing.current = false; last.current = null; if (live) { window.clearTimeout(liveTimer.current); liveTimer.current = window.setTimeout(() => go(true), 1200); } };
  return <div className="card">
    <p className="hint" style={{ marginTop: 0 }}>Draw rough shapes and colours, say what it is, and Burrow draws the picture from it. With <b>Live</b> on,
      a quick small version is redrawn each time you stop drawing for a moment (the picture model stays loaded while you draw).</p>
    <div className="studio-edit">
      <div className="studio-prev">
        <canvas ref={canvas} width={768} height={768} className="sketch-pad"
          onPointerDown={(e) => { drawing.current = true; last.current = pos(e); (e.target as HTMLElement).setPointerCapture(e.pointerId); line(e); }}
          onPointerMove={line} onPointerUp={stopped} onPointerLeave={() => { if (drawing.current) stopped(); }} />
        <div className="row" style={{ gap: 6, marginTop: 6, flexWrap: "wrap" }}>
          {["#3a6ea5", "#6fb4e6", "#3f8f3f", "#8a5a2b", "#e0b040", "#d04040", "#f0e6d6", "#222222", "#ffffff"].map((c) =>
            <button key={c} className={"swatch" + (color === c ? " on" : "")} style={{ background: c }} onClick={() => setColor(c)} aria-label={c} />)}
          <input type="color" value={color} onChange={(e) => setColor(e.target.value)} aria-label="Any colour" />
          <input type="range" min={3} max={80} value={brush} onChange={(e) => setBrush(Number(e.target.value))} aria-label="Brush size" />
          <button className="btn small" onClick={() => { const c = canvas.current!; const x = c.getContext("2d")!; x.fillStyle = "#ffffff"; x.fillRect(0, 0, c.width, c.height); }}>Clear</button>
        </div>
      </div>
      <div className="studio-side">
        <label className="field"><span>What is it?</span><textarea className="tool-box" rows={3} value={prompt} onChange={(e) => setPrompt(e.target.value)} placeholder="a lighthouse on a cliff at sunset, painting" /></label>
        <label className="field"><span>Picture model</span><select value={model} onChange={(e) => setModel(e.target.value)}>
          <option value="">the one I used last</option>{models.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select></label>
        <label className="slider-row small"><span>Follow my drawing</span><input type="range" min={0} max={1} step={0.05} value={follow} onChange={(e) => setFollow(Number(e.target.value))} /></label>
        <label className="row small" style={{ gap: 6 }}><input type="checkbox" checked={live} onChange={(e) => setLive(e.target.checked)} /> Live (redraw as I go)</label>
        <button className="btn primary" disabled={!!busy && !busy.startsWith("Live")} onClick={() => go(false)}>Draw it</button>
        {busy && <p className="small"><span className="spinner" /> {busy}</p>}
        {msg && <p className="small">{msg}</p>}
        <div className="pick-grid">{out.map((i) => <a key={i} className="pick" href={imageUrl(i)} target="_blank" rel="noreferrer"><img src={thumbUrl(i)} alt="" /></a>)}</div>
      </div>
    </div>
  </div>;
}

function Mix() {
  const models = useModels();
  const [a, setA] = useState("");
  const [b, setB] = useState("");
  const [ratio, setRatio] = useState(0.5);
  const [name, setName] = useState("");
  const [st, setSt] = useState<MixState | null>(null);
  const [msg, setMsg] = useState("");
  useEffect(() => {
    let stop = false;
    const tick = async () => { try { const s = await studioApi.mixState(); if (!stop) { setSt(s); if (s.state === "running") setTimeout(tick, 1500); } } catch { /* fine */ } };
    tick();
    return () => { stop = true; };
  }, []);
  const ma = models.find((m) => m.id === a), mb = models.find((m) => m.id === b);
  const clash = ma && mb && ma.family !== mb.family;
  return <div className="card">
    <p className="hint" style={{ marginTop: 0 }}>Blend two picture models of the same kind into a new one, for example the colours of one and the faces of
      another. It's done piece by piece on the processor, so it never needs much memory, and the new model appears with your others.</p>
    <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
      <label className="field"><span>First model</span><select value={a} onChange={(e) => setA(e.target.value)}><option value="">pick…</option>
        {models.map((m) => <option key={m.id} value={m.id}>{m.name} ({m.family_label})</option>)}</select></label>
      <label className="field"><span>Second model</span><select value={b} onChange={(e) => setB(e.target.value)}><option value="">pick…</option>
        {models.filter((m) => !ma || m.family === ma.family).map((m) => <option key={m.id} value={m.id}>{m.name} ({m.family_label})</option>)}</select></label>
    </div>
    <label className="slider-row small"><span>{Math.round(ratio * 100)}% first · {Math.round((1 - ratio) * 100)}% second</span>
      <input type="range" min={0.05} max={0.95} step={0.05} value={ratio} onChange={(e) => setRatio(Number(e.target.value))} /></label>
    <label className="field"><span>Name for the new model</span><input type="text" value={name} onChange={(e) => setName(e.target.value)} placeholder="My blend" /></label>
    {clash && <p className="warn-text small">These are different kinds of model, so they can't be mixed.</p>}
    <button className="btn primary" disabled={!a || !b || a === b || !name.trim() || !!clash || st?.state === "running"} onClick={async () => {
      setMsg("");
      try { setSt(await studioApi.mix(a, b, ratio, name)); const t = async () => { const s = await studioApi.mixState(); setSt(s); if (s.state === "running") setTimeout(t, 1500); }; setTimeout(t, 1500); }
      catch (e) { setMsg(err(e)); }
    }}>Make the new model</button>
    {st && st.state !== "idle" && <p className="small">{st.state === "running" && <span className="spinner" />} {st.status}</p>}
    {msg && <ErrorNote style={{ marginTop: 8 }}>{msg}</ErrorNote>}
  </div>;
}

function Print() {
  const [picked, setPicked] = useState<string[]>([]);
  const [checks, setChecks] = useState<PrintCheck[]>([]);
  const id = picked[0];
  useEffect(() => { if (id) studioApi.printCheck(id).then(setChecks).catch(() => setChecks([])); }, [id]);
  return <div className="stack" style={{ gap: 14 }}>
    <Picker picked={picked} onPick={setPicked} />
    {id && <div className="card">
      <h2>Make it print-ready</h2>
      <p className="hint" style={{ marginTop: 0 }}>Each one comes out at the size the print shop wants, at 300 dots per inch. Posters and canvas get an extra edge to
        trim (the bleed). T-shirts and stickers have the background removed. A ⚠ means the picture is small for that size, so press
        <b> Sharper and larger</b> in the Photo studio first.</p>
      {checks.map((c) => <div key={c.id} className="row" style={{ gap: 8, margin: "4px 0" }}>
        <span style={{ flex: 1 }}>{c.label}</span>
        <span className={c.sharp ? "faint small" : "warn-text small"}>{c.sharp ? `sharp (${c.dpi} dpi)` : `⚠ soft (${c.dpi} dpi)`}</span>
        <a className="btn small" href={`/api/studio/${id}/print?product=${c.id}`} download>Download</a></div>)}
    </div>}
  </div>;
}
