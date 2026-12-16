import { deleteChatsWithUndo } from "../components/Toast";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Conversation, Project, api, fmtAgo } from "../api";
import { Glyph } from "../components/glyphs";
import { ConfirmDialog, Modal } from "../components/Modal";
import { RenameInput } from "../components/Sidebar";
import { IconPlus, IconSearch, IconStar, IconTrash } from "../components/icons";

/** Claude-style "Your chat history": every chat, newest first, with a search box and a way to delete several at once. */
export function ChatsPage({ convs, projects, go, refreshConvs }: {
  convs: Conversation[]; projects: Project[]; go: (page: string, id?: string) => void; refreshConvs: () => void;
}) {
  const [q, setQ] = useState("");
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [asking, setAsking] = useState(false);
  // v0.77.0 chat filters: project, date and "has pictures"
  const [proj, setProj] = useState("");
  const [when, setWhen] = useState("");
  const [pics, setPics] = useState(false);
  const [renaming, setRenaming] = useState("");
  const [trashOpen, setTrashOpen] = useState(false);
  const selecting = picked.size > 0;
  const filtering = !!(proj || when || pics);
  const shown = useMemo(() => {
    const w = q.trim().toLowerCase();
    const days = when ? +when : 0;
    const since = days ? (days === 1 ? new Date().setHours(0, 0, 0, 0) / 1000 : Date.now() / 1000 - days * 86400) : 0;
    return [...convs].sort((a, b) => b.updated_at - a.updated_at).filter((c) => (!w || c.title.toLowerCase().includes(w))
      && (!proj || (proj === "-" ? !c.project_id : c.project_id === proj)) && c.updated_at >= since && (!pics || c.has_pictures));
  }, [convs, q, proj, when, pics]);
  const flip = (id: string) => setPicked((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const removePicked = async () => {
    setAsking(false);
    const ids = [...picked];
    deleteChatsWithUndo(ids, ids.length === 1 ? "Chat moved to Trash" : `${ids.length} chats moved to Trash`, refreshConvs);
    setPicked(new Set());
  };
  return (
    <div className="page calm-page">
      <div className="calm-inner">
        <div className="calm-head">
          <h1>Your chat history</h1>
          <div className="row" style={{ gap: 8 }}>
            <button className="btn ghost" onClick={() => setTrashOpen(true)}><IconTrash className="ico" /> Trash</button>
            <button className="btn primary" onClick={() => go("chat")}><IconPlus className="ico" /> New chat</button>
          </div>
        </div>
        <label className="calm-search"><IconSearch className="ico" />
          <input type="text" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search your chats…" aria-label="Search your chats" /></label>
        <div className="chat-filters" role="group" aria-label="Filter your chats">
          <select value={proj} onChange={(e) => setProj(e.target.value)} aria-label="Project">
            <option value="">All projects</option><option value="-">Not in a project</option>
            {projects.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </select>
          <select value={when} onChange={(e) => setWhen(e.target.value)} aria-label="When">
            <option value="">Any time</option><option value="1">Today</option><option value="7">Last 7 days</option><option value="30">Last 30 days</option>
          </select>
          <button className={"chip" + (pics ? " on" : "")} aria-pressed={pics} onClick={() => setPics(!pics)}>Has pictures</button>
          {filtering && <button className="btn small ghost" onClick={() => { setProj(""); setWhen(""); setPics(false); }}>Clear filters</button>}
        </div>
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
              <div key={c.id} className={"chat-row" + (picked.has(c.id) ? " picked" : "")} onClick={() => renaming === c.id ? undefined : selecting ? flip(c.id) : go("chat", c.id)}>
                <input type="checkbox" checked={picked.has(c.id)} onChange={() => flip(c.id)} onClick={(e) => e.stopPropagation()}
                  aria-label={`Select ${c.title}`} />
                <div className="grow">
                  {renaming === c.id
                    ? <RenameInput value={c.title} onDone={async (t) => { setRenaming(""); if (t && t !== c.title) { await api.patchConversation(c.id, { title: t }); refreshConvs(); } }} />
                    : <div className="chat-row-t" title="Double-click to rename" onDoubleClick={(e) => { e.stopPropagation(); setRenaming(c.id); }}>
                      {c.pinned && <IconStar className="ico star" />}{c.title}{c.busy && <span className="spinner conv-busy" title="Still replying" />}</div>}
                  <div className="chat-row-s">Last message {fmtAgo(c.updated_at)}
                    {p && <> · <span className="pi"><Glyph v={p.icon} fallback="folder" /></span> {p.name}</>}</div>
                </div>
              </div>
            );
          })}
          {shown.length === 0 && <div className="empty">{q || filtering ? "No chats match that." : "No chats yet."}</div>}
        </div>
      </div>
      {asking && <ConfirmDialog title={`Delete ${picked.size === 1 ? "1 chat" : `${picked.size} chats`}?`} yes="Delete" danger
        onNo={() => setAsking(false)} onYes={removePicked}>They go to the Trash, and are deleted for good after 24 hours. Until then you can bring them back from the Trash.</ConfirmDialog>}
      {trashOpen && <TrashDialog onClose={() => setTrashOpen(false)} refreshConvs={refreshConvs} go={go} />}
    </div>
  );
}

const left = (s: number) => s >= 3600 ? `${Math.floor(s / 3600)} h left` : s >= 60 ? `${Math.floor(s / 60)} min left` : "less than a minute left";

/** v0.89.2 (Ben's idea): deleted chats wait here for 24 hours. Bring one back, or delete it for good now. */
function TrashDialog({ onClose, refreshConvs, go }: { onClose: () => void; refreshConvs: () => void; go: (page: string, id?: string) => void }) {
  const [chats, setChats] = useState<{ id: string; title: string; left_s: number }[] | null>(null);
  const [err, setErr] = useState("");
  const [sure, setSure] = useState(false);
  const load = useCallback(() => api.trash().then((t) => setChats(t.chats)).catch((e) => setErr(e.message)), []);
  useEffect(() => { load(); }, [load]);
  const act = async (fn: () => Promise<unknown>) => { setErr(""); try { await fn(); } catch (e) { setErr((e as Error).message); } await load(); refreshConvs(); };
  return (
    <Modal title="Trash" onClose={onClose}>
      <p className="hint" style={{ marginTop: 0 }}>Deleted chats wait here for 24 hours, then they're deleted for good.</p>
      {err && <p className="warn-text">{err}</p>}
      {chats === null ? <p className="hint">Loading…</p> : chats.length === 0 ? <div className="empty">The Trash is empty.</div> : (
        <div className="chat-list">{chats.map((c) => (
          <div key={c.id} className="chat-row">
            <div className="grow"><div className="chat-row-t">{c.title}</div><div className="chat-row-s">{left(c.left_s)}</div></div>
            <button className="btn small" onClick={() => act(async () => { await api.restoreChat(c.id); })}>Restore</button>
            <button className="btn small ghost" onClick={() => act(async () => { await api.restoreChat(c.id); onClose(); go("chat", c.id); })}>Restore and open</button>
            <button className="btn small danger" onClick={() => act(() => api.deleteForever(c.id))}>Delete for good</button>
          </div>))}</div>)}
      {!!chats?.length && (sure
        ? <div className="row" style={{ gap: 8, marginTop: 12 }}><span className="grow">Delete all {chats.length} for good? This can't be undone.</span>
            <button className="btn small ghost" onClick={() => setSure(false)}>Cancel</button>
            <button className="btn small danger" onClick={() => { setSure(false); act(() => api.emptyTrash()); }}>Empty the Trash</button></div>
        : <div className="row" style={{ marginTop: 12, justifyContent: "flex-end" }}>
            <button className="btn small danger" onClick={() => setSure(true)}><IconTrash className="ico" /> Empty the Trash</button></div>)}
    </Modal>
  );
}
