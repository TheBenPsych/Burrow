import { useCallback, useEffect, useState } from "react";
import { DesktopStatus, EngineJob, desktopApi, pickFolder } from "../api";
import { Logo } from "./icons";

const FOLDERS: { key: keyof DesktopStatus["folders"]; name: string; hint: string }[] = [
  { key: "models", name: "Models", hint: "The big files (often 5 to 30 GB each). Pick your fastest drive with the most space." },
  { key: "data", name: "Chats, characters and settings", hint: "Small, but precious. Backups copy this." },
  { key: "pictures", name: "Pictures", hint: "Every picture Burrow draws is saved here." },
  { key: "files", name: "Files the AI makes", hint: "Word, Excel, PowerPoint and PDF files." },
];

function Progress({ job }: { job: EngineJob }) {
  const pct = job.total_mb ? Math.min(100, (job.done_mb / job.total_mb) * 100) : 0;
  return (
    <div className="setup-engine">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <b>{job.label}</b>
        <span className="muted small">
          {job.state === "done" ? "Ready" : job.state === "error" ? "Stopped"
            : job.state === "working" ? (job.total_mb ? `${(job.done_mb / 1024).toFixed(1)} of ${(job.total_mb / 1024).toFixed(1)} GB` : "Starting…")
            : `About ${job.about_gb} GB`}</span>
      </div>
      <div className="bar"><i style={{ width: `${job.state === "done" ? 100 : pct}%` }} /></div>
      {job.step && job.state === "working" && <div className="muted small">{job.step}</div>}
      {job.error && <div className="notice bad small">{job.error}</div>}
    </div>
  );
}

/** v0.33.0: the desktop app's first start: folders, the two engines, and (if it's there) the Docker version's things. */
export function DesktopSetup({ status, onDone }: { status: DesktopStatus; onDone: () => void }) {
  const [st, setSt] = useState(status);
  const [step, setStep] = useState<"folders" | "engines" | "docker">("folders");
  const [err, setErr] = useState("");
  const [paths, setPaths] = useState(status.folders);
  const refresh = useCallback(() => desktopApi.status().then(setSt).catch(() => {}), []);
  useEffect(() => { const t = setInterval(refresh, 1000); return () => clearInterval(t); }, [refresh]);

  const change = async (key: keyof DesktopStatus["folders"]) => {
    const got = await pickFolder(paths[key]);
    if (got === null) {
      const typed = window.prompt("Type the full folder path, like D:\\Burrow\\models", paths[key]);
      if (typed) setPaths({ ...paths, [key]: typed });
    } else if (got) setPaths({ ...paths, [key]: got });
  };
  const saveFolders = async () => {
    setErr("");
    try {
      const changed = Object.fromEntries(Object.entries(paths).filter(([k, v]) => v !== st.folders[k as keyof typeof paths]));
      const s = Object.keys(changed).length ? await desktopApi.folders(changed) : st;
      setSt(s);
      setStep("engines");
      for (const e of ["chat", "pictures"] as const) if (s.engines[e].state !== "done") await desktopApi.engine(e);
    } catch (e) { setErr((e as Error).message); }
  };
  const enginesDone = st.engines.chat.state === "done" && st.engines.pictures.state === "done";
  const finish = async () => {
    await desktopApi.finish();
    if (st.restart_needed) { await desktopApi.restart(); return; }
    onDone();
  };

  return (
    <div className="setup-screen">
      <div className="setup-box">
        <div className="lock-logo"><Logo small /></div>
        <h1>Welcome to Burrow</h1>
        {step === "folders" && <>
          <p className="muted">First, where should your things live? The suggestions are fine for most people.</p>
          {FOLDERS.map((f) => (
            <div key={f.key} className="setup-folder">
              <div><b>{f.name}</b><div className="muted small">{f.hint}</div><code>{paths[f.key]}</code></div>
              <button className="btn small" onClick={() => change(f.key)}>Change</button>
            </div>
          ))}
          {err && <div className="notice bad">{err}</div>}
          <button className="btn primary" onClick={saveFolders}>Next: get the engines</button>
        </>}
        {step === "engines" && <>
          <p className="muted">Burrow is downloading the two engines it runs, straight from their makers. This happens once and
            takes a few minutes. You can leave it running.</p>
          <Progress job={st.engines.chat} />
          <Progress job={st.engines.pictures} />
          {(st.engines.chat.state === "error" || st.engines.pictures.state === "error") &&
            <button className="btn" onClick={() => { for (const e of ["chat", "pictures"] as const) if (st.engines[e].state === "error") desktopApi.engine(e).then(setSt); }}>
              Try again</button>}
          <button className="btn primary" disabled={!enginesDone} onClick={() => st.docker.found ? setStep("docker") : finish()}>
            {enginesDone ? (st.docker.found ? "Next" : "Start using Burrow")
              : (st.engines.chat.state === "error" || st.engines.pictures.state === "error") ? "Waiting for Try again" : "Downloading…"}</button>
        </>}
        {step === "docker" && <>
          <p className="muted">Burrow found the Docker version on this PC. Bring its chats, characters, settings, pictures,
            trained looks and models into the desktop app? The Docker version is paused while it copies and is otherwise
            left as it is.</p>
          {st.import.state !== "idle" && <Progress job={{ ...st.import, label: "Bringing your things over", about_gb: 0,
            total_mb: 0 }} />}
          {st.import.state === "done" && <div className="notice">{st.import.step}</div>}
          <div className="row" style={{ gap: 10, justifyContent: "center" }}>
            {st.import.state !== "done" && <button className="btn primary" disabled={st.import.state === "working"}
              onClick={() => desktopApi.bringFromDocker().then(setSt)}>
              {st.import.state === "working" ? "Copying…" : st.import.state === "error" ? "Try again" : "Bring my stuff from Docker"}</button>}
            <button className="btn" disabled={st.import.state === "working"} onClick={finish}>
              {st.import.state === "done" ? "Restart Burrow and finish" : "Skip"}</button>
          </div>
        </>}
      </div>
    </div>
  );
}
