import { useEffect, useState } from "react";
import { Conversation, api } from "../api";
import { IconClapper, IconX } from "./icons";

/** The director's note: a few words on where the story should go next. Quietly steers every reply until changed. */
export function directorNote(conv: Conversation | null): string {
  return String((conv?.settings as Record<string, unknown> | undefined)?.director_note ?? "");
}

export function DirectorPill({ conv, open, onToggle }: { conv: Conversation; open: boolean; onToggle: () => void }) {
  const on = !!directorNote(conv).trim();
  return (
    <button className={"pill" + (on || open ? " on" : "")} onClick={onToggle} aria-pressed={open}
      title={on ? `Director's note: ${directorNote(conv)}` : "Director's note: tell the AI where the story should go next"}>
      <IconClapper className="ico" /> Director</button>
  );
}

export function DirectorBox({ conv, onSaved, onClose }: { conv: Conversation; onSaved: (c: Conversation) => void; onClose: () => void }) {
  const [text, setText] = useState(directorNote(conv));
  const [busy, setBusy] = useState(false);
  useEffect(() => { setText(directorNote(conv)); }, [conv.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const save = async (value: string) => {
    setBusy(true);
    try {
      const c = await api.patchConversation(conv.id, { settings: { ...conv.settings, director_note: value.trim() } });
      onSaved(c); onClose();
    } finally { setBusy(false); }
  };
  return (
    <div className="think-note director">
      <IconClapper className="ico" />
      <div className="grow">
        <strong>Director's note</strong>
        <div className="hint">Where should the story go next? The AI follows this in every reply until you change or clear it.
          It never mentions the note.</div>
        <textarea rows={2} value={text} onChange={(e) => setText(e.target.value)} autoFocus
          placeholder="e.g. A storm traps them in the tavern tonight. Keep it slow and tense, lots of dialogue."
          onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) save(text); }} />
        <div className="row" style={{ marginTop: 6 }}>
          <button className="btn small primary" disabled={busy} onClick={() => save(text)}>Save note</button>
          {directorNote(conv) && <button className="btn small ghost" disabled={busy} onClick={() => save("")}>Clear</button>}
        </div>
      </div>
      <button className="icon-btn" onClick={onClose} aria-label="Close" title="Close"><IconX className="ico" /></button>
    </div>
  );
}
