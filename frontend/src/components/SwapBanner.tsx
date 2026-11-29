import { useEffect, useState } from "react";
import { SystemInfo } from "../api";
import { IconCheck } from "./icons";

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
  if (act) {
    const secs = Math.max(0, now - act.since);
    return <div className="swap-banner" role="status"><span className="spinner" /><span className="grow">{act.text}</span>
      <span className="swap-time" aria-label="seconds so far">{secs.toFixed(1)} s</span></div>;
  }
  if (last && recent) {
    const what = last.to === "chat" ? "Chat model" : "Image model";
    const detail = last.steps.map((s) => `${s.text}: ${s.seconds.toFixed(1)} s`).join("\n");
    return <div className="swap-banner done" role="status" title={detail}>
      <IconCheck className="ico" /><span className="grow">{what} ready in <b>{last.seconds.toFixed(1)} s</b>
        {last.warm ? " (fast swap: kept warm in RAM)" : ""}</span></div>;
  }
  return null;
}
