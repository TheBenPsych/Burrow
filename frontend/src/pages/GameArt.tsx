import { useCallback, useEffect, useState } from "react";
import { Character, CodeProject, api, req } from "../api";
import { ErrorNote } from "../components/CopyForClaude";
import { IconDownload, IconTrash } from "../components/icons";
import { pendingFirst } from "./Chat";
import { toast } from "../components/Toast";

type Art = { id: string; kind: "texture" | "sprites"; title: string; state: string; status: string; error: string; files: string[];
  params: { kind?: string; size?: number; poses?: string[]; cell?: number; pixel?: boolean } };
type Tab = "texture" | "sprites" | "crash";
const LIVE = ["drawing", "finishing"];
const fileUrl = (a: Art, f: string, dl = false) => `/api/gameart/${a.id}/file/${f}${dl ? "?download=true" : ""}`;

/** v0.43.0 "Game art": Minecraft textures, game sprite sheets and the crash log fixer. */
export function GameArtPage({ go }: { go: (page: string, id?: string) => void }) {
  const [tab, setTab] = useState<Tab>("texture");
  const [arts, setArts] = useState<Art[]>([]);
  const [projects, setProjects] = useState<CodeProject[]>([]);
  const reload = useCallback(() => { req<Art[]>("GET", "/api/gameart").then(setArts).catch(() => {}); }, []);
  useEffect(() => { reload(); api.codeProjects().then(setProjects).catch(() => {}); }, [reload]);
  const live = arts.some((a) => LIVE.includes(a.state));
  useEffect(() => {
    if (!live) return;
    const t = setInterval(reload, 1500);
    return () => clearInterval(t);
  }, [live, reload]);
  const mine = arts.filter((a) => a.kind === tab);
  return (
    <>
      <div className="topbar"><h1>Game art</h1></div>
      <div className="page narrow">
        <p className="muted" style={{ marginTop: 0 }}>Make pixel-art textures for Minecraft mods and sprite sheets for games with your
          picture model, or find out why Minecraft crashed. Pictures are made one at a time on your graphics card.</p>
        <div className="seg" style={{ maxWidth: 520, marginBottom: 14 }}>
          <button className={tab === "texture" ? "on" : ""} onClick={() => setTab("texture")}>Minecraft textures</button>
          <button className={tab === "sprites" ? "on" : ""} onClick={() => setTab("sprites")}>Sprite sheets</button>
          <button className={tab === "crash" ? "on" : ""} onClick={() => setTab("crash")}>Fix a crash</button>
        </div>
        {tab === "texture" && <TextureForm onStarted={(a) => setArts((x) => [a, ...x])} />}
        {tab === "sprites" && <SpriteForm onStarted={(a) => setArts((x) => [a, ...x])} />}
        {tab === "crash" && <CrashFixer go={go} />}
        {tab !== "crash" && <>
          <h3 style={{ marginTop: 22 }}>{tab === "texture" ? "Your textures" : "Your sprite sheets"}</h3>
          {mine.length === 0 && <p className="muted">Nothing here yet.</p>}
          <div className="stack">{mine.map((a) => <ArtCard key={a.id} a={a} projects={projects} onChanged={reload} />)}</div>
        </>}
      </div>
    </>
  );
}

function TextureForm({ onStarted }: { onStarted: (a: Art) => void }) {
  const [what, setWhat] = useState("");
  const [kind, setKind] = useState<"item" | "block">("item");
  const [size, setSize] = useState(16);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const make = async () => {
    setBusy(true); setErr("");
    try { onStarted(await req<Art>("POST", "/api/gameart/texture", { what, kind, size, tries: 4 })); setWhat(""); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <div className="card" style={{ padding: 14 }}>
      <div className="seg" style={{ maxWidth: 300, marginBottom: 10 }}>
        <button className={kind === "item" ? "on" : ""} onClick={() => setKind("item")}>Item</button>
        <button className={kind === "block" ? "on" : ""} onClick={() => setKind("block")}>Block</button>
      </div>
      <label className="field"><span>What is it?</span>
        <input type="text" value={what} onChange={(e) => setWhat(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && what.trim()) make(); }}
          placeholder={kind === "item" ? "a glowing blue mushroom" : "ruby ore in stone"} /></label>
      <label className="field" style={{ marginTop: 8, maxWidth: 260 }}><span>Size</span>
        <select value={size} onChange={(e) => setSize(Number(e.target.value))}>
          <option value={16}>16 × 16 (normal Minecraft)</option><option value={32}>32 × 32 (more detail)</option>
        </select></label>
      {err && <ErrorNote>{err}</ErrorNote>}
      <div className="row" style={{ marginTop: 10, gap: 10, alignItems: "center" }}>
        <button className="btn primary" disabled={busy || !what.trim()} onClick={make}>{busy ? <><span className="spinner" /> Starting…</> : "Make 4 tries"}</button>
        <span className="hint">You pick the one you like, then put it in your mod.</span>
      </div>
    </div>
  );
}

function SpriteForm({ onStarted }: { onStarted: (a: Art) => void }) {
  const [chars, setChars] = useState<Character[]>([]);
  const [who, setWho] = useState("");
  const [look, setLook] = useState("");
  const [poses, setPoses] = useState("idle, standing\nwalking, left foot forward\nwalking, right foot forward\njumping in the air\nattacking, swinging a sword");
  const [cell, setCell] = useState(64);
  const [pixel, setPixel] = useState(true);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  useEffect(() => { api.characters().then(setChars).catch(() => {}); }, []);
  const list = poses.split("\n").map((x) => x.trim()).filter(Boolean).slice(0, 12);
  const make = async () => {
    setBusy(true); setErr("");
    try { onStarted(await req<Art>("POST", "/api/gameart/sprites", { character_id: who, look, poses: list, cell, pixel })); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <div className="card" style={{ padding: 14 }}>
      <label className="field"><span>Who?</span>
        <select value={who} onChange={(e) => setWho(e.target.value)}>
          <option value="">Describe someone new below</option>
          {chars.map((c) => <option key={c.id} value={c.id}>{c.name} (keeps their look)</option>)}
        </select></label>
      <label className="field" style={{ marginTop: 8 }}><span>{who ? "Anything to add (optional)" : "What do they look like?"}</span>
        <input type="text" value={look} onChange={(e) => setLook(e.target.value)} placeholder="a small knight in blue armour with a red cape" /></label>
      <label className="field" style={{ marginTop: 8 }}><span>Poses, one per line ({list.length} of 12)</span>
        <textarea rows={5} value={poses} onChange={(e) => setPoses(e.target.value)} /></label>
      <div className="row" style={{ gap: 14, marginTop: 8, flexWrap: "wrap", alignItems: "center" }}>
        <label className="field" style={{ margin: 0, minWidth: 200 }}><span>Frame size</span>
          <select value={cell} onChange={(e) => setCell(Number(e.target.value))}>
            {[32, 64, 128, 256].map((n) => <option key={n} value={n}>{n} × {n}</option>)}
          </select></label>
        <label className="row" style={{ gap: 8 }}><input type="checkbox" checked={pixel} onChange={(e) => setPixel(e.target.checked)} /> Pixel art</label>
      </div>
      {err && <ErrorNote>{err}</ErrorNote>}
      <div className="row" style={{ marginTop: 10, gap: 10, alignItems: "center" }}>
        <button className="btn primary" disabled={busy || (!who && !look.trim()) || !list.length} onClick={make}>
          {busy ? <><span className="spinner" /> Starting…</> : "Make the sprite sheet"}</button>
        <span className="hint">One picture per pose, all in one go. Burrow cuts them out and lines them up.</span>
      </div>
    </div>
  );
}

function ArtCard({ a, projects, onChanged }: { a: Art; projects: CodeProject[]; onChanged: () => void }) {
  const tries = a.files.filter((f) => f.startsWith("try"));
  const frames = a.files.filter((f) => f.startsWith("frame"));
  const [pick, setPick] = useState(a.kind === "texture" ? tries[0] || "try1.png" : "sheet.png");
  const [proj, setProj] = useState("");
  const [name, setName] = useState(a.title.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "").slice(0, 40));
  const [frame, setFrame] = useState(0);
  const [msg, setMsg] = useState("");
  useEffect(() => {
    if (a.kind !== "sprites" || frames.length < 2) return;
    const t = setInterval(() => setFrame((f) => (f + 1) % frames.length), 220);
    return () => clearInterval(t);
  }, [a.kind, frames.length]);
  const put = async () => {
    try {
      const r = await req<{ path: string; mod_id: string }>("POST", `/api/gameart/${a.id}/to-project`, { project_id: proj, pick, name });
      setMsg(`Saved as ${r.path}${r.mod_id ? "" : " (this project isn't a mod yet, so it went in a textures folder)"}`);
      toast("Put into the project");
    } catch (e) { setMsg((e as Error).message); }
  };
  return (
    <div className="card" style={{ padding: 12 }}>
      <div className="row" style={{ gap: 8, alignItems: "center" }}>
        <strong className="grow">{a.title}</strong>
        <span className="hint">{a.kind === "texture" ? `${a.params.kind} · ${a.params.size}×${a.params.size}` : `${a.params.poses?.length} poses · ${a.params.cell}px`}</span>
        {LIVE.includes(a.state) && <button className="btn small ghost" onClick={() => req("POST", `/api/gameart/${a.id}/cancel`).then(onChanged)}>Stop</button>}
        <button className="icon-btn" title="Delete" onClick={() => req("DELETE", `/api/gameart/${a.id}`).then(onChanged)}><IconTrash /></button>
      </div>
      {LIVE.includes(a.state) && <div className="row" style={{ gap: 10, marginTop: 8 }}><span className="spinner" />
        <span>{a.state === "finishing" ? "Turning it into pixel art…" : a.status}</span></div>}
      {a.state === "error" && <ErrorNote>{a.error}</ErrorNote>}
      {a.state === "done" && a.kind === "texture" && (
        <div className="row" style={{ gap: 12, marginTop: 10, flexWrap: "wrap" }}>
          {tries.map((f) => (
            <button key={f} className={"pix-pick" + (pick === f ? " on" : "")} onClick={() => setPick(f)} title="Pick this one">
              <img src={fileUrl(a, f)} alt="" className="pix" width={96} height={96} />
              <img src={fileUrl(a, f.replace("try", "big"))} alt="" width={48} height={48} style={{ borderRadius: 6, opacity: 0.8 }} />
            </button>
          ))}
        </div>
      )}
      {a.state === "done" && a.kind === "sprites" && (
        <div className="row" style={{ gap: 14, marginTop: 10, alignItems: "flex-end", flexWrap: "wrap" }}>
          <img src={fileUrl(a, "sheet.png")} alt="Sprite sheet" className={a.params.pixel ? "pix checker" : "checker"} style={{ width: "100%", maxWidth: 520, height: "auto" }} />
          {frames.length > 0 && <div className="stack" style={{ alignItems: "center", gap: 4 }}>
            <img src={fileUrl(a, frames[frame] || frames[0])} alt="" className={a.params.pixel ? "pix checker" : "checker"} width={128} height={128} />
            <span className="hint">Playing the frames</span></div>}
        </div>
      )}
      {a.state === "done" && (
        <div className="row" style={{ gap: 8, marginTop: 10, flexWrap: "wrap", alignItems: "center" }}>
          <a className="btn small" href={fileUrl(a, pick, true)}><IconDownload className="ico" /> Download {a.kind === "texture" ? "PNG" : "sheet"}</a>
          {a.kind === "sprites" && <a className="btn small ghost" href={fileUrl(a, "sheet.json", true)}>Frame list (.json)</a>}
          {projects.length > 0 && <>
            <span className="hint" style={{ marginLeft: 6 }}>or put it in</span>
            <select value={proj} onChange={(e) => setProj(e.target.value)} style={{ maxWidth: 200 }}>
              <option value="">a Code project…</option>
              {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
            {proj && <>
              <input type="text" value={name} onChange={(e) => setName(e.target.value)} style={{ maxWidth: 160 }} title="File name in the mod, like ruby_ore" />
              <button className="btn small primary" disabled={!name.trim()} onClick={put}>Put it in</button>
            </>}
          </>}
        </div>
      )}
      {msg && <p className="hint" style={{ marginBottom: 0 }}>{msg}</p>}
    </div>
  );
}

type Reading = { kind: string; title: string; error: string; caused_by: string; mods: string[]; fixes: string[]; looks_like: boolean; trimmed: string };

function CrashFixer({ go }: { go: (page: string, id?: string) => void }) {
  const [text, setText] = useState("");
  const [r, setR] = useState<Reading | null>(null);
  const [err, setErr] = useState("");
  const read = async (t = text) => {
    setErr("");
    try { setR(await req<Reading>("POST", "/api/crashlog/read", { text: t })); } catch (e) { setErr((e as Error).message); }
  };
  const pickFile = async (f: File | undefined) => {
    if (!f) return;
    const t = await f.text();
    setText(t); read(t);
  };
  const ask = async () => {
    if (!r) return;
    try {
      const c = await api.createConversation(null, null);
      pendingFirst.set(c.id, `My Minecraft crashed. Why, and how do I fix it?\n\n\`\`\`\n${r.trimmed}\n\`\`\``);
      go("chat", c.id);
    } catch (e) { setErr((e as Error).message); }
  };
  return (
    <div className="card" style={{ padding: 14 }}>
      <p className="hint" style={{ marginTop: 0 }}>Paste the crash report (from the crash-reports folder) or latest.log (from the logs folder),
        or pick the file. You can also just paste a log into any chat.</p>
      <textarea rows={8} value={text} onChange={(e) => setText(e.target.value)} placeholder="---- Minecraft Crash Report ----" style={{ fontFamily: "var(--mono, monospace)", fontSize: 12 }} />
      <div className="row" style={{ gap: 10, marginTop: 8, alignItems: "center" }}>
        <button className="btn primary" disabled={!text.trim()} onClick={() => read()}>Read it</button>
        <label className="btn ghost">Pick a file<input type="file" accept=".txt,.log" hidden onChange={(e) => pickFile(e.target.files?.[0])} /></label>
      </div>
      {err && <ErrorNote>{err}</ErrorNote>}
      {r && (
        <div style={{ marginTop: 12 }}>
          {!r.looks_like && <p className="hint">This doesn't look like a crash log, but here's what Burrow found.</p>}
          {r.title && <p><b>What the game said:</b> {r.title}</p>}
          {(r.caused_by || r.error) && <p><b>The error:</b> <code style={{ wordBreak: "break-word" }}>{(r.caused_by || r.error).slice(0, 300)}</code></p>}
          {r.mods.length > 0 && <p><b>Most likely involved:</b> {r.mods.join(", ")}</p>}
          {r.fixes.length > 0 && <><b>Known fixes</b><ol style={{ marginTop: 4 }}>{r.fixes.map((f) => <li key={f}>{f}</li>)}</ol></>}
          {!r.fixes.length && <p className="hint">No well-known fix matched. The AI can read the whole log.</p>}
          <button className="btn primary" onClick={ask}>Ask the AI to explain and fix it</button>
        </div>
      )}
    </div>
  );
}
