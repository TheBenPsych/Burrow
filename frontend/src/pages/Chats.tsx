import { deleteChatsWithUndo } from "../components/Toast";
import { useMemo, useState } from "react";
import { Conversation, Project, api, fmtAgo } from "../api";
import { Glyph } from "../components/glyphs";
import { ConfirmDialog } from "../components/Modal";
import { IconPlus, IconSearch, IconStar, IconTrash } from "../components/icons";

/** Claude-style "Your chat history": every chat, newest first, with a search box and a way to delete several at once. */
export function ChatsPage({ convs, projects, go, refreshConvs }: {
  convs: Conversation[]; projects: Project[]; go: (page: string, id?: string) => void; refreshConvs: () => void;
}) {
  const [q, setQ] = useState("");
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [asking, setAsking] = useState(false);
  const selecting = picked.size > 0;
  const shown = useMemo(() => {
    const w = q.trim().toLowerCase();
    return [...convs].sort((a, b) => b.updated_at - a.updated_at).filter((c) => !w || c.title.toLowerCase().includes(w));
  }, [convs, q]);
  const flip = (id: string) => setPicked((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const removePicked = async () => {
    setAsking(false);
    const ids = [...picked];
    deleteChatsWithUndo(ids, ids.length === 1 ? "Chat deleted" : `${ids.length} chats deleted`, refreshConvs);
    setPicked(new Set());
  };
  return (
    <div className="page calm-page">
      <div className="calm-inner">
        <div className="calm-head">
          <h1>Your chat history</h1>
          <button className="btn primary" onClick={() => go("chat")}><IconPlus className="ico" /> New chat</button>
        </div>
        <label className="calm-search"><IconSearch className="ico" />
          <input type="text" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search your chats…" aria-label="Search your chats" /></label>
        <div className="calm-sub">
          {selecting
            ? <><span>{picked.size} selected</span>
              <button className="btn small ghost" onClick={() => setPicked(new Set(shown.map((c) => c.id)))}>Select all</button>
              <button className="btn small ghost" onClick={() => setPicked(new Set())}>Cancel</button>
              <button className="btn small danger" onClick={() => setAsking(true)}><IconTrash className="ico" /> Delete</button></>
            : <span>{convs.length === 1 ? "1 chat" : `${convs.length} chats`}. Tick the box on a chat to select several.</span>}
        </div>
        <div className="chat-list">
          {shown.map((c) => {
            const p = projects.find((x) => x.id === c.project_id);
            return (
              <div key={c.id} className={"chat-row" + (picked.has(c.id) ? " picked" : "")} onClick={() => selecting ? flip(c.id) : go("chat", c.id)}>
                <input type="checkbox" checked={picked.has(c.id)} onChange={() => flip(c.id)} onClick={(e) => e.stopPropagation()}
                  aria-label={`Select ${c.title}`} />
                <div className="grow">
                  <div className="chat-row-t">{c.pinned && <IconStar className="ico star" />}{c.title}</div>
                  <div className="chat-row-s">Last message {fmtAgo(c.updated_at)}
                    {p && <> · <span className="pi"><Glyph v={p.icon} fallback="folder" /></span> {p.name}</>}</div>
                </div>
              </div>
            );
          })}
          {shown.length === 0 && <div className="empty">{q ? "No chats match that." : "No chats yet."}</div>}
        </div>
      </div>
      {asking && <ConfirmDialog title={`Delete ${picked.size === 1 ? "1 chat" : `${picked.size} chats`}?`} yes="Delete" danger
        onNo={() => setAsking(false)} onYes={removePicked}>The chats and all their messages will be deleted. This can't be undone.</ConfirmDialog>}
    </div>
  );
}
