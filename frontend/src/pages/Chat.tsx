import { useCallback, useEffect, useRef, useState } from "react";
import { Character, ContextInfo, Conversation, Message, Project, SystemInfo, api, streamChat } from "../api";
import { Composer } from "../components/Composer";
import { ContextMeter } from "../components/ContextMeter";
import { IconBulb, IconCheck, IconCopy, IconEdit, IconFolder, IconPlay, IconRefresh, IconSliders, IconTrash, IconX, Logo } from "../components/icons";
import { Markdown } from "../components/Markdown";
import { ModelPicker } from "../components/ModelPicker";

type Step = { id: string; text: string; state: "active" | "done" | "error" };
type Live = { content: string; reasoning: string; steps: Step[]; thinkStart?: number; thinkEnd?: number } | null;

/** A first message typed on the home screen or a project page, sent as soon as the new chat opens. */
export const pendingFirst = new Map<string, string>();

const THINK_NOTE = "Think first is on: the AI plans before it writes. Replies start slower (often 20 to 60 seconds) and the " +
  "thinking counts toward the reply length, so long stories may need Continue. Plots and logic stay more careful.";

function greeting() {
  const h = new Date().getHours();
  return h < 5 ? "Burning the midnight oil" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

/** Home screen: Claude-style blank chat, ready to type. Characters are optional chips under the box. */
export function ChatHome({ sys, refreshSys, onConvsChanged, onOpen, go }: {
  sys: SystemInfo | null; refreshSys: () => void; onConvsChanged: () => void; onOpen: (id: string) => void;
  go: (page: string) => void;
}) {
  const [chars, setChars] = useState<Character[]>([]);
  const [pick, setPick] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const ready = sys?.llm.state === "ready" || !!sys?.chat_swapped_out;
  useEffect(() => { api.characters().then(setChars).catch(() => {}); }, []);
  const chosen = chars.find((c) => c.id === pick);

  const start = async () => {
    const t = text.trim();
    if (!t) return;
    if (!ready) { setError("Load a chat model first (top right)."); return; }
    try {
      const c = await api.createConversation(pick);
      pendingFirst.set(c.id, t);
      onConvsChanged();
      onOpen(c.id);
    } catch (e) { setError((e as Error).message); }
  };

  return (
    <>
      <div className="topbar"><h1 /><ModelPicker sys={sys} refresh={refreshSys} onGoModels={() => go("models")} /></div>
      <div className="home">
        <div className="home-inner">
          <div className="home-hello"><span className="logo-slot"><Logo /></span>{greeting()}</div>
          <Composer big value={text} onChange={setText} onSend={start} autoFocus
            placeholder={ready ? (chosen ? `Message ${chosen.name}…` : "How can I help, or what shall we write?") : "Load a chat model to start (top right)"} />
          <div className="chips">
            <button className={"chip" + (pick === null ? " on" : "")} onClick={() => setPick(null)}>✨ Blank chat</button>
            {chars.map((c) => (
              <button key={c.id} className={"chip" + (pick === c.id ? " on" : "")} title={c.description}
                onClick={() => setPick(pick === c.id ? null : c.id)}>{c.avatar} {c.name}</button>
            ))}
          </div>
          {chosen?.greeting && <div className="hint center">{chosen.name} will open with: "{chosen.greeting}"</div>}
          {error && <div className="notice bad" style={{ marginTop: 16 }}>{error}</div>}
        </div>
      </div>
    </>
  );
}

export function ChatPage({ convId, sys, refreshSys, onConvsChanged, go }: {
  convId: string; sys: SystemInfo | null; refreshSys: () => void;
  onConvsChanged: () => void; go: (page: string, id?: string) => void;
}) {
  const [conv, setConv] = useState<Conversation | null>(null);
  const [chars, setChars] = useState<Character[]>([]);
  const [project, setProject] = useState<Project | null>(null);
  const [ctxInfo, setCtxInfo] = useState<ContextInfo | null>(null);
  const [text, setText] = useState("");
  const [live, setLive] = useState<Live>(null);
  const [error, setError] = useState("");
  const [drawer, setDrawer] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const [contId, setContId] = useState<string | null>(null);
  const [thinkNote, setThinkNote] = useState(false);
  const abortRef = useRef<(() => void) | undefined>(undefined);
  const scroller = useRef<HTMLDivElement>(null);
  const stick = useRef(true);
  const [, tick] = useState(0);
  // A chat model that was put away to make room for pictures counts as ready: Burrow swaps it back in.
  const ready = sys?.llm.state === "ready" || !!sys?.chat_swapped_out;

  useEffect(() => { api.characters().then(setChars).catch(() => {}); }, []);
  const refreshCtx = useCallback(() => { api.context(convId).then(setCtxInfo).catch(() => {}); }, [convId]);
  useEffect(() => {
    setError(""); setLive(null); setDrawer(false); setEditing(null); setThinkNote(false); setCtxInfo(null);
    api.conversation(convId).then(setConv).catch((e) => setError(e.message));
    refreshCtx();
  }, [convId, refreshCtx]);
  useEffect(() => { refreshCtx(); }, [sys?.llm.ctx, sys?.llm.state, refreshCtx]);
  useEffect(() => {
    if (conv?.project_id) api.project(conv.project_id).then(setProject).catch(() => setProject(null));
    else setProject(null);
  }, [conv?.project_id]);

  useEffect(() => {
    const el = scroller.current;
    if (el && stick.current) el.scrollTop = el.scrollHeight;
  }, [conv?.messages, live]);

  // While thinking, update the "Thinking… 12s" counter.
  useEffect(() => {
    if (!live?.thinkStart || live.thinkEnd) return;
    const t = setInterval(() => tick((n) => n + 1), 1000);
    return () => clearInterval(t);
  }, [live?.thinkStart, live?.thinkEnd]);

  const character = chars.find((c) => c.id === conv?.character_id);
  const streaming = live !== null;
  const think = typeof conv?.settings.think === "boolean" ? (conv.settings.think as boolean) : (ctxInfo?.think ?? true);

  const run = (body: { content?: string; regenerate?: boolean; cont?: boolean }, continuing?: string, c = conv) => {
    if (!c) return;
    setContId(continuing ?? null);
    setError("");
    stick.current = true;
    setLive({ content: "", reasoning: "", steps: [] });
    const s = streamChat(c.id, body, (ev) => {
      if (ev.type === "user") setConv((x) => x && { ...x, messages: [...(x.messages || []), ev.message] });
      else if (ev.type === "content") setLive((l) => l && { ...l, content: l.content + ev.text, thinkEnd: l.thinkStart && !l.thinkEnd ? Date.now() : l.thinkEnd });
      else if (ev.type === "reasoning") setLive((l) => l && { ...l, reasoning: l.reasoning + ev.text, thinkStart: l.thinkStart ?? Date.now() });
      else if (ev.type === "step") setLive((l) => l && { ...l, steps: [...l.steps.filter((x) => x.id !== ev.id), { id: ev.id, text: ev.text, state: ev.state }] });
      else if (ev.type === "error") setError(ev.detail);
    });
    abortRef.current = s.abort;
    s.done.finally(async () => {
      abortRef.current = undefined;
      try { setConv(await api.conversation(c.id)); } catch { /* ignore */ }
      setLive(null);
      setContId(null);
      refreshCtx();
      onConvsChanged();
    });
  };

  // Send the first message typed on the home screen / project page.
  useEffect(() => {
    if (!conv || conv.id !== convId) return;
    const first = pendingFirst.get(conv.id);
    if (first) { pendingFirst.delete(conv.id); run({ content: first }, undefined, conv); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [conv?.id, convId]);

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
    refreshCtx();
  };

  const deleteFrom = async (m: Message) => {
    if (!conv) return;
    const r = await api.deleteFrom(conv.id, m.id);
    setConv({ ...conv, messages: r.messages });
    refreshCtx();
  };

  const toggleThink = async () => {
    if (!conv) return;
    const on = !think;
    const c = await api.patchConversation(conv.id, { settings: { ...conv.settings, think: on } });
    setConv({ ...conv, ...c, messages: conv.messages });
    setThinkNote(on);
    refreshCtx();
  };

  const picker = <ModelPicker sys={sys} refresh={refreshSys} onGoModels={() => go("models")} />;

  if (!conv) {
    return (<><div className="topbar"><h1 />{picker}</div>
      <div className="page narrow">{error ? <div className="notice bad">{error}</div> : <div className="empty"><span className="spinner" /></div>}</div></>);
  }

  const msgs = conv.messages || [];
  const lastAssistant = [...msgs].reverse().find((m) => m.role === "assistant");
  const thinkSecs = live?.thinkStart ? Math.max(1, Math.round(((live.thinkEnd ?? Date.now()) - live.thinkStart) / 1000)) : 0;
  const liveSteps: Step[] = live ? [
    ...live.steps,
    ...(live.reasoning ? [{ id: "think", text: live.thinkEnd ? `Thought for ${thinkSecs}s` : `Thinking… ${thinkSecs}s`, state: (live.thinkEnd ? "done" : "active") as Step["state"] }] : []),
    ...(live.content ? [{ id: "write", text: contId ? "Continuing the reply" : "Writing the reply", state: "active" as const }] : []),
  ] : [];
  if (live && liveSteps.length === 0) liveSteps.push({ id: "wait", text: "Reading the conversation", state: "active" });

  return (
    <>
      <div className="topbar">
        <h1 title={conv.title}>
          {project && <><button className="crumb" onClick={() => go("project", project.id)}><IconFolder className="ico" />{project.name}</button><span className="crumb-sep">/</span></>}
          {character ? `${character.avatar} ` : ""}{conv.title}
        </h1>
        <button className={"btn ghost" + (drawer ? " on" : "")} onClick={() => setDrawer(!drawer)} title="Chat settings">
          <IconSliders /> Settings
        </button>
        {picker}
      </div>
      {drawer && <ChatSettings conv={conv} onSaved={(c) => { setConv({ ...conv, ...c }); onConvsChanged(); refreshCtx(); }} />}
      <div className="chat">
        <div className="msgs" ref={scroller}
          onScroll={(e) => { const el = e.currentTarget; stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80; }}>
          <div className="msgs-inner">
            {msgs.length === 0 && !live && (
              <div className="empty"><div className="big">{character?.avatar ?? "💬"}</div>Say hello to start.</div>
            )}
            {msgs.map((m, i) => (
              <div key={m.id} style={{ display: "contents" }}>
                <MessageView m={m} avatar={character?.avatar} name={character?.name}
                  extra={contId === m.id && live ? live.content : undefined}
                  onContinue={i === msgs.length - 1 && m.role === "assistant" && !streaming ? () => keepGoing(m) : undefined}
                  editing={editing === m.id} onEdit={() => setEditing(m.id)} onCancelEdit={() => setEditing(null)}
                  onSaveEdit={(t) => (m.role === "user" ? resendEdited(m, t) : saveAssistantEdit(m, t))}
                  onRegenerate={m.id === lastAssistant?.id && msgs[msgs.length - 1]?.id === m.id && !streaming ? regenerate : undefined}
                  onDelete={streaming ? undefined : () => deleteFrom(m)} />
                {conv.summary_upto === m.id && conv.summary && (
                  <div className="fold-line" title="The AI now reads a summary of everything above instead of the full text">
                    <span>Everything above is summarized for the AI</span></div>
                )}
              </div>
            ))}
            {live && (
              <div className="steps" role="status" aria-live="polite">
                {liveSteps.map((st) => (
                  <div key={st.id} className={"step " + st.state}>
                    {st.state === "active" ? <span className="spinner" /> : st.state === "done" ? <IconCheck className="ico" /> : <IconX className="ico" />}
                    <span>{st.text}</span>
                  </div>
                ))}
              </div>
            )}
            {live && !contId && (live.content || live.reasoning) && (
              <div className="msg assistant">
                {character && <div className="av">{character.avatar}</div>}
                <div className="bubble">
                  {character && <div className="who">{character.name}</div>}
                  {live.reasoning && <details className="think"><summary>{live.thinkEnd ? `Thought for ${thinkSecs}s` : `Thinking… ${thinkSecs}s`}</summary><div>{live.reasoning}</div></details>}
                  {live.content && <Markdown text={live.content} streaming />}
                </div>
              </div>
            )}
            {error && <div className="notice bad">{error}</div>}
            {sys?.llm.state === "error" && sys.llm.error && <div className="notice bad">{sys.llm.error}</div>}
          </div>
        </div>
        <div className="composer">
          {thinkNote && (
            <div className="think-note"><IconBulb className="ico" /><span>{THINK_NOTE}</span>
              <button className="icon-btn" onClick={() => setThinkNote(false)} aria-label="Dismiss"><IconX className="ico" /></button></div>
          )}
          <Composer value={text} onChange={setText} onSend={send} onStop={() => abortRef.current?.()} streaming={streaming}
            placeholder={ready ? (character ? `Message ${character.name}…` : "Reply…") : "Load a chat model to start (top right)"}
            left={<>
              <button className={"pill" + (think ? " on" : "")} onClick={toggleThink} aria-pressed={think}
                title={think ? "Think first: ON. The AI plans before it writes (slower, more careful). Click to turn off."
                  : "Think first: OFF. Faster replies. Click to turn on (slower, more careful)."}>
                <IconBulb className="ico" /> Think</button>
              <ContextMeter cid={conv.id} info={ctxInfo} inProject={!!conv.project_id} onChanged={setCtxInfo} />
            </>} />
          <div className="meta">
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
      {!isUser && avatar && <div className="av">{avatar}</div>}
      <div className="bubble" style={editing ? { flex: 1, maxWidth: "100%" } : undefined}>
        {!isUser && name && <div className="who">{name}</div>}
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
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectId, setProjectId] = useState(conv.project_id ?? "");
  useEffect(() => { api.projects().then(setProjects).catch(() => {}); }, []);
  const save = async () => {
    const c = await api.patchConversation(conv.id, {
      title, system_prompt: system, settings: { ...conv.settings, generation: { temperature: temp, max_tokens: maxTok } },
      project_id: projectId,
    });
    onSaved(c); setSaved(true); setTimeout(() => setSaved(false), 1500);
  };
  return (
    <div className="drawer"><div className="drawer-inner">
      <div className="row wrap" style={{ gap: 16, alignItems: "flex-start" }}>
        <label className="field grow" style={{ minWidth: 220 }}><span>Chat name</span><input type="text" value={title} onChange={(e) => setTitle(e.target.value)} /></label>
        <label className="field" style={{ minWidth: 200 }}><span>Project</span>
          <select value={projectId} onChange={(e) => setProjectId(e.target.value)} style={{ width: "100%" }}>
            <option value="">No project</option>
            {projects.map((p) => <option key={p.id} value={p.id}>{p.icon} {p.name}</option>)}
          </select></label>
      </div>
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
