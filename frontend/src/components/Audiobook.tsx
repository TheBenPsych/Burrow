import { useEffect, useRef, useState } from "react";
import { Book, FeelingStatus, bookUrl, voiceApi } from "../voice";
import { Modal } from "./Modal";
import { ErrorNote } from "./CopyForClaude";

/** v0.36.0: turn a story chat or a project into one MP3 the user can listen to anywhere. */
export function AudiobookDialog({ kind, id, onClose }: { kind: "conversations" | "projects"; id: string; onClose: () => void }) {
  const [f, setF] = useState<FeelingStatus | null>(null);
  const [feeling, setFeeling] = useState(false);
  const [voices, setVoices] = useState(true);
  const [book, setBook] = useState<Book | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { voiceApi.feeling().then((x) => { setF(x); setFeeling(x.installed); }).catch(() => {}); }, []);
  const working = book?.state === "working";
  useEffect(() => {
    if (!working || !book) return;
    const t = setInterval(() => voiceApi.book(book.id).then(setBook).catch(() => {}), 1500);
    return () => clearInterval(t);
  }, [working, book?.id]);
  const start = () => {
    setErr("");
    voiceApi.startBook(kind, id, feeling, voices).then(setBook).catch((e) => setErr(String(e.message || e)));
  };
  return (
    <Modal title="Make an audiobook" onClose={onClose}>
      {!book && <>
        <p className="hint">The story (the AI's writing only) is read out loud and saved as one MP3 file you can play on your
          phone, in the car or anywhere. A long story can take a while: you can keep using Burrow meanwhile.</p>
        <label className="toggle" style={{ marginTop: 12 }}>
          <input type="checkbox" checked={feeling} disabled={!f?.installed} onChange={(e) => setFeeling(e.target.checked)} />
          Read it with feeling</label>
        <div className="hint" style={{ marginTop: 4 }}>{f?.installed
          ? "Uses the graphics card, so the chat model steps aside until it's done. Picks the voice of the story's character, or the narrator from Settings → Voice."
          : "Install \"Voices with feeling\" in Settings → Voice for a voice that whispers, laughs and shouts with the story. Without it, the normal voice reads."}</div>
        <label className="toggle" style={{ marginTop: 12 }}>
          <input type="checkbox" checked={voices} onChange={(e) => setVoices(e.target.checked)} />
          A voice for each person</label>
        <div className="hint" style={{ marginTop: 4 }}>The story's characters speak their own lines in their own voice (the one set on
          their character, or a different one picked for each). Everything else is read by the narrator.</div>
      </>}
      {book && <>
        <div className="progress" style={{ marginTop: 8 }}><div style={{ width: `${book.total ? (book.done / book.total) * 100 : 2}%` }} /></div>
        <div className="hint" style={{ marginTop: 6 }}>{book.status}{book.state === "done" && book.minutes ? ` · about ${Math.max(1, Math.round(book.minutes))} min` : ""}</div>
        {book.state === "error" && <ErrorNote style={{ marginTop: 8 }}>{book.error}</ErrorNote>}
        {book.state === "done" && <BookPlayer book={book} />}
      </>}
      {err && <ErrorNote style={{ marginTop: 8 }}>{err}</ErrorNote>}
      <div className="row" style={{ justifyContent: "flex-end", gap: 8, marginTop: 18 }}>
        {working && <button className="btn ghost" onClick={() => voiceApi.cancelBook(book!.id).then(() => voiceApi.book(book!.id)).then(setBook)}>Stop</button>}
        <button className="btn ghost" onClick={onClose}>{working ? "Keep going in the background" : "Close"}</button>
        {!book && <button className="btn primary" onClick={start}>Make it</button>}
        {book?.state === "done" && <a className="btn primary" href={bookUrl(book.id)} download="">Download MP3</a>}
      </div>
    </Modal>
  );
}

const clock = (s: number) => {
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = Math.floor(s % 60);
  return (h ? `${h}:${String(m).padStart(2, "0")}` : `${m}`) + `:${String(x).padStart(2, "0")}`;
};

/** v0.48: a player with chapters that picks up where you stopped (saved in Burrow, so it works on the phone too). */
export function BookPlayer({ book }: { book: Pick<Book, "id" | "chapters" | "position" | "voices"> }) {
  const audio = useRef<HTMLAudioElement>(null);
  const saved = useRef(book.position || 0);
  const [now, setNow] = useState(0);
  const save = (t: number) => {
    if (Math.abs(t - saved.current) < 3) return;
    saved.current = t;
    fetch(`/api/audiobooks/${book.id}/position`, { method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ seconds: t }) }).catch(() => {});
  };
  const jump = (t: number) => { const a = audio.current; if (a) { a.currentTime = t; a.play().catch(() => {}); } };
  const chapters = book.chapters || [];
  const at = chapters.reduce((n, c, i) => (now >= c.at ? i : n), 0);
  return (
    <div className="book-player">
      <audio ref={audio} controls preload="metadata" src={bookUrl(book.id)} style={{ width: "100%", marginTop: 6 }}
        onLoadedMetadata={(e) => { if (saved.current > 5) e.currentTarget.currentTime = Math.max(0, saved.current - 3); }}
        onTimeUpdate={(e) => { const t = e.currentTarget.currentTime; setNow(t); if (Math.abs(t - saved.current) > 10) save(t); }}
        onPause={(e) => save(e.currentTarget.currentTime)}
        onEnded={() => save(0)} />
      {!!book.position && book.position > 5 && now < 1 &&
        <div className="hint small">Picks up where you stopped ({clock(book.position)}).</div>}
      {chapters.length > 1 && <div className="book-chapters">
        {chapters.map((c, i) => (
          <button key={i} className={"chip" + (i === at && now > 0 ? " on" : "")} onClick={() => jump(c.at)}
            title={`Starts at ${clock(c.at)}`}>{c.title}</button>
        ))}
      </div>}
      {book.voices && Object.keys(book.voices).length > 0 &&
        <div className="hint small">Voices: {Object.entries(book.voices).map(([n, v]) => `${n} (${v})`).join(", ")}</div>}
    </div>
  );
}
