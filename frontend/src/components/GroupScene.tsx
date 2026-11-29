import { useState } from "react";
import { Character, Conversation, api } from "../api";
import { IconUsers, IconX } from "./icons";
import { Glyph } from "./glyphs";

/** Group scenes: several characters in one chat. You choose who answers next, or leave it on Auto. */
export const groupIds = (conv: Conversation | null): string[] =>
  ((conv?.settings as Record<string, unknown> | undefined)?.group as string[] | undefined) ?? [];

export function GroupPill({ conv, open, onToggle }: { conv: Conversation; open: boolean; onToggle: () => void }) {
  const n = groupIds(conv).length;
  return (
    <button className={"pill" + (n || open ? " on" : "")} onClick={onToggle} aria-pressed={open}
      title={n ? `Group scene with ${n} characters` : "Group scene: add more characters to this chat"}>
      <IconUsers className="ico" /> {n ? `Group (${n})` : "Group"}</button>
  );
}

export function GroupPicker({ conv, chars, onSaved, onClose }: {
  conv: Conversation; chars: Character[]; onSaved: (c: Conversation) => void; onClose: () => void;
}) {
  const start = groupIds(conv).length ? groupIds(conv) : (conv.character_id ? [conv.character_id] : []);
  const [ids, setIds] = useState<string[]>(start);
  const [busy, setBusy] = useState(false);
  const toggle = (id: string) => setIds((x) => (x.includes(id) ? x.filter((y) => y !== id) : [...x, id]));
  const save = async (list: string[]) => {
    setBusy(true);
    try { onSaved(await api.setGroup(conv.id, list)); onClose(); } finally { setBusy(false); }
  };
  return (
    <div className="think-note director">
      <IconUsers className="ico" />
      <div className="grow">
        <strong>Group scene</strong>
        <div className="hint">Tick two or more characters. They take turns answering, each in their own voice. Name someone in
          your message to have them answer, or pick who goes next above the message box.</div>
        <div className="chip-row">
          {chars.map((c) => (
            <button key={c.id} className={"chip" + (ids.includes(c.id) ? " on" : "")} onClick={() => toggle(c.id)}>
              <Glyph v={c.avatar} label={c.name} /> {c.name}</button>
          ))}
        </div>
        <div className="row" style={{ marginTop: 6 }}>
          <button className="btn small primary" disabled={busy || ids.length < 2} onClick={() => save(ids)}>
            {ids.length < 2 ? "Pick at least 2" : `Start group scene (${ids.length})`}</button>
          {groupIds(conv).length > 0 && <button className="btn small ghost" disabled={busy} onClick={() => save([])}>Back to one character</button>}
        </div>
      </div>
      <button className="icon-btn" onClick={onClose} aria-label="Close" title="Close"><IconX className="ico" /></button>
    </div>
  );
}

export function NextSpeaker({ members, value, onChange }: { members: Character[]; value: string; onChange: (id: string) => void }) {
  return (
    <div className="next-speaker">
      <span className="faint small">Who answers:</span>
      <button className={"chip" + (value === "" ? " on" : "")} onClick={() => onChange("")} title="Burrow picks: whoever you named, or the next in turn">Auto</button>
      {members.map((m) => (
        <button key={m.id} className={"chip" + (value === m.id ? " on" : "")} onClick={() => onChange(m.id)}><Glyph v={m.avatar} label={m.name} /> {m.name}</button>
      ))}
    </div>
  );
}
