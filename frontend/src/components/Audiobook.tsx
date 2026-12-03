import { useEffect, useState } from "react";
import { Book, FeelingStatus, bookUrl, voiceApi } from "../voice";
import { Modal } from "./Modal";
import { ErrorNote } from "./CopyForClaude";

/** v0.36.0: turn a story chat or a project into one MP3 the user can listen to anywhere. */
export function AudiobookDialog({ kind, id, onClose }: { kind: "conversations" | "projects"; id: string; onClose: () => void }) {
  const [f, setF] = useState<FeelingStatus | null>(null);
  const [feeling, setFeeling] = useState(false);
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
    voiceApi.startBook(kind, id, feeling).then(setBook).catch((e) => setErr(String(e.message || e)));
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
      </>}
      {book && <>
        <div className="progress" style={{ marginTop: 8 }}><div style={{ width: `${book.total ? (book.done / book.total) * 100 : 2}%` }} /></div>
        <div className="hint" style={{ marginTop: 6 }}>{book.status}{book.state === "done" && book.minutes ? ` · about ${Math.max(1, Math.round(book.minutes))} min` : ""}</div>
        {book.state === "error" && <ErrorNote style={{ marginTop: 8 }}>{book.error}</ErrorNote>}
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
