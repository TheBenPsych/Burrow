import { useEffect, useState } from "react";
import { req } from "../api";
import { ErrorNote } from "./CopyForClaude";
import { Modal } from "./Modal";
import { toast } from "./Toast";
import { IconEdit, IconPlus, IconTrash } from "./icons";

// v0.30.0: the prompt library. Messages you use often, saved once, dropped into the message box from the + menu.

export type SavedPrompt = { id: string; title: string; text: string };

/** Put a prompt in the message box and select its first {blank}, so typing replaces it. */
export function fillComposer(text: string, setText: (t: string) => void) {
  setText(text);
  setTimeout(() => {
    const ta = document.querySelector<HTMLTextAreaElement>(".composer textarea");
    if (!ta) return;
    ta.focus();
    const m = /\{[^}\n]{1,60}\}/.exec(text);
    if (m) ta.setSelectionRange(m.index, m.index + m[0].length);
    else ta.setSelectionRange(text.length, text.length);
  }, 30);
}

export function PromptsDialog({ onPick, onClose, start }: { onPick: (text: string) => void; onClose: () => void; start?: string }) {
  const [items, setItems] = useState<SavedPrompt[] | null>(null);
  const [q, setQ] = useState("");
  const [edit, setEdit] = useState<Partial<SavedPrompt> | null>(start ? { title: "", text: start } : null);
  const [err, setErr] = useState("");
  useEffect(() => { req<SavedPrompt[]>("GET", "/api/prompts").then(setItems).catch((e) => setErr(e.message)); }, []);
  const save = async () => {
    if (!edit) return;
    const body = { title: (edit.title || "").trim() || (edit.text || "").trim().split("\n")[0].slice(0, 60), text: edit.text || "" };
    try {
      setItems(await req<SavedPrompt[]>(edit.id ? "PUT" : "POST", edit.id ? `/api/prompts/${edit.id}` : "/api/prompts", body));
      setEdit(null); setErr(""); toast("Prompt saved");
    } catch (e) { setErr((e as Error).message); }
  };
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  const shown = (items || []).filter((p) => words.every((w) => (p.title + " " + p.text).toLowerCase().includes(w)));
  return (
    <Modal title={edit ? (edit.id ? "Edit prompt" : "Save a prompt") : "Prompt library"} onClose={edit && !start ? () => setEdit(null) : onClose}>
      {!edit ? <>
        <p className="hint" style={{ marginTop: 0 }}>Click one to put it in the message box. Words in {"{curly brackets}"} are blanks: the
          first one is selected, so you can type over it.</p>
        <input type="text" className="prompt-search" placeholder="Search your prompts" value={q} autoFocus onChange={(e) => setQ(e.target.value)} />
        <div className="prompt-list">
          {shown.map((p) => (
            <div key={p.id} className="prompt-row">
              <button className="prompt-use" onClick={() => { onPick(p.text); onClose(); }}>
                <b>{p.title}</b><small>{p.text}</small></button>
              <button className="icon-btn" title="Edit" aria-label="Edit" onClick={() => setEdit(p)}><IconEdit /></button>
              <button className="icon-btn" title="Delete" aria-label="Delete" onClick={async () => { setItems(await req<SavedPrompt[]>("DELETE", `/api/prompts/${p.id}`)); toast("Prompt deleted"); }}><IconTrash /></button>
            </div>
          ))}
          {items && !shown.length && <p className="hint">{q ? "No prompts match." : "No prompts yet."}</p>}
        </div>
        <button className="btn" style={{ marginTop: 12 }} onClick={() => setEdit({ title: "", text: "" })}><IconPlus className="ico" /> New prompt</button>
      </> : <>
        <label className="field"><span>Name</span>
          <input type="text" value={edit.title || ""} autoFocus maxLength={80} placeholder="e.g. Weekly meal plan" onChange={(e) => setEdit({ ...edit, title: e.target.value })} /></label>
        <label className="field"><span>Prompt (use {"{blanks}"} for parts that change)</span>
          <textarea rows={7} value={edit.text || ""} maxLength={8000} placeholder="e.g. Plan dinners for {number} people this week. We don't eat {foods}."
            onChange={(e) => setEdit({ ...edit, text: e.target.value })} /></label>
        {err && <ErrorNote>{err}</ErrorNote>}
        <div className="row" style={{ marginTop: 8 }}>
          <button className="btn primary" disabled={!(edit.text || "").trim()} onClick={save}>Save prompt</button>
          <button className="btn ghost" onClick={() => (start ? onClose() : setEdit(null))}>Cancel</button>
        </div>
      </>}
      {err && !edit && <ErrorNote>{err}</ErrorNote>}
    </Modal>
  );
}
