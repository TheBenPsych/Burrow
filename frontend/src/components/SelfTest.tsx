import { useCallback, useEffect, useState } from "react";
import { req } from "../api";
import { ErrorNote } from "./CopyForClaude";
import { toast } from "./Toast";

type Step = { key: string; name: string; state: "waiting" | "running" | "ok" | "failed" | "skipped"; note: string; secs: number };
type State = { running: boolean; steps: Step[]; report: string; finished_at: number; parts: { key: string; name: string }[] };
const MARK: Record<string, string> = { ok: "✓", failed: "✗", skipped: "–", waiting: "·", running: "" };

/** v0.50 Settings → Updates and help: run each big part of Burrow once and copy a report for Claude. */
export function SelfTestCard() {
  const [st, setSt] = useState<State | null>(null);
  const [err, setErr] = useState("");
  const load = useCallback(() => req<State>("GET", "/api/selftest").then(setSt).catch(() => {}), []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!st?.running) return;
    const t = setInterval(load, 1000);
    return () => clearInterval(t);
  }, [st?.running, load]);
  const start = async () => {
    setErr("");
    try { setSt(await req<State>("POST", "/api/selftest/start", {})); } catch (e) { setErr((e as Error).message); }
  };
  const stop = async () => { try { setSt(await req<State>("POST", "/api/selftest/stop")); } catch { /* it ends anyway */ } };
  const copy = () => navigator.clipboard?.writeText(st?.report || "").then(() => toast("Copied. Paste it into your chat with Claude.")).catch(() => {});
  const failed = st?.steps.filter((s) => s.state === "failed").length || 0;
  const done = !!st && !st.running && st.steps.length > 0;
  return (
    <div className="card">
      <h2>Test everything</h2>
      <p className="hint" style={{ marginTop: 0 }}>Runs each big part of Burrow once on your PC: chat, pictures, read aloud, talk to type,
        meaning search, web search, the browser and the coding sandbox. One at a time, so it never overloads the graphics card.
        It takes a few minutes. Parts you haven't downloaded are skipped. Then copy the report and paste it to Claude.</p>
      {st && st.steps.length > 0 && (
        <ul className="selftest">
          {st.steps.map((s) => (
            <li key={s.key} className={s.state}>
              <span className="mark">{s.state === "running" ? <span className="spinner" /> : MARK[s.state]}</span>
              <b>{s.name}</b>
              <span className="muted">{s.note || (s.state === "waiting" ? "waiting" : s.state === "running" ? "testing…" : "")}</span>
              {s.secs > 0 && <span className="muted small">{s.secs.toFixed(0)} s</span>}
            </li>
          ))}
        </ul>
      )}
      {done && <p className={failed ? "hint" : "ok-note"}>{failed ? `${failed} part${failed > 1 ? "s" : ""} didn't work. Copy the report for Claude.` : "Everything that's set up works."}</p>}
      {err && <ErrorNote>{err}</ErrorNote>}
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        {st?.running ? <button className="btn" onClick={stop}>Stop</button>
          : <button className="btn primary" onClick={start}>{done ? "Test again" : "Test everything"}</button>}
        {done && <button className="btn" onClick={copy}>Copy the report for Claude</button>}
      </div>
    </div>
  );
}

type CheckState = {
  running: boolean; done: number; total: number; current: string; passed: number; checks: number; file: string;
  summary: string; error: string; cases: number; quick_cases: number; folder: string; finished_at: number;
};

/** v0.83.0 Settings → Updates and help: ask the loaded chat model a bank of everyday questions, unattended, and save
 * the answers to the logs folder for Claude to check. */
export function ChatCheckCard() {
  const [st, setSt] = useState<CheckState | null>(null);
  const [err, setErr] = useState("");
  const load = useCallback(() => req<CheckState>("GET", "/api/selfcheck").then(setSt).catch(() => {}), []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!st?.running) return;
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
  }, [st?.running, load]);
  const start = async (quick: boolean) => {
    setErr("");
    try { setSt(await req<CheckState>("POST", "/api/selfcheck/start", { quick })); } catch (e) { setErr((e as Error).message); }
  };
  const stop = async () => { try { setSt(await req<CheckState>("POST", "/api/selfcheck/stop")); } catch { /* it ends anyway */ } };
  const copy = () => navigator.clipboard?.writeText(st?.summary || "").then(() => toast("Copied. Paste it into your chat with Claude.")).catch(() => {});
  const finished = !!st && !st.running && st.finished_at > 0;
  return (
    <div className="card">
      <h2>Check chat answers</h2>
      <p className="hint" style={{ marginTop: 0 }}>Asks your chat model {st?.cases || "100+"} everyday questions, one after another, the way
        you would: news, prices and coupons, car and home fixes, "show me…", how-tos, sums, writing, code and follow-ups.
        It uses test chats that change nothing and are deleted afterwards. The full check takes about an hour (the quick one
        about 20 minutes), so start it and leave Burrow open. After the fixed checks, the chat model also grades each answer
        out of 5 (the AI judge). The answers are saved in your logs folder for Claude to check.</p>
      {st?.running && (
        <p><span className="spinner" /> {st.done} of {st.total} done{st.current ? ` · now: ${st.current}` : ""}
          {st.checks > 0 && <span className="muted"> · {st.passed}/{st.checks} checks passed so far</span>}</p>
      )}
      {finished && !st.error && <p className="ok-note">Done: {st.done} questions, {st.passed}/{st.checks} checks passed. Tell Claude it's finished.</p>}
      {finished && st.error && <p className="hint">{st.error} ({st.done} of {st.total} questions were saved.)</p>}
      {st?.file && <p className="hint small">Saved in {st.folder}</p>}
      {err && <ErrorNote>{err}</ErrorNote>}
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        {st?.running ? <button className="btn" onClick={stop}>Stop</button> : <>
          <button className="btn primary" onClick={() => start(false)}>Check all {st?.cases || ""} questions</button>
          <button className="btn" onClick={() => start(true)}>Quick check ({st?.quick_cases || 30})</button>
        </>}
        {finished && st.summary && <button className="btn" onClick={copy}>Copy the summary for Claude</button>}
      </div>
    </div>
  );
}

type ProjectCheckState = {
  running: boolean; done: number; total: number; current: string; passed: number; checks: number; file: string;
  summary: string; error: string; scenarios: number; folder: string; finished_at: number;
};

/** v0.91.0 Settings → Updates and help: run a few made-up projects through the coordinator and its threads, unattended,
 * and save what happened to the logs folder for Claude to check. */
export function ProjectCheckCard() {
  const [st, setSt] = useState<ProjectCheckState | null>(null);
  const [err, setErr] = useState("");
  const load = useCallback(() => req<ProjectCheckState>("GET", "/api/projectcheck").then(setSt).catch(() => {}), []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!st?.running) return;
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
  }, [st?.running, load]);
  const start = async () => {
    setErr("");
    try { setSt(await req<ProjectCheckState>("POST", "/api/projectcheck/start", {})); } catch (e) { setErr((e as Error).message); }
  };
  const stop = async () => { try { setSt(await req<ProjectCheckState>("POST", "/api/projectcheck/stop")); } catch { /* it ends anyway */ } };
  const copy = () => navigator.clipboard?.writeText(st?.summary || "").then(() => toast("Copied. Paste it into your chat with Claude.")).catch(() => {});
  const finished = !!st && !st.running && st.finished_at > 0;
  return (
    <div className="card">
      <h2>Check project chats</h2>
      <p className="hint" style={{ marginTop: 0 }}>Makes {st?.scenarios || "a few"} test projects and gives each project's coordinator a job,
        the way you would: a story in chapters, a party plan in two pieces, a quick question, a change halfway through, and
        characters handed over to a scene. The threads it starts run to the end, and their questions get answered for you.
        Nothing outside the test projects changes, no pictures are drawn, and the test projects are deleted afterwards.
        It takes about 30 to 60 minutes, so start it and leave Burrow open. The results are saved in your logs folder for Claude to check.</p>
      {st?.running && (
        <p><span className="spinner" /> {st.done} of {st.total} projects done{st.current ? ` · now: ${st.current}` : ""}
          {st.checks > 0 && <span className="muted"> · {st.passed}/{st.checks} checks passed so far</span>}</p>
      )}
      {finished && !st.error && <p className="ok-note">Done: {st.done} projects, {st.passed}/{st.checks} checks passed. Tell Claude it's finished.</p>}
      {finished && st.error && <p className="hint">{st.error} ({st.done} of {st.total} projects were saved.)</p>}
      {st?.file && <p className="hint small">Saved in {st.folder}</p>}
      {err && <ErrorNote>{err}</ErrorNote>}
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        {st?.running ? <button className="btn" onClick={stop}>Stop</button>
          : <button className="btn primary" onClick={start}>Check project chats</button>}
        {finished && st.summary && <button className="btn" onClick={copy}>Copy the summary for Claude</button>}
      </div>
    </div>
  );
}

type PictureCheckState = {
  running: boolean; done: number; total: number; current: string; passed: number; checks: number; file: string;
  summary: string; error: string; cases: number; folder: string; finished_at: number;
};

/** v1.1.0 Settings → Updates and help: draw a fixed set of test pictures and score them (same face, right scene,
 * right number of people, words), so updates can be compared. */
export function PictureCheckCard() {
  const [st, setSt] = useState<PictureCheckState | null>(null);
  const [err, setErr] = useState("");
  const load = useCallback(() => req<PictureCheckState>("GET", "/api/picturecheck").then(setSt).catch(() => {}), []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!st?.running) return;
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
  }, [st?.running, load]);
  const start = async () => {
    setErr("");
    try { setSt(await req<PictureCheckState>("POST", "/api/picturecheck/start", {})); } catch (e) { setErr((e as Error).message); }
  };
  const stop = async () => { try { setSt(await req<PictureCheckState>("POST", "/api/picturecheck/stop")); } catch { /* it ends anyway */ } };
  const copy = () => navigator.clipboard?.writeText(st?.summary || "").then(() => toast("Copied. Paste it into your chat with Claude.")).catch(() => {});
  const finished = !!st && !st.running && st.finished_at > 0;
  return (
    <div className="card">
      <h2>Check pictures</h2>
      <p className="hint" style={{ marginTop: 0 }}>Draws {st?.cases || "about 20"} test pictures with the picture model a new chat
        would use: places, one, two and three people, hands, words on signs, and your first saved character. Then it scores
        each one: does the face match, are the right number of people there, and does it show what was asked (your chat
        model looks at them, if it can see pictures). It takes about 15 to 30 minutes. The test pictures don't go into your
        gallery: they and the scores are saved in your logs folder for Claude to check.</p>
      {st?.running && (
        <p><span className="spinner" /> {st.done} of {st.total} drawn{st.current ? ` · now: ${st.current}` : ""}
          {st.checks > 0 && <span className="muted"> · {st.passed}/{st.checks} checks passed so far</span>}</p>
      )}
      {finished && !st.error && <p className="ok-note">Done: {st.total} pictures, {st.passed}/{st.checks} checks passed. Tell Claude it's finished.</p>}
      {finished && st.error && <p className="hint">{st.error} ({st.done} of {st.total} pictures were drawn.)</p>}
      {st?.file && <p className="hint small">Saved in {st.folder}</p>}
      {err && <ErrorNote>{err}</ErrorNote>}
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        {st?.running ? <button className="btn" onClick={stop}>Stop</button>
          : <button className="btn primary" onClick={start}>Check pictures</button>}
        {finished && st.summary && <button className="btn" onClick={copy}>Copy the summary for Claude</button>}
      </div>
    </div>
  );
}
