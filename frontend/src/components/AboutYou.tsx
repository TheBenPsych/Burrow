import { useEffect, useState } from "react";
import { AboutYou, Conversation, Persona, QuickReply, api } from "../api";
import { IconPlus, IconTrash } from "./icons";
import { Modal } from "./Modal";
import { ErrorNote } from "./CopyForClaude";

/** Settings → Chat: who you are (personas), what Burrow remembers about you, and the one-click reply buttons. */
export function AboutYouCards() {
  const [y, setY] = useState<AboutYou | null>(null);
  const [err, setErr] = useState("");
  const [newMem, setNewMem] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  const [editText, setEditText] = useState("");
  const [confirmForget, setConfirmForget] = useState(false);
  useEffect(() => { api.you().then(setY).catch((e) => setErr(e.message)); }, []);
  if (!y) return err ? <ErrorNote>{err}</ErrorNote> : null;
  const save = async (p: Parameters<typeof api.saveYou>[0]) => {
    setErr(""); try { setY(await api.saveYou(p)); } catch (e) { setErr((e as Error).message); }
  };
  const setPersonas = (list: Persona[]) => setY({ ...y, personas: list });
  const savePersonas = () => save({ personas: y.personas.filter((p) => p.name.trim()) });
  const setQuick = (list: QuickReply[]) => setY({ ...y, quick_replies: list });
  return (
    <div className="stack" style={{ gap: 16 }}>
      <div className="card">
        <h2>About you</h2>
        <p className="hint" style={{ marginTop: 0 }}>Tell the AI who you are, so it can call you by name and, in stories, knows which
          character is yours (it won't write your character's words for you). Make more than one if you play different
          characters, and pick one per chat in the chat's Settings.</p>
        {y.personas.length === 0 && <p className="muted">No one yet. The AI just calls you "the user".</p>}
        <div className="stack" style={{ gap: 12 }}>
          {y.personas.map((p, i) => (
            <div key={p.id || i} className="persona-row">
              <label className="toggle" title="Use this one in chats unless a chat picks another">
                <input type="radio" name="persona_default" checked={y.persona_default === p.id} disabled={!p.id}
                  onChange={() => save({ persona_default: p.id })} /> Default</label>
              <div className="grow stack" style={{ gap: 6 }}>
                <input type="text" placeholder="Name (e.g. Ben, or your character's name)" value={p.name} maxLength={60}
                  onChange={(e) => setPersonas(y.personas.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))}
                  onBlur={savePersonas} />
                <textarea rows={2} placeholder="About you or your character (optional): looks, personality, what you like…" value={p.about} maxLength={2000}
                  onChange={(e) => setPersonas(y.personas.map((x, j) => (j === i ? { ...x, about: e.target.value } : x)))}
                  onBlur={savePersonas} />
              </div>
              <button className="icon-btn" title="Remove" onClick={() => save({ personas: y.personas.filter((_, j) => j !== i) })}><IconTrash /></button>
            </div>
          ))}
        </div>
        <button className="btn small" style={{ marginTop: 10 }} disabled={y.personas.length >= 12}
          onClick={() => setPersonas([...y.personas, { id: "", name: "", about: "" }])}><IconPlus /> Add a persona</button>
      </div>

      <div className="card">
        <h2>Memory across chats</h2>
        <label className="toggle"><input type="checkbox" checked={y.memory_on} onChange={(e) => save({ memory_on: e.target.checked })} />
          Let the AI remember things about you in every chat</label>
        <p className="hint">Burrow never saves anything by itself. In a chat, press <b>Remember</b> at the top and pick what's worth keeping,
          or type it here. Everything stays on your PC. Each chat can turn memory off in its own Settings.</p>
        <div className="row" style={{ gap: 8 }}>
          <input type="text" className="grow" placeholder="e.g. I like slow-burn fantasy stories with lots of dialogue" value={newMem} maxLength={400}
            onChange={(e) => setNewMem(e.target.value)}
            onKeyDown={async (e) => { if (e.key === "Enter" && newMem.trim()) { setY(await api.addMemories([newMem])); setNewMem(""); } }} />
          <button className="btn small" disabled={!newMem.trim()} onClick={async () => { setY(await api.addMemories([newMem])); setNewMem(""); }}>Add</button>
        </div>
        {y.memories.length > 0 && (
          <div className="list" style={{ marginTop: 10 }}>
            {y.memories.slice().reverse().map((m) => (
              <div className="item" key={m.id} style={{ padding: "8px 10px" }}>
                {editing === m.id ? (
                  <input type="text" className="grow" value={editText} autoFocus maxLength={400} onChange={(e) => setEditText(e.target.value)}
                    onBlur={async () => { if (editText.trim()) setY(await api.editMemory(m.id, editText)); setEditing(null); }}
                    onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }} />
                ) : (
                  <div className="grow" style={{ cursor: "text" }} title="Click to change" onClick={() => { setEditing(m.id); setEditText(m.text); }}>{m.text}</div>
                )}
                <button className="icon-btn" title="Forget this" onClick={async () => setY(await api.deleteMemory(m.id))}><IconTrash /></button>
              </div>
            ))}
          </div>
        )}
        {y.memories.length > 0 && <button className="btn small ghost" style={{ marginTop: 8 }} onClick={() => setConfirmForget(true)}>Forget everything</button>}
        {confirmForget && (
          <Modal title="Forget everything?" onClose={() => setConfirmForget(false)}>
            <p>All {y.memories.length} things Burrow remembers about you will be deleted. Your chats stay.</p>
            <div className="row"><button className="btn danger" onClick={async () => { setY(await api.forgetAll()); setConfirmForget(false); }}>Forget everything</button>
              <button className="btn ghost" onClick={() => setConfirmForget(false)}>Cancel</button></div>
          </Modal>
        )}
      </div>

      <div className="card">
        <h2>One-click replies</h2>
        <p className="hint" style={{ marginTop: 0 }}>Buttons above the message box that send a message you use a lot, like "Keep going".</p>
        <label className="field" style={{ maxWidth: 420 }}><span>Show them in</span>
          <select value={y.quick_on} onChange={(e) => save({ quick_on: e.target.value as AboutYou["quick_on"] })}>
            <option value="stories">Story and character chats</option>
            <option value="all">Every chat</option>
            <option value="off">No chats</option>
          </select></label>
        <div className="stack" style={{ gap: 8, marginTop: 10 }}>
          {y.quick_replies.map((q, i) => (
            <div className="row wrap" key={i} style={{ gap: 8 }}>
              <input type="text" style={{ width: 150 }} placeholder="Button" value={q.label} maxLength={40}
                onChange={(e) => setQuick(y.quick_replies.map((x, j) => (j === i ? { ...x, label: e.target.value } : x)))}
                onBlur={() => save({ quick_replies: y.quick_replies })} />
              <input type="text" className="grow" placeholder="Message it sends" value={q.text} maxLength={1000}
                onChange={(e) => setQuick(y.quick_replies.map((x, j) => (j === i ? { ...x, text: e.target.value } : x)))}
                onBlur={() => save({ quick_replies: y.quick_replies })} />
              <label className="toggle" title="Untick to put the text in the message box instead of sending it">
                <input type="checkbox" checked={q.send} onChange={(e) => save({ quick_replies: y.quick_replies.map((x, j) => (j === i ? { ...x, send: e.target.checked } : x)) })} /> Send at once</label>
              <button className="icon-btn" title="Remove" onClick={() => save({ quick_replies: y.quick_replies.filter((_, j) => j !== i) })}><IconTrash /></button>
            </div>
          ))}
        </div>
        <button className="btn small" style={{ marginTop: 10 }} disabled={y.quick_replies.length >= 12}
          onClick={() => setQuick([...y.quick_replies, { label: "", text: "", send: true }])}><IconPlus /> Add a button</button>
      </div>
      {err && <ErrorNote>{err}</ErrorNote>}
    </div>
  );
}

/** Chat → Remember: the loaded model suggests things about you from this chat; you pick what to keep. */
export function RememberDialog({ conv, ready, onClose }: { conv: Conversation; ready: boolean; onClose: () => void }) {
  const [state, setState] = useState<"loading" | "pick" | "error" | "saved">("loading");
  const [items, setItems] = useState<{ text: string; on: boolean }[]>([]);
  const [err, setErr] = useState("");
  const [own, setOwn] = useState("");
  useEffect(() => {
    if (!ready) { setState("error"); setErr("Load a chat model first (top right): it reads the chat for you."); return; }
    api.suggestMemories(conv.id).then((r) => { setItems(r.suggestions.map((t) => ({ text: t, on: true }))); setState("pick"); })
      .catch((e) => { setErr((e as Error).message); setState("error"); });
  }, [conv.id, ready]);
  const keep = async () => {
    const texts = [...items.filter((x) => x.on).map((x) => x.text), own].filter((t) => t.trim());
    try { if (texts.length) await api.addMemories(texts, conv.id); setState("saved"); } catch (e) { setErr((e as Error).message); }
  };
  return (
    <Modal title="Remember about you" onClose={onClose}>
      {state === "loading" && <div className="row muted"><span className="spinner" /> Reading this chat for things worth remembering…</div>}
      {state === "error" && <ErrorNote>{err}</ErrorNote>}
      {state === "saved" && <><p>Saved. The AI will remember these in every chat (Settings → Chat → Memory across chats).</p>
        <button className="btn primary" onClick={onClose}>OK</button></>}
      {state === "pick" && (
        <>
          {items.length === 0 ? <p className="muted">Nothing new about you was found in this chat. You can still type something below.</p>
            : <p className="hint" style={{ marginTop: 0 }}>Tick the ones to keep. You can fix the wording.</p>}
          <div className="facts">
            {items.map((f, i) => (
              <label key={i} className={"fact" + (f.on ? "" : " off")}>
                <input type="checkbox" checked={f.on} onChange={() => setItems(items.map((x, j) => (j === i ? { ...x, on: !x.on } : x)))} />
                <input type="text" value={f.text} onChange={(e) => setItems(items.map((x, j) => (j === i ? { ...x, text: e.target.value } : x)))} />
              </label>
            ))}
          </div>
          <input type="text" style={{ marginTop: 10 }} placeholder="Or type your own (e.g. I'm learning to draw)" value={own} maxLength={400}
            onChange={(e) => setOwn(e.target.value)} />
          {err && <ErrorNote>{err}</ErrorNote>}
          <div className="row" style={{ marginTop: 12 }}>
            <button className="btn primary" onClick={keep} disabled={!items.some((x) => x.on) && !own.trim()}>Remember</button>
            <button className="btn ghost" onClick={onClose}>Cancel</button>
          </div>
        </>
      )}
    </Modal>
  );
}
