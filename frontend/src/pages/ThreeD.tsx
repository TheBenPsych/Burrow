import { useEffect, useState } from "react";

import { ImageJob, req } from "../api";
import { ErrorNote } from "../components/CopyForClaude";
import { ModelView } from "../components/Figure";
import { KitCard, KitStatus } from "../components/KitCard";
import { designApi, saveBlob } from "../design";
import { waitJob } from "../studio";
import { Picker } from "./Studio";

type Go = (page: string, id?: string) => void;
type Tab = "props" | "material" | "rig" | "scan" | "print" | "sky" | "sprites" | "puppet";
const TABS: [Tab, string, string][] = [
  ["props", "Props and level kits", "Describe a theme and its parts: each part is drawn, then made into a coloured 3D model, one at a time."],
  ["material", "Materials", "Any picture as a seamless material: colour, normal, height, roughness and shadow maps, for Blender, Unity, Unreal or Godot."],
  ["rig", "Rigged characters", "A 3D figure gets a skeleton and wave, idle and walk animations, ready for games and Blender."],
  ["scan", "Scan real things", "Photos of a real object (front, and if you like left, back and right) into a 3D model."],
  ["print", "3D printing helper", "Check an STL, OBJ or GLB for size, holes and overhangs, see filament and cost, and repair it."],
  ["sky", "Skybox maker", "A 360 sky or scene as a panorama and the six cube sides game engines want."],
  ["sprites", "3D to sprites", "Any 3D model drawn from all sides as a sprite sheet, smooth or as pixel art."],
  ["puppet", "2D puppet", "A character picture cut into body parts with joints, with a moving preview and GIFs."],
];
type Fig = { id: string; kind: string; file: string; title: string; image_id: string; params: Record<string, unknown> };
type Kit = { id: string; theme: string; state: string; items: { name: string; state: string; image_id?: string; figure_id?: string; error?: string }[] };
const err = (e: unknown) => (e as Error).message || "Something went wrong.";
const figUrl = (id: string) => `/api/figures/${id}/file`;

/** v0.70.0 3D page. */
export function ThreeDPage({ id }: { id: string | null; go: Go }) {
  const [tab, setTab] = useState<Tab>(() => (TABS.some(([k]) => k === id) ? id as Tab : "props"));
  const info = TABS.find(([k]) => k === tab)!;
  return <div className="page calm-page"><div className="calm-inner wide">
    <div className="calm-head"><h1>3D</h1></div>
    <p className="calm-lead">Make 3D models, materials, skies and sprites for games, Blender and 3D printing. Only the steps that draw
      or shape something new use the graphics card, one at a time with the usual fit checks.</p>
    <div className="tabs" style={{ flexWrap: "wrap" }}>
      {TABS.map(([k, l]) => <button key={k} className={tab === k ? "on" : ""} onClick={() => { setTab(k); window.location.hash = `#/3d/${k}`; }}>{l}</button>)}
    </div>
    <p className="muted small">{info[2]}</p>
    {tab === "props" && <Props />}
    {tab === "material" && <Material />}
    {tab === "rig" && <Rig />}
    {tab === "scan" && <Scan />}
    {tab === "print" && <PrintHelp />}
    {tab === "sky" && <Sky />}
    {tab === "sprites" && <Sprites />}
    {tab === "puppet" && <Puppet />}
  </div></div>;
}

function useFigures(kinds: string[]) {
  const [list, setList] = useState<Fig[]>([]);
  const load = () => req<Fig[]>("GET", "/api/figures").then((l) => setList(l.filter((f) => kinds.includes(f.kind)))).catch(() => {});
  useEffect(() => { load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return { list, load };
}

function FigPicker({ kinds, value, onPick }: { kinds: string[]; value: string; onPick: (f: Fig) => void }) {
  const { list } = useFigures(kinds);
  if (!list.length) return <p className="muted small">No 3D models yet. Make one on the Props tab, from a character (Characters → 3D figure), or by scanning.</p>;
  return <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>{list.slice(0, 60).map((f) =>
    <button key={f.id} className={"chip small" + (value === f.id ? " on" : "")} onClick={() => onPick(f)}>{f.title || f.kind}</button>)}</div>;
}

function ShowFig({ id, clip }: { id: string; clip?: string }) {
  return <div className="card"><ModelView url={figUrl(id)} clip={clip} />
    <div className="row" style={{ gap: 8, marginTop: 6 }}><a className="btn small" href={`${figUrl(id)}?download=true`}>Download .glb</a></div></div>;
}

function Props() {
  const [opts, setOpts] = useState<{ kits: Record<string, string[]>; scan_ready: boolean } | null>(null);
  const [theme, setTheme] = useState("dungeon");
  const [items, setItems] = useState("");
  const [style, setStyle] = useState("");
  const [kit, setKit] = useState<Kit | null>(null);
  const [kitStatus, setKitStatus] = useState<KitStatus | null>(null);
  const [error, setError] = useState("");
  const [shown, setShown] = useState("");
  // v0.99.0 any ready 3D model will do; otherwise offer TRELLIS.2 (the one Burrow suggests)
  const loadKit = () => req<{ kit: KitStatus; models: KitStatus[] }>("GET", "/api/figures/status").then((r) =>
    setKitStatus(r.models?.find((m) => m.ready) || r.models?.[0] || r.kit)).catch(() => {});
  useEffect(() => {
    req<{ kits: Record<string, string[]>; scan_ready: boolean }>("GET", "/api/3d/options").then((o) => { setOpts(o); setItems(o.kits.dungeon.join(", ")); }).catch(() => {});
    loadKit();
  }, []);
  useEffect(() => {
    if (!kit || kit.state !== "running") return;
    const t = setInterval(() => req<Kit>("GET", `/api/3d/props/${kit.id}`).then(setKit).catch(() => {}), 2500);
    return () => clearInterval(t);
  }, [kit]);
  return <div className="stack">
    {kitStatus && !kitStatus.ready && <KitCard kit={kitStatus} installUrl={`/api/figures/install?model=${kitStatus.key === "figure" ? "hunyuan21" : kitStatus.key}`} onChanged={loadKit} primary />}
    <div className="card stack" style={{ gap: 8 }}>
      <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>{Object.keys(opts?.kits || {}).map((k) =>
        <button key={k} className={"chip small" + (theme === k ? " on" : "")} onClick={() => { setTheme(k); setItems(opts!.kits[k].join(", ")); }}>{k}</button>)}</div>
      <label className="small">Theme <input value={theme} onChange={(e) => setTheme(e.target.value)} /></label>
      <label className="small">Parts (comma between them, up to 12) <textarea rows={2} value={items} onChange={(e) => setItems(e.target.value)} /></label>
      <label className="small">Look (optional) <input value={style} placeholder="low poly, hand painted, realistic…" onChange={(e) => setStyle(e.target.value)} /></label>
      <div><button className="btn primary" disabled={!items.trim() || kit?.state === "running"} onClick={async () => {
        setError("");
        try { setKit(await req<Kit>("POST", "/api/3d/props", { theme, style, items: items.split(",").map((s) => s.trim()).filter(Boolean).slice(0, 12) })); } catch (e) { setError(err(e)); }
      }}>Make the kit</button></div>
    </div>
    {kit && <div className="card stack" style={{ gap: 6 }}>
      <div className="row" style={{ justifyContent: "space-between" }}><strong>{kit.theme || "Kit"}</strong>
        <span className="row" style={{ gap: 6 }}>
          {kit.state === "running" && <button className="btn ghost small" onClick={() => req("POST", `/api/3d/props/${kit.id}/stop`)}>Stop after this part</button>}
          <a className="btn small" href={`/api/3d/props/${kit.id}/zip`}>Download all (.zip)</a></span></div>
      {kit.items.map((it, i) => <div key={i} className="row small" style={{ gap: 8, justifyContent: "space-between" }}>
        <span>{it.name}</span>
        <span className="muted">{it.state === "done" ? <button className="btn ghost small" onClick={() => setShown(it.figure_id || "")}>Show</button> : it.error || it.state}</span></div>)}
    </div>}
    {shown && <ShowFig id={shown} />}
    {error && <ErrorNote>{error}</ErrorNote>}
  </div>;
}

function Material() {
  const [picked, setPicked] = useState<string[]>([]);
  const [what, setWhat] = useState("");
  const [b, setB] = useState({ strength: 1, metal: false, size: 1024, name: "material" });
  const [preview, setPreview] = useState("");
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  return <div className="stack">
    <div className="card row" style={{ gap: 8, flexWrap: "wrap" }}>
      <label className="small">Draw a new one (optional) <input value={what} placeholder="mossy cobblestone" onChange={(e) => setWhat(e.target.value)} /></label>
      <button className="btn" disabled={what.trim().length < 2 || !!status} onClick={async () => {
        setError("");
        try {
          const j = await req<ImageJob>("POST", "/api/3d/material/draw", { what });
          const end = await waitJob(j.id, (x) => setStatus(x.status));
          setStatus("");
          if (end?.state === "done" && end.images[0]) setPicked([end.images[0].id]); else if (end) setError(end.error);
        } catch (e) { setStatus(""); setError(err(e)); }
      }}>Draw it</button>
      {status && <span className="muted small">{status}</span>}
    </div>
    <Picker picked={picked} onPick={setPicked} />
    <div className="card stack" style={{ gap: 8 }}>
      <label className="slider-row small"><span>Bumpiness</span><input type="range" min={0.2} max={3} step={0.1} value={b.strength} onChange={(e) => setB({ ...b, strength: Number(e.target.value) })} /></label>
      <label className="row small" style={{ gap: 6 }}><input type="checkbox" checked={b.metal} onChange={(e) => setB({ ...b, metal: e.target.checked })} />It's metal</label>
      <label className="small">Size <select value={b.size} onChange={(e) => setB({ ...b, size: Number(e.target.value) })}>{[512, 1024, 2048].map((s) => <option key={s} value={s}>{s}</option>)}</select></label>
      <label className="small">Name <input value={b.name} onChange={(e) => setB({ ...b, name: e.target.value })} /></label>
      <div className="row" style={{ gap: 8 }}>
        <button className="btn" disabled={!picked.length} onClick={async () => { setError(""); try { setPreview(URL.createObjectURL(await designApi.blob("/api/3d/material/preview", { ...b, image_id: picked[0] }))); } catch (e) { setError(err(e)); } }}>Preview</button>
        <button className="btn primary" disabled={!picked.length} onClick={() => designApi.download("/api/3d/material", { ...b, image_id: picked[0] }, `${b.name || "material"}.zip`).catch((e) => setError(err(e)))}>Download the maps</button>
      </div>
    </div>
    {preview && <img src={preview} alt="Material on a ball" style={{ width: 256 }} />}
    {error && <ErrorNote>{error}</ErrorNote>}
  </div>;
}

function Rig() {
  const [fig, setFig] = useState("");
  const [made, setMade] = useState<Fig | null>(null);
  const [clip, setClip] = useState("Wave");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  return <div className="stack">
    <FigPicker kinds={["3d", "scan"]} value={fig} onPick={(f) => setFig(f.id)} />
    <div><button className="btn primary" disabled={!fig || busy} onClick={async () => {
      setBusy(true); setError("");
      try { setMade(await req<Fig>("POST", "/api/3d/rig", { figure_id: fig })); } catch (e) { setError(err(e)); }
      setBusy(false);
    }}>{busy ? "Rigging…" : "Add a skeleton"}</button></div>
    {made && <>
      <div className="row" style={{ gap: 6 }}>{["Wave", "Idle", "Walk"].map((c) => <button key={c} className={"chip small" + (clip === c ? " on" : "")} onClick={() => setClip(c)}>{c}</button>)}</div>
      <ShowFig id={made.id} clip={clip} />
      <p className="muted small">In Blender: File → Import → glTF. The animations are in the Action list. Unity and Godot import the .glb directly.</p>
    </>}
    {error && <ErrorNote>{error}</ErrorNote>}
  </div>;
}

function Scan() {
  const [views, setViews] = useState<Record<string, string[]>>({ front: [], left: [], back: [], right: [] });
  const [view, setView] = useState("front");
  const [kit, setKit] = useState<KitStatus | null>(null);
  const [job, setJob] = useState<{ id: string; state: string; status: string; error: string; result?: Fig | null } | null>(null);
  const [error, setError] = useState("");
  const load = () => req<{ kit: KitStatus }>("GET", "/api/3d/scan/status").then((r) => setKit(r.kit)).catch(() => {});
  useEffect(() => {
    if (!job || !["queued", "preparing", "running"].includes(job.state)) return;
    const t = setInterval(() => req<typeof job[]>("GET", "/api/figures/jobs").then((js) => { const j = js.find((x) => x?.id === job.id); if (j) setJob(j); }).catch(() => {}), 2000);
    return () => clearInterval(t);
  }, [job]);
  const several = Object.values(views).filter((v) => v.length).length > 1;
  return <div className="stack">
    <p className="small">Take photos of the thing on a plain table: the front, and for a better result also the left, back and right side.
      One photo works too.</p>
    <div className="row" style={{ gap: 6 }}>{Object.keys(views).map((v) => <button key={v} className={"chip small" + (view === v ? " on" : "")} onClick={() => setView(v)}>
      {v}{views[v].length ? " ✓" : ""}</button>)}</div>
    <Picker picked={views[view]} onPick={(ids) => setViews({ ...views, [view]: ids.slice(0, 1) })} />
    {several && kit && !kit.ready && <KitCard kit={kit} installUrl="/api/3d/scan/install" onChanged={load} />}
    {several && !kit && <button className="btn small" onClick={load}>Check the photos-to-3D model</button>}
    <div><button className="btn primary" disabled={!views.front.length} onClick={async () => {
      setError("");
      try {
        setJob(await req("POST", "/api/3d/scan", { front: views.front[0], left: views.left[0] || "", back: views.back[0] || "", right: views.right[0] || "" }));
      } catch (e) { setError(err(e)); }
    }}>Make the 3D model</button></div>
    {job && job.state !== "done" && <p className="muted small">{job.error || job.status}</p>}
    {job?.state === "done" && job.result && <ShowFig id={job.result.id} />}
    {error && <ErrorNote>{error}</ErrorNote>}
  </div>;
}

type Report = { size_mm: number[]; volume_cm3: number; grams: number; cost: number; hours: number; triangles: number; watertight: boolean; problems: string[] };

function PrintHelp() {
  const [file, setFile] = useState<File | null>(null);
  const [rep, setRep] = useState<Report | null>(null);
  const [price, setPrice] = useState(20);
  const [height, setHeight] = useState(0);
  const [base, setBase] = useState(0);
  const [drawing, setDrawing] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const check = async (f: File) => {
    setBusy(true); setError(""); setRep(null);
    try {
      const r = await fetch(`/api/3d/print/check?name=${encodeURIComponent(f.name)}&price_per_kg=${price}`, { method: "POST", body: f });
      const j = await r.json();
      if (!r.ok) throw new Error(j.detail || "Failed");
      setRep(j);
    } catch (e) { setError(err(e)); }
    setBusy(false);
  };
  return <div className="stack">
    <div className="card row" style={{ gap: 8, flexWrap: "wrap" }}>
      <label className="btn primary">{busy ? "Checking…" : file ? "Check another file" : "Add an STL, OBJ or GLB"}
        <input type="file" hidden accept=".stl,.obj,.glb" onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) { setFile(f); check(f); } }} /></label>
      <label className="small">Filament price per kg <input type="number" min={1} value={price} onChange={(e) => setPrice(Number(e.target.value))} /></label>
    </div>
    {rep && <div className="card stack" style={{ gap: 4 }}>
      <strong>{file?.name}</strong>
      <span className="small">Size: {rep.size_mm.join(" × ")} mm · {rep.triangles.toLocaleString()} triangles</span>
      <span className="small">About {rep.grams} g of PLA (15% infill), about {rep.cost} to print, about {rep.hours} hours</span>
      <span className="small">{rep.watertight ? "✓ Closed surface (good to print)" : "✗ Has holes"}</span>
      {rep.problems.map((p) => <span key={p} className="small">⚠ {p}</span>)}
    </div>}
    {file && <div className="card stack" style={{ gap: 8 }}>
      <strong>Repair and resize</strong>
      <label className="small">Height in mm (0 = keep) <input type="number" min={0} value={height} onChange={(e) => setHeight(Number(e.target.value))} /></label>
      <label className="small">Flatten the bottom by mm (0 = no) <input type="number" min={0} step={0.5} value={base} onChange={(e) => setBase(Number(e.target.value))} /></label>
      <div><button className="btn primary" onClick={async () => {
        setError("");
        try {
          const r = await fetch(`/api/3d/print/fix?name=${encodeURIComponent(file.name)}&height_mm=${height}&flat_base_mm=${base}`, { method: "POST", body: file });
          if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || "Failed");
          saveBlob(await r.blob(), file.name.replace(/\.[^.]+$/, "") + "-fixed.stl");
        } catch (e) { setError(err(e)); }
      }}>Download the fixed STL</button></div>
    </div>}
    {file && <div className="card stack" style={{ gap: 8 }}>
      <strong>Measured drawing</strong>
      <p className="hint" style={{ margin: 0 }}>Front, side and top views with their sizes in mm, to check against a ruler or print.</p>
      <div className="row" style={{ gap: 8 }}><button className="btn" onClick={async () => {
        setError("");
        try {
          const r = await fetch(`/api/3d/print/drawing?name=${encodeURIComponent(file.name)}`, { method: "POST", body: file });
          if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || "Failed");
          setDrawing(await r.text());
        } catch (e) { setError(err(e)); }
      }}>Make the drawing</button>
        {drawing && <button className="btn ghost" onClick={() => saveBlob(new Blob([drawing], { type: "image/svg+xml" }), file.name.replace(/\.[^.]+$/, "") + "-drawing.svg")}>Download it</button>}</div>
      {drawing && <img alt="Measured drawing" style={{ maxWidth: "100%", background: "#fff", borderRadius: 8 }}
        src={"data:image/svg+xml;charset=utf-8," + encodeURIComponent(drawing)} />}
    </div>}
    <PartsFit />
    {error && <ErrorNote>{error}</ErrorNote>}
  </div>;
}

/** v0.96.0 two printed parts, exported where they go together: do they fit? */
function PartsFit() {
  const [parts, setParts] = useState<File[]>([]);
  const [res, setRes] = useState<{ verdict: string; advice: string; gap_mm?: number; overlap_mm?: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const read = (f: File) => new Promise<string>((ok, bad) => { const r = new FileReader(); r.onload = () => ok(String(r.result)); r.onerror = () => bad(new Error("Couldn't read that file")); r.readAsDataURL(f); });
  const check = async (fs: File[]) => {
    setBusy(true); setError(""); setRes(null);
    try { setRes(await req("POST", "/api/3d/print/fit", { a_name: fs[0].name, a: await read(fs[0]), b_name: fs[1].name, b: await read(fs[1]) })); }
    catch (e) { setError(err(e)); }
    setBusy(false);
  };
  return <div className="card stack" style={{ gap: 8 }}>
    <strong>Do two parts fit together?</strong>
    <p className="hint" style={{ margin: 0 }}>Export both parts from your 3D program in the position they go together (as one assembly), then add them here.
      Burrow measures the gap where they meet and says what to change.</p>
    <label className="btn">{busy ? "Measuring…" : "Add the two parts (STL, OBJ or GLB)"}
      <input type="file" hidden multiple accept=".stl,.obj,.glb" onChange={(e) => {
        const fs = [...(e.target.files || [])].slice(0, 2); e.target.value = "";
        if (fs.length < 2) { setError("Pick both parts at once (hold Ctrl and click the second one)."); return; }
        setParts(fs); check(fs);
      }} /></label>
    {res && <div className="small">{res.verdict === "good" ? "✓ " : "⚠ "}{parts.map((p) => p.name).join(" + ")}: {res.advice}</div>}
    {error && <ErrorNote>{error}</ErrorNote>}
  </div>;
}

function Sky() {
  const [picked, setPicked] = useState<string[]>([]);
  const [what, setWhat] = useState("");
  const [size, setSize] = useState(1024);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  return <div className="stack">
    <div className="card row" style={{ gap: 8, flexWrap: "wrap" }}>
      <label className="small">Describe the sky or place <input value={what} placeholder="sunset over pink clouds" onChange={(e) => setWhat(e.target.value)} /></label>
      <button className="btn" disabled={what.trim().length < 2 || !!status} onClick={async () => {
        setError("");
        try {
          const j = await req<ImageJob>("POST", "/api/3d/skybox/draw", { what });
          const end = await waitJob(j.id, (x) => setStatus(x.status));
          setStatus("");
          if (end?.state === "done" && end.images[0]) setPicked([end.images[0].id]); else if (end) setError(end.error);
        } catch (e) { setStatus(""); setError(err(e)); }
      }}>Draw it</button>
      {status && <span className="muted small">{status}</span>}
    </div>
    <p className="small">Or pick a wide picture (twice as wide as tall works best):</p>
    <Picker picked={picked} onPick={setPicked} />
    <div className="row" style={{ gap: 8 }}>
      <label className="small">Cube side <select value={size} onChange={(e) => setSize(Number(e.target.value))}>{[512, 1024, 2048].map((s) => <option key={s} value={s}>{s}</option>)}</select></label>
      <button className="btn primary" disabled={!picked.length} onClick={() => designApi.download("/api/3d/skybox", { image_id: picked[0], size }, "skybox.zip").catch((e) => setError(err(e)))}>Download the skybox</button>
    </div>
    {error && <ErrorNote>{error}</ErrorNote>}
  </div>;
}

function Sprites() {
  const [fig, setFig] = useState("");
  const [b, setB] = useState({ directions: 8, size: 256, pitch: 20, pixel: 0, colors: 24 });
  const [error, setError] = useState("");
  return <div className="stack">
    <FigPicker kinds={["3d", "scan", "rigged"]} value={fig} onPick={(f) => setFig(f.id)} />
    <div className="card row" style={{ gap: 8, flexWrap: "wrap" }}>
      <label className="small">Sides <select value={b.directions} onChange={(e) => setB({ ...b, directions: Number(e.target.value) })}>{[1, 4, 8, 16].map((n) => <option key={n}>{n}</option>)}</select></label>
      <label className="small">Size <select value={b.size} onChange={(e) => setB({ ...b, size: Number(e.target.value) })}>{[64, 128, 256, 512].map((n) => <option key={n}>{n}</option>)}</select></label>
      <label className="small">Look down <input type="number" min={-10} max={80} value={b.pitch} onChange={(e) => setB({ ...b, pitch: Number(e.target.value) })} />°</label>
      <label className="small">Pixel art <select value={b.pixel} onChange={(e) => setB({ ...b, pixel: Number(e.target.value) })}>
        <option value={0}>no (smooth)</option>{[16, 24, 32, 48, 64].map((n) => <option key={n} value={n}>{n} pixels</option>)}</select></label>
      <button className="btn primary" disabled={!fig} onClick={() => designApi.download("/api/3d/sprites", { ...b, figure_id: fig }, "sprites.zip").catch((e) => setError(err(e)))}>Download the sprites</button>
    </div>
    {error && <ErrorNote>{error}</ErrorNote>}
  </div>;
}

function Puppet() {
  const [picked, setPicked] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  return <div className="stack">
    <p className="small">Pick a picture of one character standing, arms a little away from the body, whole body in view.</p>
    <Picker picked={picked} onPick={setPicked} />
    <div><button className="btn primary" disabled={!picked.length || busy} onClick={async () => {
      setBusy(true); setError("");
      try { await designApi.download("/api/3d/puppet", { image_id: picked[0] }, "puppet.zip"); } catch (e) { setError(err(e)); }
      setBusy(false);
    }}>{busy ? "Cutting it up…" : "Make the puppet"}</button></div>
    <p className="muted small">Open preview.html from the ZIP to see it move. The parts and rig.json work in game engines and animation apps.</p>
    {error && <ErrorNote>{error}</ErrorNote>}
  </div>;
}
