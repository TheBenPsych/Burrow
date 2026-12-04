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
