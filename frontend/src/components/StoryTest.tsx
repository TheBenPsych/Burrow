import { useEffect, useState } from "react";
import { api, InstalledModel, req } from "../api";
import { ErrorNote } from "./CopyForClaude";

type Pair = { idea: string; versions: string[]; pick: number | "same" | null; who?: ("alone" | "split")[] };
type View = { running: boolean; step: string; error: string; done: number; total: number; pairs: Pair[];
  planner: string; writer: string; score: { split: number; alone: number; same: number } };
const WHO = { alone: "One model alone", split: "Planner + writer" };

/** v1.1.3 (batch 27, 10) Settings → Updates and help: does a second model write better from your model's plan? */
export function StoryTestCard() {
  const [v, setV] = useState<View | null>(null);
  const [models, setModels] = useState<InstalledModel[]>([]);
  const [writer, setWriter] = useState("");
  const [err, setErr] = useState("");
  const load = () => req<View>("GET", "/api/storytest").then(setV).catch((e) => setErr((e as Error).message));
  useEffect(() => { load(); api.models().then(setModels).catch(() => {}); }, []);
  useEffect(() => {
    if (!v?.running) return;
    const t = window.setInterval(load, 3000);
    return () => window.clearInterval(t);
  }, [v?.running]);
  const choose = (index: number, choice: number | "same") =>
    req<View>("POST", "/api/storytest/pick", { index, choice }).then(setV).catch((e) => setErr((e as Error).message));
  if (!v) return err ? <ErrorNote>{err}</ErrorNote> : <span className="spinner" />;
  const others = models.filter((m) => !m.loaded && !m.unsupported);
  const allPicked = v.pairs.length > 0 && v.pairs.every((p) => p.pick !== null);
  return (
    <div>
      <h3 style={{ margin: "0 0 4px" }}>Story writer blind test</h3>
      <p className="hint">A test only (story work is paused, so nothing changes). Your chat model writes three short
        chapters on its own, and also plans them; then a second model writes the same chapters from those plans. You
        see both versions without knowing which is which, and pick the better one. Takes about 10 to 20 minutes and two
        model swaps.</p>
      {v.running ? <div><div className="hint">{v.step}</div>
        <div className="progress" style={{ marginTop: 6 }}><div style={{ width: `${v.total ? (v.done / v.total) * 100 : 3}%` }} /></div>
        <button className="btn small" style={{ marginTop: 6 }} onClick={() => req<View>("POST", "/api/storytest/stop").then(setV)}>Stop</button></div>
        : <div className="row wrap" style={{ gap: 8 }}>
          <select value={writer} onChange={(e) => setWriter(e.target.value)}>
            <option value="">Writer model…</option>
            {others.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
          </select>
          <button className="btn primary" disabled={!writer} onClick={() => { setErr("");
            req<View>("POST", "/api/storytest/start", { writer }).then(setV).catch((e) => setErr((e as Error).message)); }}>
            {v.pairs.length ? "Run a new test" : "Start the test"}</button>
        </div>}
      {!v.running && !others.length && <p className="hint">Download a second chat model to use as the writer, such as
        Gemma 4 31B Uncensored from Models.</p>}
      {v.error && <ErrorNote>{v.error}</ErrorNote>}
      {v.pairs.map((p, i) => (
        <div key={i} className="card" style={{ marginTop: 12 }}>
          <b>{i + 1}. {p.idea}</b>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12, marginTop: 8 }}>
            {p.versions.map((t, k) => (
              <div key={k}>
                <div className="lbl">Version {k + 1}{p.who ? ` · ${WHO[p.who[k]]}` : ""}{p.pick === k ? " ✓" : ""}</div>
                <div style={{ whiteSpace: "pre-wrap", maxHeight: 320, overflow: "auto", fontSize: 14 }}>{t}</div>
              </div>))}
          </div>
          {p.pick === null && <div className="row" style={{ gap: 8, marginTop: 8 }}>
            <button className="btn small" onClick={() => choose(i, 0)}>Version 1 is better</button>
            <button className="btn small" onClick={() => choose(i, 1)}>Version 2 is better</button>
            <button className="btn ghost small" onClick={() => choose(i, "same")}>About the same</button>
          </div>}
        </div>))}
      {allPicked && <p style={{ marginTop: 10 }}><b>Result:</b> planner + writer {v.score.split}, {v.planner} alone {v.score.alone},
        about the same {v.score.same}. Saved in your logs folder as storytest-latest.md.</p>}
      {err && <ErrorNote>{err}</ErrorNote>}
    </div>
  );
}
