import { useMemo } from "react";

import type { Message } from "../api";
import { IconX } from "./icons";

/** v0.60.0 chat outline: every question you asked (and headings in the replies), click one to jump there. */
type Row = { mid: string; text: string; head: boolean };

function short(t: string, n = 70): string {
  const s = t.replace(/<[^>]+>/g, " ").replace(/^>.*$/gm, "").replace(/[`*_#]/g, "").replace(/\s+/g, " ").trim();
  return s.length > n ? s.slice(0, n - 1) + "…" : s;
}

export function outlineOf(msgs: Message[]): Row[] {
  const rows: Row[] = [];
  for (const m of msgs) {
    if (m.role === "user") {
      const t = short(m.content);
      if (t) rows.push({ mid: m.id, text: t, head: false });
    } else if (m.role === "assistant") {
      for (const h of m.content.matchAll(/^#{1,3}\s+(.+)$/gm)) rows.push({ mid: m.id, text: short(h[1], 60), head: true });
    }
  }
  return rows;
}

export function ChatOutline({ msgs, onClose }: { msgs: Message[]; onClose: () => void }) {
  const rows = useMemo(() => outlineOf(msgs), [msgs]);
  const jump = (mid: string) => {
    const el = document.querySelector(`.msg[data-mid="${CSS.escape(mid)}"]`);
    el?.scrollIntoView({ behavior: "smooth", block: "start" });
    el?.classList.add("flash");
    setTimeout(() => el?.classList.remove("flash"), 1400);
  };
  return (
    <aside className="chat-outline" aria-label="Chat outline">
      <div className="co-head"><strong>Outline</strong>
        <button className="icon-btn" onClick={onClose} aria-label="Close the outline" title="Close"><IconX className="ico" /></button></div>
      {rows.length === 0 ? <p className="hint">Your questions show up here as the chat grows.</p> : (
        <ol>
          {rows.map((r, i) => (
            <li key={i} className={r.head ? "co-h" : "co-q"}><button onClick={() => jump(r.mid)} title={r.text}>{r.text}</button></li>
          ))}
        </ol>
      )}
    </aside>
  );
}
