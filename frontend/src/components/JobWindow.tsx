import { useEffect, useState } from "react";
import { req } from "../api";

type Job = { kind: string; id: string; label: string; status: string; pct: number | null; eta_s?: number | null;
  page: string; page_id?: string; cancel?: string };

const KIND: Record<string, string> = { picture: "Picture", clip: "Clip", training: "Training", goal: "Goal", music: "Song" };
const KEY = "burrow.jobwindow.open";

/** v0.59.0 mini job window: what's running, from any page, small in the corner. Hidden when nothing runs. */
export function JobWindow({ go }: { go: (page: string, id?: string) => void }) {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [open, setOpen] = useState(() => { try { return localStorage.getItem(KEY) !== "0"; } catch { return true; } });
  useEffect(() => {
    let stop = false;
    let t: number | undefined;
    const tick = async () => {
      try { const r = await req<{ jobs: Job[] }>("GET", "/api/jobs/now"); if (!stop) setJobs(r.jobs); } catch { /* ignore */ }
      if (!stop) t = window.setTimeout(tick, document.hidden ? 10000 : 3000);
    };
    tick();
    return () => { stop = true; window.clearTimeout(t); };
  }, []);
  if (!jobs.length) return null;
  const flip = () => { const v = !open; setOpen(v); try { localStorage.setItem(KEY, v ? "1" : "0"); } catch { /* ignore */ } };
  return (
    <div className="job-window" role="status" aria-live="polite">
      <div className="jw-head" onClick={flip}><span className="spinner" /><b className="grow">{jobs.length} job{jobs.length > 1 ? "s" : ""} running</b>
        <span className="hint">{open ? "Hide" : "Show"}</span></div>
      {open && jobs.slice(0, 6).map((j) => (
        <div key={j.kind + j.id} className="jw-row">
          <div className="row" style={{ gap: 6 }}>
            <button className="linkish grow" style={{ textAlign: "left" }} onClick={() => go(j.page, j.page_id)}>
              <b>{KIND[j.kind] || j.kind}</b> · {j.label}</button>
            {j.cancel && <button className="linkish" onClick={() => req("POST", j.cancel!, {}).catch(() => {})}>Cancel</button>}
          </div>
          <span className="hint">{j.status}{j.eta_s ? ` · about ${j.eta_s < 90 ? `${Math.round(j.eta_s)} s` : `${Math.round(j.eta_s / 60)} min`} left` : ""}</span>
          {j.pct != null && <div className="jw-bar"><div style={{ width: `${j.pct}%` }} /></div>}
        </div>))}
    </div>
  );
}
