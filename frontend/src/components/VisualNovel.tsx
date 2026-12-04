import { useEffect, useState } from "react";
import { req } from "../api";
import { Modal } from "./Modal";
import { ErrorNote } from "./CopyForClaude";

type Job = { id: string; state: string; status: string; error: string; title: string };
type Tools = { cutout: { ready: boolean; downloading: boolean; error: string }; voices: boolean };

/** v0.38.0: the story as one file that plays like a visual novel game (pictures as backgrounds, characters on the
 *  stage, every Retry as a choice, optional voices). */
export function NovelDialog({ kind, id, onClose }: { kind: "conversations" | "projects"; id: string; onClose: () => void }) {
  const [mine, setMine] = useState(true);
  const [branches, setBranches] = useState(true);
  const [voices, setVoices] = useState(false);
  const [tools, setTools] = useState<Tools | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { req<Tools>("GET", "/api/novel/tools").then(setTools).catch(() => {}); }, []);
  useEffect(() => {
    if (!job || job.state !== "running") return;
    const t = setInterval(() => req<Job>("GET", `/api/novel/jobs/${job.id}`).then(setJob).catch((e) => setErr((e as Error).message)), 1200);
    return () => clearInterval(t);
  }, [job]);
  const make = async () => {
    setErr("");
    try { setJob(await req<Job>("POST", `/api/novel/${kind}/${id}`, { mine, branches, voices })); }
    catch (e) { setErr((e as Error).message); }
  };
  return (
    <Modal title="Visual novel" onClose={onClose}>
      <p className="hint" style={{ marginTop: 0 }}>Turns the story into one file you double-click to play, like a visual
        novel game: the story's pictures are the backgrounds, the characters stand on the stage with their names, and every
        time you pressed Retry becomes a choice for the reader. It works offline and opens in any browser, also on a phone.</p>
      {!job && <>
        <label className="row" style={{ gap: 8 }}><input type="checkbox" checked={branches} onChange={(e) => setBranches(e.target.checked)} />
          Other ways the story went become choices</label>
        <label className="row" style={{ gap: 8, marginTop: 6 }}><input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} />
          Show my own messages too</label>
        <label className="row" style={{ gap: 8, marginTop: 6 }}>
          <input type="checkbox" checked={voices} disabled={!tools?.voices} onChange={(e) => setVoices(e.target.checked)} />
          Read every line aloud (each character in their own voice){!tools?.voices && <span className="muted small"> · install Read aloud in Settings → Voice first</span>}</label>
        {tools && !tools.cutout.ready && <p className="muted small">The first time, Burrow downloads a small tool (about 200 MB)
          that cuts characters out of their pictures. Without it they stand in a picture frame.</p>}
        <div className="row" style={{ gap: 8, marginTop: 14 }}>
          <button className="btn primary" onClick={make}>Make the visual novel</button>
          <button className="btn ghost" onClick={onClose}>Cancel</button>
        </div>
      </>}
      {job?.state === "running" && <div className="row" style={{ gap: 10 }}>
        <span className="muted"><span className="spinner" /> {job.status}</span>
        <button className="btn small ghost" onClick={() => req("POST", `/api/novel/jobs/${job.id}/cancel`)}>Stop</button>
      </div>}
      {job?.state === "done" && <>
        <p>Ready. Download it, then double-click the file to play.</p>
        <div className="row" style={{ gap: 8 }}>
          <a className="btn primary" href={`/api/novel/jobs/${job.id}/file`} download>Download (.html)</a>
          <button className="btn ghost" onClick={onClose}>Close</button>
        </div>
      </>}
      {job?.state === "error" && <ErrorNote>{job.error}</ErrorNote>}
      {err && <ErrorNote>{err}</ErrorNote>}
    </Modal>
  );
}
