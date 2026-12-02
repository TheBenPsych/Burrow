import { useEffect, useState } from "react";
import { ReplyStyle, StylesInfo, api } from "../api";
import { ErrorNote } from "./CopyForClaude";
import { Modal } from "./Modal";
import { toast } from "./Toast";
import { IconEdit, IconPlus, IconTrash } from "./icons";

// v0.22.0: reply styles (like Claude's Styles) and your profile (like Claude's personal preferences).

let cache: StylesInfo | null = null;
const subs = new Set<(s: StylesInfo) => void>();
export function loadStyles(): Promise<StylesInfo> {
  return api.styles().then((s) => { cache = s; subs.forEach((f) => f(s)); return s; });
}
export function useStyles(): StylesInfo | null {
  const [s, setS] = useState<StylesInfo | null>(cache);
  useEffect(() => { subs.add(setS); if (!cache) loadStyles().catch(() => {}); return () => { subs.delete(setS); }; }, []);
  return s;
}
const share = (s: StylesInfo) => { cache = s; subs.forEach((f) => f(s)); };

export function StylesDialog({ onClose }: { onClose: () => void }) {
  const info = useStyles();
  const [edit, setEdit] = useState<Partial<ReplyStyle> | null>(null);
  const [err, setErr] = useState("");
  const save = async () => {
    if (!edit) return;
    try {
      const body = { name: (edit.name || "").trim() || "My style", text: edit.text || "", sample: edit.sample || "" };
      share(edit.id ? await api.editStyle(edit.id, body) : await api.addStyle(body));
      setEdit(null); setErr(""); toast("Style saved");
    } catch (e) { setErr((e as Error).message); }
  };
  return (
    <Modal title={edit ? (edit.id ? "Edit style" : "New style") : "Reply styles"} onClose={edit ? () => setEdit(null) : onClose}>
      {!edit ? <>
        <p className="hint" style={{ marginTop: 0 }}>A style changes how the AI writes, not what it knows. Pick one for a chat in the
          {" "}<b>+</b> menu. The one marked <b>Default</b> is used for new chats.</p>
        <div className="style-rows">
          {(info?.styles || []).map((s) => (
            <div key={s.id} className="style-row">
              <div className="grow"><b>{s.name}</b><small>{s.blurb || s.text || (s.sample ? "Copies a writing sample" : "")}</small></div>
              {info?.default === s.id
                ? <span className="badge accent">Default</span>
                : <button className="btn small ghost" onClick={async () => share(await api.setDefaultStyle(s.id))}>Make default</button>}
              {s.custom && <>
                <button className="icon-btn" title="Edit" aria-label="Edit" onClick={() => setEdit(s)}><IconEdit /></button>
                <button className="icon-btn" title="Delete" aria-label="Delete" onClick={async () => { share(await api.deleteStyle(s.id)); toast("Style deleted"); }}><IconTrash /></button>
              </>}
            </div>
          ))}
        </div>
        <button className="btn" style={{ marginTop: 12 }} onClick={() => setEdit({ name: "", text: "", sample: "" })}><IconPlus className="ico" /> Make your own style</button>
      </> : <>
        <label className="field"><span>Name</span>
          <input type="text" value={edit.name || ""} autoFocus maxLength={40} placeholder="e.g. Cozy narrator" onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></label>
        <label className="field"><span>Describe how replies should sound</span>
          <textarea rows={4} value={edit.text || ""} maxLength={2000} placeholder="e.g. Warm and playful, short paragraphs, lots of sensory detail, no lists."
            onChange={(e) => setEdit({ ...edit, text: e.target.value })} /></label>
        <label className="field"><span>Or paste some writing to copy its voice (optional)</span>
          <textarea rows={6} value={edit.sample || ""} maxLength={6000} placeholder="Paste a few paragraphs you like: your own writing, or a style you enjoy."
            onChange={(e) => setEdit({ ...edit, sample: e.target.value })} /></label>
        {err && <ErrorNote>{err}</ErrorNote>}
        <div className="row" style={{ marginTop: 8 }}>
          <button className="btn primary" onClick={save}>Save style</button>
          <button className="btn ghost" onClick={() => setEdit(null)}>Cancel</button>
        </div>
      </>}
    </Modal>
  );
}

/** Settings → Chat: what you do and how you like answers. Goes into every chat. */
export function ProfileCard() {
  const [p, setP] = useState<{ work: string; prefs: string } | null>(null);
  const [dirty, setDirty] = useState(false);
  const [styles, setStyles] = useState(false);
  useEffect(() => { api.profile().then(setP).catch(() => {}); }, []);
  if (!p) return null;
  return (
    <div className="card">
      <h2>Your profile</h2>
      <p className="hint" style={{ marginTop: 0 }}>Shared with every chat, so you don't have to repeat yourself. Your name is under
        {" "}<b>About you</b>.</p>
      <label className="field"><span>What do you do, or what are you into?</span>
        <input type="text" value={p.work} maxLength={600} placeholder="e.g. I write fantasy stories and I'm learning to make Minecraft mods"
          onChange={(e) => { setP({ ...p, work: e.target.value }); setDirty(true); }} /></label>
      <label className="field"><span>How do you like answers?</span>
        <textarea rows={3} value={p.prefs} maxLength={2000} placeholder="e.g. Explain things simply, step by step. Use short paragraphs. I'm on Windows."
          onChange={(e) => { setP({ ...p, prefs: e.target.value }); setDirty(true); }} /></label>
      <div className="row" style={{ gap: 8 }}>
        {dirty && <button className="btn small primary" onClick={async () => { setP(await api.saveProfile(p)); setDirty(false); toast("Saved"); }}>Save profile</button>}
        <button className="btn small" onClick={() => setStyles(true)}>Reply styles…</button>
      </div>
      {styles && <StylesDialog onClose={() => setStyles(false)} />}
    </div>
  );
}
