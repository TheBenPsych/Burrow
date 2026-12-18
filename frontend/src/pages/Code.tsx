import { GithubCard } from "../components/Bridges";
import { askYes } from "../components/Ask";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  CodeEvent, CodeFile, CodeProject, CodeProjectFull, CodeSettings, CodeStatus, CodeTask, api, req, uploadCodeZip,
} from "../api";
import { IconCheck, IconCode, IconDownload, IconGlobe, IconPlay, IconSend, IconStop, IconTrash, IconUpload, IconX } from "../components/icons";
import { ErrorNote } from "../components/CopyForClaude";
import { Markdown } from "../components/Markdown";
import { SandboxFrame, frameDoc } from "../components/ArtifactPanel";
import "../code.css";

type Go = (page: string, id?: string) => void;
const BUSY = ["running", "waiting_ok"];

function size(n?: number): string {
  if (n == null) return "";
  if (n < 1024) return `${n} B`;
  if (n < 1024 ** 2) return `${(n / 1024).toFixed(0)} KB`;
  return `${(n / 1024 ** 2).toFixed(1)} MB`;
}

/** Sidebar page "Code": the coding helper. Without an id: your code projects; with one: that project. */
export function CodePage({ id, go }: { id: string | null; go: Go }) {
  const [st, setSt] = useState<CodeStatus | null>(null);
  const [err, setErr] = useState("");
  const loadStatus = useCallback(() => api.codeStatus().then(setSt).catch((e) => setErr(e.message)), []);
  useEffect(() => { loadStatus(); }, [loadStatus]);
  useEffect(() => { // follow the one-time sandbox setup
    if (!st?.sandbox.setup.running) return;
    const t = setTimeout(loadStatus, 1500);
    return () => clearTimeout(t);
  }, [st, loadStatus]);

  if (id) return <ProjectView key={id} id={id} st={st} go={go} />;
  return (
    <>
      <div className="topbar"><h1>Code</h1></div>
      <div className="page narrow">
        <div>
          <p className="muted" style={{ marginTop: 0 }}>A coding helper that runs on your own PC. Tell it what to build; it plans,
            edits files and runs builds in a locked sandbox, and you approve every change and command.</p>
          {err && <ErrorNote>{err}</ErrorNote>}
          <TalkStart go={go} />
          {st && <SandboxCard st={st} onSetup={() => api.codeSetup().then(loadStatus).catch((e) => setErr(e.message))} />}
          <NewProject st={st} go={go} />
          <ProjectList go={go} />
          <GithubCard go={go} />
          <HelperSettings />
        </div>
      </div>
    </>
  );
}

/** The big box at the top: start a new project by talking it through (nothing is changed until you say so). */
function TalkStart({ go }: { go: Go }) {
  const [text, setText] = useState("");
  const [web, setWeb] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  useEffect(() => { api.codeSettings().then((s) => setWeb(s.code_web_default)).catch(() => {}); }, []);
  const go2 = async () => {
    const t = text.trim();
    if (!t) return;
    setBusy(true); setErr("");
    try { const r = await api.codeStart(t, web); go("code", r.project.id); }
    catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };
  return (
    <div className="card code-gap code-talk-start">
      <strong>What do you want to make?</strong>
      <p className="muted small" style={{ margin: "4px 0 10px" }}>Talk it through first: ask questions, agree on a plan, then press
        Start building. Nothing is changed until you do.</p>
      <textarea className="tool-box" rows={3} value={text} placeholder="For example: A Minecraft mod with ruby ore, ruby tools and a ruby block. Which version should I use?"
        onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); go2(); } }} />
      <div className="row" style={{ marginTop: 8 }}>
        <WebPill on={web} onToggle={() => setWeb(!web)} />
        <span className="grow" />
        <button className="btn primary" disabled={busy || !text.trim()} onClick={go2}>{busy ? <span className="spinner" /> : <IconSend />} Start talking</button>
      </div>
      {err && <ErrorNote style={{ marginTop: 10 }}>{err}</ErrorNote>}
    </div>
  );
}

export function WebPill({ on, onToggle }: { on: boolean; onToggle: () => void }) {
  return (
    <button className={"pill" + (on ? " on" : "")} aria-pressed={on} onClick={onToggle}
      title={on ? "Web: ON. It can search the web (Burrow's private search box) and read pages. Every search shows up. Click to turn off."
        : "Web: OFF. Nothing goes online. Click to let it search the web and read pages."}>
      <IconGlobe className="ico" /> Web</button>
  );
}

function SandboxCard({ st, onSetup }: { st: CodeStatus; onSetup: () => void }) {
  const s = st.sandbox;
  if (s.ready) {
    return <div className="notice good code-gap"><IconCheck className="ico" /> Sandbox ready. Commands run {s.windows ? "with downloads blocked" : "offline"} unless you
      allow internet, with up to {Math.round(st.limits.mem_mb / 1024)} GB of memory, {st.limits.cpus} CPU cores and {st.limits.timeout_min} minutes each.
      {st.model ? <> Coding model: <b>{st.model.name}</b>.</> : <> No coding model installed yet: it will use the chat model you have loaded.
        For best results install the Coding setup in Recommended setups.</>}
      {s.windows && s.note && <div className="hint" style={{ marginTop: 6 }}>{s.note}</div>}</div>;
  }
  return (
    <div className="card code-gap">
      <strong>Set up the sandbox (one time)</strong>
      <p className="muted small" style={{ margin: "6px 0 10px" }}>The helper's commands (builds, tests) run in a separate locked box that
        {s.windows
          ? <>can only change the project's own files. Setting it up downloads Java, git, Python and Node.js into Burrow's own
            tools folder (about 600 MB, a few minutes). Nothing is installed into Windows.</>
          : <>can only see the project's own files. Setting it up downloads Java, git and Python into Docker (about 1 GB, a few minutes).</>}
        {" "}Nothing else goes online.</p>
      {s.note && !s.setup.running && <div className="notice warn" style={{ marginBottom: 10 }}>{s.note}</div>}
      {s.setup.error && <ErrorNote>{s.setup.error}</ErrorNote>}
      {s.setup.running
        ? <><div className="row"><span className="spinner" /> Setting up… {Math.floor(s.setup.elapsed_s / 60)}:{String(s.setup.elapsed_s % 60).padStart(2, "0")}</div>
            <pre className="code-log">{s.setup.log}</pre></>
        : <button className="btn primary" disabled={!(s.can_setup ?? (s.docker && s.api_ok))} onClick={onSetup}>Set up the sandbox</button>}
    </div>
  );
}

function NewProject({ st, go }: { st: CodeStatus | null; go: Go }) {
  const [name, setName] = useState("");
  const [starter, setStarter] = useState("empty");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const file = useRef<HTMLInputElement>(null);
  const online = starter === "fabric" || starter === "neoforge";
  const make = async () => {
    setBusy(true); setErr("");
    try {
      const r = await api.codeNewProject(name.trim(), starter);
      go("code", r.project.id);
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };
  const upload = async (f: File) => {
    setBusy(true); setErr("");
    try { const r = await uploadCodeZip(f); go("code", r.project.id); } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };
  return (
    <div className="card code-gap">
      <strong>Or start from a template</strong>
      <div className="code-starters">
        {(st?.starters || []).map((s) => (
          <button key={s.id} className={"code-starter" + (starter === s.id ? " on" : "")} onClick={() => setStarter(s.id)}>
            <b>{s.label}</b><span>{s.about}</span>
          </button>
        ))}
      </div>
      <div className="row" style={{ flexWrap: "wrap" }}>
        <input className="grow" placeholder="Name (optional)" value={name} maxLength={80} onChange={(e) => setName(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && make()} />
        <button className="btn primary" disabled={busy || (online && !st?.sandbox.ready)} onClick={make}>
          {busy ? <span className="spinner" /> : null} Make project</button>
        <button className="btn" disabled={busy} onClick={() => file.current?.click()} title="Start from a .zip of a project you already have">
          <IconUpload /> Upload a ZIP</button>
        <input ref={file} type="file" accept=".zip" hidden onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) upload(f); }} />
      </div>
      {online && <p className="hint" style={{ marginBottom: 0 }}>This starter downloads from GitHub once, when you press Make project.
        {!st?.sandbox.ready && " Set up the sandbox first."}</p>}
      {err && <ErrorNote style={{ marginTop: 10 }}>{err}</ErrorNote>}
    </div>
  );
}

function ProjectList({ go }: { go: Go }) {
  const [list, setList] = useState<CodeProject[] | null>(null);
  useEffect(() => { api.codeProjects().then(setList).catch(() => setList([])); }, []);
  if (!list || list.length === 0) return null;
  return (
    <div className="code-gap">
      <div className="side-section" style={{ padding: "6px 2px" }}><span>Your code projects</span></div>
      <div className="cards">
        {list.map((p) => (
          <button key={p.id} className="card code-proj" onClick={() => go("code", p.id)}>
            <IconCode /><b>{p.name}</b><span className="faint small">{new Date(p.updated_at * 1000).toLocaleString()}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

function HelperSettings() {
  const [s, setS] = useState<CodeSettings | null>(null);
  const [open, setOpen] = useState(false);
  const [saved, setSaved] = useState(false);
  useEffect(() => { if (open && !s) api.codeSettings().then(setS).catch(() => {}); }, [open, s]);
  const save = (patch: Partial<CodeSettings>) => api.saveCodeSettings(patch).then((x) => { setS(x); setSaved(true); setTimeout(() => setSaved(false), 1200); });
  return (
    <details className="card code-gap" open={open} onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}>
      <summary><strong>Helper settings</strong> {saved && <span className="faint small">Saved</span>}</summary>
      {s && <div className="code-settings">
        <label className="field"><span className="lbl">Model for coding</span>
          <select value={s.code_model} onChange={(e) => save({ code_model: e.target.value })}>
            <option value="auto">Automatic{s.auto_name ? ` (${s.auto_name})` : " (the recommended Coding model, else the loaded one)"}</option>
            {s.models.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
          </select></label>
        <label className="field"><span className="lbl">Memory for long tasks</span>
          <select value={s.code_ctx} onChange={(e) => save({ code_ctx: +e.target.value })}>
            {[16384, 24576, 32768, 49152, 65536].map((n) => <option key={n} value={n}>{n / 1024}K{n === 32768 ? " (recommended)" : ""}</option>)}
          </select><span className="hint">If it doesn't fit on your graphics card, Burrow uses the biggest that fits.</span></label>
        <label className="field"><span className="lbl">Sandbox memory cap</span>
          <select value={s.code_mem_mb} onChange={(e) => save({ code_mem_mb: +e.target.value })}>
            <option value={0}>Automatic (a quarter of your RAM, up to 8 GB)</option>
            {[2048, 4096, 6144, 8192, 12288].map((n) => <option key={n} value={n}>{n / 1024} GB</option>)}
          </select></label>
        <label className="field"><span className="lbl">Time limit for one command</span>
          <select value={s.code_timeout_min} onChange={(e) => save({ code_timeout_min: +e.target.value })}>
            {[5, 10, 20, 30, 60].map((n) => <option key={n} value={n}>{n} minutes</option>)}
          </select></label>
        <label className="field"><span className="lbl">Stop and ask after this many failed tries in a row</span>
          <select value={s.code_fail_limit} onChange={(e) => save({ code_fail_limit: +e.target.value })}>
            {[2, 3, 4, 6, 8].map((n) => <option key={n} value={n}>{n}</option>)}
          </select></label>
        <label className="row" style={{ marginBottom: 8 }}><input type="checkbox" checked={s.code_web_default}
          onChange={(e) => save({ code_web_default: e.target.checked })} /> Let new tasks use the web from the start (you can switch it per task)</label>
        <label className="row" style={{ marginBottom: 14 }}><input type="checkbox" checked={s.code_think}
          onChange={(e) => save({ code_think: e.target.checked })} /> Think before each step (slower, usually better)</label>
        <label className="row" style={{ marginBottom: 8 }}><input type="checkbox" checked={s.code_auto_build}
          onChange={(e) => save({ code_auto_build: e.target.checked })} /> Run plain builds and tests without asking (offline, in the locked sandbox)</label>
        <label className="row" style={{ marginBottom: 8 }}><input type="checkbox" checked={s.coding_mode}
          onChange={(e) => save({ coding_mode: e.target.checked })} /> Coding mode in chats: coding questions get calm settings and the coding model, never a story character</label>
        <label className="row" style={{ marginBottom: 14 }}><input type="checkbox" checked={s.code_self_check}
          onChange={(e) => save({ code_self_check: e.target.checked })} /> Check code in chat replies for mistakes before it's final (a little slower)</label>
        <label className="row" style={{ marginBottom: 14, marginTop: -6 }}><input type="checkbox" checked={s.page_check !== false}
          onChange={(e) => save({ page_check: e.target.checked })} /> Check web pages at phone and PC size before you see them (a few seconds)</label>
        <label className="row" style={{ marginBottom: 14, marginTop: -6 }}><input type="checkbox" checked={s.three_looks !== false}
          onChange={(e) => save({ three_looks: e.target.checked })} /> Show three looks to pick from before making a new web page</label>
        <label className="row" style={{ marginBottom: 14, marginTop: -6 }}><input type="checkbox" checked={s.code_long_jobs}
          onChange={(e) => save({ code_long_jobs: e.target.checked })} /> Long jobs: keep going past {60} steps while the plan keeps moving forward (up to 240)</label>
        <label className="field"><span className="lbl">Standing instructions (it reads these every step)</span>
          <textarea rows={3} defaultValue={s.code_instructions} maxLength={4000} placeholder="For example: My mods use the mod id rubymod."
            onBlur={(e) => e.target.value !== s.code_instructions && save({ code_instructions: e.target.value })} /></label>
      </div>}
    </details>
  );
}

// ---------- one project ----------

function ProjectView({ id, st, go }: { id: string; st: CodeStatus | null; go: Go }) {
  const [p, setP] = useState<CodeProjectFull | null>(null);
  const [err, setErr] = useState("");
  const [taskId, setTaskId] = useState<string | null>(null);
  const [fresh, setFresh] = useState(false); // "New task" pressed
  const [file, setFile] = useState<string | null>(null);
  const [showFiles, setShowFiles] = useState(true);
  const reload = useCallback(() => api.codeProject(id).then((x) => {
    setP(x);
    setTaskId((cur) => cur ?? (x.tasks[0]?.id || null));
  }).catch((e) => setErr(e.message)), [id]);
  useEffect(() => { reload(); }, [reload]);

  const rename = () => {
    const name = window.prompt("Project name", p?.name || "");
    if (name && name.trim()) api.codeRename(id, name.trim()).then(reload).catch((e) => setErr(e.message));
  };
  const remove = async () => {
    if (!(await askYes(`Delete "${p?.name}"?`, "Delete it and all its files? This can't be undone. (Download a ZIP first if you want to keep it.)", { yes: "Delete", danger: true }))) return;
    api.codeDelete(id).then(() => go("code")).catch((e) => setErr(e.message));
  };
  if (!p) return <><div className="topbar"><h1>Code</h1></div><div className="page">{err ? <ErrorNote>{err}</ErrorNote> : <span className="spinner" />}</div></>;

  return (
    <>
      <div className="topbar">
        <button className="btn small ghost" onClick={() => go("code")}>← Projects</button>
        <h1 onDoubleClick={rename} title="Double-click to rename">{p.name}</h1>
        {p.jars[0] && <a className="btn small primary" href={`/api/code/projects/${id}/file?path=${encodeURIComponent(p.jars[0].path)}&download=1`}
          title={`Built ${new Date(p.jars[0].at * 1000).toLocaleString()}`}><IconDownload /> {p.jars[0].name}</a>}
        <a className="btn small" href={`/api/code/projects/${id}/zip`} title="The project's files (without build output)"><IconDownload /> ZIP</a>
        <button className="btn small ghost" onClick={() => setShowFiles((v) => !v)}>{showFiles ? "Hide files" : "Files"}</button>
        <button className="icon-btn" title="Delete project" aria-label="Delete project" onClick={remove}><IconTrash /></button>
      </div>
      <div className="code-split">
        {showFiles && <aside className="code-side">
          <div className="code-side-head"><span>Tasks</span>
            <button className="btn small ghost" onClick={() => { setFresh(true); setTaskId(null); }}>+ New task</button></div>
          <div className="code-tasks">
            {p.tasks.map((t) => (
              <button key={t.id} className={"code-task-item" + (t.id === taskId && !fresh ? " on" : "")}
                onClick={() => { setFresh(false); setTaskId(t.id); }}>
                <span className={"dot " + t.state} />{t.title}</button>
            ))}
            {p.tasks.length === 0 && <div className="hint" style={{ padding: "4px 8px" }}>No tasks yet.</div>}
          </div>
          <div className="code-side-head"><span>Files</span><button className="btn small ghost" onClick={reload}>Refresh</button></div>
          <FileTree files={p.files} on={file} onOpen={setFile} />
        </aside>}
        <section className="code-main">
          {err && <ErrorNote>{err}</ErrorNote>}
          {p.files.some((f) => f.path === "gradlew" || f.path === "gradlew.bat") && <McTest pid={id} onFixTask={(tid) => { setFresh(false); setTaskId(tid); reload(); }} />}
          <TaskView key={(fresh ? "new" : taskId) || "none"} pid={id} tid={fresh ? null : taskId} st={st}
            onCreated={(tid) => { setFresh(false); setTaskId(tid); reload(); }} onChanged={reload} onOpenFile={setFile} />
        </section>
        {file && <FilePanel pid={id} path={file} onClose={() => setFile(null)} />}
      </div>
    </>
  );
}

type McRun = { state: string; status?: string; possible: boolean; autofix: boolean; reason: string; tail: string; fix_task?: string;
  crash?: { title?: string; error?: string; caused_by?: string; fixes?: string[] } };
const MC_LIVE = ["starting", "building", "running"];

/** v0.50: start the mod in Minecraft on this computer, watch the log, and let the coding helper fix a crash. */
function McTest({ pid, onFixTask }: { pid: string; onFixTask: (tid: string) => void }) {
  const [r, setR] = useState<McRun | null>(null);
  const [open, setOpen] = useState(false);
  const [err, setErr] = useState("");
  const [log, setLog] = useState(false);
  const seenFix = useRef("");
  const load = useCallback(() => req<McRun>("GET", `/api/code/projects/${pid}/mctest`).then(setR).catch(() => {}), [pid]);
  useEffect(() => { load(); }, [load]);
  const live = !!r && MC_LIVE.includes(r.state);
  useEffect(() => {
    if (!live) return;
    const t = window.setInterval(load, 1500);
    return () => window.clearInterval(t);
  }, [live, load]);
  useEffect(() => {
    if (r?.fix_task && r.fix_task !== seenFix.current) { seenFix.current = r.fix_task; onFixTask(r.fix_task); }
  }, [r?.fix_task, onFixTask]);
  if (!r) return null;
  const go = () => {
    setErr(""); setOpen(true);
    req<McRun>("POST", `/api/code/projects/${pid}/mctest`).then(setR).catch((e) => setErr(e.message));
  };
  const stop = () => req<McRun>("POST", `/api/code/projects/${pid}/mctest/stop`).then(setR).catch((e) => setErr(e.message));
  return (
    <div className="mctest">
      <div className="row" style={{ gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        {live
          ? <><span className="spinner" /><span className="grow">{r.status}</span><button className="btn small" onClick={stop}><IconStop /> Stop</button></>
          : <><button className="btn small primary" disabled={!r.possible} onClick={go} title={r.reason || "Builds the mod and opens Minecraft with it"}>
              <IconPlay /> Test in Minecraft</button>
            <span className="grow hint">{r.state !== "idle" && r.status ? r.status : r.possible
              ? "Opens Minecraft with this mod on this computer. If it crashes, the coding helper reads the crash and fixes it."
              : r.reason}</span>
            {r.state !== "idle" && <button className="btn small ghost" onClick={() => setOpen((v) => !v)}>{open ? "Hide" : "Details"}</button>}</>}
      </div>
      {err && <ErrorNote>{err}</ErrorNote>}
      {(open || live) && r.state !== "idle" && <>
        {r.crash?.title && <div className="mctest-crash"><b>{r.crash.title}</b>{r.crash.error && <div className="small">{r.crash.error}</div>}
          {r.crash.caused_by && <div className="small faint">Caused by: {r.crash.caused_by}</div>}
          {!!r.crash.fixes?.length && <ul className="small">{r.crash.fixes.map((f, i) => <li key={i}>{f}</li>)}</ul>}</div>}
        {r.fix_task && <button className="btn small" onClick={() => onFixTask(r.fix_task!)}>See the fix</button>}
        <label className="row small" style={{ gap: 6, margin: "6px 0" }}><input type="checkbox" checked={r.autofix}
          onChange={(e) => req("PUT", "/api/code/mctest/settings", { autofix: e.target.checked }).then(load)} /> Fix crashes by itself</label>
        {r.tail && <><button className="linkish" onClick={() => setLog((v) => !v)}>{log ? "Hide the log" : "Show the log"}</button>
          {log && <pre className="mctest-log">{r.tail}</pre>}</>}
      </>}
    </div>
  );
}

function FileTree({ files, on, onOpen }: { files: CodeFile[]; on: string | null; onOpen: (p: string) => void }) {
  const [closed, setClosed] = useState<Set<string>>(() => new Set(files.filter((f) => f.dir && f.depth >= 1).map((f) => f.path)));
  const hidden = (f: CodeFile) => [...closed].some((c) => f.path.startsWith(c + "/"));
  return (
    <div className="code-files">
      {files.filter((f) => !hidden(f)).map((f) => (
        <button key={f.path} className={"code-file" + (on === f.path ? " on" : "") + (f.heavy ? " faint" : "")}
          style={{ paddingLeft: 8 + f.depth * 14 }} disabled={f.heavy}
          title={f.heavy ? "Build output and caches aren't listed" : f.path}
          onClick={() => {
            if (!f.dir) return onOpen(f.path);
            setClosed((s) => { const n = new Set(s); n.has(f.path) ? n.delete(f.path) : n.add(f.path); return n; });
          }}>
          {f.dir ? (closed.has(f.path) || f.heavy ? "▸ " : "▾ ") : ""}{f.path.split("/").pop()}{f.dir ? "/" : ""}
          {!f.dir && <span className="faint small"> {size(f.size)}</span>}
        </button>
      ))}
      {files.length === 0 && <div className="hint" style={{ padding: "4px 8px" }}>Empty folder.</div>}
    </div>
  );
}

function FilePanel({ pid, path, onClose }: { pid: string; path: string; onClose: () => void }) {
  const [text, setText] = useState<string | null>(null);
  const [doc, setDoc] = useState("");
  const [tab, setTab] = useState<"preview" | "code">("preview");
  const [note, setNote] = useState("");
  const [n, setN] = useState(0);
  const ext = path.split(".").pop()?.toLowerCase() || "";
  const isImg = ["png", "jpg", "jpeg", "gif", "webp"].includes(ext);
  const canPreview = ["html", "htm", "svg"].includes(ext);
  useEffect(() => {
    setText(null); setDoc(""); setNote("");
    if (isImg) return;
    api.codeFile(pid, path).then((r) => r.binary ? setNote(`A binary file (${size(r.size)}). Download it to open it.`) : setText(r.text ?? ""))
      .catch((e) => setNote(e.message));
    if (canPreview) api.codePreview(pid, path).then((r) => setDoc(frameDoc(r.html, r.kind))).catch(() => {});
  }, [pid, path, isImg, canPreview, n]);
  const show = canPreview ? tab : "code";
  const raw = `/api/code/projects/${pid}/file?path=${encodeURIComponent(path)}`;
  return (
    <aside className="art-panel code-panel" aria-label="File">
      <div className="art-head">
        <div className="art-title"><strong title={path}>{path.split("/").pop()}</strong><span className="faint small">{path}</span></div>
        <button className="icon-btn" onClick={onClose} title="Close" aria-label="Close"><IconX /></button>
      </div>
      <div className="art-bar">
        {canPreview && <div className="seg">
          <button className={show === "preview" ? "on" : ""} onClick={() => setTab("preview")}>Preview</button>
          <button className={show === "code" ? "on" : ""} onClick={() => setTab("code")}>Code</button></div>}
        <span className="grow" />
        <button className="btn small ghost" onClick={() => setN((x) => x + 1)}>Reload</button>
        <a className="btn small ghost" href={raw + "&download=1"}><IconDownload /> Download</a>
      </div>
      <div className="art-body">
        {isImg ? <div className="code-img"><img src={raw} alt={path} /></div>
          : note ? <div className="art-doc"><div className="notice">{note}</div></div>
          : show === "preview" && doc ? <SandboxFrame key={doc.length + path} doc={doc} title={path} />
          : text === null ? <div className="empty"><span className="spinner" /></div>
          : <pre className="art-code"><code>{text}</code></pre>}
      </div>
    </aside>
  );
}

// ---------- a task: the helper's steps ----------

function TaskView({ pid, tid, st, onCreated, onChanged, onOpenFile }: {
  pid: string; tid: string | null; st: CodeStatus | null; onCreated: (tid: string) => void; onChanged: () => void;
  onOpenFile: (p: string) => void;
}) {
  const [t, setT] = useState<CodeTask | null>(null);
  const [text, setText] = useState("");
  const [err, setErr] = useState("");
  const [sending, setSending] = useState(false);
  const [talkFirst, setTalkFirst] = useState(true);
  const rev = useRef(-1);
  const end = useRef<HTMLDivElement>(null);
  const stick = useRef(true);
  const feed = useRef<HTMLDivElement>(null);
  const wasBusy = useRef(false);

  const poll = useCallback(async () => {
    if (!tid) return;
    try {
      const r = await api.codeTask(tid, rev.current);
      if (r.changed) { rev.current = r.rev; setT(r as CodeTask); }
    } catch (e: any) { setErr(e.message); }
  }, [tid]);
  useEffect(() => { poll(); }, [poll]);
  const busy = !!t && BUSY.includes(t.state);
  useEffect(() => {
    if (!tid) return;
    const every = busy ? 700 : 4000;
    const h = setInterval(poll, every);
    return () => clearInterval(h);
  }, [tid, busy, poll]);
  useEffect(() => { // when it stops working, refresh the file list (it may have made files or a built mod)
    if (wasBusy.current && !busy) onChanged();
    wasBusy.current = busy;
  }, [busy, onChanged]);
  useEffect(() => { if (stick.current) end.current?.scrollIntoView({ block: "end" }); }, [t?.rev]);

  const send = async () => {
    const msg = text.trim();
    if (!msg) return;
    setSending(true); setErr("");
    try {
      if (!tid) { const r = await api.codeNewTask(pid, msg, talkFirst ? "talk" : "build"); setText(""); onCreated(r.id); }
      else { await api.codeSay(tid, msg); setText(""); poll(); }
    } catch (e: any) { setErr(e.message); } finally { setSending(false); }
  };
  const answer = (body: Parameters<typeof api.codeAnswer>[1]) => tid && api.codeAnswer(tid, body).then(poll).catch((e) => setErr(e.message));

  const build = () => tid && api.codeBuild(tid).then(poll).catch((e) => setErr(e.message));
  const talking = t?.mode === "talk";
  const placeholder = !tid ? (talkFirst ? "What would you like to make or change? Ask anything; it won't change files until you press Start building."
      : "What should it build or fix? For example: Add a ruby item with its own texture, then build the mod.")
    : busy ? "It's working… you can type your next message" : "Reply, give a hint, or type “carry on”";
  return (
    <div className="code-task">
      <div className="code-feed" ref={feed} onScroll={(e) => {
        const el = e.currentTarget; stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80; }}>
        {!tid && <div className="empty"><div className="big"><IconCode /></div>Tell the helper what you want. It makes a short plan, then
          works through it. You'll approve each change and each command.</div>}
        {t && t.plan.length > 0 && <PlanCard plan={t.plan} />}
        {t && !busy && t.mode !== "talk" && t.state !== "done" && t.plan.some((s) => !s.done) && t.events.length > 2 && (
          <div className="code-resume">
            <span>It stopped before the checklist was finished.</span>
            <button className="btn primary small" onClick={() => tid && api.codeResume(tid).then(poll).catch((e) => setErr(e.message))}>
              Pick up where it left off (step {t.plan.findIndex((s) => !s.done) + 1} of {t.plan.length})</button>
          </div>
        )}
        {t && groupEvents(t.events).map((g) => g.quiet
          ? <QuietGroup key={g.items[0].n} items={g.items} onOpenFile={onOpenFile} />
          : <Step key={g.items[0].n} e={g.items[0]} onAnswer={answer} onOpenFile={onOpenFile} />)}
        {t && !busy && t.state === "stopped" && <div className="hint">Stopped. Type below to carry on.</div>}
        <div ref={end} />
      </div>
      {err && <ErrorNote>{err}</ErrorNote>}
      {st && !st.sandbox.ready && <div className="notice warn small">The sandbox isn't set up, so it can read and change files but can't run
        builds yet. Set it up on the Code page.</div>}
      <div className="code-composer">
        {talking && <div className="code-talk-bar">
          <span><b>Talking it through.</b> Nothing is changed yet.{t.plan.length ? " The plan is at the top." : ""}</span>
          <span className="grow" />
          <button className="btn primary" disabled={busy} onClick={build}><IconPlay /> Start building</button>
        </div>}
        {!tid && <div className="row small code-trust">
          <label><input type="checkbox" checked={talkFirst} onChange={(e) => setTalkFirst(e.target.checked)} /> Talk it through first</label>
        </div>}
        {t && <div className="row small code-trust">
          <label><input type="checkbox" checked={!!t.allow_web} onChange={(e) => api.codeTrust(t.id, { allow_web: e.target.checked }).then(poll)} />
            Let it use the web</label>
          <label><input type="checkbox" checked={t.allow_edits} onChange={(e) => api.codeTrust(t.id, { allow_edits: e.target.checked }).then(poll)} />
            Allow file changes without asking</label>
          <label><input type="checkbox" checked={t.allow_runs} onChange={(e) => api.codeTrust(t.id, { allow_runs: e.target.checked }).then(poll)} />
            Allow offline commands without asking</label>
          <span className="grow" />
          {t.model && <span className="faint">{t.model}</span>}
        </div>}
        <div className="row">
          <textarea className="grow" rows={2} value={text} placeholder={placeholder} onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !busy) { e.preventDefault(); send(); } }} />
          {busy
            ? <button className="btn danger" onClick={() => tid && api.codeStop(tid).then(poll)}><IconStop /> Stop</button>
            : <button className="btn primary" disabled={sending || !text.trim()} onClick={send}><IconSend /> Send</button>}
        </div>
      </div>
    </div>
  );
}

function PlanCard({ plan }: { plan: { text: string; done: boolean; doing?: boolean }[] }) {
  const done = plan.filter((s) => s.done).length;
  const marked = plan.findIndex((s) => s.doing && !s.done);
  const cur = marked >= 0 ? marked : plan.findIndex((s) => !s.done);
  return (
    <div className="code-plan">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <span className="faint small">Plan · {done} of {plan.length} done{cur >= 0 ? ` · on step ${cur + 1}` : ""}</span>
        <span className="code-plan-bar"><i style={{ width: `${plan.length ? (done / plan.length) * 100 : 0}%` }} /></span>
      </div>
      {plan.map((s, i) => <div key={i} className={"code-plan-step" + (s.done ? " done" : i === cur ? " doing" : "")}>
        {s.done ? <IconCheck className="ico" /> : i === cur ? <span className="spinner small" /> : <span className="box" />}{s.text}</div>)}
    </div>
  );
}

function Diff({ text }: { text: string }) {
  return (
    <pre className="code-diff">{text.split("\n").filter((l) => !l.startsWith("---") && !l.startsWith("+++")).map((l, i) => (
      <div key={i} className={l.startsWith("+") ? "add" : l.startsWith("-") ? "del" : l.startsWith("@@") ? "hunk" : ""}>{l || " "}</div>
    ))}</pre>
  );
}

// Finished, routine steps (looked at a file, read a page, saved a change, ran a command) fold into one quiet line,
// so the feed shows only what matters: the conversation, what's running now, and anything waiting for an OK.
function isQuiet(e: CodeEvent) {
  switch (e.kind) {
    case "look": case "thought": case "plan": return true;
    case "status": return e.state !== "running";
    case "web": case "run": return e.state !== "pending" && e.state !== "running";
    case "change": return e.state !== "pending";
    default: return false;
  }
}

function groupEvents(events: CodeEvent[]) {
  const out: { quiet: boolean; items: CodeEvent[] }[] = [];
  for (const e of events) {
    if (e.kind === "plan") continue; // shown as the plan card at the top
    const q = isQuiet(e);
    const last = out[out.length - 1];
    if (q && last?.quiet) last.items.push(e);
    else out.push({ quiet: q, items: [e] });
  }
  return out;
}

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
const host = (u?: string) => { try { return new URL(u || "").hostname.replace(/^www\./, ""); } catch { return u || ""; } };
const failedRun = (e: CodeEvent) => e.kind === "run" && (e.state === "error" || (e.state === "done" && e.exit !== 0));

function summarize(items: CodeEvent[]) {
  const n = (f: (e: CodeEvent) => boolean) => items.filter(f).length;
  const files = new Set(items.filter((e) => e.kind === "change" && (e.state === "allowed" || e.state === "auto")).map((e) => e.path)).size;
  const parts = [
    n((e) => e.kind === "look") && `Looked at ${plural(n((e) => e.kind === "look"), "thing", "things")}`,
    n((e) => e.kind === "web" && e.what !== "read_page" && e.state === "done") && `Searched the web ${plural(n((e) => e.kind === "web" && e.what !== "read_page" && e.state === "done"), "time", "times")}`,
    n((e) => e.kind === "web" && e.what === "read_page" && e.state === "done") && `Read ${plural(n((e) => e.kind === "web" && e.what === "read_page" && e.state === "done"), "page", "pages")}`,
    files && `Changed ${plural(files, "file", "files")}`,
    n((e) => e.kind === "run" && e.state === "done") && `Ran ${plural(n((e) => e.kind === "run" && e.state === "done"), "command", "commands")}`,
    n((e) => e.kind === "status") && items.filter((e) => e.kind === "status").slice(-1)[0].text,
  ].filter(Boolean) as string[];
  if (!parts.length) parts.push(n((e) => e.kind === "thought") ? "Thought it through" : "Skipped a step");
  const failed = n(failedRun) + n((e) => e.kind === "web" && e.state === "error");
  const skipped = n((e) => e.state === "skipped" || e.state === "stopped");
  return { text: parts.join(" · "), failed, skipped };
}

function QuietGroup({ items, onOpenFile }: { items: CodeEvent[]; onOpenFile: (p: string) => void }) {
  const [open, setOpen] = useState(false);
  const s = summarize(items);
  return (
    <div className={"code-quiet" + (open ? " open" : "")}>
      <button className="code-quiet-head" onClick={() => setOpen(!open)} aria-expanded={open}>
        <span className="chev">{open ? "▾" : "▸"}</span>
        <span className="grow">{s.text}</span>
        {s.failed > 0 && <span className="warnish">{plural(s.failed, "try", "tries")} didn't work</span>}
        {s.skipped > 0 && <span className="faint">{s.skipped} skipped</span>}
      </button>
      {open && <div className="code-quiet-list">{items.map((e) => <QuietItem key={e.n} e={e} onOpenFile={onOpenFile} />)}</div>}
    </div>
  );
}

function QuietItem({ e, onOpenFile }: { e: CodeEvent; onOpenFile: (p: string) => void }) {
  const bad = failedRun(e) || e.state === "error";
  const off = e.state === "skipped" || e.state === "stopped";
  const mark = bad ? <span className="mk bad">✕</span> : off ? <span className="mk">–</span> : <span className="mk good">✓</span>;
  const extra = (label: string, body: React.ReactNode) => <details className="code-more"><summary>{label}</summary>{body}</details>;
  switch (e.kind) {
    case "look": return <div className="code-qi">{mark}<span>{e.text}</span></div>;
    case "status": return <div className="code-qi">{mark}<span>{e.text}</span></div>;
    case "thought": return <div className="code-qi"><span className="mk">·</span><div className="grow">{extra("Its thinking", <div className="code-thought-text">{e.text}</div>)}</div></div>;
    case "web": {
      const read = e.what === "read_page";
      return (
        <div className="code-qi">{mark}<div className="grow">
          <div>{read ? <>Read <a href={e.target} target="_blank" rel="noreferrer noopener">{host(e.target)}</a></> : <>Searched for “{e.target}”</>}
            {off && <span className="faint"> (skipped)</span>}</div>
          {e.state === "error" && e.note && <div className="faint small">{e.note}</div>}
          {!!e.results?.length && extra(plural(e.results.length, "result", "results"), <ul className="code-results">{e.results.map((r) => <li key={r.url}>
            <a href={r.url} target="_blank" rel="noreferrer noopener">{r.title}</a><span className="faint small"> {r.snippet}</span></li>)}</ul>)}
        </div></div>
      );
    }
    case "change": {
      const verb = e.action === "create" ? "Made" : e.action === "replace" ? "Rewrote" : "Changed";
      return (
        <div className="code-qi">{mark}<div className="grow">
          <div>{off ? "Skipped a change to " : `${verb} `}<button className="linkish" onClick={() => onOpenFile(e.path || "")}>{e.path}</button></div>
          {e.note && <div className="faint small">Your note: {e.note}</div>}
          {e.diff && extra("Show changes", <Diff text={e.diff} />)}
        </div></div>
      );
    }
    case "run": return (
      <div className="code-qi">{mark}<div className="grow">
        <div>{e.why || "Ran a command"}<span className="faint small">
          {off ? " (skipped)" : bad ? ` · didn't work${e.exit != null ? ` (code ${e.exit})` : ""}` : ""}{e.seconds ? ` · ${Math.round(e.seconds)}s` : ""}</span></div>
        {e.note && <div className="faint small">Your note: {e.note}</div>}
        {extra(e.output ? "Show command and output" : "Show command", <>
          <pre className="code-cmd">$ {e.command}</pre>{e.output && <pre className="code-outtext">{e.output}</pre>}</>)}
      </div></div>
    );
    default: return null;
  }
}

function Step({ e, onAnswer, onOpenFile }: { e: CodeEvent; onAnswer: (b: Parameters<typeof api.codeAnswer>[1]) => void;
  onOpenFile: (p: string) => void }) {
  const out = useRef<HTMLPreElement>(null);
  useEffect(() => { if (out.current) out.current.scrollTop = out.current.scrollHeight; }, [e.output]);
  if (e.state === "pending" && (e.kind === "run" || e.kind === "change" || e.kind === "web"))
    return <Approval e={e} onAnswer={onAnswer} />;
  switch (e.kind) {
    case "you": return <div className="code-you">{e.text}</div>;
    case "say": return <div className="code-say"><Markdown text={e.text || ""} /></div>;
    case "thinking": return <div className="code-now"><span className="spinner" /> Thinking…{e.chars ? <span className="faint"> {Math.round((e.chars || 0) / 4)} words so far</span> : null}</div>;
    case "status": return <div className="code-now"><span className="spinner" /> {e.text}</div>;
    case "web": return <div className="code-now"><span className="spinner" />
      {e.what === "read_page" ? <>Reading {host(e.target)}…</> : <>Searching the web for “{e.target}”…</>}</div>;
    case "run": return (
      <div className="code-now-box">
        <div className="code-now"><span className="spinner" /> {e.why || "Running a command"}…</div>
        <details className="code-more"><summary>Show command and live output</summary>
          <pre className="code-cmd">$ {e.command}</pre><pre ref={out} className="code-outtext">{e.output || "…"}</pre></details>
      </div>
    );
    case "ask": return <div className="notice code-ask"><b>Question for you:</b> {e.text}</div>;
    case "stuck": return <div className="notice warn">{e.text}</div>;
    case "error": return <div className="notice bad">{e.text}</div>;
    case "done": return <div className="notice good"><IconCheck className="ico" /> {e.text}</div>;
    default: return null;
  }
}

// The one place that asks for an OK: a plain sentence, Allow / Skip, and everything else tucked away.
function Approval({ e, onAnswer }: { e: CodeEvent; onAnswer: (b: Parameters<typeof api.codeAnswer>[1]) => void }) {
  const [note, setNote] = useState("");
  const [all, setAll] = useState(false);
  const [net, setNet] = useState(!!e.internet);
  const adds = (e.diff || "").split("\n").filter((l) => l.startsWith("+") && !l.startsWith("+++")).length;
  const dels = (e.diff || "").split("\n").filter((l) => l.startsWith("-") && !l.startsWith("---")).length;
  let title: React.ReactNode, detail: React.ReactNode = null, allowBody: Parameters<typeof api.codeAnswer>[1];
  let allLabel = "";
  if (e.kind === "run") {
    title = e.why || "Run a command";
    detail = <details className="code-more"><summary>Show command</summary><pre className="code-cmd">$ {e.command}</pre></details>;
    allowBody = { event: e.n, allow: true, internet: net, all_runs: all };
    allLabel = "Run offline commands without asking";
  } else if (e.kind === "change") {
    const verb = e.action === "create" ? "Make a new file" : e.action === "replace" ? "Rewrite" : "Change";
    title = <>{verb} <code>{e.path}</code></>;
    detail = <details className="code-more"><summary>Show changes <span className="faint">(+{adds} −{dels})</span></summary><Diff text={e.diff || ""} /></details>;
    allowBody = { event: e.n, allow: true, all_edits: all };
    allLabel = "Allow all file changes for this task";
  } else {
    title = e.what === "read_page" ? <>Read a page on {host(e.target)}</> : <>Search the web for “{e.target}”</>;
    if (e.what === "read_page") detail = <div className="faint small code-target">{e.target}</div>;
    allowBody = { event: e.n, allow: true, all_web: all };
    allLabel = "Allow the web for the rest of this task";
  }
  const needsNet = e.kind === "web" || (e.kind === "run" && net);
  return (
    <div className="code-approve">
      <div className="code-approve-label">Needs your OK</div>
      <div className="code-approve-title">{title}</div>
      {needsNet && <div className="faint small">Uses the internet</div>}
      {detail}
      <div className="code-approve-buttons">
        <button className="btn primary" onClick={() => onAnswer(allowBody)}><IconCheck /> Allow</button>
        <button className="btn" onClick={() => onAnswer({ event: e.n, allow: false, note })}>Skip</button>
      </div>
      <details className="code-more">
        <summary>More options</summary>
        <div className="code-approve-more">
          <label className="small"><input type="checkbox" checked={all} onChange={(x) => setAll(x.target.checked)} /> {allLabel}</label>
          {e.kind === "run" && <label className="small"><input type="checkbox" checked={net} onChange={(x) => setNet(x.target.checked)} /> Let this command use the internet</label>}
          {e.kind !== "web" && <input placeholder="If you skip, tell it what to do instead (optional)" value={note} onChange={(x) => setNote(x.target.value)} />}
        </div>
      </details>
    </div>
  );
}
