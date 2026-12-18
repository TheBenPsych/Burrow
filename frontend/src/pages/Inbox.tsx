import { useEffect, useState } from "react";
import { ago } from "../auto";
import { ErrorNote } from "../components/CopyForClaude";
import { toast } from "../components/Toast";
import { GOAL_STATE, Goal, InboxItem, work } from "../work";

/** v0.46.0 Inbox and big goals: questions and OKs from the AI's background work, and the goals it is working on. */
export function InboxPage({ go, onCount }: { go: (page: string, id?: string) => void; onCount: (n: number) => void }) {
  const [items, setItems] = useState<InboxItem[] | null>(null);
  const [goals, setGoals] = useState<Goal[]>([]);
  const [goal, setGoal] = useState("");
  const [away, setAway] = useState(false);
  const [tell, setTell] = useState<Record<string, string>>({});
  const [err, setErr] = useState("");
  const load = () => {
    work.inbox().then((b) => { setItems(b.items); onCount(b.open); }).catch((e) => setErr((e as Error).message));
    work.goals().then((g) => setGoals(g.goals)).catch(() => {});
  };
  useEffect(() => {
    load();
    const t = window.setInterval(load, 5000);
    return () => window.clearInterval(t);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const act = async (f: () => Promise<unknown>, done?: string) => {
    setErr("");
    try { await f(); if (done) toast(done); load(); } catch (e) { setErr((e as Error).message); }
  };
  const start = () => act(async () => {
    if (goal.trim().length < 3) throw new Error("Write the goal first.");
    await work.newGoal(goal.trim(), away);
    setGoal("");
  }, away ? "Saved. It starts when you're away." : "Started");
  const open = (items || []).filter((i) => i.state === "open");
  const past = (items || []).filter((i) => i.state !== "open").slice(0, 20);
  return (
    <div className="page calm-page">
      <div className="calm-inner">
        <div className="calm-head"><h1>Inbox</h1></div>
        <p className="calm-lead">Questions and OKs from work the AI does on its own, and the big goals it's working on.</p>
        {err && <ErrorNote>{err}</ErrorNote>}

        <div className="card">
          <h2>Give the AI a big goal</h2>
          <p className="hint">One goal, like "a 10-chapter story with pictures" or "five characters for my fantasy world". It plans the
            steps, works through them, writes into its own chat, and draws all the pictures at the end in one go.</p>
          <textarea rows={3} value={goal} onChange={(e) => setGoal(e.target.value)} placeholder="What should it do?" />
          <label className="toggle" style={{ marginTop: 8 }}><input type="checkbox" checked={away} onChange={(e) => setAway(e.target.checked)} />
            Only while I'm away (Burrow open and untouched for 10 minutes)</label>
          <div className="row" style={{ marginTop: 8 }}><button className="btn primary" onClick={start}>Start</button></div>
        </div>

        <h2 style={{ marginTop: 20 }}>Waiting for you {open.length > 0 && <span className="badge accent">{open.length}</span>}</h2>
        {items === null ? <div className="empty"><span className="spinner" /></div>
          : !open.length ? <p className="hint">Nothing is waiting for you.</p>
          : open.map((i) => <Question key={i.id} item={i} onAnswer={(a) => act(() => work.answer(i.id, a), "Sent")}
            onDismiss={() => act(() => work.dismiss(i.id))} />)}

        {goals.length > 0 && <>
          <h2 style={{ marginTop: 20 }}>Big goals</h2>
          {goals.map((g) => <div key={g.id} className="card">
            <div className="row" style={{ justifyContent: "space-between" }}>
              <b>{g.goal.split("\n")[0].slice(0, 120)}</b>
              <span className="hint" style={{ margin: 0 }}>{g.state === "running" && <span className="spinner" />} {GOAL_STATE[g.state]}</span>
            </div>
            {g.plan.length > 0 && <ul className="plain-list" style={{ marginTop: 8 }}>
              {g.plan.map((s, n) => <li key={n}>{s.done ? "✓" : "○"} {s.text}</li>)}
            </ul>}
            {g.summary && <p>{g.summary}</p>}
            {g.error && <div className="notice bad">{g.error}</div>}
            {g.log.length > 0 && <p className="hint">Last: {g.log[g.log.length - 1].text} · {ago(g.log[g.log.length - 1].at)}</p>}
            {!!g.extra?.minutes && <p className="hint">Time limit {g.extra.minutes} min · used {Math.round((g.extra.used || 0) / 60)} min (only while Burrow is open)</p>}
            {["running", "queued"].includes(g.state) && <div className="row" style={{ marginBottom: 8 }}>
              <input type="text" value={tell[g.id] || ""} placeholder="Tell it more (read at its next step)"
                onChange={(e) => setTell({ ...tell, [g.id]: e.target.value })} />
              <button className="btn small" disabled={!(tell[g.id] || "").trim()}
                onClick={() => act(async () => { const r = await work.tellGoal(g.id, tell[g.id]); setTell({ ...tell, [g.id]: "" }); return r; }, "Added")}>Add</button>
            </div>}
            <div className="row">
              <button className="btn small" onClick={() => go("chat", g.conversation_id)}>Open its chat</button>
              {["running", "queued", "paused"].includes(g.state) && <button className="btn small ghost" onClick={() => act(() => work.stopGoal(g.id), "Stopping")}>Stop</button>}
              {["stopped", "error", "paused"].includes(g.state) && <button className="btn small ghost" onClick={() => act(() => work.resumeGoal(g.id), "Carrying on")}>Carry on</button>}
              {g.state !== "running" && <button className="btn small ghost" onClick={() => act(() => work.deleteGoal(g.id))}>Remove</button>}
            </div>
          </div>)}
        </>}

        {past.length > 0 && <>
          <h2 style={{ marginTop: 20 }}>Answered</h2>
          <ul className="plain-list">
            {past.map((i) => <li key={i.id}><b>{i.title}</b> · {i.state === "closed" ? "dismissed" : `you said "${i.answer}"`}
              {i.note && ` · ${i.note}`} · {ago(i.at)}</li>)}
          </ul>
        </>}
      </div>
    </div>
  );
}

function Question({ item, onAnswer, onDismiss }: { item: InboxItem; onAnswer: (a: string) => void; onDismiss: () => void }) {
  const [text, setText] = useState("");
  return (
    <div className="card">
      <b>{item.title}</b>
      {item.body && <p style={{ whiteSpace: "pre-wrap" }}>{item.body}</p>}
      <div className="row" style={{ flexWrap: "wrap" }}>
        {item.options.map((o) => <button key={o} className="btn small" onClick={() => onAnswer(o)}>{o}</button>)}
        <button className="btn small ghost" onClick={onDismiss}>Dismiss</button>
      </div>
      {item.kind === "question" && <div className="row" style={{ marginTop: 8 }}>
        <input type="text" value={text} onChange={(e) => setText(e.target.value)} placeholder="Or write your answer"
          onKeyDown={(e) => { if (e.key === "Enter" && text.trim()) onAnswer(text.trim()); }} />
        <button className="btn small primary" disabled={!text.trim()} onClick={() => onAnswer(text.trim())}>Send</button>
      </div>}
      <p className="hint" style={{ marginBottom: 0 }}>{ago(item.at)}</p>
    </div>
  );
}
