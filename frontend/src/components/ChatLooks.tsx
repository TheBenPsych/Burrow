import { useState } from "react";
import { api } from "../api";
import { ChatPictures } from "../pictures";

/** The people the AI made up in this chat and what they look like. Burrow adds their look to every picture of them.
 *  Nothing here is lost with one click: Forget has an Undo, and a forgotten look can be brought back from the story. */
export function ChatLooks({ convId, pics, onSave, onChanged, go }: {
  convId: string; pics: ChatPictures; onSave: (looks: Record<string, string>) => Promise<void>;
  onChanged: () => void; go: (page: string, id?: string) => void;
}) {
  const [open, setOpen] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [undo, setUndo] = useState<Record<string, string>>({});  // looks forgotten just now, word for word
  const [kept, setKept] = useState<string[]>([]);
  const [err, setErr] = useState("");
  const looks = pics.looks || {};
  const gone: Record<string, string> = { ...(pics.forgotten || {}), ...undo };
  for (const n of Object.keys(looks)) delete gone[n];
  if (!Object.keys(looks).length && !Object.keys(gone).length && !kept.length) return null;

  const forget = async (name: string) => {
    const rest = { ...looks };
    delete rest[name];
    setUndo((u) => ({ ...u, [name]: looks[name] }));
    setOpen(null);
    await onSave(rest);
  };
  const bringBack = async (name: string) => {
    await onSave({ ...looks, [name]: gone[name] });
    setUndo((u) => { const n = { ...u }; delete n[name]; return n; });
  };
  const saveEdit = async (name: string) => {
    if (!draft.trim()) return;
    await onSave({ ...looks, [name]: draft.trim() });
    setOpen(null);
  };
  const keep = async (name: string) => {
    setErr("");
    try {
      await api.keepLook(convId, name);
      setKept((k) => [...k, name]);
      setOpen(null);
      onChanged();
    } catch (e) { setErr(e instanceof Error ? e.message : String(e)); }
  };

  return (
    <div className="looks">
      <b>People in this story</b>
      <div className="looks-hint">The AI made these people up. Burrow remembers what each one looks like and uses it in
        every picture, so they stay the same. This is saved with the chat. Press <b>Save to Characters</b> to keep
        someone for good and use them in other chats too.</div>
      {Object.entries(looks).map(([name, look]) => (
        <div className="look-row" key={name}>
          <div className="look-head">
            <b>{name}</b>
            <span className="look-text">{look}</span>
          </div>
          {open === name ? (
            <div className="look-edit">
              <label htmlFor={`look-${name}`}>What {name} looks like (short words, commas between them)</label>
              <textarea id={`look-${name}`} rows={3} value={draft} onChange={(e) => setDraft(e.target.value)} maxLength={400} />
              <div className="look-btns">
                <button className="btn small primary" disabled={!draft.trim()} onClick={() => saveEdit(name)}>Save changes</button>
                <button className="btn small" onClick={() => setOpen(null)}>Cancel</button>
              </div>
            </div>
          ) : (
            <div className="look-btns">
              <button className="btn small" onClick={() => { setOpen(name); setDraft(look); }}>Change look</button>
              <button className="btn small" onClick={() => keep(name)}>Save to Characters</button>
              <button className="btn small" onClick={() => forget(name)}>Forget</button>
            </div>
          )}
        </div>
      ))}
      {Object.keys(gone).map((name) => (
        <div className="look-row gone" key={name}>
          <span>Burrow is no longer keeping <b>{name}</b>'s look, so new pictures of them may look different.</span>
          <button className="btn small primary" onClick={() => bringBack(name)}>{undo[name] ? "Undo" : "Bring back"}</button>
        </div>
      ))}
      {kept.map((name) => (
        <div className="look-row gone" key={name}>
          <span><b>{name}</b> is now saved in Characters and keeps this look in every chat.</span>
          <button className="btn small" onClick={() => go("characters")}>Open Characters</button>
        </div>
      ))}
      {err && <div className="look-err" role="alert">{err}</div>}
    </div>
  );
}
