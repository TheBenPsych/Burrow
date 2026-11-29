import { useEffect, useRef, useState } from "react";
import { Character, Conversation, Message, SystemInfo, api, streamChat } from "../api";
import { IconCopy, IconEdit, IconPlay, IconRefresh, IconSend, IconSliders, IconStop, IconTrash } from "../components/icons";
import { Markdown } from "../components/Markdown";
import { ModelPicker } from "../components/ModelPicker";

type Live = { content: string; reasoning: string; status?: string } | null;

export function ChatPage({ convId, sys, refreshSys, onConvsChanged, onOpen, go }: {
  convId: string | null; sys: SystemInfo | null; refreshSys: () => void;
  onConvsChanged: () => void; onOpen: (id: string) => void; go: (page: string) => void;
}) {
  const [conv, setConv] = useState<Conversation | null>(null);
  const [chars, setChars] = useState<Character[]>([]);
  const [text, setText] = useState("");
  const [live, setLive] = useState<Live>(null);
  const [error, setError] = useState("");
  const [drawer, setDrawer] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const [contId, setContId] = useState<string | null>(null);
  const abortRef = useRef<(() => void) | undefined>(undefined);
  const scroller = useRef<HTMLDivElement>(null);
  const stick = useRef(true);
  // A chat model that was put away to make room for pictures counts as ready: Burrow swaps it back in.
  const ready = sys?.llm.state === "ready" || !!sys?.chat_swapped_out;

  useEffect(() => { api.characters().then(setChars).catch(() => {}); }, []);
  useEffect(() => {
    setError(""); setLive(null); setDrawer(false); setEditing(null);
    if (!convId) { setConv(null); return; }
    api.conversation(convId).then(setConv).catch((e) => setError(e.message));
  }, [convId]);

  useEffect(() => {
    const el = scroller.current;
    if (el && stick.current) el.scrollTop = el.scrollHeight;
  }, [conv?.messages, live]);

  const character = chars.find((c) => c.id === conv?.character_id);
  const streaming = live !== null;

  const run = (body: { content?: string; regenerate?: boolean; cont?: boolean }, continuing?: string) => {
    if (!conv) return;
    setContId(continuing ?? null);
    setError("");
    stick.current = true;
    setLive({ content: "", reasoning: "" });
    const s = streamChat(conv.id, body, (ev) => {
      if (ev.type === "user") setConv((c) => c && { ...c, messages: [...(c.messages || []), ev.message] });
      else if (ev.type === "content") setLive((l) => l && { ...l, content: l.content + ev.text });
      else if (ev.type === "reasoning") setLive((l) => l && { ...l, reasoning: l.reasoning + ev.text });
      else if (ev.type === "status") setLive((l) => l && { ...l, status: ev.text });
      else if (ev.type === "error") setError(ev.detail);
    });
    abortRef.current = s.abort;
    s.done.finally(async () => {
      abortRef.current = undefined;
      try { setConv(await api.conversation(conv.id)); } catch { /* ignore */ }
      setLive(null);
      setContId(null);
      onConvsChanged();
    });
  };

  const send = () => {
    const t = text.trim();
    if (!t || streaming || !conv) return;
    if (!ready) { setError("Load a chat model first (top right)."); return; }
    setText("");
    run({ content: t });
  };

  const regenerate = () => { if (ready && !streaming) run({ regenerate: true }); };
  const keepGoing = (m: Message) => {
    if (streaming) return;
    if (!ready) { setError("Load a chat model first (top right)."); return; }
    run({ cont: true }, m.id);
  };

  const resendEdited = async (m: Message, content: string) => {
    if (!conv) return;
    setEditing(null);
    const r = await api.deleteFrom(conv.id, m.id);
    setConv({ ...conv, messages: r.messages });
    if (ready) run({ content }); else setError("Load a chat model first (top right).");
  };

  const saveAssistantEdit = async (m: Message, content: string) => {
    if (!conv) return;
    setEditing(null);
    const r = await api.editMessage(conv.id, m.id, content);
    setConv({ ...conv, messages: r.messages });
  };

  const deleteFrom = async (m: Message) => {
    if (!conv) return;
    const r = await api.deleteFrom(conv.id, m.id);
    setConv({ ...conv, messages: r.messages });
  };

  const start = async (cid?: string) => {
    const c = await api.createConversation(cid);
    onConvsChanged();
    onOpen(c.id);
  };

  const picker = <ModelPicker sys={sys} refresh={refreshSys} onGoModels={() => go("models")} />;

  if (!convId || !conv) {
    return (
      <>
        <div className="topbar"><h1>Chat</h1>{picker}</div>
        <div className="page narrow">
          <div className="empty" style={{ paddingBottom: 30 }}>
            <div className="big">🦊</div>
            <div style={{ fontSize: 18, color: "var(--text)", marginBottom: 4 }}>Who do you want to talk to?</div>
            <div>Start a chat with a character, or a blank chat.</div>
          </div>
          <div className="chars">
            <button className="char" style={{ cursor: "pointer", textAlign: "left" }} onClick={() => start()}>
              <div className="face">✨</div><strong>Blank chat</strong>
              <div className="desc">No character, no instructions.</div>
            </button>
            {[...chars].sort((a, b) => (b.name === "Storyteller" ? 1 : 0) - (a.name === "Storyteller" ? 1 : 0)).map((c) => (
              <button key={c.id} className="char" style={{ cursor: "pointer", textAlign: "left" }} onClick={() => start(c.id)}>
                <div className="row"><div className="face">{c.avatar}</div>
                  {c.name === "Storyteller" && <span className="badge accent">Best for stories</span>}</div>
                <strong>{c.name}</strong>
                <div className="desc">{c.description}</div>
              </button>
            ))}
          </div>
          {error && <div className="notice bad" style={{ marginTop: 16 }}>{error}</div>}
        </div>
      </>
    );
  }

  const msgs = conv.messages || [];
  const lastAssistant = [...msgs].reverse().find((m) => m.role === "assistant");

  return (
    <>
      <div className="topbar">
        <h1 title={conv.title}>{character ? `${character.avatar} ` : ""}{conv.title}</h1>
        <button className={"btn ghost" + (drawer ? " on" : "")} onClick={() => setDrawer(!drawer)} title="Chat settings">
          <IconSliders /> Settings
        </button>
        {picker}
      </div>
      {drawer && <ChatSettings conv={conv} onSaved={(c) => { setConv({ ...conv, ...c }); onConvsChanged(); }} />}
      <div className="chat">
        <div className="msgs" ref={scroller}
          onScroll={(e) => { const el = e.currentTarget; stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80; }}>
          <div className="msgs-inner">
            {msgs.length === 0 && !live && (
              <div className="empty"><div className="big">{character?.avatar ?? "💬"}</div>Say hello to start.</div>
            )}
            {msgs.map((m, i) => (
              <MessageView key={m.id} m={m} avatar={character?.avatar} name={character?.name}
                extra={contId === m.id && live ? live.content : undefined}
                onContinue={i === msgs.length - 1 && m.role === "assistant" && !streaming ? () => keepGoing(m) : undefined}
                editing={editing === m.id} onEdit={() => setEditing(m.id)} onCancelEdit={() => setEditing(null)}
                onSaveEdit={(t) => (m.role === "user" ? resendEdited(m, t) : saveAssistantEdit(m, t))}
                onRegenerate={m.id === lastAssistant?.id && msgs[msgs.length - 1]?.id === m.id && !streaming ? regenerate : undefined}
                onDelete={streaming ? undefined : () => deleteFrom(m)} />
            ))}
            {live && !contId && (
              <div className="msg assistant">
                <div className="av">{character?.avatar ?? "🦊"}</div>
                <div className="bubble">
                  <div className="who">{character?.name ?? "Assistant"}</div>
                  {live.reasoning && <details className="think" open={!live.content}><summary>Thinking…</summary><div>{live.reasoning}</div></details>}
                  {live.status && !live.content && <div className="muted row" style={{ gap: 8 }}><span className="spinner" /> {live.status}</div>}
                  {live.content ? <Markdown text={live.content} streaming /> : !live.reasoning && !live.status && <span className="spinner faint" />}
                </div>
              </div>
            )}
            {error && <div className="notice bad">{error}</div>}
            {sys?.llm.state === "error" && sys.llm.error && <div className="notice bad">{sys.llm.error}</div>}
          </div>
        </div>
        <div className="composer">
          <div className="composer-inner">
            <textarea rows={1} value={text} placeholder={ready ? "Write a message…" : "Load a chat model to start (top right)"}
              onChange={(e) => { setText(e.target.value); e.target.style.height = "auto"; e.target.style.height = e.target.scrollHeight + "px"; }}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }} />
            {streaming
              ? <button className="btn" onClick={() => abortRef.current?.()} title="Stop"><IconStop /> Stop</button>
              : <button className="btn primary" onClick={send} disabled={!text.trim()} title="Send (Enter)"><IconSend /></button>}
          </div>
          <div className="meta">
            <span>Enter to send · Shift+Enter for a new line</span>
            <span>{sys?.llm.model_name ?? (sys?.chat_swapped_out ? "Chat model resting while pictures are made (comes back when you send)" : "No model loaded")}</span>
          </div>
        </div>
      </div>
    </>
  );
}

function MessageView({ m, avatar, name, extra, editing, onEdit, onCancelEdit, onSaveEdit, onRegenerate, onContinue, onDelete }: {
  m: Message; avatar?: string; name?: string; extra?: string; onContinue?: () => void;
  editing: boolean; onEdit: () => void; onCancelEdit: () => void;
  onSaveEdit: (t: string) => void; onRegenerate?: () => void; onDelete?: () => void;
}) {
  const [draft, setDraft] = useState(m.content);
  useEffect(() => { if (editing) setDraft(m.content); }, [editing, m.content]);
  const isUser = m.role === "user";
  return (
    <div className={"msg " + m.role}>
      <div className="av">{isUser ? "🙂" : avatar ?? "🦊"}</div>
      <div className="bubble" style={editing ? { flex: 1, maxWidth: "100%" } : undefined}>
        {!isUser && <div className="who">{name ?? "Assistant"}</div>}
        {editing ? (
          <div className="stack" style={{ gap: 8 }}>
            <textarea rows={Math.min(14, draft.split("\n").length + 2)} value={draft} onChange={(e) => setDraft(e.target.value)} autoFocus />
            <div className="row">
              <button className="btn small primary" onClick={() => onSaveEdit(draft)}>{isUser ? "Save & resend" : "Save"}</button>
              <button className="btn small ghost" onClick={onCancelEdit}>Cancel</button>
            </div>
          </div>
        ) : isUser ? m.content : (
          <>
            {m.reasoning && <details className="think"><summary>Thought process</summary><div>{m.reasoning}</div></details>}
            <Markdown text={extra !== undefined ? m.content + extra : m.content} streaming={extra !== undefined} />
            {m.truncated && onContinue ? (
              <div className="row" style={{ marginTop: 10 }}>
                <span className="hint">This reply hit the length limit.</span>
                <button className="btn small primary" onClick={onContinue}>Continue ▸</button>
              </div>
            ) : null}
          </>
        )}
        {!editing && (
          <div className="tools" style={isUser ? { justifyContent: "flex-end" } : undefined}>
            <button className="icon-btn" title="Copy" onClick={() => navigator.clipboard?.writeText(m.content)}><IconCopy /></button>
            <button className="icon-btn" title="Edit" onClick={onEdit}><IconEdit /></button>
            {onRegenerate && <button className="icon-btn" title="Write a new reply" onClick={onRegenerate}><IconRefresh /></button>}
            {onContinue && !m.truncated && <button className="icon-btn" title="Keep writing" onClick={onContinue}><IconPlay /></button>}
            {onDelete && <button className="icon-btn" title="Delete this and everything after it" onClick={onDelete}><IconTrash /></button>}
          </div>
        )}
      </div>
    </div>
  );
}

function ChatSettings({ conv, onSaved }: { conv: Conversation; onSaved: (c: Conversation) => void }) {
  const gen = (conv.settings.generation as Record<string, number> | undefined) || {};
  const [title, setTitle] = useState(conv.title);
  const [system, setSystem] = useState(conv.system_prompt);
  const [temp, setTemp] = useState<number>(gen.temperature ?? 0.8);
  const [maxTok, setMaxTok] = useState<number>(gen.max_tokens ?? 1024);
  const [saved, setSaved] = useState(false);
  const save = async () => {
    const c = await api.patchConversation(conv.id, {
      title, system_prompt: system, settings: { ...conv.settings, generation: { temperature: temp, max_tokens: maxTok } },
    });
    onSaved(c); setSaved(true); setTimeout(() => setSaved(false), 1500);
  };
  return (
    <div className="drawer"><div className="drawer-inner">
      <label className="field"><span>Chat name</span><input type="text" value={title} onChange={(e) => setTitle(e.target.value)} /></label>
      <label className="field"><span>Instructions for the AI (system prompt)</span>
        <textarea rows={4} value={system} onChange={(e) => setSystem(e.target.value)}
          placeholder="e.g. You are a gritty fantasy narrator. Never break character." /></label>
      <div className="row wrap" style={{ gap: 24 }}>
        <label className="field grow" style={{ minWidth: 220 }}><span>Creativity: {temp.toFixed(2)}</span>
          <input type="range" min={0} max={2} step={0.05} value={temp} onChange={(e) => setTemp(+e.target.value)} style={{ width: "100%" }} />
          <span className="hint">Low = focused and predictable. High = wild and creative.</span></label>
        <label className="field" style={{ width: 200 }}><span>Max reply length (tokens)</span>
          <input type="number" min={16} max={16384} value={maxTok} onChange={(e) => setMaxTok(+e.target.value)} /></label>
      </div>
      <button className="btn primary" onClick={save}>{saved ? "Saved ✓" : "Save"}</button>
    </div></div>
  );
}
