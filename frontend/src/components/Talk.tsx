import { useCallback, useEffect, useState } from "react";
import { Character, api, clipUrl, imageUrl, req } from "../api";
import { Modal } from "./Modal";
import { ErrorNote } from "./CopyForClaude";
import { KitCard, KitStatus } from "./KitCard";

type Mode = "one" | "two";
type Status = { kits: Record<Mode, KitStatus>; voice: boolean; feeling: boolean; max_seconds: Record<Mode, number>; line_max_seconds: number };
type Job = { id: string; state: string; status: string; error: string; result?: { id: string } | null };
type Track = { id: string; title: string };
const LIVE = ["queued", "preparing", "running"];

/** v0.39.0 "Talk": a picture of a character says a line in their own voice, lips in time (or sings a song).
 *  Two people in one picture can talk to each other. The clip also lands on the Video page. */
export function TalkDialog({ imageId, who, messageId, conversationId, onClose }: {
  imageId: string; who?: string; messageId?: string; conversationId?: string; onClose: () => void;
}) {
  const [st, setSt] = useState<Status | null>(null);
  const [chars, setChars] = useState<Character[]>([]);
  const [songs, setSongs] = useState<Track[]>([]);
  const [mode, setMode] = useState<Mode>("one");
  const [what, setWhat] = useState<"line" | "song">("line");
  const [line, setLine] = useState("");
  const [line2, setLine2] = useState("");
  const [cid, setCid] = useState("");
  const [cid2, setCid2] = useState("");
  const [track, setTrack] = useState("");
  const [job, setJob] = useState<Job | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const load = useCallback(() => req<Status>("GET", "/api/talk/status").then(setSt).catch((e) => setErr(e.message)), []);
  useEffect(() => {
    load();
    api.characters().then((cs) => {
      setChars(cs);
      const names = (who || "").split(/,| and /).map((s) => s.trim().toLowerCase()).filter(Boolean);
      const found = names.map((n) => cs.find((c) => c.name.toLowerCase() === n || c.name.toLowerCase().split(" ")[0] === n)).filter(Boolean) as Character[];
      if (found[0]) setCid(found[0].id);
      if (found[1]) { setCid2(found[1].id); setMode("two"); }
      if (messageId) req<{ lines: string[] }>("GET", `/api/talk/lines?message_id=${messageId}&character_id=${found[0]?.id || ""}`)
        .then((r) => { if (r.lines[0]) setLine(r.lines[0]); if (r.lines[1]) setLine2(r.lines[1]); }).catch(() => {});
    }).catch(() => {});
    req<Track[]>("GET", "/api/music/tracks?kind=music").then(setSongs).catch(() => {});
  }, [load, who, messageId]);
  const kit = st?.kits[mode];
  const live = !!job && LIVE.includes(job.state);
  useEffect(() => {
    if (!live && !kit?.downloading) return;
    const t = setInterval(() => {
      if (job && live) req<Job[]>("GET", "/api/talk/jobs").then((js) => { const j = js.find((x) => x.id === job.id); if (j) setJob(j); }).catch(() => {});
      if (kit?.downloading) load();
    }, 1500);
    return () => clearInterval(t);
  }, [live, job, kit?.downloading, load]);

  const make = async () => {
    setBusy(true); setErr("");
    try {
      setJob(await req<Job>("POST", "/api/talk", {
        image_id: imageId, mode, line: what === "line" ? line : "", line2: mode === "two" ? line2 : "", character_id: cid,
        character_id2: mode === "two" ? cid2 : "", track_id: what === "song" ? track : "",
        conversation_id: conversationId || "", message_id: messageId || "",
      }));
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const can = what === "song" ? !!track : line.trim() && (mode === "one" || line2.trim());
  const pick = (v: string, set: (v: string) => void, label: string) => (
    <label className="field" style={{ minWidth: 160 }}><span>{label}</span>
      <select value={v} onChange={(e) => set(e.target.value)}>
        <option value="">Default voice</option>
        {chars.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
      </select></label>);

  return (
    <Modal title="Make them talk" onClose={onClose}>
      <div className="row" style={{ gap: 14, alignItems: "flex-start", flexWrap: "wrap" }}>
        <img src={imageUrl(imageId)} alt="" style={{ width: 140, borderRadius: 10, objectFit: "cover" }} />
        <div className="grow" style={{ minWidth: 240 }}>
          <div className="seg" style={{ marginBottom: 10 }}>
            <button className={mode === "one" ? "on" : ""} onClick={() => setMode("one")}>One person</button>
            <button className={mode === "two" ? "on" : ""} onClick={() => { setMode("two"); setWhat("line"); }}>Two people talking</button>
          </div>
          {st && !st.voice && !st.feeling && what === "line" &&
            <div className="hint" style={{ marginBottom: 8 }}>Talking needs a voice. Install Read aloud in Settings → Voice first.</div>}
          {kit && !kit.ready && <KitCard kit={kit} installUrl={`/api/talk/install/${mode}`} onChanged={load} primary />}
          {kit?.ready && !job && <>
            {mode === "one" && songs.length > 0 && <div className="row" style={{ gap: 14, marginBottom: 8 }}>
              <label className="row" style={{ gap: 6 }}><input type="radio" checked={what === "line"} onChange={() => setWhat("line")} /> Say a line</label>
              <label className="row" style={{ gap: 6 }}><input type="radio" checked={what === "song"} onChange={() => setWhat("song")} /> Sing one of my songs</label>
            </div>}
            {what === "song"
              ? <label className="field"><span>Song</span><select value={track} onChange={(e) => setTrack(e.target.value)}>
                <option value="">Pick a song…</option>{songs.map((t) => <option key={t.id} value={t.id}>{t.title}</option>)}</select>
                <span className="hint">The first {st?.max_seconds.one || 20} seconds are sung.</span></label>
              : <>
                <div className="row" style={{ gap: 10, alignItems: "flex-end", flexWrap: "wrap" }}>
                  <label className="field grow"><span>{mode === "two" ? "The person on the left says" : "They say"}</span>
                    <textarea rows={2} value={line} onChange={(e) => setLine(e.target.value)} placeholder="We have to go, now, before they wake." /></label>
                  {pick(cid, setCid, "Voice")}
                </div>
                {mode === "two" && <div className="row" style={{ gap: 10, alignItems: "flex-end", flexWrap: "wrap", marginTop: 8 }}>
                  <label className="field grow"><span>Then the person on the right answers</span>
                    <textarea rows={2} value={line2} onChange={(e) => setLine2(e.target.value)} placeholder="Then lead the way." /></label>
                  {pick(cid2, setCid2, "Voice")}
                </div>}
                <div className="hint">Up to {st?.line_max_seconds || 12} seconds per line. About 1 to 2 minutes of making for every 3 seconds of talking.</div>
              </>}
            {err && <ErrorNote>{err}</ErrorNote>}
            <div className="row" style={{ marginTop: 10 }}>
              <button className="btn primary" disabled={busy || !can} onClick={make}>
                {busy ? <><span className="spinner" /> Recording the voice…</> : "Make the clip"}</button>
            </div>
          </>}
          {job && live && <div className="row" style={{ gap: 10 }}><span className="spinner" /><span className="grow">{job.status}</span>
            <button className="btn small ghost" onClick={() => req("POST", `/api/talk/jobs/${job.id}/cancel`)}>Stop</button></div>}
          {job?.state === "error" && <><ErrorNote>{job.error}</ErrorNote>
            <button className="btn small" onClick={() => setJob(null)}>Try again</button></>}
          {job?.state === "done" && job.result && <>
            <video src={clipUrl(job.result.id)} controls autoPlay style={{ width: "100%", borderRadius: 10 }} />
            <div className="row" style={{ gap: 8, marginTop: 8 }}>
              <a className="btn small" href={`#/video`}>Open the Video page</a>
              <button className="btn small ghost" onClick={() => setJob(null)}>Make another</button>
            </div></>}
        </div>
      </div>
    </Modal>
  );
}
