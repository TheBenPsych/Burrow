import { useCallback, useEffect, useRef, useState } from "react";
import {
  CodeEvent, CodeFile, CodeProject, CodeProjectFull, CodeSettings, CodeStatus, CodeTask, api, uploadCodeZip,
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
      <textarea rows={3} value={text} placeholder="For example: A Minecraft mod with ruby ore, ruby tools and a ruby block. Which version should I use?"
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
    return <div className="notice good code-gap"><IconCheck className="ico" /> Sandbox ready. Commands run offline unless you
      allow internet, with up to {Math.round(st.limits.mem_mb / 1024)} GB of memory, {st.limits.cpus} CPU cores and {st.limits.timeout_min} minutes each.
      {st.model ? <> Coding model: <b>{st.model.name}</b>.</> : <> No coding model installed yet: it will use the chat model you have loaded.
        For best results install the Coding setup in Recommended setups.</>}</div>;
  }
  return (
    <div className="card code-gap">
      <strong>Set up the sandbox (one time)</strong>
      <p className="muted small" style={{ margin: "6px 0 10px" }}>The helper's commands (builds, tests) run in a separate locked box that
        can only see the project's own files. Setting it up downloads Java, git and Python into Docker (about 1 GB, a few minutes).
        Nothing else goes online.</p>
      {s.note && !s.setup.running && <div className="notice warn" style={{ marginBottom: 10 }}>{s.note}</div>}
      {s.setup.error && <ErrorNote>{s.setup.error}</ErrorNote>}
      {s.setup.running
        ? <><div className="row"><span className="spinner" /> Setting up… {Math.floor(s.setup.elapsed_s / 60)}:{String(s.setup.elapsed_s % 60).padStart(2, "0")}</div>
            <pre className="code-log">{s.setup.log}</pre></>
        : <button className="btn primary" disabled={!s.docker || !s.api_ok} onClick={onSetup}>Set up the sandbox</button>}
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
  const remove = () => {
    if (!window.confirm(`Delete "${p?.name}" and all its files? This can't be undone. (Download a ZIP first if you want to keep it.)`)) return;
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
          <TaskView key={(fresh ? "new" : taskId) || "none"} pid={id} tid={fresh ? null : taskId} st={st}
            onCreated={(tid) => { setFresh(false); setTaskId(tid); reload(); }} onChanged={reload} onOpenFile={setFile} />
        </section>
        {file && <FilePanel pid={id} path={file} onClose={() => setFile(null)} />}
      </div>
    </>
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
        {t?.events.map((e) => <Step key={e.n} e={e} onAnswer={answer} onOpenFile={onOpenFile} />)}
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

function PlanCard({ plan }: { plan: { text: string; done: boolean }[] }) {
  const done = plan.filter((s) => s.done).length;
  return (
    <div className="code-plan">
      <div className="faint small">Plan · {done} of {plan.length} done</div>
      {plan.map((s, i) => <div key={i} className={"code-plan-step" + (s.done ? " done" : "")}>
        {s.done ? <IconCheck className="ico" /> : <span className="box" />}{s.text}</div>)}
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

function Step({ e, onAnswer, onOpenFile }: { e: CodeEvent; onAnswer: (b: Parameters<typeof api.codeAnswer>[1]) => void;
  onOpenFile: (p: string) => void }) {
  const [note, setNote] = useState("");
  const [all, setAll] = useState(false);
  const [net, setNet] = useState(!!e.internet);
  const out = useRef<HTMLPreElement>(null);
  useEffect(() => { if (out.current) out.current.scrollTop = out.current.scrollHeight; }, [e.output]);
  const pendingNow = e.state === "pending";
  switch (e.kind) {
    case "you": return <div className="code-you">{e.text}</div>;
    case "say": return <div className="code-say"><Markdown text={e.text || ""} /></div>;
    case "thought": return <details className="code-thought"><summary>Thought it through</summary><div>{e.text}</div></details>;
    case "thinking": return <div className="code-line"><span className="spinner" /> Thinking…{e.chars ? ` (${Math.round((e.chars || 0) / 4)} words so far)` : ""}</div>;
    case "look": return <div className="code-line faint">· {e.text}</div>;
    case "plan": return null; // shown as the plan card at the top
    case "status": return <div className="code-line">{e.state === "running" ? <span className="spinner" /> : <IconCheck className="ico" />} {e.text}</div>;
    case "web": {
      const label = e.what === "read_page" ? "Read a web page" : "Search the web";
      return (
        <div className={"code-card" + (pendingNow ? " ask" : "")}>
          <div className="row"><b>{label}</b><span className="muted code-target">{e.target}</span><span className="grow" />
            {e.state === "pending" ? <span className="badge accent">Waiting for you</span>
              : e.state === "running" ? <span className="badge"><span className="spinner" /> Looking</span>
              : e.state === "skipped" ? <span className="badge">Skipped</span>
              : e.state === "error" ? <span className="badge too_big">Didn't work</span>
              : <span className="badge fits">Done</span>}</div>
          {e.state === "error" && e.note && <div className="hint">{e.note}</div>}
          {pendingNow && <div className="code-actions">
            <button className="btn primary" onClick={() => onAnswer({ event: e.n, allow: true })}><IconCheck /> Allow once</button>
            <button className="btn" onClick={() => onAnswer({ event: e.n, allow: true, all_web: true })}>Allow the web for this task</button>
            <button className="btn" onClick={() => onAnswer({ event: e.n, allow: false })}>No</button>
          </div>}
          {!!e.results?.length && <details className="code-out"><summary>{e.results.length} results</summary>
            <ul className="code-results">{e.results.map((r) => <li key={r.url}>
              <a href={r.url} target="_blank" rel="noreferrer noopener">{r.title}</a><span className="faint small"> {r.snippet}</span></li>)}</ul></details>}
          {e.what === "read_page" && e.state === "done" && e.text && <div className="hint">{e.text}</div>}
        </div>
      );
    }
    case "ask": return <div className="notice code-ask"><b>Question for you:</b> {e.text}</div>;
    case "stuck": return <div className="notice warn">{e.text}</div>;
    case "error": return <div className="notice bad">{e.text}</div>;
    case "done": return <div className="notice good"><IconCheck className="ico" /> {e.text}</div>;
    case "change": {
      const label = e.action === "create" ? "New file" : e.action === "replace" ? "Rewrite" : "Change";
      return (
        <div className={"code-card" + (pendingNow ? " ask" : "")}>
          <div className="row"><b>{label}</b><button className="linkish" onClick={() => onOpenFile(e.path || "")}>{e.path}</button>
            <span className="grow" /><StateBadge s={e.state} /></div>
          <Diff text={e.diff || ""} />
          {e.note && <div className="hint">Your note: {e.note}</div>}
          {pendingNow && <div className="code-actions">
            <button className="btn primary" onClick={() => onAnswer({ event: e.n, allow: true, all_edits: all })}><IconCheck /> Allow</button>
            <input className="grow" placeholder="Skip with a note (optional): what should it do instead?" value={note} onChange={(x) => setNote(x.target.value)} />
            <button className="btn" onClick={() => onAnswer({ event: e.n, allow: false, note })}>Skip</button>
            <label className="small row"><input type="checkbox" checked={all} onChange={(x) => setAll(x.target.checked)} /> Allow all changes for this task</label>
          </div>}
        </div>
      );
    }
    case "run": {
      const failed = e.state === "done" && e.exit !== 0;
      return (
        <div className={"code-card" + (pendingNow ? " ask" : "")}>
          <div className="row"><b>Run</b>{e.why && <span className="muted">{e.why}</span>}<span className="grow" />
            {e.internet && <span className="badge tight" title="This command may use the internet">uses internet</span>}
            <StateBadge s={e.state} exit={e.exit} seconds={e.seconds} /></div>
          <pre className="code-cmd">$ {e.command}</pre>
          {pendingNow && <div className="code-actions">
            <button className="btn primary" onClick={() => onAnswer({ event: e.n, allow: true, internet: net, all_runs: all })}><IconCheck /> Allow</button>
            <input className="grow" placeholder="Skip with a note (optional)" value={note} onChange={(x) => setNote(x.target.value)} />
            <button className="btn" onClick={() => onAnswer({ event: e.n, allow: false, note })}>Skip</button>
            <label className="small row"><input type="checkbox" checked={net} onChange={(x) => setNet(x.target.checked)} /> Let this command use the internet</label>
            <label className="small row"><input type="checkbox" checked={all} onChange={(x) => setAll(x.target.checked)} /> Run offline commands without asking</label>
          </div>}
          {(e.output || e.state === "running") && (
            <details className="code-out" open={e.state === "running" || failed || e.state === "error"}>
              <summary>Output{e.state === "running" && <> <span className="spinner" /></>}</summary>
              <pre ref={out}>{e.output || "…"}</pre>
            </details>
          )}
        </div>
      );
    }
    default: return null;
  }
}

function StateBadge({ s, exit, seconds }: { s?: string; exit?: number | null; seconds?: number }) {
  if (s === "pending") return <span className="badge accent">Waiting for you</span>;
  if (s === "running") return <span className="badge"><span className="spinner" /> Running</span>;
  if (s === "skipped") return <span className="badge">Skipped</span>;
  if (s === "stopped") return <span className="badge">Stopped</span>;
  if (s === "error") return <span className="badge too_big">Couldn't run</span>;
  if (s === "done") return exit === 0
    ? <span className="badge fits">Worked{seconds ? ` · ${Math.round(seconds)}s` : ""}</span>
    : <span className="badge too_big">Failed ({exit ?? "?"}){seconds ? ` · ${Math.round(seconds)}s` : ""}</span>;
  if (s === "allowed" || s === "auto") return <span className="badge fits">Saved</span>;
  return null;
}
