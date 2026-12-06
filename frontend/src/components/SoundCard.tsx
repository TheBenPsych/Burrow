import { useEffect, useState } from "react";
import { req } from "../api";
import { GlyphSvg } from "./glyphs";

type Track = { id: string; title: string; params: { message_id?: string; idx?: number; ogg?: string } };
type Job = { id: string; state: string; status?: string; error?: string; params?: { message_id?: string; idx?: number } };
const LIVE = ["queued", "preparing", "running", "installing", "waiting"];

/** A sound effect the AI asked for in a reply (v0.39.1): made by Burrow's sound engine, with a player and downloads. */
export function SoundCard({ convId, messageId, index, title, prompt, writing }: {
  convId?: string; messageId?: string; index: number; title: string; prompt: string; writing: boolean;
}) {
  const [track, setTrack] = useState<Track | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [ready, setReady] = useState<boolean | null>(null);
  const [err, setErr] = useState("");
  const [tick, setTick] = useState(0);

  useEffect(() => {
    if (writing || !convId || !messageId) return;
    let stop = false;
    (async () => {
      try {
        const tracks = await req<Track[]>("GET", `/api/music/tracks?kind=sfx&conversation_id=${convId}`);
        const t = tracks.find((x) => x.params?.message_id === messageId && x.params?.idx === index);
        if (stop) return;
        if (t) { setTrack(t); setJob(null); return; }
        const jobs = await req<Job[]>("GET", "/api/music/jobs");
        const j = jobs.find((x) => x.params?.message_id === messageId && x.params?.idx === index) || null;
        if (stop) return;
        setJob(j);
        if (!j) {
          const st = await req<{ kits: { sfx: { ready: boolean } } }>("GET", "/api/music/status");
          if (!stop) setReady(st.kits.sfx.ready);
        }
      } catch (e) { if (!stop) setErr((e as Error).message); }
    })();
    return () => { stop = true; };
  }, [convId, messageId, index, writing, tick]);

  // While it's being made, look again every few seconds.
  useEffect(() => {
    if (!job || !LIVE.includes(job.state)) return;
    const t = setTimeout(() => setTick((n) => n + 1), 3000);
    return () => clearTimeout(t);
  }, [job, tick]);

  const make = async () => {
    setErr("");
    try {
      setJob(await req<Job>("POST", "/api/music/make", { kind: "sfx", prompt, title, ai_writes: false, seconds: 5,
        conversation_id: convId, message_id: messageId, idx: index }));
    } catch (e) { setErr((e as Error).message); }
  };

  const busy = job && LIVE.includes(job.state);
  return (
    <div className="file-card">
      <div className="file-row">
        <span className="art-ico">{writing || busy ? <span className="spinner" /> : <GlyphSvg name="play" />}</span>
        <span className="art-meta">
          <strong>{title}</strong>
          <span>Sound effect{writing ? " · writing…" : busy ? ` · ${job?.status || "making it…"}` : ""}</span>
        </span>
        {track && <>
          <a className="btn small ghost" href={`/api/music/tracks/${track.id}/file?fmt=ogg&download=true`}>
            <GlyphSvg name="download" /> .ogg</a>
          <a className="btn small ghost" href={`/api/music/tracks/${track.id}/file?download=true`}>.mp3</a>
        </>}
        {!writing && !track && !busy && ready && <button className="btn small" onClick={make}>Make this sound</button>}
      </div>
      {track && <audio controls preload="none" src={`/api/music/tracks/${track.id}/file`} style={{ width: "100%", marginTop: 6 }} />}
      {!writing && !track && !busy && ready === false &&
        <div className="hint" style={{ marginTop: 6 }}>Sound effects need a one-time download: your name menu → All tools → Music &amp; sounds.</div>}
      {job?.state === "error" && <div className="hint" style={{ marginTop: 6 }}>{job.error || "Couldn't make it."}</div>}
      {err && <div className="hint" style={{ marginTop: 6 }}>{err}</div>}
      {!track && <div className="hint" style={{ marginTop: 4 }}>{prompt}</div>}
    </div>
  );
}
