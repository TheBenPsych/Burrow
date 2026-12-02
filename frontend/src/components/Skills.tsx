import { useEffect, useRef, useState } from "react";
import { req } from "../api";
import { ErrorNote } from "./CopyForClaude";
import { Modal } from "./Modal";
import { toast } from "./Toast";
import { IconDownload, IconEdit, IconPlus, IconTrash, IconUpload } from "./icons";

// v0.24.0: Skills, like Claude's: instruction packs the AI picks up by itself when your message needs them.

export type Skill = { id: string; name: string; when: string; text: string; enabled: boolean };
type SkillIn = Omit<Skill, "id" | "enabled"> & { enabled?: boolean };
const skillsApi = {
  list: () => req<Skill[]>("GET", "/api/skills"),
  add: (s: SkillIn) => req<Skill[]>("POST", "/api/skills", s),
  edit: (id: string, s: SkillIn) => req<Skill[]>("PUT", `/api/skills/${id}`, s),
  toggle: (id: string, enabled: boolean) => req<Skill[]>("PATCH", `/api/skills/${id}`, { enabled }),
  remove: (id: string) => req<Skill[]>("DELETE", `/api/skills/${id}`),
  importMd: (md: string) => req<Skill[]>("POST", "/api/skills/import", { md }),
  md: (id: string) => req<{ name: string; md: string }>("GET", `/api/skills/${id}/md`),
};

export function SkillsCard() {
  const [list, setList] = useState<Skill[] | null>(null);
  const [edit, setEdit] = useState<Partial<Skill> | null>(null);
  const [err, setErr] = useState("");
  const pick = useRef<HTMLInputElement>(null);
  useEffect(() => { skillsApi.list().then(setList).catch((e) => setErr(e.message)); }, []);
  const save = async () => {
    if (!edit) return;
    try {
      const body = { name: (edit.name || "").trim(), when: edit.when || "", text: edit.text || "", enabled: edit.enabled ?? true };
      setList(edit.id ? await skillsApi.edit(edit.id, body) : await skillsApi.add(body));
      setEdit(null); setErr(""); toast("Skill saved");
    } catch (e) { setErr((e as Error).message); }
  };
  const download = async (s: Skill) => {
    const f = await skillsApi.md(s.id);
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([f.md], { type: "text/markdown" })); a.download = f.name; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  };
  const upload = async (files: FileList | null) => {
    for (const f of Array.from(files || [])) {
      try { setList(await skillsApi.importMd(await f.text())); toast(`Added ${f.name}`); } catch (e) { setErr((e as Error).message); }
    }
  };
  return (
    <div className="card">
      <h2>Your skills</h2>
      <p className="hint" style={{ marginTop: 0 }}>For example how to lay out a
        Minecraft mod or a character sheet. The reply shows which skill it used. To use one on purpose, type <b>/</b> and its
        name, like <code>/story-outline</code>. In stories and role-play, skills are only used when you call them by name.</p>
      {err && <ErrorNote>{err}</ErrorNote>}
      <div className="skill-rows">
        {(list || []).map((s) => (
          <div key={s.id} className={"skill-row" + (s.enabled ? "" : " off")}>
            <input type="checkbox" aria-label={`Use ${s.name}`} title={s.enabled ? "On (click to switch off)" : "Off (click to switch on)"}
              checked={s.enabled} onChange={async () => setList(await skillsApi.toggle(s.id, !s.enabled))} />
            <div className="grow"><b>{s.name}</b><small>{s.when || "Only when called by name"}</small></div>
            <button className="icon-btn" title="Download as SKILL.md" aria-label="Download" onClick={() => download(s)}><IconDownload /></button>
            <button className="icon-btn" title="Edit" aria-label="Edit" onClick={() => setEdit(s)}><IconEdit /></button>
            <button className="icon-btn" title="Delete" aria-label="Delete" onClick={async () => { setList(await skillsApi.remove(s.id)); toast("Skill deleted"); }}><IconTrash /></button>
          </div>
        ))}
      </div>
      <div className="row" style={{ gap: 8, marginTop: 10 }}>
        <button className="btn small" onClick={() => setEdit({ name: "", when: "", text: "", enabled: true })}><IconPlus className="ico" /> New skill</button>
        <button className="btn small ghost" onClick={() => pick.current?.click()} title="Add a SKILL.md file, for example one shared by a friend">
          <IconUpload className="ico" /> Add a SKILL.md file</button>
        <input ref={pick} type="file" accept=".md,.markdown,.txt" multiple hidden onChange={(e) => { upload(e.target.files); e.target.value = ""; }} />
      </div>
      {edit && (
        <Modal title={edit.id ? "Edit skill" : "New skill"} onClose={() => setEdit(null)}>
          <label className="field"><span>Name</span>
            <input type="text" value={edit.name || ""} autoFocus maxLength={60} placeholder="e.g. Recipe card" onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></label>
          <label className="field"><span>Use it when the message is about… (words, the more the better)</span>
            <input type="text" value={edit.when || ""} maxLength={600} placeholder="e.g. recipe cooking dinner ingredients baking"
              onChange={(e) => setEdit({ ...edit, when: e.target.value })} /></label>
          <label className="field"><span>Instructions for the AI</span>
            <textarea rows={8} value={edit.text || ""} maxLength={8000} placeholder="e.g. List the ingredients first, then numbered steps with times. Offer one swap for anything hard to find."
              onChange={(e) => setEdit({ ...edit, text: e.target.value })} /></label>
          {err && <ErrorNote>{err}</ErrorNote>}
          <div className="row" style={{ marginTop: 8 }}>
            <button className="btn primary" disabled={!edit.name?.trim() || !edit.text?.trim()} onClick={save}>Save skill</button>
            <button className="btn ghost" onClick={() => setEdit(null)}>Cancel</button>
          </div>
        </Modal>
      )}
    </div>
  );
}
