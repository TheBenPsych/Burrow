import { useCallback, useEffect, useState } from "react";

import { Thread, Waiting, isActive, threadsApi } from "../threads";
import { IconX } from "./icons";

/** v0.61.0 the right side of a coordinator chat: "Waiting on you", running threads with progress, and result cards. */
export function ThreadsPanel({ pid, go, onClose }: { pid: string; go: (page: string, id?: string) => void; onClose: () => void }) {
  const [threads, setThreads] = useState<Thread[] | null>(null);
  const [waiting, setWaiting] = useState<Waiting[]>([]);
  const [err, setErr] = useState("");
  const [ask, setAsk] = useState("");
  const [adding, setAdding] = useState(false);
  const load = useCallback(() => threadsApi.list(pid).then((r) => { setThreads(r.threads); setWaiting(r.waiting); setErr(""); })
    .catch((e) => setErr(e.message)), [pid]);
  useEffect(() => { load(); const t = setInterval(load, 4000); return () => clearInterval(t); }, [load]);
  const act = async (t: Thread, a: "pause" | "resume" | "stop") => {
    try { await threadsApi.act(t.id, a); load(); } catch (e) { setErr((e as Error).message); }
  };
  const newThread = async () => {
    if (!ask.trim()) return;
    try { await threadsApi.start(pid, ask.trim()); setAsk(""); setAdding(false); load(); } catch (e) { setErr((e as Error).message); }
  };
  const running = (threads || []).filter((t) => t.state !== "done");
  const results = (threads || []).filter((t) => t.state === "done");
  return (
    <aside className="thr-panel" aria-label="Threads">
      <div className="thr-head"><strong className="grow">Threads</strong>
        <button className="btn small" onClick={() => setAdding(!adding)}>New thread</button>
        <button className="icon-btn" onClick={onClose} aria-label="Hide threads" title="Hide threads"><IconX className="ico" /></button></div>
      {adding && <div className="thr-new">
        <textarea rows={3} value={ask} placeholder="What should this thread do?" onChange={(e) => setAsk(e.target.value)} autoFocus />
        <div className="row" style={{ gap: 6 }}><button className="btn small primary" disabled={!ask.trim()} onClick={newThread}>Start</button>
          <button className="btn small ghost" onClick={() => setAdding(false)}>Cancel</button></div></div>}
      {err && <p className="warn-text">{err}</p>}
      {waiting.length > 0 && <div className="thr-wait">
        <div className="thr-sub">Waiting on you ({waiting.length})</div>
        {waiting.map((w) => <WaitCard key={w.id} w={w} onDone={load} onOpen={() => { const t = threads?.find((x) => x.id === w.thread_id); if (t) go("chat", t.conversation_id); }} />)}
      </div>}
      {threads === null && <div className="empty"><span className="spinner" /></div>}
      {threads && threads.length === 0 && <p className="hint">No threads yet. Ask the coordinator for something that takes a while,
        like "write chapters 1 to 3" or "make the cast", and it starts threads for it here. Or press New thread.</p>}
      {running.map((t) => <ThreadCard key={t.id} t={t} onOpen={() => go("chat", t.conversation_id)} act={(a) => act(t, a)} />)}
      {results.length > 0 && <><div className="thr-sub">Results</div>
        {results.map((t) => (
          <button key={t.id} className="thr-card thr-result" onClick={() => go("chat", t.conversation_id)}>
            <span className="thr-title">✓ {t.title}</span>
            {t.summary && <span className="thr-last">{t.summary}</span>}
          </button>
        ))}</>}
    </aside>
  );
}

function ThreadCard({ t, onOpen, act }: { t: Thread; onOpen: () => void; act: (a: "pause" | "resume" | "stop") => void }) {
  const pct = t.total ? Math.round((100 * t.done) / t.total) : 0;
  return (
    <div className={"thr-card" + (t.waiting ? " wait" : "")}>
      <button className="thr-open" onClick={onOpen}>
        <span className="thr-title">{t.title}</span>
        <span className={"thr-state s-" + t.state}>{isActive(t) && t.state === "running" && <span className="spinner sm" />}{t.state_label}
          {t.total > 0 && ` · ${t.done} of ${t.total}`}</span>
        {t.total > 0 && <span className="thr-bar"><i style={{ width: pct + "%" }} /></span>}
        {t.last && <span className="thr-last">{t.last}</span>}
      </button>
      <div className="thr-btns">
        {["running", "queued"].includes(t.state) && <button className="btn small ghost" onClick={() => act("pause")}>Pause</button>}
        {["paused", "stopped", "error"].includes(t.state) && <button className="btn small ghost" onClick={() => act("resume")}>Carry on</button>}
        {!["stopped", "done"].includes(t.state) && <button className="btn small ghost" onClick={() => act("stop")}>Stop</button>}
      </div>
    </div>
  );
}

function WaitCard({ w, onDone, onOpen }: { w: Waiting; onDone: () => void; onOpen: () => void }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const send = async (a: string) => {
    if (!a.trim()) return;
    setBusy(true);
    try { await threadsApi.answer(w.id, a.trim()); onDone(); } finally { setBusy(false); }
  };
  return (
    <div className="thr-card wait">
      <button className="thr-open" onClick={onOpen}><span className="thr-last">{w.thread_title}</span><span className="thr-title">{w.title}</span></button>
      {w.options.length > 0 && <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
        {w.options.map((o) => <button key={o} className="btn small" disabled={busy} onClick={() => send(o)}>{o}</button>)}</div>}
      <div className="row" style={{ gap: 6, marginTop: 6 }}>
        <input value={text} placeholder="Or type an answer" onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter") send(text); }} />
        <button className="btn small primary" disabled={busy || !text.trim()} onClick={() => send(text)}>Send</button></div>
    </div>
  );
}

/** v0.61.0 the right side of a thread's chat: its live checklist, plan to check first, and pause, stop or change. */
export function ThreadSide({ tid, go, onClose }: { tid: string; go: (page: string, id?: string) => void; onClose: () => void }) {
  const [t, setT] = useState<Thread | null>(null);
  const [steps, setSteps] = useState<string[] | null>(null);
  const [change, setChange] = useState("");
  const [err, setErr] = useState("");
  const load = useCallback(() => threadsApi.get(tid).then(setT).catch((e) => setErr(e.message)), [tid]);
  useEffect(() => { load(); const i = setInterval(load, 3000); return () => clearInterval(i); }, [load]);
  useEffect(() => { if (t && t.state === "draft" && steps === null) setSteps(t.plan.map((s) => s.text)); }, [t, steps]);
  const act = async (a: "pause" | "resume" | "stop" | "change" | "plan", text = "", st?: string[]) => {
    try { setT(await threadsApi.act(tid, a, text, st)); setErr(""); } catch (e) { setErr((e as Error).message); }
  };
  if (!t) return <aside className="thr-panel">{err ? <p className="warn-text">{err}</p> : <span className="spinner" />}</aside>;
  return (
    <aside className="thr-panel" aria-label="Thread checklist">
      <div className="thr-head"><strong className="grow">{t.title}</strong>
        <button className="icon-btn" onClick={onClose} aria-label="Hide the checklist" title="Hide"><IconX className="ico" /></button></div>
      <div className={"thr-state s-" + t.state}>{t.state === "running" && <span className="spinner sm" />}{t.state_label}</div>
      {t.state === "planning" && <p className="hint"><span className="spinner sm" /> Writing the plan…</p>}
      {t.state === "draft" && steps && <>
        <p className="hint">Check the plan. Change, add or remove steps, then press Start. Nothing runs before that.</p>
        <ol className="flow-plan">{steps.map((s, i) => <li key={i}>
          <input value={s} aria-label={`Step ${i + 1}`} onChange={(e) => setSteps(steps.map((x, k) => k === i ? e.target.value : x))} />
          <button className="icon-btn" title="Remove this step" onClick={() => setSteps(steps.filter((_, k) => k !== i))}>✕</button></li>)}</ol>
        <div className="row" style={{ gap: 8 }}>
          <button className="btn small" onClick={() => setSteps([...steps, ""])}>Add a step</button>
          <button className="btn small primary" disabled={!steps.some((s) => s.trim())} onClick={() => act("plan", "", steps.filter((s) => s.trim()))}>Start</button></div>
      </>}
      {t.state !== "draft" && t.state !== "planning" && <ul className="build-steps">{t.plan.map((s, i) => (
        <li key={i} className={s.done ? "done" : "todo"}><span className="tick">{s.done ? "✓" : ""}</span>{s.text}</li>))}</ul>}
      {t.last && t.state !== "draft" && <p className="hint">Latest: {t.last}</p>}
      {t.summary && <p>{t.summary}</p>}
      {(err || t.error) && <p className="warn-text">{err || t.error}</p>}
      <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
        {["running", "queued"].includes(t.state) && <button className="btn small" onClick={() => act("pause")}>Pause</button>}
        {["paused", "stopped", "error"].includes(t.state) && <button className="btn small" onClick={() => act("resume")}>Carry on</button>}
        {!["stopped", "done"].includes(t.state) && <button className="btn small ghost" onClick={() => act("stop")}>Stop</button>}
        <button className="btn small ghost" onClick={() => go("project", t.project_id)}>Project</button>
      </div>
      <div className="thr-sub">Change it</div>
      <textarea rows={2} value={change} placeholder="A new instruction. It reads it at its next step." onChange={(e) => setChange(e.target.value)} />
      <button className="btn small" disabled={!change.trim()} onClick={() => { act("change", change.trim()); setChange(""); }}>Send to the thread</button>
    </aside>
  );
}
