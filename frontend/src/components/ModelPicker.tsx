import { useEffect, useState } from "react";
import { ApiError, InstalledModel, LoadPlan, SystemInfo, api, fmtGB } from "../api";
import { sortModels } from "../pages/Models";
import { ProblemDetails } from "./ChatKit";

const CTX_CHOICES = [4096, 8192, 16384, 32768, 65536, 131072];

export function ModelPicker({ sys, refresh, onGoModels }: {
  sys: SystemInfo | null; refresh: () => void; onGoModels: () => void;
}) {
  const [models, setModels] = useState<InstalledModel[] | null>(null);
  const [pick, setPick] = useState("");
  const [ctx, setCtx] = useState(8192);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<{ msg: string; log?: string; plan?: LoadPlan } | null>(null);
  const llm = sys?.llm;

  useEffect(() => {
    api.models().then((m) => {
      setModels(sortModels(m));
      setPick((p) => p || llm?.model_id || m[0]?.id || "");
    }).catch(() => setModels([]));
    api.settings().then((s) => setCtx((c) => (llm?.ctx || s.default_ctx || c))).catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (llm?.model_id) setPick(llm.model_id);
    if (llm?.ctx) setCtx(llm.ctx);
  }, [llm?.model_id, llm?.ctx]);

  const load = async (c = ctx, layers?: number | null) => {
    if (!pick) return;
    setBusy(true); setProblem(null);
    try {
      await api.load(pick, c, layers);
      setCtx(c);
    } catch (e) {
      const err = e as ApiError;
      if (err.code === "superseded") return; // you picked something else (or unloaded) while it was loading
      setProblem({ msg: err.message, log: err.details?.log, plan: err.code === "too_big" ? err.details : undefined });
    } finally {
      setBusy(false); refresh();
    }
  };
  const unload = async () => { setBusy(true); try { await api.unload(); } finally { setBusy(false); refresh(); } };

  if (models && models.length === 0) {
    return <button className="btn primary" onClick={onGoModels}>Download a chat model</button>;
  }
  const loadedHere = llm?.model_id === pick && llm?.state === "ready" && llm.ctx === ctx;
  const loading = busy || llm?.state === "loading";
  return (
    <div className="stack" style={{ gap: 6, alignItems: "flex-end" }}>
      <div className="picker">
        <select aria-label="Chat model" value={pick} onChange={(e) => setPick(e.target.value)} disabled={loading}>
          {(models || []).map((m) => <option key={m.id} value={m.id}>{m.meta?.favorite ? "★ " : ""}{m.name}{m.meta?.speed ? ` · ${m.meta.speed.tok_s} tok/s` : ""}</option>)}
        </select>
        <select aria-label="Context size" value={ctx} onChange={(e) => setCtx(+e.target.value)} disabled={loading}
          title="How much of the conversation the model can remember at once. Bigger uses more VRAM.">
          {[...new Set([...CTX_CHOICES, llm?.ctx || 0])].filter(Boolean).sort((a, b) => a - b).map((c) => <option key={c} value={c}>{c / 1024}k memory</option>)}
        </select>
        {loading ? <span className="btn" aria-busy><span className="spinner" /> Loading…</span>
          : loadedHere ? <>
            <span className="badge fits" title={llm?.load_seconds ? `Loaded in ${llm.load_seconds} seconds` : undefined}><span className="dot" />Ready{llm?.load_seconds ? ` · ${llm.load_seconds}s` : ""}</span>
            <button className="btn small ghost" onClick={unload} title="Free up your GPU">Unload</button>
          </> : <button className="btn primary" onClick={() => load()}>Load</button>}
      </div>
      {loadedHere && llm?.fit_note && <span className="hint" style={{ maxWidth: 560, textAlign: "right" }}>{llm.fit_note}</span>}
      {problem && (
        <div className={"notice model-problem-inline " + (problem.plan ? "warn" : "bad")} style={{ maxWidth: 560 }}>
          <div className="mp-msg">{problem.msg}</div>
          {problem.log && <ProblemDetails text={problem.log} />}
          {!problem.plan && <button className="btn small ghost" style={{ marginTop: 8 }} onClick={() => setProblem(null)}>Dismiss</button>}
          {problem.plan && (
            <div className="row wrap" style={{ marginTop: 10 }}>
              {problem.plan.suggested_ctx && (
                <button className="btn small" onClick={() => load(problem.plan!.suggested_ctx!)}>
                  Use {problem.plan.suggested_ctx / 1024}k memory instead
                </button>
              )}
              {problem.plan.partial_layers != null && problem.plan.partial_layers > 0 && (
                <button className="btn small" onClick={() => load(ctx, problem.plan!.partial_layers)}
                  title={`Borrows normal RAM for the part that doesn't fit (about ${fmtGB(problem.plan.ram_needed_mb || 0)}). Works, but replies are much slower.`}>
                  Load partly on CPU (slower)
                </button>
              )}
              {problem.plan.ram_short && <div className="muted" style={{ width: "100%" }}>Borrowing normal RAM isn't offered: your PC doesn't have enough free RAM right now, and it could freeze.</div>}
              <button className="btn small ghost" onClick={() => setProblem(null)}>Dismiss</button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
