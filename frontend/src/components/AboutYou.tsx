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
  useEffect(() => {
    const load = () => api.you().then(setY).catch((e) => setErr(e.message));
    load();
    window.addEventListener("burrow-you-changed", load);  // v0.77.0 the Capabilities switch changes it too
    return () => window.removeEventListener("burrow-you-changed", load);
  }, []);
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

/** v0.77.0 what to paste into ChatGPT, Claude or another AI, so it lists what it knows about you. */
export const HANDOFF_PROMPT = `I'm moving to another assistant and want to bring what you know about me. List every fact you remember about me \
or have learned from our chats: my name, work, hobbies, likes and dislikes, how I like answers written, ongoing projects, and \
anything else useful. Write one short fact per line, in plain sentences that start with "I" (for example: "I like short \
answers."). No numbering, no headings, nothing else.`;

/** v0.77.0 import memory from other AIs: paste their list, pick what to keep. */
export function ImportMemoryCard() {
  const [text, setText] = useState("");
  const [picked, setPicked] = useState<{ t: string; on: boolean }[] | null>(null);
  const [copied, setCopied] = useState(false);
  const [msg, setMsg] = useState("");
  const read = () => setPicked(text.split(/\r?\n/).map((l) => l.replace(/^\s*(?:[-*•]|\d+[.)])\s*/, "").trim())
    .filter((l) => l.length > 2 && !/^#+\s/.test(l)).slice(0, 200).map((t) => ({ t: t.slice(0, 400), on: true })));
  const keep = async () => {
    const list = (picked || []).filter((x) => x.on).map((x) => x.t);
    try {
      for (let i = 0; i < list.length; i += 50) await api.addMemories(list.slice(i, i + 50), "import");
      window.dispatchEvent(new Event("burrow-you-changed"));
      setMsg(`Added ${list.length} ${list.length === 1 ? "thing" : "things"} to what Burrow remembers.`);
      setPicked(null); setText("");
    } catch (e) { setMsg((e as Error).message); }
  };
  return (
    <div className="card">
      <h2>Bring your memory from another AI</h2>
      <ol className="plain-steps">
        <li>Copy this message: <button className="btn small" onClick={() => { navigator.clipboard?.writeText(HANDOFF_PROMPT).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1500); }).catch(() => {}); }}>
          {copied ? "Copied" : "Copy the message"}</button></li>
        <li>Paste it into ChatGPT, Claude, Gemini or another AI you use, and send it.</li>
        <li>Copy its whole answer and paste it below, then press <b>Read it</b>. Untick anything you don't want kept.</li>
      </ol>
      <details className="tm-details"><summary>See the message</summary><p className="hint" style={{ whiteSpace: "pre-wrap" }}>{HANDOFF_PROMPT}</p></details>
      {!picked ? <>
        <textarea rows={5} value={text} onChange={(e) => setText(e.target.value)} placeholder="Paste the other AI's answer here" aria-label="The other AI's answer" style={{ width: "100%", marginTop: 8 }} />
        <button className="btn small primary" style={{ marginTop: 8 }} disabled={!text.trim()} onClick={read}>Read it</button>
      </> : <>
        <p className="hint">{picked.length} things found. Untick any you don't want Burrow to remember.</p>
        <div className="list import-list">{picked.map((x, i) => <label key={i} className="toggle item"><input type="checkbox" checked={x.on}
          onChange={(e) => setPicked(picked.map((y, j) => j === i ? { ...y, on: e.target.checked } : y))} /> {x.t}</label>)}</div>
        <div className="row" style={{ marginTop: 8, gap: 6 }}>
          <button className="btn small primary" disabled={!picked.some((x) => x.on)} onClick={keep}>Keep {picked.filter((x) => x.on).length}</button>
          <button className="btn small ghost" onClick={() => setPicked(null)}>Back</button></div>
      </>}
      {msg && <p className="hint" role="status">{msg}</p>}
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
