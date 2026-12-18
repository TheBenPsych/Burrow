import { useEffect, useState } from "react";
import { api, EditorStatus, KitJob, thumbUrl } from "../api";
import { ErrorNote } from "./CopyForClaude";

type Pair = { prompt: string; anima?: string; anima_s?: number; current?: string; current_job?: string; current_error?: string };
export type AnimaStatus = EditorStatus & { current: string;
  results: { pairs?: Pair[]; current_name?: string; decision?: "kept" | "removed"; at?: number } };

/** v1.1.4 (batch 27, 11) Settings → Pictures: try Anima Turbo next to the anime model you use now. */
export function AnimaTrialCard() {
  const [st, setSt] = useState<AnimaStatus | null>(null);
  const [job, setJob] = useState<KitJob | null>(null);
  const [err, setErr] = useState("");
  const load = () => api.anima().then(setSt).catch((e) => setErr((e as Error).message));
  useEffect(() => { load(); }, []);
  const live = !!job && ["queued", "preparing", "running"].includes(job.state);
  const waiting = (st?.results.pairs || []).some((p) => p.current_job && !p.current && !p.current_error);
  useEffect(() => {
    if (!st?.downloading && !live && !waiting) return;
    const t = window.setInterval(async () => {
      if (live) {
        const j = (await api.animaJobs().catch(() => [] as KitJob[])).find((x) => x.id === job!.id);
        if (j) { setJob(j); if (j.state === "error") setErr(j.error); }
      }
      load();
    }, 3000);
    return () => window.clearInterval(t);
  }, [st?.downloading, live, waiting]);
  if (!st) return err ? <ErrorNote>{err}</ErrorNote> : <span className="spinner" />;
  const gb = (mb: number) => `${(mb / 1024).toFixed(1)} GB`;
  const pairs = st.results.pairs || [];
  return (
    <div>
      <h3 style={{ margin: "0 0 4px" }}>Try Anima Turbo</h3>
      <p className="hint">A small, fast anime model (2B) that understands both tags and sentences. Burrow draws six test
        pictures with it and the same six with {st.current ? <b>{st.current}</b> : "your anime model"}, side by side, so you
        can choose. Nothing changes until you decide.</p>
      {st.results.decision === "removed" ? <p className="hint">You removed Anima Turbo. Press Get it to try again.</p> : null}
      {!st.ready ? <>
        <p>One-time download of about <b>{gb(st.missing_mb)}</b>. {st.licence}</p>
        {st.downloading ? <div className="row muted"><span className="spinner" /> Downloading… it keeps going if you leave.</div>
          : <button className="btn primary" onClick={() => api.installAnima().then(setSt).catch((e) => setErr((e as Error).message))}>Get it ({gb(st.missing_mb)})</button>}
      </> : live ? <div><div className="hint">{job!.status}</div>
          <div className="progress" style={{ marginTop: 6 }}><div style={{ width: `${job!.steps ? (job!.step / job!.steps) * 100 : 3}%` }} /></div></div>
        : <button className="btn primary" onClick={() => { setErr(""); api.startAnima().then(setJob).catch((e) => setErr((e as Error).message)); }}>
          {pairs.length ? "Run the test again" : "Run the side-by-side test"}</button>}
      {pairs.length > 0 && <>
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8, marginTop: 12 }}>
          <b>Anima Turbo</b><b>{st.results.current_name || st.current || "Your model"}</b>
          {pairs.map((p, i) => [
            <figure key={`a${i}`} style={{ margin: 0 }}>{p.anima ? <img src={thumbUrl(p.anima)} alt="" style={{ width: "100%", borderRadius: 8 }} /> : null}
              <figcaption className="hint">{p.prompt}{p.anima_s ? ` · ${p.anima_s} s` : ""}</figcaption></figure>,
            <figure key={`c${i}`} style={{ margin: 0 }}>{p.current ? <img src={thumbUrl(p.current)} alt="" style={{ width: "100%", borderRadius: 8 }} />
              : p.current_error ? <span className="hint">{p.current_error}</span> : <span className="spinner" />}</figure>,
          ])}
        </div>
        {st.ready && !st.results.decision && <div className="row" style={{ gap: 8, marginTop: 10 }}>
          <button className="btn" onClick={() => api.keepAnima().then(setSt)}>Keep Anima Turbo</button>
          <button className="btn ghost" onClick={() => api.removeAnima().then(setSt)}>Remove it (frees {gb(st.size_mb)})</button>
        </div>}
        {st.results.decision === "kept" && <p className="hint">Kept. Pick Anima Turbo as a chat's picture model when you want it.</p>}
      </>}
      {err && <ErrorNote>{err}</ErrorNote>}
    </div>
  );
}
