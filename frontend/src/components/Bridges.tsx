import { useEffect, useRef, useState } from "react";

import { api, thumbUrl } from "../api";
import { bridgesApi, copy, GithubInfo, readFileAs, Recipe, RecipeJob } from "../bridges";
import { ErrorNote } from "./CopyForClaude";
import { Modal } from "./Modal";

type Go = (page: string, id?: string) => void;
const err = (e: unknown) => (e as Error).message || "Something went wrong.";

// ------------------------------------------------------------------------------------- import a ComfyUI workflow

/** v0.64.0 Images page: a ComfyUI workflow file turned into a simple form (no nodes to look at). */
export function RecipesCard() {
  const [list, setList] = useState<Recipe[]>([]);
  const [open, setOpen] = useState<Recipe | null>(null);
  const [msg, setMsg] = useState("");
  const load = () => bridgesApi.recipes().then(setList).catch(() => {});
  useEffect(() => { load(); }, []);
  const add = async (f?: File) => {
    if (!f) return;
    setMsg("");
    try {
      const r = await bridgesApi.importRecipe(f.name.replace(/\.json$/i, ""), await readFileAs(f, "text"));
      await load(); setOpen({ ...r, files: r.files });
    } catch (e) { setMsg(err(e)); }
  };
  return <div className="card">
    <h2>Workflows from ComfyUI</h2>
    <p className="hint" style={{ marginTop: 0 }}>Got a workflow file (.json) from someone, or from ComfyUI? Add it here and Burrow turns
      it into a simple form: the words, size, steps and strength boxes you'd normally change. No nodes. It runs with the same
      graphics card checks as everything else.</p>
    <label className="btn">Add a workflow file
      <input type="file" hidden accept=".json,application/json" onChange={(e) => { add(e.target.files?.[0]); e.target.value = ""; }} /></label>
    {msg && <ErrorNote style={{ marginTop: 8 }}>{msg}</ErrorNote>}
    {list.length > 0 && <div className="stack" style={{ marginTop: 10, gap: 6 }}>
      {list.map((r) => <div key={r.id} className="row" style={{ gap: 8 }}>
        <button className="btn" onClick={() => setOpen(r)}>{r.name}</button>
        {r.files.some((f) => !f.have) && <span className="faint small">needs {r.files.filter((f) => !f.have).length} model file(s)</span>}
        <button className="btn ghost small" onClick={async () => { await bridgesApi.deleteRecipe(r.id); load(); }}>Remove</button>
      </div>)}
    </div>}
    {open && <RecipeForm rec={open} onClose={() => setOpen(null)} />}
  </div>;
}

function RecipeForm({ rec, onClose }: { rec: Recipe; onClose: () => void }) {
  const [vals, setVals] = useState<Record<string, unknown>>(() =>
    Object.fromEntries(rec.fields.map((f) => [`${f.node}.${f.input}`, f.kind === "seed" ? -1 : f.value])));
  const [job, setJob] = useState<RecipeJob | null>(null);
  const [msg, setMsg] = useState("");
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const poll = (id: string) => {
    timer.current = window.setTimeout(async () => {
      try {
        const j = await bridgesApi.recipeJob(id);
        setJob(j);
        if (["queued", "preparing", "running"].includes(j.state)) poll(id);
      } catch (e) { setMsg(err(e)); }
    }, 1500);
  };
  const run = async () => {
    setMsg("");
    try { const j = await bridgesApi.runRecipe(rec.id, vals); setJob(j); poll(j.id); } catch (e) { setMsg(err(e)); }
  };
  const missing = rec.files.filter((f) => !f.have);
  const busy = !!job && ["queued", "preparing", "running"].includes(job.state);
  return <Modal title={rec.name} onClose={onClose} wide>
    {missing.length > 0 && <div className="notice">First get these model files (Models → Image models, or Civitai):{" "}
      {missing.map((f) => f.file).join(", ")}</div>}
    <div className="stack" style={{ gap: 10 }}>
      {rec.fields.map((f) => {
        const k = `${f.node}.${f.input}`;
        const set = (v: unknown) => setVals((s) => ({ ...s, [k]: v }));
        if (f.kind === "text") return <label key={k} className="field"><span>{f.label}</span>
          <textarea rows={3} value={String(vals[k] ?? "")} onChange={(e) => set(e.target.value)} /></label>;
        if (f.kind === "image") return <label key={k} className="field"><span>{f.label}</span>
          <input type="file" accept="image/*" onChange={async (e) => {
            const file = e.target.files?.[0]; if (!file) return;
            try { set((await api.uploadStart(await readFileAs(file, "url"))).name); } catch (er) { setMsg(err(er)); }
          }} />{vals[k] ? <span className="faint small">Added.</span> : null}</label>;
        return <label key={k} className="field"><span>{f.label}</span>
          <input type="number" step={f.kind === "float" ? 0.05 : 1} value={String(vals[k] ?? "")}
            onChange={(e) => set(e.target.value === "" ? "" : Number(e.target.value))} /></label>;
      })}
      {rec.fields.length === 0 && <p className="hint">This workflow has nothing to change. Press Make to run it as it is.</p>}
    </div>
    {msg && <ErrorNote style={{ marginTop: 8 }}>{msg}</ErrorNote>}
    {job && <p className="small" style={{ marginTop: 8 }}>{job.state === "error" ? job.error : job.status}</p>}
    {job?.result?.images && <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
      {job.result.images.map((id) => <img key={id} src={thumbUrl(id)} alt="" style={{ width: 120, borderRadius: 8 }} />)}
      <span className="faint small">Saved to your gallery.</span></div>}
    <div className="row" style={{ justifyContent: "flex-end", gap: 8, marginTop: 12 }}>
      {busy && job && <button className="btn" onClick={() => bridgesApi.cancelRecipe(job.id)}>Stop</button>}
      <button className="btn" onClick={onClose}>Close</button>
      <button className="btn primary" disabled={busy || missing.length > 0} onClick={run}>{busy ? "Making…" : "Make"}</button>
    </div>
  </Modal>;
}

// ------------------------------------------------------------------------------------- download safety check

/** v0.64.0 Settings → Privacy: every model download is checked for hidden programs before it's used. */
export function SafetyCard() {
  const [on, setOn] = useState(true);
  const [res, setRes] = useState<Awaited<ReturnType<typeof bridgesApi.scanAll>> | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const scan = async () => {
    setBusy(true); setMsg("");
    try { const r = await bridgesApi.scanAll(); setRes(r); setOn(r.on); } catch (e) { setMsg(err(e)); } finally { setBusy(false); }
  };
  return <div className="card">
    <h2>Download safety check</h2>
    <p className="hint" style={{ marginTop: 0 }}>Every model file Burrow downloads is checked before it's used. Older model formats
      (.ckpt, .pt, .bin) can hide code that runs programs; Burrow reads them without running anything and deletes one that asks to
      run programs, open files or reach the internet. Programs wearing a model's name are refused too.</p>
    <label className="row" style={{ gap: 8 }}>
      <input type="checkbox" checked={on} onChange={async (e) => setOn((await bridgesApi.setScan(e.target.checked)).on)} />
      Check downloads (recommended)</label>
    <div style={{ marginTop: 10 }}><button className="btn" disabled={busy} onClick={scan}>{busy ? "Checking…" : "Check the model files I have"}</button></div>
    {msg && <ErrorNote style={{ marginTop: 8 }}>{msg}</ErrorNote>}
    {res && <p className="small" style={{ marginTop: 8 }}>{res.bad.length === 0
      ? `Checked ${res.checked} files. All safe.`
      : `Checked ${res.checked} files. ${res.bad.length} look unsafe:`}</p>}
    {res?.bad.map((b) => <div key={b.file} className="notice bad small">{b.file}: {b.why}</div>)}
    {res && res.log.length > 0 && <details style={{ marginTop: 8 }}><summary className="small">Downloads it refused</summary>
      {res.log.map((l, i) => <div key={i} className="faint small">{l.file}: {l.why}</div>)}</details>}
  </div>;
}

// ------------------------------------------------------------------------------------- share your own add-ons

/** v0.64.0 Settings → Skills: save the skills, prompts, tools and styles you made into one file, or add someone's. */
export function AddonsCard() {
  const [pack, setPack] = useState<unknown>(null);
  const [inside, setInside] = useState<Record<string, string[]> | null>(null);
  const [pick, setPick] = useState<Record<string, Set<number>>>({});
  const [msg, setMsg] = useState("");
  const names: Record<string, string> = { skills: "Skills", prompts: "Saved prompts", my_tools: "Tools", styles: "Picture styles" };
  const save = async () => {
    try {
      const p = await bridgesApi.exportAddons();
      const url = URL.createObjectURL(new Blob([JSON.stringify(p, null, 1)], { type: "application/json" }));
      const a = document.createElement("a"); a.href = url; a.download = "my-burrow-addons.json"; a.click();
      setTimeout(() => URL.revokeObjectURL(url), 5000);
    } catch (e) { setMsg(err(e)); }
  };
  const look = async (f?: File) => {
    if (!f) return;
    setMsg("");
    try {
      const p = JSON.parse(await readFileAs(f, "text"));
      const r = await bridgesApi.lookAddons(p);
      setPack(p); setInside(r.inside);
      setPick(Object.fromEntries(Object.entries(r.inside).map(([k, v]) => [k, new Set(k === "my_tools" ? [] : v.map((_, i) => i))])));
    } catch (e) { setMsg(err(e)); }
  };
  const add = async () => {
    try {
      const r = await bridgesApi.importAddons(pack, Object.fromEntries(Object.entries(pick).map(([k, s]) => [k, [...s]])));
      setMsg(`Added ${r.added}.` + (r.tools_waiting ? ` ${r.tools_waiting} tool(s) wait in your Inbox for your OK, because tools run code.` : ""));
      setInside(null); setPack(null);
    } catch (e) { setMsg(err(e)); }
  };
  const flip = (k: string, i: number) => setPick((p) => { const s = new Set(p[k]); if (s.has(i)) s.delete(i); else s.add(i); return { ...p, [k]: s }; });
  return <div className="card">
    <h2>Share your add-ons</h2>
    <p className="hint" style={{ marginTop: 0 }}>Save the skills, prompts, tools and picture styles you made into one file to give to
      someone, or add theirs. You pick what comes in. Tools run code, so each one waits in your Inbox for your OK.</p>
    <div className="row" style={{ gap: 8 }}>
      <button className="btn" onClick={save}>Save mine to a file</button>
      <label className="btn">Add from a file
        <input type="file" hidden accept=".json" onChange={(e) => { look(e.target.files?.[0]); e.target.value = ""; }} /></label>
    </div>
    {inside && <div style={{ marginTop: 10 }}>
      {Object.entries(inside).filter(([, v]) => v.length > 0).map(([k, v]) => <div key={k} style={{ marginBottom: 6 }}>
        <strong className="small">{names[k] || k}</strong>
        {v.map((n, i) => <label key={i} className="row small" style={{ gap: 6 }}>
          <input type="checkbox" checked={pick[k]?.has(i) || false} onChange={() => flip(k, i)} />{n}</label>)}
      </div>)}
      <button className="btn primary" onClick={add}>Add the ticked ones</button>
    </div>}
    {msg && <p className="small" style={{ marginTop: 8 }}>{msg}</p>}
  </div>;
}

// ------------------------------------------------------------------------------------- try a project from GitHub

/** v0.64.0 Code page: paste a GitHub link, see what it is in plain words, and try it in the locked sandbox. */
export function GithubCard({ go }: { go: Go }) {
  const [url, setUrl] = useState("");
  const [info, setInfo] = useState<GithubInfo | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const look = async () => {
    setBusy(true); setMsg(""); setInfo(null);
    try { setInfo(await bridgesApi.githubLook(url.trim())); } catch (e) { setMsg(err(e)); } finally { setBusy(false); }
  };
  const tryIt = async () => {
    setBusy(true); setMsg("");
    try {
      const r = await bridgesApi.githubTry(url.trim());
      await api.codeNewTask(r.project.id, r.first_message, "build");
      go("code", r.project.id);
    } catch (e) { setMsg(err(e)); setBusy(false); }
  };
  return <div className="card code-gap">
    <strong>Try a project from GitHub</strong>
    <p className="muted small" style={{ margin: "4px 0 10px" }}>Paste a GitHub link. Burrow tells you what it is and how to try it, then
      can download and set it up inside its locked sandbox (never on the rest of your PC).</p>
    <div className="row" style={{ gap: 8 }}>
      <input type="text" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://github.com/someone/project"
        aria-label="GitHub link" style={{ flex: 1 }} onKeyDown={(e) => { if (e.key === "Enter" && url.trim()) look(); }} />
      <button className="btn" disabled={busy || !url.trim()} onClick={look}>{busy && !info ? "Looking…" : "Look"}</button>
    </div>
    {msg && <ErrorNote style={{ marginTop: 8 }}>{msg}</ErrorNote>}
    {info && <div style={{ marginTop: 10 }}>
      <strong>{info.owner}/{info.repo}</strong>{info.about && <span className="muted"> · {info.about}</span>}
      <div className="small" style={{ whiteSpace: "pre-wrap", marginTop: 6 }}>{info.explained ||
        "Load a chat model for a plain-words explanation. Here's the start of its README:\n\n" + info.readme_start}</div>
      <button className="btn primary" style={{ marginTop: 10 }} disabled={busy} onClick={tryIt}>Try it in the sandbox</button>
    </div>}
  </div>;
}

// ------------------------------------------------------------------------------------- continue in another AI

/** v0.64.0 Chat title menu: the whole chat as one message to paste into another AI (or another Burrow). */
export function HandoffDialog({ cid, onClose }: { cid: string; onClose: () => void }) {
  const [size, setSize] = useState("medium");
  const [text, setText] = useState("");
  const [words, setWords] = useState(0);
  const [done, setDone] = useState("");
  useEffect(() => {
    bridgesApi.handoff(cid, size).then((r) => { setText(r.text); setWords(r.words); }).catch((e) => setText(err(e)));
  }, [cid, size]);
  return <Modal title="Continue in another AI" onClose={onClose} wide>
    <p className="hint" style={{ marginTop: 0 }}>This is the whole chat squeezed into one message: who's who, what's happened and the
      latest messages. Paste it into another AI (or another Burrow) and it carries on from here.</p>
    <div className="row" style={{ gap: 6, marginBottom: 8 }}>
      {[["short", "Short"], ["medium", "Medium"], ["long", "Long"]].map(([k, l]) =>
        <button key={k} className={"btn small" + (size === k ? " primary" : "")} onClick={() => setSize(k)}>{l}</button>)}
      <span className="faint small">{words.toLocaleString()} words</span>
    </div>
    <textarea readOnly value={text} rows={14} style={{ width: "100%" }} />
    <div className="row" style={{ justifyContent: "flex-end", gap: 8, marginTop: 10 }}>
      {done && <span className="small">{done}</span>}
      <button className="btn" onClick={onClose}>Close</button>
      <button className="btn primary" onClick={async () => setDone((await copy(text)) ? "Copied." : "Select the text and copy it.")}>Copy</button>
    </div>
  </Modal>;
}

// ------------------------------------------------------------------------------------- project from a folder

/** v0.64.0 Projects page: a project that follows a folder on your PC. */
export function FromFolderDialog({ onClose, onMade }: { onClose: () => void; onMade: (id: string) => void }) {
  const [path, setPath] = useState("");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const make = async () => {
    setBusy(true); setMsg("");
    try { const r = await bridgesApi.fromFolder(path, name); onMade(r.project.id); } catch (e) { setMsg(err(e)); setBusy(false); }
  };
  return <Modal title="New project from a folder" onClose={onClose}>
    <p className="hint" style={{ marginTop: 0 }}>Point it at a folder of notes, documents or code. Burrow reads it, keeps up with
      changes, and every chat in the project can answer from those files (and says which file).</p>
    <label className="field"><span>The folder</span>
      <input type="text" value={path} onChange={(e) => setPath(e.target.value)} placeholder="C:\Users\you\Documents\My notes" /></label>
    <p className="faint small">In File Explorer, open the folder, click the address bar, copy it, and paste it here.</p>
    <label className="field"><span>Name (optional)</span>
      <input type="text" value={name} onChange={(e) => setName(e.target.value)} placeholder="The folder's name" /></label>
    {msg && <ErrorNote>{msg}</ErrorNote>}
    <div className="row" style={{ justifyContent: "flex-end", gap: 8, marginTop: 10 }}>
      <button className="btn" onClick={onClose}>Cancel</button>
      <button className="btn primary" disabled={busy || !path.trim()} onClick={make}>{busy ? "Reading the folder…" : "Make the project"}</button>
    </div>
  </Modal>;
}

// ------------------------------------------------------------------------------------- send from your phone

/** v0.64.0 #send: a tiny page for your phone. Text, a link or a photo lands in Burrow's Inbox. */
export function SendPage() {
  const [text, setText] = useState("");
  const [image, setImage] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  useEffect(() => {  // shared from another app: ?text=… or ?url=…
    const q = new URLSearchParams(window.location.search);
    const got = [q.get("title"), q.get("text"), q.get("url")].filter(Boolean).join("\n");
    if (got) setText(got);
  }, []);
  const send = async () => {
    setBusy(true); setMsg("");
    try { await bridgesApi.phoneSend(text, image, ""); setText(""); setImage(""); setMsg("Sent. It's in Burrow's Inbox on your PC."); }
    catch (e) { setMsg(err(e)); } finally { setBusy(false); }
  };
  return <div className="page calm-page"><div className="calm-inner">
    <div className="calm-head"><h1>Send to Burrow</h1></div>
    <p className="calm-lead">Send text, a link or a photo from this phone. It lands in the Inbox on your PC, where you can start a chat with it.</p>
    <textarea rows={6} value={text} onChange={(e) => setText(e.target.value)} placeholder="Type or paste something…" style={{ width: "100%" }} />
    <label className="btn" style={{ marginTop: 8 }}>{image ? "Photo added ✓" : "Add a photo"}
      <input type="file" hidden accept="image/*" onChange={async (e) => {
        const f = e.target.files?.[0]; e.target.value = "";
        if (f) { try { setImage(await readFileAs(f, "url")); } catch (er) { setMsg(err(er)); } }
      }} /></label>
    <div style={{ marginTop: 12 }}><button className="btn primary" disabled={busy || (!text.trim() && !image)} onClick={send}>{busy ? "Sending…" : "Send"}</button></div>
    {msg && <p style={{ marginTop: 10 }}>{msg}</p>}
  </div></div>;
}
