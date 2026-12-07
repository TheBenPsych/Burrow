// v0.81.0 first run with no setup pages: when no chat model is installed yet, the home screen shows one card with
// the setup Burrow recommends for this graphics card and a single "Get it" button. Downloads show right here.
import { useEffect, useState } from "react";
import { api, type Download } from "../api";
import { recApi, type RecSetup } from "../recommend";

const gb = (n: number) => `${(n / 1e9).toFixed(1)} GB`;

export function FirstRun({ onSetups, onReady }: { onSetups: () => void; onReady?: () => void }) {
  const [need, setNeed] = useState<boolean | null>(null);
  const [setup, setSetup] = useState<RecSetup | null>(null);
  const [gpu, setGpu] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [started, setStarted] = useState(false);
  const [dls, setDls] = useState<Download[]>([]);

  useEffect(() => {
    api.models().then((m) => setNeed(m.length === 0)).catch(() => setNeed(false));
  }, []);
  useEffect(() => {
    if (!need) return;
    recApi.overview().then((o) => {
      setGpu(o.gpu_name);
      const p = o.projects.find((x) => x.default && x.setup) || o.projects.find((x) => x.setup && !x.soon);
      setSetup(p?.setup || null);
    }).catch((e) => setErr((e as Error).message));
  }, [need]);
  // while downloading: show progress, and hide the card once a chat model is in
  useEffect(() => {
    if (!started) return;
    const t = window.setInterval(async () => {
      try {
        const [m, d] = await Promise.all([api.models(), api.downloads()]);
        setDls(d.filter((x) => x.state === "downloading" || x.state === "queued"));
        if (m.length > 0) { setNeed(false); onReady?.(); }
      } catch { /* try again next tick */ }
    }, 3000);
    return () => window.clearInterval(t);
  }, [started, onReady]);

  if (!need) return null;
  const get = async () => {
    if (!setup) return;
    setBusy(true); setErr("");
    try {
      const r = await recApi.install(setup.id);
      const bad = r.results.filter((x) => x.state === "error");
      if (bad.length) setErr(bad.map((x) => `${x.name}: ${x.error || "couldn't start"}`).join(" "));
      // only show "Downloading" when at least one download really started
      if (r.results.some((x) => x.state === "started" || x.state === "installed")) setStarted(true);
    } catch (e) { setErr((e as Error).message); }
    setBusy(false);
  };
  const chat = setup?.picks.find((p) => p.role === "chat");
  return (
    <div className="build-card first-run" role="region" aria-label="Get started">
      {!started ? <>
        <div className="build-head"><b className="grow">To start, Burrow needs an AI model on this PC</b></div>
        {setup ? <>
          <p className="muted">{gpu ? `For your ${gpu}` : "For this PC"}, this is the one to get: <b>{chat?.name || "the recommended setup"}</b>
            {setup.picks.length > 1 && <> plus {setup.picks.length - 1} more for pictures</>}. About {Math.round(setup.download_gb)} GB to download, once.</p>
          <div className="row">
            <button className="btn primary" disabled={busy} onClick={get}>{busy ? "Starting…" : "Get it"}</button>
            <button className="btn ghost" onClick={onSetups}>Other choices</button>
          </div>
        </> : !err && <p className="muted">Finding the best fit for your graphics card…</p>}
      </> : <>
        <div className="build-head"><b className="grow">Downloading. You can chat as soon as the model is in.</b></div>
        {dls.map((d) => <div key={d.id} className="first-run-dl">
          <span className="grow">{d.name}</span>
          <small>{d.total ? `${gb(d.downloaded)} of ${gb(d.total)}` : "Waiting…"}</small>
          <div className="bar"><i style={{ width: `${d.total ? Math.round((d.downloaded / d.total) * 100) : 0}%` }} /></div>
        </div>)}
        {!dls.length && <p className="muted">Starting the download…</p>}
      </>}
      {err && <p className="warn-text">{err}</p>}
    </div>
  );
}
