import { FromFolderDialog } from "../components/Bridges";
import { MouseEvent, useEffect, useMemo, useState } from "react";
import { ReadyNote } from "../components/ReadyNote";
import { Storage, threadsApi, tidyApi } from "../threads";
import { Character, CodeProject, InstalledModel, Project, ProjectNote, SystemInfo, api, approxTokens, fmtAgo, fmtBytes } from "../api";
import { Composer } from "../components/Composer";
import { FirstTime } from "../tutorials";
import { IconChat, IconChevronRight, IconCode, IconDots, IconDownload, IconEdit, IconFolder, IconKey, IconNote, IconPin, IconPlus, IconSearch, IconSort, IconStar, IconTrash, IconUpload, IconUsers } from "../components/icons";
import { Modal } from "../components/Modal";
import { Glyph, GlyphSvg } from "../components/glyphs";
import { IconButtonPicker, IconColorPicker, ProjectIcon } from "../components/ProjectIcon";
import { Dropdown, MenuItem } from "../components/Menu";
import { ModelMenu } from "../components/ModelMenu";
import { RecommendedSetup } from "../components/RecommendedSetup";
import { pendingFirst } from "./Chat";
import { TEXT_FILES, readNoteFile } from "../notefiles";
import { ExportOptions } from "../components/ChatExtras";
import { AudiobookDialog } from "../components/Audiobook";
import { ComicDialog } from "../components/ComicPages";
import { NovelDialog } from "../components/VisualNovel";
import { ErrorNote } from "../components/CopyForClaude";
import { FolderCard } from "../components/FolderCard";
import { ProjectGoalCard } from "../components/WorkCards";
import { toast } from "../components/Toast";



/** All projects, as a calm card grid (v0.20.0, like Claude): search, sort, starred first. */
export function ProjectsPage({ go, onChanged }: { go: (page: string, id?: string) => void; onChanged: () => void }) {
  const [list, setList] = useState<Project[] | null>(null);
  const [making, setMaking] = useState(false);
  const [fromFolder, setFromFolder] = useState(false);
  const [err, setErr] = useState("");
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<"recent" | "name">("recent");
  const [opening, setOpening] = useState(false);
  const load = () => api.projects().then(setList).catch((e) => setErr(e.message));
  const openStory = async (f: File | undefined) => {  // v0.50: a whole story someone shared
    if (!f) return;
    setErr(""); setOpening(true);
    try {
      const r = await fetch("/api/storypack", { method: "POST", body: f });
      const j = await r.json();
      if (!r.ok) throw new Error(j.detail || "Couldn't open that story file");
      toast(`Added ${j.project.name}: ${j.chats} chat${j.chats === 1 ? "" : "s"}, ${j.characters} character${j.characters === 1 ? "" : "s"}, ${j.pictures} picture${j.pictures === 1 ? "" : "s"}`);
      onChanged(); go("project", j.project.id);
    } catch (e) { setErr((e as Error).message); } finally { setOpening(false); }
  };
  useEffect(() => { load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const star = async (e: MouseEvent, p: Project) => {
    e.stopPropagation();
    try { await api.patchProject(p.id, { pinned: !p.pinned }); load(); onChanged(); } catch (x) { setErr((x as Error).message); }
  };
  const shown = useMemo(() => {
    const t = q.trim().toLowerCase();
    const l = (list || []).filter((p) => !t || `${p.name} ${p.description}`.toLowerCase().includes(t));
    return [...l].sort((a, b) => sort === "name" ? a.name.localeCompare(b.name) : (b.updated_at ?? 0) - (a.updated_at ?? 0));
  }, [list, q, sort]);
  // v1.0 (Ben): a calm two-column list like Claude's projects: coloured icon, name, when it was last used, a pin
  const row = (p: Project) => (
    <div key={p.id} role="button" tabIndex={0} className="proj-row" onClick={() => go("project", p.id)}
      onKeyDown={(e) => { if (e.key === "Enter") go("project", p.id); }} title={p.description || undefined}>
      <ProjectIcon p={p} />
      <span className="proj-row-t"><b>{p.name}</b><small>{fmtAgo(Math.max(p.updated_at, ...(p.conversations || []).map((c) => c.updated_at)))}</small></span>
      <button className={"icon-btn proj-pin" + (p.pinned ? " on" : "")} title={p.pinned ? "Unpin" : "Pin to the top"}
        aria-pressed={!!p.pinned} aria-label="Pin" onClick={(e) => star(e, p)}><IconPin /></button>
    </div>
  );
  const [searching, setSearching] = useState(false);
  return (
    <div className="page calm-page projects-v1">
      <div className="calm-inner">
        <div className="calm-head"><h1>Projects</h1>
          <div className="row" style={{ gap: 4 }}>
            <button className={"icon-btn" + (searching ? " on" : "")} title="Search projects" aria-label="Search projects" onClick={() => { setSearching(!searching); setQ(""); }}><IconSearch /></button>
            <button className="icon-btn" title={sort === "recent" ? "Sorted by recent activity (click for A to Z)" : "Sorted A to Z (click for recent activity)"}
              aria-label="Change the order" onClick={() => setSort(sort === "recent" ? "name" : "recent")}><IconSort /></button>
            <Dropdown align="right" title="More ways to start a project" trigger={<IconDots />}>
              {(close) => <>
                <MenuItem icon={<IconFolder />} onClick={() => { close(); setFromFolder(true); }} hint="Answers from the files in a folder on your PC">From a folder</MenuItem>
                <label className="mi" title="A .burrowstory file someone shared: the whole story, its characters, lore and pictures">
                  <IconUpload className="ico" /><span className="mi-txt">{opening ? "Opening…" : "Open a story file"}</span>
                  <input type="file" hidden accept=".burrowstory" disabled={opening} onChange={(e) => { close(); openStory(e.target.files?.[0]); e.target.value = ""; }} /></label>
              </>}
            </Dropdown>
            <button className="btn primary" onClick={() => setMaking(true)}>New project</button></div></div>
        {searching && <label className="calm-search"><IconSearch className="ico" />
          <input type="text" value={q} autoFocus onChange={(e) => setQ(e.target.value)} placeholder="Search projects…" aria-label="Search projects" /></label>}
        {err && <ErrorNote>{err}</ErrorNote>}
        {list && list.length === 0 && <div className="empty"><div className="big"><GlyphSvg name="folder" /></div>No projects yet. A project keeps related
          work together: a coordinator you talk to, and threads that do the work.
          <div style={{ marginTop: 14 }}><button className="btn primary" onClick={() => setMaking(true)}><IconPlus /> Make your first project</button></div></div>}
        {list === null && <div className="proj-list">{[0, 1, 2, 3].map((i) => <div key={i} className="proj-row skel" />)}</div>}
        {list && list.length > 0 && shown.length === 0 && <div className="empty">Nothing matches that.</div>}
        <div className="proj-list">{[...shown.filter((p) => p.pinned), ...shown.filter((p) => !p.pinned)].map(row)}</div>
      </div>
      {fromFolder && <FromFolderDialog onClose={() => setFromFolder(false)} onMade={(id) => { onChanged(); go("project", id); }} />}
      {making && <NewProjectDialog onClose={() => setMaking(false)} onMade={(p) => { onChanged(); go("project", p.id); }} />}
    </div>
  );
}

/** v1.0 (Ben): a short New project box like Claude's: a name (the icon and its colour sit inside the box), what you
 * want to work on, and any files to start with. What you want to work on goes to the coordinator as its first message. */
export function NewProjectDialog({ onClose, onMade }: { onClose: () => void; onMade: (p: Project) => void }) {
  const [name, setName] = useState("");
  const [icon, setIcon] = useState("📁");
  const [color, setColor] = useState("teal");
  const [work, setWork] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [typed, setTyped] = useState<{ title: string; content: string }[]>([]);
  const [writing, setWriting] = useState<{ title: string; content: string } | null>(null);
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const add = (l: FileList | null) => {
    const ok = Array.from(l || []).filter((f) => /\.(txt|md|markdown|text|html?)$/i.test(f.name));
    if (l && ok.length < l.length) setErr("Only text files (.txt, .md, .html) can be added here for now. The rest were left out.");
    setFiles((x) => [...x, ...ok]);
  };
  const make = async () => {
    setBusy(true); setErr("");
    try {
      const p = await api.createProject({ name: name.trim() || work.trim().split(/\s+/).slice(0, 5).join(" ") || "New project", icon, color,
        description: work.trim().slice(0, 2000), kind: "auto" });
      for (const f of files) {
        const text = await readNoteFile(f);
        if (text) await api.addNote(p.id, { title: f.name.replace(/\.[^.]+$/, ""), content: text.slice(0, 200000) });
      }
      for (const n of typed) if (n.content.trim()) await api.addNote(p.id, { title: n.title.trim() || "Note", content: n.content });
      // the coordinator starts on it right away, but only when a chat model is there to answer (otherwise its hello
      // offers "Plan this with me" once a model is picked)
      const sys = await api.system().catch(() => null);
      const ready = !!sys && (["ready", "loading"].includes(sys.llm.state) || !!sys.chat_swapped_out || !!sys.chat_autoload);
      if (work.trim() && ready) { const c = await threadsApi.coordinator(p.id); pendingFirst.set(c.id, work.trim()); }
      onMade(p);
    } catch (e) { setErr((e as Error).message); setBusy(false); }
  };
  return (
    <Modal title="New project" onClose={onClose}>
      <div className="np">
        <label className="field"><span>Name</span>
          <div className="np-name"><IconButtonPicker icon={icon} color={color} onIcon={setIcon} onColor={setColor} />
            <input type="text" value={name} autoFocus placeholder="e.g. The Ashen Isles" onChange={(e) => setName(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && !busy && make()} /></div></label>
        <label className="field"><span>What do you want to work on? <i className="faint">(optional)</i></span>
          <textarea rows={3} value={work} placeholder="e.g. Write a mystery set in a rainy neon city, three chapters long"
            onChange={(e) => setWork(e.target.value)} /></label>
        <div className={"np-ctx" + (over ? " over" : "")} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
          onDrop={(e) => { e.preventDefault(); setOver(false); add(e.dataTransfer.files); }}>
          <div className="np-ctx-head"><b>Context</b> <i className="faint">(optional)</i>
            <button type="button" className="icon-btn" title="Write a note" aria-label="Write a note" onClick={() => setWriting({ title: "", content: "" })}><IconPlus /></button></div>
          {(files.length > 0 || typed.length > 0) && <ul className="np-files">
            {files.map((f, i) => <li key={"f" + i}><IconNote className="ico" />{f.name}<button type="button" className="icon-btn" aria-label={`Remove ${f.name}`}
              onClick={() => setFiles(files.filter((_, k) => k !== i))}><IconTrash /></button></li>)}
            {typed.map((n, i) => <li key={"t" + i}><IconNote className="ico" />{n.title || "Note"}<button type="button" className="icon-btn" aria-label="Remove the note"
              onClick={() => setTyped(typed.filter((_, k) => k !== i))}><IconTrash /></button></li>)}</ul>}
          {writing ? <div className="np-write">
            <input type="text" value={writing.title} placeholder="Title, e.g. The world's rules" onChange={(e) => setWriting({ ...writing, title: e.target.value })} />
            <textarea rows={4} value={writing.content} placeholder="Anything every chat and thread should know" onChange={(e) => setWriting({ ...writing, content: e.target.value })} />
            <div className="row" style={{ gap: 6 }}><button type="button" className="btn small" disabled={!writing.content.trim()}
              onClick={() => { setTyped([...typed, writing]); setWriting(null); }}>Add note</button>
              <button type="button" className="btn small ghost" onClick={() => setWriting(null)}>Cancel</button></div></div>
          : <label className="np-drop">Drop in text files, or <u>pick them</u>
              <input type="file" multiple hidden accept={TEXT_FILES} onChange={(e) => { add(e.target.files); e.target.value = ""; }} /></label>}
        </div>
        {err && <ErrorNote>{err}</ErrorNote>}
        <div className="np-foot">
          <button className="btn ghost" onClick={onClose}>Cancel</button>
          <button className="btn primary" disabled={busy} onClick={make}>{busy ? "Creating…" : "Create project"}</button>
        </div>
      </div>
    </Modal>
  );
}

const KINDS: { id: "auto" | "story" | "assistant"; label: string; hint: string }[] = [
  { id: "auto", label: "Burrow decides", hint: "Each chat starts as the normal assistant. If your first message asks for a story or role-play, that chat becomes a story." },
  { id: "story", label: "Story", hint: "Every chat starts with the Storyteller." },
  { id: "assistant", label: "Assistant", hint: "Every chat is the normal assistant: questions, code, web pages, plans." },
];

/** v0.45.1: what the chats in a project are. */
function KindPicker({ value, onPick }: { value: string; onPick: (k: "auto" | "story" | "assistant") => void }) {
  const cur = KINDS.find((k) => k.id === value);
  return (
    <label className="field"><span>What are the chats in it?</span>
      <select value={cur ? value : ""} onChange={(e) => onPick(e.target.value as "auto" | "story" | "assistant")}>
        {!cur && <option value="">Stories (made before Burrow decided)</option>}
        {KINDS.map((k) => <option key={k.id} value={k.id}>{k.label}</option>)}
      </select>
      {cur && <span className="hint">{cur.hint}</span>}
    </label>
  );
}

/** One project: start a chat, see its chats, and edit what every chat in it shares. */
export function ProjectPage({ id, sys, refreshSys, go, onChanged }: {
  id: string; sys: SystemInfo | null; refreshSys: () => void; go: (page: string, id?: string) => void; onChanged: () => void;
}) {
  const [p, setP] = useState<Project | null>(null);
  const [chars, setChars] = useState<Character[]>([]);
  const [err, setErr] = useState("");
  const [text, setText] = useState("");
  const [instr, setInstr] = useState("");
  const [instrSaved, setInstrSaved] = useState(true);
  const [editNote, setEditNote] = useState<Partial<ProjectNote> | null>(null);
  const [editHead, setEditHead] = useState(false);
  const [del, setDel] = useState(false);
  const [defaultCtx, setDefaultCtx] = useState(8192);
  const [notice, setNotice] = useState("");
  const [exporting, setExporting] = useState(false);
  const [audioOpen, setAudioOpen] = useState(false);
  const [comicOpen, setComicOpen] = useState(false);
  const [novelOpen, setNovelOpen] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [room, setRoom] = useState<Storage | null>(null);  // v0.63.0 storage per project
  const ready = sys?.llm.state === "ready" || sys?.llm.state === "loading" || !!sys?.chat_swapped_out || !!sys?.chat_autoload;

  const load = () => api.project(id).then((x) => { setP(x); setInstr(x.instructions); setInstrSaved(true); }).catch((e) => setErr(e.message));
  useEffect(() => { tidyApi.storage(id).then(setRoom).catch(() => {}); }, [id]);
  useEffect(() => { load(); api.characters().then(setChars).catch(() => {}); api.settings().then((s) => setDefaultCtx(s.default_ctx)).catch(() => {}); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!p) return <><div className="topbar"><h1>Project</h1></div><div className="page narrow">{err ? <ErrorNote>{err}</ErrorNote> : <div className="empty"><span className="spinner" /></div>}</div></>;

  const patch = async (x: Parameters<typeof api.patchProject>[1]) => {
    try { const n = await api.patchProject(p.id, x); setP({ ...n, conversations: p.conversations }); onChanged(); } catch (e) { setErr((e as Error).message); }
  };
  const start = async () => {
    const t = text.trim();
    if (!t) return;
    if (!ready) { setErr("Pick a chat model first (the button next to Send)."); return; }
    try {
      const c = await api.createConversation(null, p.id);
      pendingFirst.set(c.id, t);
      onChanged();
      go("chat", c.id);
    } catch (e) { setErr((e as Error).message); }
  };
  const saveNote = async () => {
    if (!editNote) return;
    try {
      if (editNote.id) await api.patchNote(p.id, editNote.id, { title: editNote.title, content: editNote.content, keys: editNote.keys ?? "" });
      else await api.addNote(p.id, { title: editNote.title, content: editNote.content, keys: editNote.keys ?? "" });
      setEditNote(null); load();
    } catch (e) { setErr((e as Error).message); }
  };
  const upload = async (files: FileList | File[] | null) => {
    if (!files) return;
    const msgs: string[] = [];
    for (const f of Array.from(files)) {
      if (!/\.(txt|md|markdown|text|html?)$/i.test(f.name)) { msgs.push(`${f.name}: only text files (.txt, .md, .html) can be notes.`); continue; }
      try {
        const text = await readNoteFile(f);
        if (!text) { msgs.push(`${f.name} is empty.`); continue; }
        if (text.length > 200000) { msgs.push(`${f.name} is too long (over about 60,000 words). Split it into smaller files.`); continue; }
        const tokens = approxTokens(text);
        const big = tokens > ctx * 0.25;
        await api.addNote(p.id, { title: f.name.replace(/\.[^.]+$/, ""), content: text, enabled: !big });
        msgs.push(big ? `${f.name} added but switched off: it's about ${tokens.toLocaleString()} tokens, more than a quarter of the AI's memory. Switch it on only when you need it, or split it.`
          : `${f.name} added (about ${tokens.toLocaleString()} tokens).`);
      } catch (e) { msgs.push(`${f.name}: ${(e as Error).message}`); }
    }
    setNotice(msgs.join("\n"));
    load();
  };
  const toggleCast = (cid: string) => {
    const has = p.character_ids.includes(cid);
    patch({ character_ids: has ? p.character_ids.filter((x) => x !== cid) : [...p.character_ids, cid] });
  };

  // Chats are chapters, numbered oldest first.
  const order = [...(p.conversations || [])].sort((a, b) => (a.created_at ?? 0) - (b.created_at ?? 0)).map((c) => c.id);
  const chapterNo = (id: string) => order.indexOf(id) + 1;

  // How much of the AI's memory the shared parts take (rough, same rule as the server).
  const cast = chars.filter((c) => p.character_ids.includes(c.id));
  const shared = approxTokens(p.instructions) + p.notes.filter((n) => n.enabled && !n.keys?.trim()).reduce((a, n) => a + approxTokens(n.title + n.content), 0)
    + cast.reduce((a, c) => a + approxTokens(c.name + c.description + (c.look || "")), 0);
  const ctx = sys?.llm.ctx || defaultCtx;
  const sharePct = Math.round((100 * shared) / ctx);

  return (
    <>
      <div className="topbar">
        <h1><button className="crumb" onClick={() => go("projects")}><IconFolder className="ico" />Projects</button><span className="crumb-sep">/</span>{p.name}</h1>
      </div>
      <div className="page">
        <div className="proj-layout">
          <div className="proj-main">
            <div className="proj-head">
              <ProjectIcon p={p} size="lg" />
              <div className="grow">
                <div className="page-title">{p.name}</div>
                {p.description && <div className="muted">{p.description}</div>}
              </div>
              <button className={"icon-btn proj-star" + (p.pinned ? " on" : "")} title={p.pinned ? "Unstar" : "Star (keeps it at the top)"}
                aria-pressed={!!p.pinned} aria-label="Star" onClick={() => patch({ pinned: !p.pinned })}><IconStar /></button>
              <div className="menu-wrap">
                <button className="icon-btn" title="Export the whole project as one story (each chat is a chapter)" aria-label="Export"
                  onClick={() => setExporting(!exporting)}><IconDownload /></button>
                {exporting && <ExportOptions kind="projects" id={p.id} onPick={() => setExporting(false)}
                  onAudio={() => { setExporting(false); setAudioOpen(true); }}
                  onComic={() => { setExporting(false); setComicOpen(true); }}
                  onNovel={() => { setExporting(false); setNovelOpen(true); }} />}
                {novelOpen && <NovelDialog kind="projects" id={p.id} onClose={() => setNovelOpen(false)} />}
                {comicOpen && <ComicDialog kind="projects" id={p.id} onClose={() => setComicOpen(false)} />}
                {audioOpen && <AudiobookDialog kind="projects" id={p.id} onClose={() => setAudioOpen(false)} />}
              </div>
              <button className="icon-btn" title="Rename / change icon" onClick={() => setEditHead(true)}><IconEdit /></button>
            </div>
            <Composer value={text} onChange={setText} onSend={start}
              right={<ModelMenu sys={sys} refresh={refreshSys} onGoModels={() => go("models", "setups")} />}
              placeholder={ready ? `Start a new chat in ${p.name}…` : "Pick a chat model to start (next to Send)"} />
            <ReadyNote sys={sys} />
            <ProjectModelNote p={p} sys={sys} refreshSys={refreshSys} />
            {err && <ErrorNote style={{ marginTop: 12 }}>{err}</ErrorNote>}
            <div style={{ marginTop: 14 }}><FirstTime id="projects" /></div>
            <button className="proj-coord" onClick={async () => {
              try { const c = await threadsApi.coordinator(p.id); onChanged(); go("chat", c.id); } catch (e) { setErr((e as Error).message); }
            }}>
              <IconUsers className="ico" /><span className="grow"><b>Coordinator and threads</b><br />
                <span className="faint small">Talk to the coordinator on the left; it starts threads that work on their own, shown on the right.</span></span>
              <IconChevronRight className="ico" /></button>
            {room && <div className="hint proj-room">This project uses {fmtBytes(room.total_bytes)}: {room.chats} chats ({fmtBytes(room.text_bytes)} of text),
              {" "}{room.pictures} pictures ({fmtBytes(room.picture_bytes)}). <a href={tidyApi.zipUrl(p.id)} download>Download everything as a ZIP</a> (clear file names).</div>}
            <div className="calm-sub" style={{ marginTop: 26 }}><span>Chats in this project</span><span className="faint">Each chat is a chapter</span></div>
            {(p.conversations || []).length === 0 && <div className="hint">No chats yet. Type above to start the first one.</div>}
            <div className="proj-chats">
              {(p.conversations || []).map((c) => (
                <button key={c.id} className="proj-chat" onClick={() => go("chat", c.id)}>
                  <IconChat className="ico" /><span className="ch-num" title="Chapter number (oldest chat is chapter 1)">Ch. {chapterNo(c.id)}</span><span className="t">{c.title}</span><span className="faint small">{fmtAgo(c.updated_at)}</span>
                </button>
              ))}
            </div>
          </div>

          <aside className="proj-side">
            <div className={"card" + (dragging ? " drop" : "")}
              onDragOver={(e) => { e.preventDefault(); setDragging(true); }} onDragLeave={() => setDragging(false)}
              onDrop={(e) => { e.preventDefault(); setDragging(false); upload(e.dataTransfer.files); }}>
              <div className="row" style={{ justifyContent: "space-between" }}><h2 style={{ margin: 0 }}>Knowledge</h2>
                <div className="row" style={{ gap: 6 }}>
                  <label className="btn small" title="Add text files (.txt, .md, .html) as notes. You can also drag files here.">
                    <IconUpload className="ico" /> Upload
                    <input type="file" multiple accept={TEXT_FILES} hidden onChange={(e) => { upload(e.target.files); e.target.value = ""; }} /></label>
                  <button className="btn small" onClick={() => setEditNote({ title: "", content: "" })}><IconPlus className="ico" /> Add</button>
                </div></div>
              <div className={"know-fill" + (sharePct > 60 ? " warn" : "")}
                title={`About ${shared.toLocaleString()} tokens of the AI's ${(ctx / 1024).toFixed(0)}k memory, in every chat`}>
                <div className="know-bar"><div style={{ width: `${Math.max(2, Math.min(sharePct, 100))}%` }} /></div>
                <span>{sharePct < 1 ? "Under 1%" : `${sharePct}%`} of the AI's memory{sharePct > 30 ? ". That's more than fits at once, so each message gets the parts that match it." : " used by this project"}</span>
              </div>
              <p className="hint">World facts, places, history, a story-so-far. Switch a note off to keep it but stop sharing it.
                Drop text files here to add them. In a project chat, <strong>Story facts</strong> (top right) finds new facts for you.</p>
              {notice && <div className="notice" style={{ fontSize: 13, marginBottom: 8 }}>{notice}</div>}
              {p.notes.length === 0 && <div className="hint">No notes yet.</div>}
              {p.notes.map((n) => (
                <div key={n.id} className={"note" + (n.enabled ? "" : " off")}>
                  {n.keys?.trim() ? <span title={`Lore entry: only sent when the chat mentions ${n.keys}`}><IconKey className="ico" /></span> : <IconNote className="ico" />}
                  <button className="t" onClick={() => setEditNote(n)} title="Edit">{n.title || n.content.slice(0, 40) || "Untitled"}</button>
                  <span className="faint small">{approxTokens(n.title + n.content)}</span>
                  <input type="checkbox" title={n.enabled ? "Shared with chats (click to switch off)" : "Not shared (click to switch on)"}
                    checked={n.enabled} onChange={async () => { await api.patchNote(p.id, n.id, { enabled: !n.enabled }); load(); }} />
                  <button className="icon-btn" title="Delete note" onClick={async () => { await api.deleteNote(p.id, n.id); load(); }}><IconTrash className="ico" /></button>
                </div>
              ))}
            </div>

            <FolderCard projectId={p.id} />
            <ProjectGoalCard pid={p.id} go={go} />

            <div className="card">
              <h2>Instructions</h2>
              <p className="hint" style={{ marginTop: 0 }}>Rules every chat here follows: genre, tone, point of view, things to always or never do.</p>
              <textarea rows={6} value={instr} placeholder="e.g. Dark fantasy, written in third person past tense. Mature themes are fine. Keep chapters short."
                onChange={(e) => { setInstr(e.target.value); setInstrSaved(false); }} />
              {!instrSaved && <button className="btn small primary" style={{ marginTop: 8 }} onClick={() => patch({ instructions: instr }).then(() => setInstrSaved(true))}>Save instructions</button>}
            </div>

            <div className="card">
              <h2>Kind of chats</h2>
              <KindPicker value={p.kind ?? ""} onPick={(k) => patch({ kind: k })} />
            </div>

            <div className="card">
              <h2>Who you talk to</h2>
              <p className="hint" style={{ marginTop: 0 }}>New chats in this project start with this character.</p>
              <select value={p.character_id ?? ""} style={{ width: "100%" }} onChange={(e) => patch({ character_id: e.target.value || null })}>
                <option value="">Nobody in particular (blank)</option>
                {chars.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </select>
            </div>

            <div className="card">
              <h2>Cast</h2>
              <p className="hint" style={{ marginTop: 0 }}>Characters in this world. Their description and looks are shared with every chat, so the AI keeps them consistent.</p>
              <div className="cast">
                {chars.map((c) => (
                  <label key={c.id} className={"cast-item" + (p.character_ids.includes(c.id) ? " on" : "")}>
                    <input type="checkbox" checked={p.character_ids.includes(c.id)} onChange={() => toggleCast(c.id)} />
                    <span className="cast-face"><Glyph v={c.avatar} label={c.name} /></span><span className="t">{c.name}</span>
                  </label>
                ))}
              </div>
              <button className="btn small ghost" style={{ marginTop: 6 }} onClick={() => go("characters")}><IconPlus className="ico" /> Make a character</button>
            </div>

            <div className="card">
              <h2>Best models for this</h2>
              <RecommendedSetup defaultProject="story" />
            </div>
            <ProjectCode projectId={p.id} go={go} />

            <button className="btn small ghost danger" onClick={() => setDel(true)}><IconTrash className="ico" /> Delete project</button>
          </aside>
        </div>
      </div>

      {editNote && (
        <Modal title={editNote.id ? "Edit note" : "New note"} onClose={() => setEditNote(null)}>
          <label className="field"><span>Title</span><input type="text" value={editNote.title || ""} autoFocus
            placeholder="e.g. The city of Vell" onChange={(e) => setEditNote({ ...editNote, title: e.target.value })} /></label>
          <label className="field"><span>Note</span><textarea rows={12} value={editNote.content || ""}
            onChange={(e) => setEditNote({ ...editNote, content: e.target.value })} /></label>
          <label className="field"><span>Keywords (optional, makes this a lore entry)</span><input type="text" value={editNote.keys || ""}
            placeholder="e.g. Vell, the old city, harbor" onChange={(e) => setEditNote({ ...editNote, keys: e.target.value })} />
            <span className="hint" style={{ display: "block", marginTop: 4 }}>Leave empty and the AI always sees this note. With keywords, it's only sent
              when one of them comes up in the last few messages, so big worlds don't fill the AI's memory.</span></label>
          <div className="hint" style={{ marginBottom: 10 }}>About {approxTokens((editNote.title || "") + (editNote.content || ""))} tokens{editNote.keys?.trim() ? ", only when it comes up" : ""}.</div>
          <div className="row"><button className="btn primary" onClick={saveNote}>Save</button>
            <button className="btn ghost" onClick={() => setEditNote(null)}>Cancel</button></div>
        </Modal>
      )}
      {editHead && <EditHead p={p} onClose={() => setEditHead(false)} onSave={(x) => { patch(x); setEditHead(false); }} />}
      {del && (
        <Modal title={`Delete "${p.name}"?`} onClose={() => setDel(false)}>
          <p>The project's instructions, cast list and notes will be deleted. Your characters themselves are kept.</p>
          <p className="muted small">Chats you delete with it wait in Chats → Trash for 24 hours, in case you want one back.</p>
          <div className="row wrap">
            <button className="btn" onClick={async () => { await api.deleteProject(p.id, false); onChanged(); go("projects"); }}>Delete, keep its {p.chat_count} chats</button>
            <button className="btn danger" onClick={async () => { await api.deleteProject(p.id, true); onChanged(); go("projects"); }}>Delete it and its chats</button>
            <button className="btn ghost" onClick={() => setDel(false)}>Cancel</button>
          </div>
        </Modal>
      )}
    </>
  );
}

function EditHead({ p, onClose, onSave }: { p: Project; onClose: () => void; onSave: (x: { name: string; icon: string; description: string; color: string }) => void }) {
  const [name, setName] = useState(p.name);
  const [icon, setIcon] = useState(p.icon);
  const [color, setColor] = useState(p.color || "");
  const [description, setDescription] = useState(p.description);
  return (
    <Modal title="Edit project" onClose={onClose}>
      <label className="field"><span>Name</span><input type="text" value={name} onChange={(e) => setName(e.target.value)} /></label>
      <div className="field"><span className="label">Icon</span>
        <IconColorPicker icon={icon} color={color} onIcon={setIcon} onColor={setColor} /></div>
      <label className="field"><span>Description</span><textarea rows={2} value={description} onChange={(e) => setDescription(e.target.value)} /></label>
      <div className="row"><button className="btn primary" onClick={() => onSave({ name, icon, description, color })}>Save</button>
        <button className="btn ghost" onClick={onClose}>Cancel</button></div>
    </Modal>
  );
}


/** Code projects that grew out of this project's chats ("Build this in Code"), plus a way to start one here. */
function ProjectCode({ projectId, go }: { projectId: string; go: (page: string, id?: string) => void }) {
  const [list, setList] = useState<CodeProject[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  useEffect(() => { api.codeProjects(projectId).then(setList).catch(() => {}); }, [projectId]);
  const start = async () => {
    if (!text.trim()) return;
    setBusy(true); setErr("");
    try { const r = await api.codeStart(text.trim(), false, projectId); go("code", r.project.id); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <div className="card">
      <h2>Code</h2>
      <p className="hint">Build something for this project with the coding helper: press the <strong>&lt;/&gt;</strong> button under
        any reply in its chats, or describe it here.</p>
      {list.map((c) => <button key={c.id} className="btn small ghost" style={{ display: "flex", width: "100%" }}
        onClick={() => go("code", c.id)}><IconCode className="ico" /> {c.name}</button>)}
      <div className="row" style={{ marginTop: 8 }}>
        <input className="grow" type="text" value={text} placeholder="What should it make?" onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && start()} />
        <button className="btn small" disabled={busy || !text.trim()} onClick={start}>Talk it through</button>
      </div>
      {err && <ErrorNote style={{ marginTop: 8 }}>{err}</ErrorNote>}
    </div>
  );
}

/** v0.77.0 the project remembers its model: offer to switch back to it (loading goes through the usual fit checks). */
function ProjectModelNote({ p, sys, refreshSys }: { p: Project; sys: SystemInfo | null; refreshSys: () => void }) {
  const [models, setModels] = useState<InstalledModel[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  useEffect(() => { api.models().then(setModels).catch(() => {}); }, []);
  const want = p.defaults?.model_id;
  const m = models.find((x) => x.id === want);
  if (!m || (sys?.llm.model_id === want && sys?.llm.state !== "idle")) return null;
  return <div className="proj-model-note">
    <span>This project's chats used <b>{m.name.replace(/-GGUF$/i, "").replace(/[-_.]?(Q\d[_A-Z0-9]*|IQ\d[_A-Z0-9]*)$/i, "")}</b> last time.</span>
    <button className="btn small" disabled={busy || sys?.llm.state === "loading"} onClick={async () => {
      setBusy(true); setErr("");
      try { await api.load(m.id, sys?.llm.ctx || 8192); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); refreshSys(); }
    }}>{busy ? <><span className="spinner" /> Switching…</> : "Switch to it"}</button>
    {err && <span className="err small">{err}</span>}
  </div>;
}
