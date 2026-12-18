import { useCallback, useEffect, useRef, useState } from "react";
import { Project, api, req } from "../api";
import { ErrorNote } from "../components/CopyForClaude";
import { Markdown } from "../components/Markdown";
import { IconLock, IconStop, IconTrash } from "../components/icons";
import { pendingFirst } from "./Chat";
import { toast } from "../components/Toast";

type Ev = { n: number; t: number; kind: string; text?: string; state?: string; url?: string; title?: string; shot?: string;
  failed?: boolean; pages?: string[] };
type Job = { id: string; title: string; state: string; events: Ev[]; pages: string[]; allow_all?: boolean; rev?: number; saved_to?: string };
type Item = { id: string; title: string; state: string; updated_at: number };
type Status = { available: boolean; note: string; online: boolean; busy: string | null; vision: boolean; can_see: boolean };
const LIVE = ["starting", "running", "waiting_ok"];
const IDEAS = [
  "Find the newest Fabric version for Minecraft 1.21 and tell me what changed",
  "Compare the prices of the RTX 5090 on three big shops",
  "Find a simple pancake recipe without eggs and list the steps",
];

/** v0.45.0 "Browser": the AI clicks through web pages for you, in a fresh, locked browser. */
export function BrowserPage({ go }: { go: (page: string, id?: string) => void }) {
  const [status, setStatus] = useState<Status | null>(null);
  const [items, setItems] = useState<Item[]>([]);
  const [open, setOpen] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const reload = useCallback(() => {
    req<Item[]>("GET", "/api/browse/tasks").then(setItems).catch(() => {});
    req<Status>("GET", "/api/browse/status").then(setStatus).catch(() => {});
  }, []);
  useEffect(reload, [reload]);
  const start = async () => {
    setBusy(true); setErr("");
    try {
      const j = await req<Job>("POST", "/api/browse/start", { text });
      setText(""); setOpen(j.id); reload();
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <>
      <div className="topbar"><h1>Browser</h1></div>
      <div className="page narrow">
        <p className="muted" style={{ marginTop: 0 }}>Give the AI a job on the web and it clicks through the pages for you, step by step,
          while you watch. It uses a fresh, locked browser every time: none of your logins or passwords, only public websites,
          no downloads, and it asks you before anything that buys, signs in, sends or deletes.</p>
        {status && !status.available && <ErrorNote>{status.note}</ErrorNote>}
        {status && !open && (
          <label className="toggle" style={{ marginBottom: 12 }} title="Only works with a chat model that can read pictures">
            <input type="checkbox" checked={status.vision} onChange={async (e) => {
              try { setStatus(await req<Status>("PUT", "/api/browse/settings", { vision: e.target.checked })); } catch { /* keep as is */ }
            }} />
            Let the AI see a picture of each page {status.vision && <span className="muted small">({status.can_see ? "your chat model can read pictures" : "needs a chat model that can read pictures; it reads the page as text until then"})</span>}
          </label>
        )}
        {status && !status.online && <ErrorNote>Going online is turned off in Settings → Privacy, so the browser can't open pages.</ErrorNote>}
        {open ? <JobView id={open} onBack={() => { setOpen(null); reload(); }} go={go} /> : <>
          <div className="card" style={{ padding: 14 }}>
            <label className="field"><span>What should it do?</span>
              <textarea className="tool-box" rows={3} value={text} onChange={(e) => setText(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && text.trim()) { e.preventDefault(); start(); } }}
                placeholder="Find out which Minecraft version the newest Create mod needs" /></label>
            {err && <ErrorNote>{err}</ErrorNote>}
            <div className="row" style={{ marginTop: 10, gap: 10, alignItems: "center", flexWrap: "wrap" }}>
              <button className="btn primary" disabled={busy || !text.trim() || !!status?.busy} onClick={start}>
                {busy ? <><span className="spinner" /> Starting…</> : "Start"}</button>
              <span className="hint"><IconLock /> Runs on the processor, so it never takes the AI's graphics card memory.</span>
            </div>
            {!text && <div className="row" style={{ gap: 6, flexWrap: "wrap", marginTop: 10 }}>
              {IDEAS.map((x) => <button key={x} className="chip" onClick={() => setText(x)}>{x}</button>)}
            </div>}
          </div>
          <h3 style={{ marginTop: 22 }}>Your browser jobs</h3>
          {items.length === 0 && <p className="muted">Nothing here yet.</p>}
          <div className="stack">
            {items.map((x) => (
              <button key={x.id} className="card browse-item" onClick={() => setOpen(x.id)}>
                <span className="grow">{x.title}</span>
                <span className="muted small">{LIVE.includes(x.state) ? <><span className="spinner" /> working</> : x.state === "done" ? "done" : x.state === "error" ? "didn't finish" : "waiting for you"}</span>
              </button>
            ))}
          </div>
        </>}
      </div>
    </>
  );
}

function JobView({ id, onBack, go }: { id: string; onBack: () => void; go: (page: string, id?: string) => void }) {
  const [job, setJob] = useState<Job | null>(null);
  const [say, setSay] = useState("");
  const [err, setErr] = useState("");
  const [big, setBig] = useState<string | null>(null);
  const [typed, setTyped] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const load = useCallback(() => req<Job>("GET", `/api/browse/tasks/${id}`).then(setJob).catch((e) => setErr((e as Error).message)), [id]);
  useEffect(() => { load(); }, [load]);
  const live = !!job && LIVE.includes(job.state);
  useEffect(() => {
    if (!live) return;
    const t = setInterval(load, 800);
    return () => clearInterval(t);
  }, [live, load]);
  const count = job?.events.length || 0;
  useEffect(() => { end.current?.scrollIntoView({ block: "nearest", behavior: "smooth" }); }, [count]);
  if (!job) return err ? <ErrorNote>{err}</ErrorNote> : <p className="muted"><span className="spinner" /> Loading…</p>;
  const shots = job.events.filter((e) => e.shot);
  const lastShot = shots[shots.length - 1];
  const answer = async (e: Ev, allow: boolean, all = false) => {
    try { await req("POST", `/api/browse/tasks/${id}/answer`, { event: e.n, allow, all }); load(); } catch (x) { setErr((x as Error).message); }
  };
  const send = async () => {
    setErr("");
    try { await req("POST", `/api/browse/tasks/${id}/say`, { text: say }); setSay(""); load(); } catch (x) { setErr((x as Error).message); }
  };
  const stop = async () => { await req("POST", `/api/browse/tasks/${id}/stop`).catch(() => {}); load(); };
  const mine = job.state === "yours";  // v0.97.0 you took over the browser
  const take = async () => { setErr(""); try { setJob(await req<Job>("POST", `/api/browse/tasks/${id}/take`)); } catch (x) { setErr((x as Error).message); } };
  const act = async (b: Record<string, unknown>) => {
    setErr("");
    try { setJob(await req<Job>("POST", `/api/browse/tasks/${id}/take/act`, b)); } catch (x) { setErr((x as Error).message); }
  };
  const handBack = async () => {
    setErr("");
    try { await req("POST", `/api/browse/tasks/${id}/hand-back`, { text: say }); setSay(""); load(); } catch (x) { setErr((x as Error).message); }
  };
  const remove = async () => { await req("DELETE", `/api/browse/tasks/${id}`).catch(() => {}); onBack(); };
  const done = [...job.events].reverse().find((e) => e.kind === "done");
  const shotUrl = (s: string) => `/api/browse/tasks/${id}/shot/${s}`;
  return (
    <div>
      <div className="row" style={{ gap: 8, alignItems: "center", marginBottom: 10 }}>
        <button className="btn" onClick={onBack}>← All jobs</button>
        <strong className="grow" style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{job.title}</strong>
        {live && <button className="btn" onClick={stop}><IconStop /> Stop</button>}
        {!mine && lastShot && <button className="btn" title="Pause the AI and click and type in its browser yourself" onClick={take}>Take over</button>}
        {mine && <button className="btn primary" onClick={handBack}>Hand it back</button>}
        {!live && <button className="btn ghost" title="Delete this job" onClick={remove}><IconTrash /></button>}
      </div>
      {lastShot && (
        <figure className="browse-view">
          <img src={shotUrl(lastShot.shot!)} alt={`The page: ${lastShot.title || lastShot.url}`} style={mine ? { cursor: "crosshair" } : undefined}
            onClick={(e) => {
              if (!mine) { setBig(lastShot.shot!); return; }
              const r = (e.target as HTMLImageElement).getBoundingClientRect();
              act({ kind: "click", x: (e.clientX - r.left) / r.width, y: (e.clientY - r.top) / r.height });
            }} />
          <figcaption className="muted small">{live && <span className="spinner" />} {lastShot.title || "Page"} · {lastShot.url}</figcaption>
        </figure>
      )}
      <div className="browse-steps">
        {job.events.map((e) => <Step key={e.n} e={e} onAnswer={answer} onShot={setBig} />)}
        {live && job.state !== "waiting_ok" && <div className="browse-step muted"><span className="spinner" /> Working…</div>}
        <div ref={end} />
      </div>
      {done && !live && (
        <div className="row" style={{ gap: 8, marginTop: 10, flexWrap: "wrap" }}>
          <button className="btn" onClick={() => navigator.clipboard?.writeText(done.text || "")}>Copy the answer</button>
          <button className="btn" onClick={async () => {
            try {
              const c = await api.createConversation(null, null);
              pendingFirst.set(c.id, `I asked the browser helper: ${job.title}\n\nWhat it found:\n\n${done.text}\n\nLet's talk about this.`);
              go("chat", c.id);
            } catch (x) { setErr((x as Error).message); }
          }}>Talk about it in a chat</button>
          <SaveToProject id={id} saved={!!job.saved_to} />
        </div>
      )}
      {mine && <div className="card stack" style={{ gap: 8, marginTop: 10 }}>
        <strong>You have the browser</strong>
        <p className="hint" style={{ margin: 0 }}>Click on the page picture to click there. Type below to type into whatever you clicked. It's the same locked
          browser: public web pages only, no downloads. Press Hand it back when you're done and the AI carries on from here.</p>
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <input type="text" className="grow" value={typed} placeholder="Text to type" onChange={(e) => setTyped(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && typed) { act({ kind: "type", text: typed }); setTyped(""); } }} />
          <button className="btn small" disabled={!typed} onClick={() => { act({ kind: "type", text: typed }); setTyped(""); }}>Type</button>
          <button className="btn small" onClick={() => act({ kind: "key", key: "Enter" })}>Enter</button>
          <button className="btn small" onClick={() => act({ kind: "key", key: "Tab" })}>Tab</button>
          <button className="btn small" onClick={() => act({ kind: "scroll", down: false })}>Scroll up</button>
          <button className="btn small" onClick={() => act({ kind: "scroll", down: true })}>Scroll down</button>
          <button className="btn small" onClick={() => act({ kind: "back" })}>Back</button>
        </div>
      </div>}
      {err && <ErrorNote>{err}</ErrorNote>}
      {!live && !mine && (
        <div className="row" style={{ gap: 8, marginTop: 14 }}>
          <input type="text" className="grow" value={say} onChange={(e) => setSay(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && say.trim()) send(); }}
            placeholder={job.state === "done" ? "Ask it to do more on these pages…" : "Answer it, give a hint, or type “carry on”"} />
          <button className="btn primary" disabled={!say.trim()} onClick={send}>Send</button>
        </div>
      )}
      {big && <div className="browse-big" onClick={() => setBig(null)} role="dialog" aria-label="Page picture"><img src={shotUrl(big)} alt="The page, big" /></div>}
    </div>
  );
}

function Step({ e, onAnswer, onShot }: { e: Ev; onAnswer: (e: Ev, allow: boolean, all?: boolean) => void; onShot: (s: string) => void }) {
  if (e.kind === "you") return <div className="browse-step you">{e.text}</div>;
  if (e.kind === "status") return <div className="browse-step muted small">{e.state === "running" && <span className="spinner" />} {e.text}</div>;
  if (e.kind === "thought") return <details className="browse-step muted small"><summary>Its thinking</summary><p style={{ whiteSpace: "pre-wrap" }}>{e.text}</p></details>;
  if (e.kind === "step") return (
    <div className={"browse-step" + (e.failed ? " failed" : "")}>
      <span>{e.text}</span>
      {e.shot && <button className="link small" onClick={() => onShot(e.shot!)}>see the page</button>}
    </div>
  );
  if (e.kind === "ok") return (
    <div className={"browse-step ask" + (e.state === "pending" ? " pending" : "")}>
      <strong>{e.state === "pending" ? "Allow this?" : e.state === "allowed" || e.state === "auto" ? "Allowed:" : "Skipped:"}</strong> {e.text}
      {e.state === "pending" && (
        <div className="row" style={{ gap: 8, marginTop: 8, flexWrap: "wrap" }}>
          <button className="btn primary" onClick={() => onAnswer(e, true)}>Allow</button>
          <button className="btn" onClick={() => onAnswer(e, false)}>Skip</button>
          <button className="btn ghost" onClick={() => onAnswer(e, true, true)}>Allow everything in this job</button>
        </div>
      )}
    </div>
  );
  if (e.kind === "question") return <div className="browse-step ask"><strong>It asks:</strong> {e.text}</div>;
  if (e.kind === "error") return <div className="browse-step failed">{e.text}</div>;
  if (e.kind === "done") return (
    <div className="browse-step answer">
      <Markdown text={e.text || ""} />
      {!!e.pages?.length && <div className="muted small" style={{ marginTop: 6 }}>Pages it used: {e.pages.map((p, i) => <span key={p}>{i > 0 && " · "}<a href={p} target="_blank" rel="noreferrer noopener">{hostOf(p)}</a></span>)}</div>}
    </div>
  );
  return null;
}

function hostOf(u: string) {
  try { return new URL(u).hostname.replace(/^www\./, ""); } catch { return u; }
}

function SaveToProject({ id, saved }: { id: string; saved: boolean }) {
  const [projects, setProjects] = useState<Project[] | null>(null);
  const [done, setDone] = useState(saved);
  if (done) return <span className="hint">Saved to the project's notes.</span>;
  if (!projects) return <button className="btn" onClick={() => api.projects().then(setProjects).catch(() => setProjects([]))}>Save to a project</button>;
  if (!projects.length) return <span className="hint">Make a project first (Projects in the sidebar).</span>;
  return (
    <select defaultValue="" onChange={async (e) => {
      if (!e.target.value) return;
      try { await req("POST", `/api/browse/tasks/${id}/to-project`, { project_id: e.target.value }); setDone(true); toast("Saved. The project's chats know it now."); }
      catch (x) { toast((x as Error).message); }
    }}>
      <option value="">Pick a project…</option>
      {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
    </select>
  );
}
