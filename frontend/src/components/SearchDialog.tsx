import { useEffect, useRef, useState } from "react";
import { AllHit, Project, SearchHit, api, fmtAgo } from "../api";
import { IconSearch } from "./icons";
import { Glyph } from "./glyphs";

/** Ctrl+K: search every chat's title and messages. */
export function SearchDialog({ projects, onClose, onOpen }: {
  projects: Project[]; onClose: () => void; onOpen: (conversationId: string) => void;
}) {
  // v0.22.0: open the chat at the message that matched.
  const pick = (h: SearchHit) => {
    if (h.message_id) { try { sessionStorage.setItem("burrow.jumpTo", JSON.stringify({ cid: h.conversation_id, mid: h.message_id })); } catch { /* private */ } }
    onOpen(h.conversation_id);
  };
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<SearchHit[] | null>(null);
  const [sel, setSel] = useState(0);
  const [all, setAll] = useState<AllHit[]>([]);
  useEffect(() => {  // v0.97.0 also everywhere else: files, notes, calendar, spending, drafts, pictures…
    setAll([]);
    if (q.trim().length < 3) return;
    const t = setTimeout(() => { api.searchAll(q).then((h) => setAll(h.filter((x) => x.where !== "Chat"))).catch(() => setAll([])); }, 400);
    return () => clearTimeout(t);
  }, [q]);
  const openAll = (h: AllHit) => {
    if (h.open.chat) { onOpen(h.open.chat); return; }
    if (h.open.href) { window.location.hash = h.open.href; onClose(); }
  };
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => { input.current?.focus(); }, []);
  useEffect(() => {
    if (!q.trim()) { setHits(null); return; }
    const t = setTimeout(() => { api.search(q).then((h) => { setHits(h); setSel(0); }).catch(() => setHits([])); }, 80);
    return () => clearTimeout(t);
  }, [q]);
  const key = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") onClose();
    else if (e.key === "ArrowDown") { e.preventDefault(); setSel((s) => Math.min(s + 1, (hits?.length || 1) - 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setSel((s) => Math.max(s - 1, 0)); }
    else if (e.key === "Enter" && hits?.[sel]) pick(hits[sel]);
  };
  const mark = (text: string) => {
    const w = q.trim().split(/\s+/)[0];
    const i = w ? text.toLowerCase().indexOf(w.toLowerCase()) : -1;
    return i < 0 ? text : <>{text.slice(0, i)}<mark>{text.slice(i, i + w.length)}</mark>{text.slice(i + w.length)}</>;
  };
  return (
    <div className="overlay top" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="search-box" role="dialog" aria-label="Search chats">
        <div className="search-in"><IconSearch />
          <input ref={input} type="search" value={q} placeholder="Search your chats and everything else…" onChange={(e) => setQ(e.target.value)} onKeyDown={key} /></div>
        <div className="search-res">
          {hits === null && <div className="hint" style={{ padding: 14 }}>Type a name, place or words from a message.</div>}
          {hits?.length === 0 && all.length === 0 && <div className="hint" style={{ padding: 14 }}>Nothing found.</div>}
          {hits?.map((h, i) => {
            const p = projects.find((x) => x.id === h.project_id);
            return (
              <button key={h.conversation_id} className={"hit" + (i === sel ? " on" : "")} onMouseEnter={() => setSel(i)} onClick={() => pick(h)}>
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <strong className="hit-title">{p && <Glyph v={p.icon} fallback="folder" />}{mark(h.title)}</strong><span className="faint small">{fmtAgo(h.updated_at)}</span></div>
                {h.snippet && <div className="snip">{mark(h.snippet)}</div>}
              </button>
            );
          })}
          {all.length > 0 && <div className="faint small" style={{ padding: "10px 14px 4px" }}>In your other things</div>}
          {all.map((h, i) => <button key={"a" + i} className="hit" onClick={() => openAll(h)}>
            <div className="row" style={{ justifyContent: "space-between" }}>
              <strong className="hit-title">{h.where}: {h.title}</strong><span className="faint small">{h.when}</span></div>
            <div className="snip">{mark(h.text.slice(0, 220))}</div>
          </button>)}
        </div>
      </div>
    </div>
  );
}
