import { useEffect, useState } from "react";
import { SystemInfo } from "../api";
import { IconCheck } from "./icons";
import { minutes } from "../pages/Training";

/** The bar at the top while models swap: what's happening, a live timer, then how long the swap really took. */
export function SwapBanner({ sys }: { sys: SystemInfo | null }) {
  const [now, setNow] = useState(() => Date.now() / 1000);
  const act = sys?.activity;
  const last = sys?.last_swap;
  const recent = !!last && now - last.at < 8;
  useEffect(() => {
    if (!act && !recent) return;
    const t = setInterval(() => setNow(Date.now() / 1000), 250);
    return () => clearInterval(t);
  }, [act, recent]);
  const tr = sys?.training;
  if (tr && !act) {
    const pct = tr.steps ? Math.min(100, ((tr.step || 0) / tr.steps) * 100) : 0;
    return <div className="swap-banner training" role="status" onClick={() => { window.location.hash = `/training/${tr.character_id}`; }}
      title="Open LoRA training"><span className="spinner" /><span className="grow">Training {tr.name}'s look: {tr.step ? `step ${tr.step} of ${tr.steps}` : (tr.phase || "getting ready…")}{tr.eta_s != null ? `, ${minutes(tr.eta_s)} left` : ""}. Chat and pictures wait until it's done.</span>
      <div className="progress"><div style={{ width: `${pct}%` }} /></div></div>;
  }
  if (act) {
    const secs = Math.max(0, now - act.since);
    return <div className="swap-banner" role="status"><span className="spinner" /><span className="grow">{act.text}</span>
      <span className="swap-time" aria-label="seconds so far">{secs.toFixed(1)} s</span></div>;
  }
  if (last && recent) {
    const what = last.to === "chat" ? "Chat model" : last.to === "video" ? "Video model" : "Image model";
    const detail = last.steps.map((s) => `${s.text}: ${s.seconds.toFixed(1)} s`).join("\n");
    return <div className="swap-banner done" role="status" title={detail}>
      <IconCheck className="ico" /><span className="grow">{what} ready in <b>{last.seconds.toFixed(1)} s</b>
        {last.warm ? " (fast swap: kept warm in RAM)" : ""}</span></div>;
  }
  return null;
}
