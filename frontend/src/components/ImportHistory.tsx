import { useRef, useState } from "react";
import { ErrorNote } from "./CopyForClaude";
import { toast } from "./Toast";

// v0.30.0: bring your chats from ChatGPT or Claude.

type Result = { added: number; skipped: number; messages: number; sources: string[] };

export function ImportHistoryCard({ onDone }: { onDone?: () => void }) {
  const pick = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState("");
  const [drag, setDrag] = useState(false);
  const [res, setRes] = useState<Result | null>(null);
  const [err, setErr] = useState("");
  const send = async (f: File | undefined) => {
    if (!f) return;
    setBusy(f.name); setErr(""); setRes(null);
    try {
      const r = await fetch("/api/import/history", { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: f });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.detail || `Error ${r.status}`);
      setRes(j as Result);
      toast(`Imported ${j.added} chats`);
      onDone?.();
      window.dispatchEvent(new Event("burrow-chats-changed"));
    } catch (e) { setErr((e as Error).message); } finally { setBusy(""); }
  };
  return (
    <div className="card">
      <h2>Bring your chats from ChatGPT or Claude</h2>
      <p className="hint" style={{ marginTop: 0 }}>Your old chats come in as normal Burrow chats, with their titles and dates, so you can search
        them and the AI can look back at them. Only the words come over, not pictures or files.</p>
      <ol className="plain-steps">
        <li>Ask for your data. In <b>ChatGPT</b>: click your name → <b>Settings</b> → <b>Data controls</b> → <b>Export data</b> → <b>Export</b>.
          In <b>Claude</b>: click your name → <b>Settings</b> → <b>Privacy</b> → <b>Export data</b>.</li>
        <li>You get an email with a download link (it can take a few minutes). Download the <b>.zip</b> file.</li>
        <li>Drop that .zip here, or click <b>Choose the file</b>. You don't need to unzip it.</li>
      </ol>
      <div className={"import-drop" + (drag ? " on" : "")}
        onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); send(e.dataTransfer.files[0]); }}>
        {busy ? <><span className="spinner" /> Importing {busy}…</> : <>Drop the export .zip here, or{" "}
          <button className="btn small" onClick={() => pick.current?.click()}>Choose the file</button></>}
        <input ref={pick} type="file" accept=".zip,.json,application/zip,application/json" hidden
          onChange={(e) => { send(e.target.files?.[0]); e.target.value = ""; }} />
      </div>
      {res && <p className="hint" style={{ marginBottom: 0 }}>Added <b>{res.added}</b> chats ({res.messages.toLocaleString()} messages)
        {res.skipped ? `, skipped ${res.skipped} you already had` : ""}. Find them under <b>Chats</b>.</p>}
      {err && <ErrorNote style={{ marginTop: 10 }}>{err}</ErrorNote>}
    </div>
  );
}
