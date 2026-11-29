import { useEffect, useRef, useState } from "react";
import { ContextInfo, api } from "../api";
import { Modal } from "./Modal";
import { IconCheck } from "./icons";

const PARTS: { key: keyof ContextInfo["parts"]; label: string; color: string }[] = [
  { key: "instructions", label: "Instructions", color: "var(--muted)" },
  { key: "project", label: "Project notes & cast", color: "var(--warn)" },
  { key: "summary", label: "Summary of older messages", color: "var(--good)" },
  { key: "messages", label: "Recent messages", color: "var(--accent)" },
];

/** A small ring in the message box showing how full the model's memory (context) is. Click for details. */
export function ContextMeter({ cid, info, inProject, onChanged }: {
  cid: string; info: ContextInfo | null; inProject: boolean; onChanged: (c: ContextInfo) => void;
}) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const off = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    window.addEventListener("mousedown", off);
    return () => window.removeEventListener("mousedown", off);
  }, [open]);

  if (!info) return null;
  const pct = Math.min(info.percent, 100);
  const level = pct >= 90 ? "bad" : pct >= 70 ? "warn" : "ok";
  const r = 8, c = 2 * Math.PI * r;
  const room = Math.max(info.ctx - info.reserve, 1);

  const run = async (f: () => Promise<ContextInfo & { folded?: number }>, done: (x: ContextInfo & { folded?: number }) => string) => {
    setBusy(true); setMsg("");
    try { const x = await f(); onChanged(x); setMsg(done(x)); } catch (e) { setMsg((e as Error).message); } finally { setBusy(false); }
  };

  return (
    <div className="ctx-wrap" ref={box}>
      <button className={"ctx-ring " + level} onClick={() => setOpen(!open)} aria-expanded={open}
        title={`Memory used: about ${pct}% (click for details)`}>
        <svg viewBox="0 0 20 20" width="20" height="20" aria-hidden="true">
          <circle cx="10" cy="10" r={r} className="track" />
          <circle cx="10" cy="10" r={r} className="fill" strokeDasharray={`${(pct / 100) * c} ${c}`} transform="rotate(-90 10 10)" />
        </svg>
        <span>{pct}%</span>
      </button>
      {open && (
        <div className="ctx-pop" role="dialog" aria-label="Memory use">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <strong>Memory use</strong>
            <span className="faint">{(info.ctx / 1024).toFixed(0)}k {info.ctx_source === "default" ? "(no model loaded)" : ""}</span>
          </div>
          <div className="hint" style={{ margin: "4px 0 10px" }}>
            What the AI can "see" right now. About {info.reserve.toLocaleString()} tokens stay free for its reply.
          </div>
          <div className="ctx-bar">
            {PARTS.map((p) => info.parts[p.key] > 0 && (
              <i key={p.key} style={{ width: `${(info.parts[p.key] / room) * 100}%`, background: p.color }} />
            ))}
          </div>
          <div className="ctx-legend">
            {PARTS.map((p) => (
              <div key={p.key} className="row" style={{ justifyContent: "space-between" }}>
                <span><i className="dot" style={{ background: p.color }} />{p.label}</span>
                <span className="faint">{info.parts[p.key].toLocaleString()}</span>
              </div>
            ))}
          </div>
          <div className="ctx-facts">
            {info.messages_summarized > 0
              ? <div><IconCheck className="ico" /> {info.messages_summarized} older messages are summarized. They're still here on screen.</div>
              : <div className="faint">Nothing summarized yet. Burrow does it automatically when memory gets full.</div>}
            {info.messages_left_out > 0 && (
              <div className="warn-text">{info.messages_left_out} of the oldest messages don't fit and are left out.
                {info.auto_compact ? " They'll be summarized when you send your next message." : " Turn on auto-summarize in Settings, or press Summarize now."}</div>
            )}
          </div>
          <div className="row wrap" style={{ gap: 6, marginTop: 10 }}>
            <button className="btn small" disabled={busy} onClick={() => run(() => api.compact(cid),
              (x) => x.folded ? `Summarized ${x.folded} messages.` : "Nothing to summarize yet (the last few messages always stay word for word).")}>
              {busy ? <span className="spinner" /> : null} Summarize now</button>
            {info.summary && <button className="btn small ghost" onClick={() => setEditing(info.summary)}>View summary</button>}
            {info.summary && inProject && (
              <button className="btn small ghost" disabled={busy} title="New chats in this project will know what happened"
                onClick={() => run(async () => { await api.summaryToProject(cid); return info; }, () => "Saved to the project's notes.")}>
                Save to project notes</button>
            )}
          </div>
          {msg && <div className="hint" style={{ marginTop: 8 }}>{msg}</div>}
        </div>
      )}
      {editing !== null && (
        <Modal title="Summary of older messages" onClose={() => setEditing(null)}>
          <p className="hint" style={{ marginTop: 0 }}>The AI reads this instead of the older messages. You can fix mistakes here.
            Clear it to have Burrow write it again.</p>
          <textarea rows={14} value={editing} onChange={(e) => setEditing(e.target.value)} />
          <div className="row" style={{ marginTop: 12 }}>
            <button className="btn primary" onClick={() => run(() => api.saveSummary(cid, editing), () => "Summary saved.").then(() => setEditing(null))}>Save</button>
            <button className="btn ghost" onClick={() => setEditing(null)}>Cancel</button>
          </div>
        </Modal>
      )}
    </div>
  );
}
