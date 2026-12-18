import { useCallback, useEffect, useMemo, useState } from "react";
import { InstalledModel, api, req } from "../api";
import { ErrorNote } from "./CopyForClaude";
import { Markdown } from "./Markdown";
import { toast } from "./Toast";

type Check = { ok: boolean; why: string };
type TestItem = { code: string; want: string; got?: string; ok?: boolean };
type CaseResult = {
  id: string; suite: string; title: string; reply: string; error: string; secs: number; first_s: number; tps: number;
  prompt_tps: number; tokens: number; finish?: string; score: number | null; ok: boolean; thinking_chars?: number;
  checks?: Record<string, Check>; grade?: { graded: boolean; passed: number; total: number; tests: TestItem[]; note: string };
};
type Totals = {
  score: number | null; by_suite: Record<string, number>; tps: number; prompt_tps: number; first_s: number; secs: number;
  tokens: number; code_tests: number; code_tests_total: number; code_solved: number; code_graded: number; code_cases: number;
  errors: number; cut_off: number;
};
type ModelRun = {
  id: string; name: string; cases: CaseResult[]; totals?: Totals; skipped?: string; load_s?: number | null;
  already_loaded?: boolean; ctx?: number; vram_used_mb?: number; vram_total_mb?: number; vram_peak_mb?: number;
  ram_used_mb?: number; ram_total_mb?: number; speed_up?: string;
};
type Run = { name: string; started_at: number; finished_at: number; suites: string[]; think: boolean; ctx: number;
  graded: boolean; grade_note: string; models: ModelRun[]; summary: string; stopped?: boolean };
type Suite = { id: string; title: string; about: string; count: number; default: boolean };
type State = { running: boolean; step: string; model: string; model_n: number; models_total: number; done: number;
  total: number; error: string; run: string; suites: Suite[]; live: Run | null; folder: string; finished_at: number };
type RunInfo = { name: string; started_at: number; models: string[]; suites: string[]; stopped: boolean };
type BankCase = { id: string; suite: string; title: string; say: string; level: string; tests: number };

const gb = (mb?: number) => (mb ? `${(mb / 1024).toFixed(1)} GB` : "–");
const when = (t: number) => new Date(t * 1000).toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
const SUITE_MIN: Record<string, number> = { coding: 0.5, reasoning: 0.25, instructions: 0.15, writing: 0.3, everyday: 0.7 };

/** v0.84.0 Compare models → Test models: the same ready-made prompts to several models, one at a time, with the
 * numbers side by side. Coding answers are run against hidden tests in the sandbox. */
export function ModelTest() {
  const [models, setModels] = useState<InstalledModel[]>([]);
  const [picked, setPicked] = useState<string[]>([]);
  const [suites, setSuites] = useState<string[]>([]);
  const [think, setThink] = useState(false);
  const [ctx, setCtx] = useState(8192);
  const [st, setSt] = useState<State | null>(null);
  const [runs, setRuns] = useState<RunInfo[]>([]);
  const [shown, setShown] = useState<Run | null>(null);
  const [bank, setBank] = useState<BankCase[]>([]);
  const [err, setErr] = useState("");

  const loadRuns = useCallback(() => req<{ runs: RunInfo[] }>("GET", "/api/modeltest/runs").then((r) => {
    setRuns(r.runs); return r.runs;
  }).catch(() => [] as RunInfo[]), []);
  const openRun = useCallback((name: string) => req<Run>("GET", `/api/modeltest/runs/${name}`).then(setShown).catch(() => {}), []);
  const load = useCallback(() => req<State>("GET", "/api/modeltest").then((s) => {
    setSt(s);
    if (s.live) setShown(s.live);
    return s;
  }).catch(() => null), []);

  useEffect(() => {
    api.models().then((ms) => {
      setModels(ms);
      setPicked(ms.filter((m) => m.fit !== "too_big").slice(0, 3).map((m) => m.id));
    }).catch((e) => setErr(e.message));
    req<{ cases: BankCase[] }>("GET", "/api/modeltest/bank").then((r) => setBank(r.cases)).catch(() => {});
    load().then((s) => {
      if (s) setSuites(s.suites.filter((x) => x.default).map((x) => x.id));
      if (!s?.live) loadRuns().then((r) => { if (r[0]) openRun(r[0].name); });
      else loadRuns();
    });
  }, [load, loadRuns, openRun]);

  useEffect(() => {
    if (!st?.running) return;
    const t = setInterval(() => load().then((s) => {
      if (s && !s.running) { loadRuns(); openRun(s.run); }
    }), 2500);
    return () => clearInterval(t);
  }, [st?.running, load, loadRuns, openRun]);

  const start = async () => {
    setErr("");
    try {
      const s = await req<State>("POST", "/api/modeltest/start", { models: picked, suites, think, ctx });
      setSt(s); if (s.live) setShown(s.live);
    } catch (e) { setErr((e as Error).message); }
  };
  const stop = async () => { try { setSt(await req<State>("POST", "/api/modeltest/stop")); loadRuns(); } catch { /* it ends anyway */ } };
  const remove = async (name: string) => {
    try {
      const r = await req<{ runs: RunInfo[] }>("DELETE", `/api/modeltest/runs/${name}`);
      setRuns(r.runs); setShown(null); if (r.runs[0]) openRun(r.runs[0].name);
    } catch (e) { setErr((e as Error).message); }
  };
  const toggle = (list: string[], id: string, on: boolean) => (on ? [...list, id] : list.filter((x) => x !== id));
  const count = (id: string) => st?.suites.find((s) => s.id === id)?.count || 0;
  const minutes = Math.max(1, Math.round(picked.length * (1 + suites.reduce((a, s) => a + count(s) * (SUITE_MIN[s] || 0.3) * (think ? 2 : 1), 0))));
  const running = !!st?.running;
  const canStart = !running && picked.length > 0 && suites.length > 0;

  return (
    <>
      <p className="muted" style={{ marginTop: 0 }}>Give several models the same ready-made tests and see who does best. Burrow loads them
        one at a time (each gets the whole graphics card, and a model that doesn't fit is skipped), measures speed and memory,
        and runs the code each model writes against hidden tests. Afterwards your chat model is put back.</p>
      {models.length < 1 && <div className="notice">Install a chat model first (Models → Get chat models).</div>}
      <BestPicks key={st?.finished_at || 0} />
      <div className="card">
        <h2 style={{ marginTop: 0 }}>Models to test</h2>
        <div className="mt-picks">
          {models.map((m) => (
            <label key={m.id} className={"toggle" + (m.fit === "too_big" ? " faint" : "")} title={m.fit_text}>
              <input type="checkbox" disabled={running || (!picked.includes(m.id) && picked.length >= 8)} checked={picked.includes(m.id)}
                onChange={(e) => setPicked(toggle(picked, m.id, e.target.checked))} />
              {" "}{m.name}{m.loaded ? " (loaded)" : ""}{m.fit === "too_big" ? " (may not fit)" : ""}
            </label>
          ))}
        </div>
        <h2>Tests</h2>
        <div className="mt-picks">
          {(st?.suites || []).map((s) => (
            <label key={s.id} className="toggle" title={s.about}>
              <input type="checkbox" disabled={running} checked={suites.includes(s.id)} onChange={(e) => setSuites(toggle(suites, s.id, e.target.checked))} />
              {" "}<b>{s.title}</b> <span className="faint small">({s.count}) {s.about}</span>
            </label>
          ))}
        </div>
        <div className="row wrap" style={{ gap: 14, marginTop: 12 }}>
          <label className="toggle" title="Thinking models think before they answer: often smarter, always slower.">
            <input type="checkbox" checked={think} disabled={running} onChange={(e) => setThink(e.target.checked)} /> Let models think first</label>
          <label className="field" style={{ margin: 0 }}><span>Context</span>
            <select value={ctx} disabled={running} onChange={(e) => setCtx(Number(e.target.value))}>
              {[4096, 8192, 16384, 32768].map((n) => <option key={n} value={n}>{n / 1024}K{n === 8192 ? " (fair default)" : ""}</option>)}
            </select></label>
          <span className="grow" />
          {running ? <button className="btn" onClick={stop}>Stop</button>
            : <button className="btn primary" disabled={!canStart} onClick={start}>Start the test (about {minutes} min)</button>}
        </div>
      </div>
      {err && <ErrorNote>{err}</ErrorNote>}
      {running && st && (
        <div className="card">
          <div className="row" style={{ gap: 8 }}><span className="spinner" />
            <span>Model {st.model_n} of {st.models_total}{st.model ? `: ${st.model}` : ""} · {st.done} of {st.total} tests done</span></div>
          {st.step && <div className="muted small" style={{ marginTop: 6 }}>{st.step}</div>}
          <div className="progress" style={{ marginTop: 10 }}><div style={{ width: `${st.total ? Math.round((100 * st.done) / st.total) : 0}%` }} /></div>
          <p className="hint small" style={{ marginBottom: 0 }}>You can leave this page; the test keeps going. Chatting while it runs makes the numbers less fair.</p>
        </div>
      )}
      {!running && st?.error && st.finished_at > 0 && <p className="hint">{st.error} What finished so far is saved below.</p>}
      {runs.length > 0 && (
        <div className="row wrap" style={{ gap: 8, margin: "14px 0 6px" }}>
          <label className="field" style={{ margin: 0 }}><span>Results</span>
            <select value={shown?.name || ""} onChange={(e) => openRun(e.target.value)}>
              {runs.map((r) => <option key={r.name} value={r.name}>{when(r.started_at)} · {r.models.join(", ")}{r.stopped ? " (stopped)" : ""}</option>)}
            </select></label>
          {shown && !running && <>
            <button className="btn small" onClick={() => navigator.clipboard?.writeText(shown.summary || "").then(() => toast("Copied. Paste it into your chat with Claude.")).catch(() => {})}>Copy summary</button>
            <button className="btn small ghost" onClick={() => remove(shown.name)}>Delete</button>
          </>}
        </div>
      )}
      {shown && <Results run={shown} bank={bank} />}
    </>
  );
}

type Row = { label: string; tip: string; val: (m: ModelRun) => number | null | undefined; show: (m: ModelRun) => string; best?: "high" | "low" };

function Results({ run, bank }: { run: Run; bank: BankCase[] }) {
  const ms = run.models;
  const t = (m: ModelRun) => m.totals;
  const rows: Row[] = useMemo(() => {
    const out: Row[] = [
      { label: "Overall score", tip: "Share of all checks passed, every test counts the same", val: (m) => t(m)?.score, show: (m) => (t(m)?.score ?? null) === null ? "–" : `${t(m)!.score}%`, best: "high" },
    ];
    const names: Record<string, string> = { coding: "Coding", reasoning: "Reasoning", instructions: "Following instructions", writing: "Writing", everyday: "Everyday (real chat)" };
    for (const s of run.suites) out.push({ label: names[s] || s, tip: "", val: (m) => t(m)?.by_suite?.[s], show: (m) => t(m)?.by_suite?.[s] !== undefined ? `${t(m)!.by_suite[s]}%` : "–", best: "high" });
    if (run.suites.includes("coding")) out.push({ label: "Coding tests passed", tip: "Hidden tests the code passed when Burrow ran it", val: (m) => t(m)?.code_tests, show: (m) => run.graded ? `${t(m)?.code_tests ?? 0} / ${t(m)?.code_tests_total ?? 0} (${t(m)?.code_solved ?? 0} fully solved)` : "not graded", best: "high" });
    out.push(
      { label: "Writing speed", tip: "Tokens a second while writing the answer (a token is about ¾ of a word)", val: (m) => t(m)?.tps, show: (m) => t(m)?.tps ? `${t(m)!.tps} tokens/s` : "–", best: "high" },
      { label: "Time to first word", tip: "Average wait before the answer starts", val: (m) => t(m)?.first_s, show: (m) => t(m)?.first_s ? `${t(m)!.first_s} s` : "–", best: "low" },
      { label: "Reading speed", tip: "Tokens a second while reading your message", val: (m) => t(m)?.prompt_tps, show: (m) => t(m)?.prompt_tps ? `${t(m)!.prompt_tps} tokens/s` : "–", best: "high" },
      { label: "Load time", tip: "Seconds to get the model ready", val: (m) => m.load_s, show: (m) => (m.load_s ? `${m.load_s} s` : m.already_loaded ? "was loaded" : "–"), best: "low" },
      { label: "Graphics card memory", tip: "Card memory in use with the model loaded (highest seen)", val: (m) => m.vram_peak_mb || m.vram_used_mb, show: (m) => `${gb(m.vram_peak_mb || m.vram_used_mb)}${m.vram_total_mb ? ` of ${gb(m.vram_total_mb)}` : ""}`, best: "low" },
      { label: "PC memory in use", tip: "All RAM in use on the PC with the model loaded", val: (m) => m.ram_used_mb, show: (m) => `${gb(m.ram_used_mb)}${m.ram_total_mb ? ` of ${gb(m.ram_total_mb)}` : ""}`, best: "low" },
      { label: "Context", tip: "How much text the model could hold", val: () => null, show: (m) => (m.ctx ? `${Math.round(m.ctx / 1024)}K` : "–") },
      { label: "Total time", tip: "All its answers together", val: (m) => t(m)?.secs, show: (m) => (t(m)?.secs ? `${Math.round(t(m)!.secs)} s` : "–"), best: "low" },
      { label: "Cut off or failed", tip: "Answers that hit the length limit or errored", val: (m) => (t(m) ? t(m)!.cut_off + t(m)!.errors : null), show: (m) => `${(t(m)?.cut_off ?? 0) + (t(m)?.errors ?? 0)}`, best: "low" },
    );
    return out;
  }, [run]);
  const bestOf = (r: Row) => {
    if (!r.best || ms.length < 2) return null;
    const vals = ms.filter((m) => !m.skipped).map((m) => r.val(m)).filter((v): v is number => typeof v === "number" && v > 0);
    if (vals.length < 2 || vals.every((v) => v === vals[0])) return null;
    return r.best === "high" ? Math.max(...vals) : Math.min(...vals);
  };
  const ids = Array.from(new Set(ms.flatMap((m) => m.cases.map((c) => c.id))));
  const [open, setOpen] = useState<string>("");
  return (
    <>
      {run.suites.includes("coding") && !run.graded && <div className="notice warn">The coding answers weren't graded because the sandbox isn't
        set up yet. Open the Code page and press Set up once, then run the test again.</div>}
      <div className="card mt-table-wrap">
        <table className="mt-table">
          <thead><tr><th />{ms.map((m) => <th key={m.id}>{m.name}</th>)}</tr></thead>
          <tbody>
            {ms.some((m) => m.skipped) && <tr><td>Skipped</td>{ms.map((m) => <td key={m.id} className="small">{m.skipped || ""}</td>)}</tr>}
            {rows.map((r) => {
              const best = bestOf(r);
              return (
                <tr key={r.label}><td title={r.tip}>{r.label}</td>
                  {ms.map((m) => <td key={m.id} className={best !== null && r.val(m) === best ? "mt-best" : ""}>{m.skipped ? "–" : r.show(m)}</td>)}</tr>
              );
            })}
          </tbody>
        </table>
        <p className="hint small" style={{ marginBottom: 0 }}>Green = best in that row. Thinking was {run.think ? "on" : "off"}; context {Math.round(run.ctx / 1024)}K.</p>
      </div>
      <h2 style={{ marginTop: 18 }}>Each test</h2>
      <div className="list">
        {ids.map((id) => {
          const any = ms.flatMap((m) => m.cases).find((c) => c.id === id)!;
          const q = bank.find((b) => b.id === id);
          return (
            <div key={id} className="card mt-case">
              <button className="mt-case-head" onClick={() => setOpen(open === id ? "" : id)}>
                <span className="grow"><b>{any.title}</b> <span className="faint small">{any.suite}{q?.level ? ` · ${q.level}` : ""}</span></span>
                {ms.map((m) => {
                  const c = m.cases.find((x) => x.id === id);
                  return <span key={m.id} className={"mt-dot " + (!c || c.score === null ? "" : c.ok ? "ok" : c.score > 0 ? "part" : "bad")} title={`${m.name}: ${caseLabel(c)}`}>{caseLabel(c)}</span>;
                })}
              </button>
              {open === id && (
                <>
                  {q && <details><summary className="small muted">The prompt</summary><pre className="mt-prompt">{q.say}</pre></details>}
                  <div className="compare-grid">
                    {ms.map((m) => {
                      const c = m.cases.find((x) => x.id === id);
                      return (
                        <div key={m.id} className="card compare-col">
                          <div className="row" style={{ justifyContent: "space-between" }}><strong>{m.name}</strong>
                            {c && <span className="faint small">{c.tps ? `${c.tps} tok/s · ` : ""}{c.secs}s</span>}</div>
                          {!c ? <span className="faint small">Not run</span> : <>
                            {c.grade && <div className="small">
                              <b>{c.grade.graded ? `${c.grade.passed} of ${c.grade.total} tests passed` : "Not graded"}</b>
                              {c.grade.note && <div className="muted">{c.grade.note}</div>}
                              {c.grade.tests.filter((x) => !x.ok).slice(0, 4).map((x, i) => (
                                <div key={i} className="mt-fail"><code>{x.code.split("\n").pop()}</code> gave <code>{x.got}</code>, wanted <code>{x.want}</code></div>))}
                            </div>}
                            {c.checks && <div className="small">{Object.entries(c.checks).filter(([, v]) => !v.ok).map(([k, v]) => <div key={k} className="mt-fail">✗ {k.replace(/^(mention|avoid):.*/, "$1")}: {v.why}</div>)}
                              {Object.values(c.checks).every((v) => v.ok) && <span className="ok-note">All checks passed</span>}</div>}
                            {c.error && <div className="small mt-fail">{c.error}</div>}
                            {c.finish === "length" && <div className="small muted">Hit the length limit.</div>}
                            <div className="compare-text mt-reply"><Markdown text={c.reply || "(no answer)"} /></div>
                          </>}
                        </div>
                      );
                    })}
                  </div>
                </>
              )}
            </div>
          );
        })}
      </div>
    </>
  );
}

function caseLabel(c?: CaseResult): string {
  if (!c) return "–";
  if (c.grade) return c.grade.graded ? `${c.grade.passed}/${c.grade.total}` : "?";
  if (c.score === null) return "?";
  return c.ok ? "✓" : `${Math.round(c.score * 100)}%`;
}

type Pick = { id: string; name: string; score: number; why: string; tested: number };
const JOBS: [string, string, string][] = [["coding", "Coding and building", "switches to it for code, pages and apps"],
  ["writing", "Long writing", "used when a chat starts with a story, essay or letter"],
  ["quick", "Quick questions", "the fastest one with a good grade (shown here only)"]];

/** v0.94.0 the best model for each job, from these tests. Burrow uses them by itself (Settings → Building). */
function BestPicks() {
  const [d, setD] = useState<{ on: boolean; picks: Record<string, Pick> } | null>(null);
  useEffect(() => { req<{ on: boolean; picks: Record<string, Pick> }>("GET", "/api/best-models").then(setD).catch(() => {}); }, []);
  if (!d || !Object.keys(d.picks).length) return null;
  const set = (on: boolean) => api.saveSettings({ best_model_auto: on }).then(() => setD({ ...d, on })).catch(() => {});
  return (
    <div className="card">
      <h2 style={{ marginTop: 0 }}>Best for each job, from your tests</h2>
      <ul className="plain-list">{JOBS.filter(([k]) => d.picks[k]).map(([k, label, how]) => (
        <li key={k}><b>{label}:</b> {d.picks[k].name} <span className="hint">({d.picks[k].why}; {how})</span></li>))}</ul>
      {Object.values(d.picks).some((p) => p.tested < 2) && <p className="hint">Test at least two models to let Burrow choose between them.</p>}
      <label className="toggle">
        <input type="checkbox" checked={d.on} onChange={(e) => set(e.target.checked)} />
        Use these picks by myself (a model you pick in Settings → Building always wins)</label>
    </div>
  );
}
