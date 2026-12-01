import { useCallback, useEffect, useRef, useState } from "react";
import { Manuscript, Project, WriteAction, api, fmtAgo, streamAssist } from "../api";
import { IconBook, IconCheck, IconDownload, IconPlus, IconRefresh, IconStop, IconTrash, IconUpload, IconX } from "../components/icons";
import { ErrorNote } from "../components/CopyForClaude";
import { Modal } from "../components/Modal";

type Go = (page: string, id?: string) => void;

const ACTIONS: { key: WriteAction; label: string; hint: string }[] = [
  { key: "rewrite", label: "Rewrite", hint: "Smoother sentences and stronger words, same length" },
  { key: "expand", label: "Expand", hint: "More detail, senses and feelings: about twice as long" },
  { key: "shorten", label: "Shorten", hint: "Tighter: about half as long" },
  { key: "polish", label: "Fix mistakes", hint: "Spelling, grammar and clumsy bits only. Keeps your style" },
  { key: "dialogue", label: "More dialogue", hint: "Let the characters show it by talking" },
  { key: "continue", label: "Keep writing", hint: "Writes the next few paragraphs from where the text (or your cursor) stops" },
];

const words = (t: string) => (t.match(/\S+/g) || []).length;

/** The paragraph around the cursor, when nothing is selected (blank lines split paragraphs). */
function rangeFor(text: string, start: number, end: number): [number, number] {
  if (start !== end) return [start, end];
  const a = text.lastIndexOf("\n\n", Math.max(start - 1, 0));
  const b = text.indexOf("\n\n", start);
  return [a >= 0 && a < start ? a + 2 : 0, b >= 0 ? b : text.length];
}

/** Sidebar page "Write": your manuscripts. With an id: the editor. */
export function WritePage({ id, go }: { id: string | null; go: Go }) {
  if (id) return <Editor key={id} id={id} go={go} />;
  return <WriteList go={go} />;
}

function WriteList({ go }: { go: Go }) {
  const [list, setList] = useState<Manuscript[] | null>(null);
  const [err, setErr] = useState("");
  const file = useRef<HTMLInputElement>(null);
  useEffect(() => { api.manuscripts().then(setList).catch((e) => setErr(e.message)); }, []);
  const make = async (body: Parameters<typeof api.newManuscript>[0]) => {
    try { const m = await api.newManuscript(body); go("write", m.id); } catch (e) { setErr((e as Error).message); }
  };
  const importFile = async (f: File) => {
    if (f.size > 3_000_000) { setErr("That file is too big (3 MB of text at most)."); return; }
    make({ title: f.name.replace(/\.(txt|md|markdown)$/i, ""), text: await f.text() });
  };
  return (
    <>
      <div className="topbar"><h1>Write</h1></div>
      <div className="page narrow">
        <div>
          <p className="muted" style={{ marginTop: 0 }}>Write your own story, with the AI as your editor. Select a passage (or just click in a
            paragraph) and ask it to rewrite, expand, shorten or fix it, or to keep writing. Its suggestion shows up beside your
            text, and nothing changes until you press <b>Use it</b>.</p>
          <div className="row wrap" style={{ gap: 8, marginBottom: 16 }}>
            <button className="btn primary" onClick={() => make({})}><IconPlus /> New story</button>
            <button className="btn" onClick={() => file.current?.click()}><IconUpload /> Open a .txt or .md file</button>
            <input ref={file} type="file" accept=".txt,.md,.markdown,text/plain,text/markdown" hidden
              onChange={(e) => { const f = e.target.files?.[0]; if (f) importFile(f); e.target.value = ""; }} />
          </div>
          {err && <ErrorNote>{err}</ErrorNote>}
          {list && list.length === 0 && <p className="muted">No stories yet. Tip: in any chat, the download button at the top has
            <b> Open in Write</b>, which turns that chat's story into a manuscript you can edit.</p>}
          <div className="list">
            {list?.map((m) => (
              <div className="item clickable" key={m.id} onClick={() => go("write", m.id)}>
                <IconBook />
                <div className="grow" style={{ minWidth: 0 }}>
                  <div><strong>{m.title}</strong></div>
                  <div className="faint small ellipsis">{m.preview || "Empty"}</div>
                </div>
                <span className="faint small">{m.words.toLocaleString()} words · {fmtAgo(m.updated_at)}</span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </>
  );
}

type Suggestion = { action: WriteAction; start: number; end: number; original: string; text: string;
  state: "writing" | "ready" | "error"; detail?: string; instruction: string };

function Editor({ id, go }: { id: string; go: Go }) {
  const [m, setM] = useState<Manuscript | null>(null);
  const [text, setText] = useState("");
  const [title, setTitle] = useState("");
  const [projects, setProjects] = useState<Project[]>([]);
  const [saved, setSaved] = useState<"saved" | "saving" | "unsaved" | "error">("saved");
  const [err, setErr] = useState("");
  const [sel, setSel] = useState<[number, number]>([0, 0]);
  const [touched, setTouched] = useState(false);
  const [instruction, setInstruction] = useState("");
  const [sug, setSug] = useState<Suggestion | null>(null);
  const [undo, setUndo] = useState<string[]>([]);
  const [redo, setRedo] = useState<string[]>([]);
  const [confirmDel, setConfirmDel] = useState(false);
  const area = useRef<HTMLTextAreaElement>(null);
  const abort = useRef<(() => void) | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const latest = useRef({ text: "", title: "" });

  useEffect(() => {
    api.manuscript(id).then((x) => { setM(x); setText(x.text || ""); setTitle(x.title); latest.current = { text: x.text || "", title: x.title }; })
      .catch((e) => setErr(e.message));
    api.projects().then(setProjects).catch(() => {});
  }, [id]);

  const save = useCallback(async () => {
    window.clearTimeout(timer.current);
    setSaved("saving");
    try { await api.saveManuscript(id, latest.current); setSaved("saved"); } catch { setSaved("error"); }
  }, [id]);
  const later = () => { setSaved("unsaved"); window.clearTimeout(timer.current); timer.current = window.setTimeout(save, 1200); };
  const dirty = useRef(false);
  useEffect(() => { dirty.current = saved === "unsaved"; }, [saved]);
  useEffect(() => () => { // leaving the page: save what's left
    window.clearTimeout(timer.current);
    abort.current?.();
    if (dirty.current) api.saveManuscript(id, latest.current).catch(() => {});
  }, [id]);
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => { if (saved !== "saved") e.preventDefault(); };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [saved]);

  const change = (t: string) => { setText(t); latest.current.text = t; later(); };
  const readSel = () => { const a = area.current; if (a) setSel([a.selectionStart, a.selectionEnd]); };

  const ask = (action: WriteAction, again?: Suggestion) => {
    if (!m) return;
    abort.current?.();
    let start: number, end: number;
    if (again) { start = again.start; end = again.end; }
    else if (action === "continue") { start = end = touched ? sel[1] : text.length; }
    else {
      [start, end] = rangeFor(text, sel[0], sel[1]);
      if (!text.slice(start, end).trim()) { setErr("Select some text first, or click inside a paragraph."); return; }
    }
    const instr = again ? again.instruction : instruction.trim();
    if (action === "custom" && !instr) { setErr("Type what to change first."); return; }
    setErr("");
    const s: Suggestion = { action, start, end, original: text.slice(start, end), text: "", state: "writing", instruction: instr };
    setSug(s);
    let out = "";
    const h = streamAssist(id, { action, text, start, end, instruction: instr }, (e) => {
      if (e.type === "content") { out += e.text; setSug((x) => (x ? { ...x, text: out } : x)); }
      else if (e.type === "error") setSug((x) => (x ? { ...x, state: "error", detail: e.detail } : x));
      else if (e.type === "done") setSug((x) => (x ? { ...x, state: "ready", text: out.trim() } : x));
    });
    abort.current = h.abort;
  };

  const stop = () => { abort.current?.(); abort.current = null; setSug((x) => (x ? { ...x, state: "ready", text: x.text.trim() } : x)); };

  const accept = () => {
    if (!sug || !sug.text.trim()) return;
    // the text may have changed while the AI wrote: only replace if the passage is still where it was
    if (text.slice(sug.start, sug.end) !== sug.original) { setErr("The text changed while the AI was writing. Press Try again."); return; }
    let piece = sug.text.trim();
    if (sug.action === "continue") {
      const before = text.slice(0, sug.start);
      const gap = !before.trim() ? "" : before.endsWith("\n\n") ? "" : before.endsWith("\n") ? "\n" : "\n\n";
      piece = gap + piece + (text.slice(sug.end).startsWith("\n") || sug.end === text.length ? "" : "\n\n");
    }
    const next = text.slice(0, sug.start) + piece + text.slice(sug.end);
    setUndo([...undo.slice(-49), text]);
    setRedo([]);
    change(next);
    setSug(null);
    const pos = sug.start + piece.length;
    requestAnimationFrame(() => { const a = area.current; if (a) { a.focus(); a.setSelectionRange(sug.start, pos); setSel([sug.start, pos]); } });
  };

  const back = () => { if (!undo.length) return; setRedo([...redo, text]); change(undo[undo.length - 1]); setUndo(undo.slice(0, -1)); };
  const fwd = () => { if (!redo.length) return; setUndo([...undo, text]); change(redo[redo.length - 1]); setRedo(redo.slice(0, -1)); };

  const download = (ext: "md" | "txt") => {
    const body = ext === "md" ? `# ${title}\n\n${text}\n` : `${title}\n\n${text}\n`;
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([body], { type: "text/plain;charset=utf-8" }));
    a.download = `${title.replace(/[\\/:*?"<>|]+/g, "").trim() || "story"}.${ext}`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  };

  if (!m) return <><div className="topbar"><h1>Write</h1></div><div className="page">{err ? <ErrorNote>{err}</ErrorNote> : <span className="spinner" />}</div></>;
  const selWords = sel[0] !== sel[1] ? words(text.slice(sel[0], sel[1])) : 0;
  const busy = sug?.state === "writing";
  return (
    <>
      <div className="topbar">
        <h1 className="row" style={{ gap: 6 }}>
          <button className="crumb" onClick={() => go("write")}><IconBook className="ico" />Write</button><span className="crumb-sep">/</span>
          <input className="title-input" value={title} maxLength={200} aria-label="Title"
            onChange={(e) => { setTitle(e.target.value); latest.current.title = e.target.value; later(); }} />
        </h1>
        <span className="faint small">{words(text).toLocaleString()} words{selWords ? ` · ${selWords} selected` : ""}</span>
        <span className={"small " + (saved === "error" ? "bad-text" : "faint")}>{saved === "saved" ? "Saved" : saved === "saving" ? "Saving…" : saved === "error" ? "Couldn't save" : "…"}</span>
        <select value={m.project_id || ""} title="Pick a project so the AI knows its characters and notes" aria-label="Project"
          onChange={async (e) => { const v = e.target.value; setM({ ...m, project_id: v || null }); await api.saveManuscript(id, { project_id: v }).catch((x) => setErr(x.message)); }}>
          <option value="">No project</option>
          {projects.map((p) => <option key={p.id} value={p.id}>World: {p.name}</option>)}
        </select>
        <button className="icon-btn" title="Download as Markdown (.md)" onClick={() => download("md")}><IconDownload /></button>
        <button className="icon-btn" title="Delete this story" onClick={() => setConfirmDel(true)}><IconTrash /></button>
      </div>
      <div className="write-wrap">
        <div className="write-main">
          <div className="write-tools" onMouseDown={(e) => { if ((e.target as HTMLElement).closest("button")) e.preventDefault(); }}>
            {ACTIONS.map((a) => <button key={a.key} className="btn small" title={a.hint} disabled={busy} onClick={() => ask(a.key)}>{a.label}</button>)}
            <span className="sep" />
            <button className="btn small ghost" title="Undo the last AI change" disabled={!undo.length} onClick={back}>Undo</button>
            <button className="btn small ghost" title="Redo" disabled={!redo.length} onClick={fwd}>Redo</button>
          </div>
          <div className="row" style={{ gap: 8, marginBottom: 10 }}>
            <input type="text" className="grow" value={instruction} maxLength={1000}
              placeholder={'Or say what to change, e.g. "make her angrier" or "set it at night in the rain"'}
              onChange={(e) => setInstruction(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && instruction.trim() && !busy) ask("custom"); }} />
            <button className="btn small" disabled={!instruction.trim() || busy} onClick={() => ask("custom")}>Change it</button>
          </div>
          <textarea ref={area} className="manuscript" value={text} spellCheck
            placeholder="Start writing here. Leave a blank line between paragraphs."
            onChange={(e) => change(e.target.value)} onSelect={readSel} onClick={() => setTouched(true)} onKeyUp={readSel}
            onBlur={() => { if (saved === "unsaved") save(); }} />
          <p className="faint small" style={{ margin: "6px 2px 0" }}>
            {sel[0] !== sel[1] ? "The buttons work on your selection." : text.trim() ? `Nothing selected: the buttons work on the paragraph your cursor is in. "Keep writing" continues from ${touched ? "your cursor" : "the end"}.` : "Tip: press Keep writing on an empty page and the AI starts the story (set a project first so it knows the world)."}
          </p>
          {err && <ErrorNote>{err}</ErrorNote>}
        </div>
        {sug && (
          <aside className="write-side">
            <div className="row" style={{ justifyContent: "space-between" }}>
              <strong>{sug.action === "continue" ? "Next part" : sug.action === "custom" ? "Changed" : ACTIONS.find((a) => a.key === sug.action)?.label}</strong>
              <button className="icon-btn" title="Discard" onClick={() => { abort.current?.(); setSug(null); }}><IconX /></button>
            </div>
            {sug.original && <details className="write-orig"><summary className="faint small">Your original ({words(sug.original)} words)</summary><p>{sug.original}</p></details>}
            {sug.state === "error" ? <ErrorNote>{sug.detail}</ErrorNote> : (
              <div className="write-sug">{sug.text || <span className="row muted"><span className="spinner" /> Writing…</span>}</div>
            )}
            <div className="row wrap" style={{ gap: 8 }}>
              {busy ? <button className="btn small" onClick={stop}><IconStop /> Stop</button> : <>
                <button className="btn primary small" disabled={!sug.text.trim()} onClick={accept}><IconCheck /> Use it</button>
                <button className="btn small" onClick={() => ask(sug.action, sug)}><IconRefresh /> Try again</button>
                <button className="btn small ghost" onClick={() => setSug(null)}>Discard</button>
              </>}
            </div>
            {!busy && sug.text && <span className="faint small">{words(sug.text)} words</span>}
          </aside>
        )}
      </div>
      {confirmDel && (
        <Modal title="Delete this story?" onClose={() => setConfirmDel(false)}>
          <p>"{title}" ({words(text).toLocaleString()} words) will be deleted. Download it first if you want a copy.</p>
          <div className="row">
            <button className="btn danger" onClick={async () => { window.clearTimeout(timer.current); dirty.current = false; setSaved("saved"); await api.deleteManuscript(id); go("write"); }}>Delete</button>
            <button className="btn ghost" onClick={() => download("txt")}>Download .txt</button>
            <button className="btn ghost" onClick={() => setConfirmDel(false)}>Cancel</button>
          </div>
        </Modal>
      )}
    </>
  );
}
