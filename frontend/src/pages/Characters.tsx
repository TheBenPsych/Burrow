import { useEffect, useState } from "react";
import { Character, api } from "../api";
import { IconPlus } from "../components/icons";
import { Modal } from "../components/Modal";

const EMPTY: Omit<Character, "id"> = { name: "", avatar: "🙂", description: "", system_prompt: "", greeting: "", look: "" };
const AVATARS = ["🙂", "🦊", "📖", "🧝", "🧙", "🐉", "🤖", "👩‍🚀", "🕵️", "🧛", "🦄", "🐺", "👑", "⚔️", "🌙", "🔥"];

export function CharactersPage({ onChat }: { onChat: (characterId: string) => void }) {
  const [chars, setChars] = useState<Character[]>([]);
  const [edit, setEdit] = useState<(Omit<Character, "id"> & { id?: string }) | null>(null);
  const [err, setErr] = useState("");
  const reload = () => api.characters().then(setChars).catch((e) => setErr(e.message));
  useEffect(() => { reload(); }, []);

  const save = async () => {
    if (!edit) return;
    try {
      const { id, ...body } = edit;
      if (id) await api.updateCharacter(id, body); else await api.createCharacter(body);
      setEdit(null); reload();
    } catch (e) { setErr((e as Error).message); }
  };

  return (
    <>
      <div className="topbar"><h1>Characters</h1>
        <button className="btn primary" onClick={() => setEdit({ ...EMPTY })}><IconPlus /> New character</button></div>
      <div className="page narrow">
        <div>
          <p className="muted" style={{ marginTop: 0 }}>A character is a saved personality: who the AI is, how it talks, and how it says hello.
            Start a chat with one and it stays in character. (Picture memory for characters arrives in Stage 4.)</p>
          {err && <div className="notice bad">{err}</div>}
          <div className="chars">
            {chars.map((c) => (
              <div className="char" key={c.id}>
                <div className="face">{c.avatar}</div>
                <strong>{c.name}</strong>
                <div className="desc">{c.description || <span className="faint">No description</span>}</div>
                <div className="row">
                  <button className="btn small primary" onClick={() => onChat(c.id)}>Chat</button>
                  <button className="btn small" onClick={() => setEdit({ ...c })}>Edit</button>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
      {edit && (
        <Modal title={edit.id ? `Edit ${edit.name}` : "New character"} onClose={() => setEdit(null)}>
          <div className="row" style={{ alignItems: "flex-start", gap: 16 }}>
            <label className="field" style={{ width: 90 }}><span>Picture</span>
              <select value={edit.avatar} onChange={(e) => setEdit({ ...edit, avatar: e.target.value })} style={{ width: "100%", fontSize: 20 }}>
                {AVATARS.map((a) => <option key={a}>{a}</option>)}
              </select></label>
            <label className="field grow"><span>Name</span>
              <input type="text" value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} placeholder="e.g. Captain Mira" /></label>
          </div>
          <label className="field"><span>Short description (just for you)</span>
            <input type="text" value={edit.description} onChange={(e) => setEdit({ ...edit, description: e.target.value })} /></label>
          <label className="field"><span>Personality and instructions</span>
            <textarea rows={7} value={edit.system_prompt} onChange={(e) => setEdit({ ...edit, system_prompt: e.target.value })}
              placeholder={"Describe who they are, how they look, how they talk, and any rules.\ne.g. You are Captain Mira, a sharp-tongued sky pirate with silver hair and a scar over one eye..."} /></label>
          <label className="field"><span>First message (optional)</span>
            <textarea rows={3} value={edit.greeting} onChange={(e) => setEdit({ ...edit, greeting: e.target.value })} /></label>
          <label className="field"><span>Appearance for pictures (optional)</span>
            <textarea rows={3} value={edit.look || ""} onChange={(e) => setEdit({ ...edit, look: e.target.value })}
              placeholder="adult, young woman, long wavy pink hair, green eyes, mole under left eye, cream sweater, denim apron" />
            <span className="hint" style={{ display: "block", marginTop: 4 }}>Tags, used word for word in every picture of this
              character so they look the same each time. Start with "adult", then hair, eyes, one standout feature and the
              full outfit. No ages in numbers.</span></label>
          <div className="row">
            {edit.id && <button className="btn danger" onClick={async () => { await api.deleteCharacter(edit.id!); setEdit(null); reload(); }}>Delete</button>}
            <span className="grow" />
            <button className="btn ghost" onClick={() => setEdit(null)}>Cancel</button>
            <button className="btn primary" disabled={!edit.name.trim()} onClick={save}>Save</button>
          </div>
        </Modal>
      )}
    </>
  );
}
