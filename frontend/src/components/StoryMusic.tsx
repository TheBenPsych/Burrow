import { useCallback, useEffect, useState } from "react";
import { req } from "../api";
import { Modal } from "./Modal";
import { ErrorNote } from "./CopyForClaude";
import { KitCard, KitStatus } from "./KitCard";

type Track = { id: string; title: string; prompt: string; seconds: number };
type Job = { id: string; kit: string; state: string; status: string; error: string; params: { conversation_id?: string } };
const LIVE = ["queued", "preparing", "running"];

/** v0.39.0 chat menu "Music for this story": the AI reads the story and writes a fitting instrumental theme.
 *  The newest one plays in the visual novel export. */
export function StoryMusicDialog({ convId, onClose }: { convId: string; onClose: () => void }) {
  const [kit, setKit] = useState<KitStatus | null>(null);
  const [tracks, setTracks] = useState<Track[]>([]);
  const [job, setJob] = useState<Job | null>(null);
  const [seconds, setSeconds] = useState(90);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const load = useCallback(() => {
    req<{ kits: { music: KitStatus } }>("GET", "/api/music/status").then((r) => setKit(r.kits.music)).catch((e) => setErr(e.message));
    req<Track[]>("GET", `/api/music/tracks?kind=music&conversation_id=${convId}`).then(setTracks).catch(() => {});
    req<Job[]>("GET", "/api/music/jobs").then((js) => setJob(js.find((j) => j.params?.conversation_id === convId && LIVE.includes(j.state)) || null)).catch(() => {});
  }, [convId]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!job && !kit?.downloading) return;
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
  }, [job, kit?.downloading, load]);
  const make = async () => {
    setBusy(true); setErr("");
    try { setJob(await req<Job>("POST", `/api/music/for-story/${convId}?seconds=${seconds}`)); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Modal title="Music for this story" onClose={onClose}>
      <p className="muted" style={{ marginTop: 0 }}>The AI reads the story so far and writes a theme that fits its mood.
        The newest one plays in the background when you export the story as a visual novel.</p>
      {err && <ErrorNote>{err}</ErrorNote>}
      {kit && !kit.ready && <KitCard kit={kit} installUrl="/api/music/install/music" onChanged={load} primary />}
      {kit?.ready && !job && <div className="row" style={{ gap: 10, alignItems: "center", flexWrap: "wrap" }}>
        <label className="field" style={{ flex: "1 1 200px" }}><span>Length: {seconds} seconds</span>
          <input type="range" min={30} max={240} step={10} value={seconds} onChange={(e) => setSeconds(Number(e.target.value))} /></label>
        <button className="btn primary" disabled={busy} onClick={make}>
          {busy ? <><span className="spinner" /> The AI is reading the story…</> : tracks.length ? "Make a new one" : "Make the music"}</button>
      </div>}
      {job && <div className="row" style={{ gap: 10, marginTop: 6 }}><span className="spinner" /><span className="grow">{job.status}</span>
        <button className="btn small ghost" onClick={() => req("POST", `/api/music/jobs/${job.id}/cancel`).then(load)}>Stop</button></div>}
      {tracks.map((t, i) => (
        <div key={t.id} className="card" style={{ padding: 10, marginTop: 10 }}>
          <div className="row" style={{ gap: 8 }}><strong className="grow">{t.title}</strong>
            {i === 0 && <span className="hint">Plays in the visual novel</span>}</div>
          <audio controls preload="none" src={`/api/music/tracks/${t.id}/file`} style={{ width: "100%", marginTop: 6 }} />
        </div>))}
    </Modal>
  );
}
