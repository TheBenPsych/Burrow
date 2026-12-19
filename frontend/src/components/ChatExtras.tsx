import { FILE_LABEL, FilePart, extOf, splitFiles } from "../files";
import { downloadMade } from "./ReplyBody";
// Chat page parts moved out of pages/Chat.tsx in v0.98.0 so that file stays easier to work on.
import { toast } from "./Toast";
import { work } from "../work";
import { useEffect, useRef, useState } from "react";
import { AboutYou, Attachment, InstalledModel, Conversation, FactsState, Message, Project, VersionInfo, api, attachmentUrl, attachmentsOf, mediaUrl, exportUrl, fmtBytes } from "../api";
import { Version, parse } from "../artifacts";
import { FileCard, openSide } from "./Viewers";
import { ChatPicture } from "../pictures";
import { IconBook, IconCheck, IconDownload, IconFile, IconImage, IconX, IconChevronDown, IconChevronRight, IconChevronLeft, IconThumbDown } from "./icons";
import { Modal } from "./Modal";
import { Dropdown, MenuLine } from "./Menu";
import { Markdown } from "./Markdown";
import { describe } from "./ModelMenu";
import { ErrorNote } from "./CopyForClaude";

export function ChatFiles({ cid, msgs, pics, pages, onPage, onClose }: { cid: string; msgs: Message[]; pics: ChatPicture[]; pages: Version[];
  onPage: (id: string) => void; onClose: () => void }) {
  const atts = msgs.flatMap((m) => attachmentsOf(m));
  const imgs = pics.flatMap((p) => p.image_ids.slice(0, 1));
  // v1.3.1 (Ben: a Word document the chat made was nowhere to be found): files the AI wrote are listed too
  const made = msgs.filter((m) => m.role === "assistant").flatMap((m) => splitFiles(m.content || "")
    .filter((p): p is Extract<FilePart, { kind: "file" }> => p.kind === "file" && p.complete && !!p.content.trim()));
  const none = !atts.length && !imgs.length && !pages.length && !made.length;
  return (
    <aside className="code-panel side-panel chat-files" aria-label="Files in this chat">
      <div className="cp-head"><b>Files in this chat</b>
        <span className="cp-btns"><button className="icon-btn" aria-label="Close" title="Close" onClick={onClose}><IconX /></button></span></div>
      <div className="sp-body">
        {none && <p className="hint">Nothing yet. Files you add, pictures it draws and pages it makes show up here.</p>}
        {pages.length > 0 && <><h3 className="cf-h">Pages and documents</h3>
          {pages.map((v) => <button key={v.id} className="cf-row" onClick={() => onPage(v.id)}><IconBook className="ico" />
            <span className="cf-t">{v.title}</span><span className="hint">{v.n > 1 ? `version ${v.n}` : v.type}</span></button>)}</>}
        {made.length > 0 && <><h3 className="cf-h">Documents it made</h3>
          {made.map((f, i) => <button key={i} className="cf-row" title="Download" onClick={() => void downloadMade(f.name, f.content)}>
            <IconFile className="ico" /><span className="cf-t">{f.name}</span>
            <span className="hint">{FILE_LABEL[extOf(f.name)] ?? "File"} · download</span></button>)}</>}
        {atts.length > 0 && <><h3 className="cf-h">Files you added</h3>
          {atts.map((a) => <button key={a.id} className="cf-row" onClick={() => openSide(a.kind === "image"
            ? { title: a.name, kind: "image", url: attachmentUrl(cid, a.id) }
            : { title: a.name, sub: a.pages ? `${a.pages} pages` : fmtBytes(a.bytes), kind: "text", url: attachmentUrl(cid, a.id) })}>
            {a.kind === "image" ? <IconImage className="ico" /> : <IconFile className="ico" />}<span className="cf-t">{a.name}</span>
            <span className="hint">{a.pages ? `${a.pages} pages` : fmtBytes(a.bytes)}</span></button>)}</>}
        {imgs.length > 0 && <><h3 className="cf-h">Pictures</h3>
          <div className="cf-grid">{imgs.map((id) => <button key={id} className="cf-pic" title="Open"
            onClick={() => openSide({ title: "Picture", kind: "image", url: `/api/images/${id}/file` })}>
            <img src={`/api/images/${id}/thumb`} alt="" loading="lazy" /></button>)}</div></>}
      </div>
    </aside>
  );
}

/** v0.76.0 the report's own heading, for the document panel. */
export function reportTitle(t: string): string {
  const h = /^#{1,3}\s+(.+)$/m.exec(t);
  return (h ? h[1] : t.split("\n")[0]).replace(/[*_`#]/g, "").trim().slice(0, 90) || "Research report";
}

/** v0.42.0: a research report (long, with numbered web sources) can be saved as a real Word or PDF document. */
export const REPORT_SOURCE = /^\s*(?:[-*]\s*)?\[\d{1,2}\]\s*.+https?:\/\//gm;
export function looksLikeReport(text: string): boolean {
  return text.length > 1200 && (text.match(REPORT_SOURCE) || []).length >= 3;
}

export function SaveReport({ text }: { text: string }) {
  const [busy, setBusy] = useState("");
  const title = (text.match(/^#{1,3}\s+(.+)$/m)?.[1] || "Research report").replace(/[\\/:*?"<>|#]/g, "").trim().slice(0, 80) || "Research report";
  const save = async (ext: "docx" | "pdf") => {
    setBusy(ext);
    try {
      const name = `${title}.${ext}`;
      const r = await fetch("/api/files/make", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name, content: text }) });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || "Couldn't make the file");
      const url = URL.createObjectURL(await r.blob());
      const a = document.createElement("a");
      a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 4000);
      toast(`Saved ${name}`);
    } catch (e) { toast((e as Error).message); } finally { setBusy(""); }
  };
  return <>
    <button className="btn small ghost" disabled={!!busy} title="Save this report as a Word document, with its sources" onClick={() => save("docx")}>
      {busy === "docx" ? <span className="spinner" /> : <IconDownload className="ico" />} Word</button>
    <button className="btn small ghost" disabled={!!busy} title="Save this report as a PDF, with its sources" onClick={() => save("pdf")}>
      {busy === "pdf" ? <span className="spinner" /> : <IconDownload className="ico" />} PDF</button>
  </>;
}

export function ChatSettings({ conv, onSaved }: { conv: Conversation; onSaved: (c: Conversation) => void }) {
  const gen = (conv.settings.generation as Record<string, number> | undefined) || {};
  const [title, setTitle] = useState(conv.title);
  const [system, setSystem] = useState(conv.system_prompt);
  // Chats saved before v0.11.0 stored 0.8 even when untouched: that counts as "the model's recommended".
  const wasCustom = gen.custom !== undefined ? !!gen.custom : gen.temperature !== undefined && Math.abs(gen.temperature - 0.8) > 1e-6;
  const [custom, setCustom] = useState<boolean>(wasCustom);
  const [temp, setTemp] = useState<number>(gen.temperature ?? 0.8);
  const [noRepeat, setNoRepeat] = useState<boolean | null>(typeof conv.settings.no_repeat === "boolean" ? (conv.settings.no_repeat as boolean) : null);
  const [persona, setPersona] = useState<string>(typeof conv.settings.persona === "string" ? (conv.settings.persona as string) : "");
  const [memory, setMemory] = useState<boolean | null>(typeof conv.settings.memory === "boolean" ? (conv.settings.memory as boolean) : null);
  const [aboutYou, setAboutYou] = useState<AboutYou | null>(null);
  useEffect(() => { api.you().then(setAboutYou).catch(() => {}); }, []);
  const [maxTok, setMaxTok] = useState<number>(gen.max_tokens ?? 1024);
  const [saved, setSaved] = useState(false);
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectId, setProjectId] = useState(conv.project_id ?? "");
  const [arts, setArts] = useState<boolean | null>(typeof conv.settings.artifacts === "boolean" ? (conv.settings.artifacts as boolean) : null);
  useEffect(() => { api.projects().then(setProjects).catch(() => {}); }, []);
  const save = async () => {
    const c = await api.patchConversation(conv.id, {
      title, system_prompt: system, settings: { ...conv.settings, generation: { temperature: temp, max_tokens: maxTok, custom: custom ? 1 : 0 },
        artifacts: arts ?? undefined, no_repeat: noRepeat ?? undefined, persona: persona || undefined, memory: memory ?? undefined },
      project_id: projectId,
    });
    onSaved(c); setSaved(true); setTimeout(() => setSaved(false), 1500);
  };
  return (
    <div className="drawer"><div className="drawer-inner">
      <div className="row wrap" style={{ gap: 16, alignItems: "flex-start" }}>
        <label className="field grow" style={{ minWidth: 220 }}><span>Chat name</span><input type="text" value={title} onChange={(e) => setTitle(e.target.value)} /></label>
        <label className="field" style={{ minWidth: 200 }}><span>Project</span>
          <select value={projectId} onChange={(e) => setProjectId(e.target.value)} style={{ width: "100%" }}>
            <option value="">No project</option>
            {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select></label>
      </div>
      <label className="field"><span>Instructions for the AI (system prompt)</span>
        <textarea rows={4} value={system} onChange={(e) => setSystem(e.target.value)}
          placeholder="e.g. You are a gritty fantasy narrator. Never break character." /></label>
      <div className="row wrap" style={{ gap: 24 }}>
        <div className="field grow" style={{ minWidth: 220 }}>
          <label className="toggle"><input type="checkbox" checked={!custom} onChange={(e) => setCustom(!e.target.checked)} />
            Creativity: same as Settings</label>
          {custom && (<label className="field" style={{ marginTop: 6 }}><span>Creativity for this chat: {temp.toFixed(2)}</span>
            <input type="range" min={0} max={2} step={0.05} value={temp} onChange={(e) => setTemp(+e.target.value)} style={{ width: "100%" }} />
            <span className="hint">Low = focused and predictable. High = wild and creative.</span></label>)}
        </div>
        <label className="field" style={{ width: 200 }}><span>Max reply length (tokens)</span>
          <input type="number" min={16} max={16384} value={maxTok} onChange={(e) => setMaxTok(+e.target.value)} /></label>
      </div>
      <label className="field" style={{ maxWidth: 420 }}><span>Artifacts and pick lists in this chat</span>
        <select value={arts === null ? "" : arts ? "on" : "off"} onChange={(e) => setArts(e.target.value === "" ? null : e.target.value === "on")}>
          <option value="">Same as Settings</option>
          <option value="on">On: the AI can show pages, diagrams and option buttons</option>
          <option value="off">Off: plain text only (saves a little memory)</option>
        </select></label>
      <div className="row wrap" style={{ gap: 16 }}>
        <label className="field" style={{ minWidth: 220 }}><span>You are</span>
          <select value={persona} onChange={(e) => setPersona(e.target.value)}>
            <option value="">Same as Settings{aboutYou?.persona_default ? ` (${aboutYou.personas.find((p) => p.id === aboutYou.persona_default)?.name ?? ""})` : ""}</option>
            <option value="none">Nobody in particular ("the user")</option>
            {aboutYou?.personas.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
          <span className="hint">Make personas in Settings → Chat → About you.</span></label>
        <label className="field" style={{ minWidth: 220 }}><span>Memory about you in this chat</span>
          <select value={memory === null ? "" : memory ? "on" : "off"} onChange={(e) => setMemory(e.target.value === "" ? null : e.target.value === "on")}>
            <option value="">Same as Settings</option>
            <option value="on">On: the AI knows what it remembers about you</option>
            <option value="off">Off for this chat</option>
          </select></label>
      </div>
      <label className="field" style={{ maxWidth: 420 }}><span>Stop repeating phrases in this chat</span>
        <select value={noRepeat === null ? "" : noRepeat ? "on" : "off"} onChange={(e) => setNoRepeat(e.target.value === "" ? null : e.target.value === "on")}>
          <option value="">Same as Settings</option>
          <option value="on">On: the AI avoids reusing runs of words it already wrote</option>
          <option value="off">Off</option>
        </select></label>
      <button className="btn primary" onClick={save}>{saved ? <><IconCheck className="ico" /> Saved</> : "Save"}</button>
    </div></div>
  );
}

export const FACTS_EVERY = 10;

export function newSinceFacts(conv: Conversation): number {
  const msgs = (conv.messages || []).filter((m) => m.role === "user" || m.role === "assistant");
  const i = conv.facts_upto ? msgs.findIndex((m) => m.id === conv.facts_upto) : -1;
  return msgs.length - (i + 1);
}

/** All versions of the message at this spot (saved ones + the one shown), oldest first. null = only one. */
export function versionList(saved: VersionInfo[] | undefined, m: Message): VersionInfo[] | null {
  if (!saved || saved.length === 0) return null;
  return [...saved, { id: "", first_at: m.created_at, preview: "" }].sort((a, b) => a.first_at - b.first_at);
}

export const RETRY_KINDS: [string, string, string][] = [
  ["", "Try again", "A new version of this reply"], ["shorter", "Shorter", "Keep only what matters most"],
  ["longer", "Longer", "A fuller reply"], ["detail", "More detail", "Add specifics, examples and steps"],
  ["simpler", "Simpler words", "Explained like you're new to it"],
];
/** v0.77.0 back where you left off: where you were reading in each chat (the last 30 chats), kept in this browser. */
export const SCROLL_KEY = "burrow.scrollAt";
export function readScroll(id: string): number | null {
  try { const v = (JSON.parse(localStorage.getItem(SCROLL_KEY) || "{}") as Record<string, number>)[id]; return typeof v === "number" ? v : null; } catch { return null; }
}
let scrollSave = 0;
export function keepScroll(id: string, y: number | null) {
  clearTimeout(scrollSave);
  scrollSave = window.setTimeout(() => {
    try {
      const m = JSON.parse(localStorage.getItem(SCROLL_KEY) || "{}") as Record<string, number>;
      delete m[id];
      if (y != null) m[id] = y;
      const keys = Object.keys(m);
      for (const k of keys.slice(0, Math.max(0, keys.length - 30))) delete m[k];
      localStorage.setItem(SCROLL_KEY, JSON.stringify(m));
    } catch { /* private window */ }
  }, 400);
}

/** v0.77.0 thumbs down teaches: say what went wrong (chips or your own words) and the reply is written again with
 * that fixed. "Keep this in mind" remembers it for the rest of the chat. */
export const WRONG = ["Too long", "Too short", "Not what I asked", "Made things up", "Wrong tone", "Ignored my instructions", "Repeats itself", "Out of character"];
export function ThumbsDown({ onSend }: { onSend: (feedback: string, remember: boolean) => void }) {
  const [picked, setPicked] = useState<string[]>([]);
  const [more, setMore] = useState("");
  const [remember, setRemember] = useState(false);
  const text = [...picked, more.trim()].filter(Boolean).join(", ");
  return (
    <Dropdown up align="left" className="thumbs-dd" title="Bad reply: say what went wrong" label="Bad reply" trigger={<IconThumbDown />}
      onOpenChange={(o) => { if (!o) { setPicked([]); setMore(""); setRemember(false); } }}>
      {(close) => <div className="thumbs-pop">
        <div className="plus-head">What went wrong?</div>
        <div className="thumbs-chips">{WRONG.map((w) => <button key={w} className={"chip" + (picked.includes(w) ? " on" : "")} aria-pressed={picked.includes(w)}
          onClick={() => setPicked((x) => x.includes(w) ? x.filter((y) => y !== w) : [...x, w])}>{w}</button>)}</div>
        <textarea rows={2} value={more} maxLength={300} placeholder="Or say it in your own words (optional)" aria-label="What went wrong"
          onChange={(e) => setMore(e.target.value)} />
        <label className="toggle small"><input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} /> Keep this in mind for the rest of this chat</label>
        <div className="row" style={{ justifyContent: "flex-end", gap: 6 }}>
          <button className="btn small ghost" onClick={close}>Cancel</button>
          <button className="btn small primary" disabled={!text} onClick={() => { close(); onSend(text, remember); }}>Write it again</button>
        </div>
      </div>}
    </Dropdown>
  );
}

export function RetryWith({ onPick, onRetry }: { onPick: (id: string) => void; onRetry?: (retry?: string) => void }) {
  const [models, setModels] = useState<InstalledModel[] | null>(null);
  return (
    <Dropdown up align="left" className="retry-dd" title="Retry options" label="Retry options"
      trigger={<IconChevronDown />} onOpenChange={(o) => { if (o && !models) api.models().then(setModels).catch(() => setModels([])); }}>
      {(close) => <div className="model-menu">
        {onRetry && <>{RETRY_KINDS.map(([k, label, hint]) => <button key={k || "again"} className="mi" onClick={() => { close(); onRetry(k || undefined); }}>
          <span className="mi-txt">{label}<small>{hint}</small></span></button>)}<MenuLine /></>}
        <div className="plus-head">Try another model</div>
        {models === null && <div className="mi-note"><span className="spinner" /> Loading the list…</div>}
        {(models || []).map((mm) => <button key={mm.id} className={"mi" + (mm.loaded ? " picked" : "")} onClick={() => { close(); onPick(mm.id); }}>
          <span className="mi-txt">{mm.name}<small>{describe(mm)}{mm.loaded ? " · loaded now" : ""}</small></span></button>)}
      </div>}
    </Dropdown>
  );
}

export function VersionNav({ list, onSwitch }: { list: VersionInfo[]; onSwitch: (vid: string) => void }) {
  const pos = list.findIndex((v) => v.id === "");
  return (
    <span className="ver-nav" title="Other versions of this message. Flip between them; nothing is lost.">
      <button className="icon-btn" disabled={pos <= 0} onClick={() => onSwitch(list[pos - 1].id)} aria-label="Previous version"><IconChevronLeft /></button>
      <span>{pos + 1} / {list.length}</span>
      <button className="icon-btn" disabled={pos >= list.length - 1} onClick={() => onSwitch(list[pos + 1].id)} aria-label="Next version"><IconChevronRight /></button>
    </span>
  );
}

export function ExportOptions({ kind, id, onPick, onWrite, onAudio, onComic, onNovel }: { kind: "conversations" | "projects"; id: string; onPick: () => void; onWrite?: () => void; onAudio?: () => void; onComic?: () => void; onNovel?: () => void }) {
  const [mode, setMode] = useState<"story" | "chat">("story");
  const item = (format: "md" | "txt" | "html" | "epub", label: string, hint: string) => (
    <a className="menu-item" href={exportUrl(kind, id, format, mode)} target={format === "html" ? "_blank" : undefined}
      rel="noreferrer" download={format === "html" ? undefined : ""} onClick={onPick}>
      <strong>{label}</strong><span>{hint}</span></a>
  );
  return (
    <div className="menu" role="menu">
      <div className="seg">
        <button className={mode === "story" ? "on" : ""} onClick={() => setMode("story")} title="Only the AI's writing, like a book">Story only</button>
        <button className={mode === "chat" ? "on" : ""} onClick={() => setMode("chat")} title="Your messages and the AI's, with names">Whole chat</button>
      </div>
      {item("html", "Book page", "Opens a printable page. Use Print → Save as PDF for a PDF.")}
      {item("epub", "E-book (.epub)", "With the pictures. Opens on phones, Kindle and other e-readers.")}
      {item("md", "Markdown (.md)", "Keeps bold and italics. Opens in most writing apps.")}
      {item("txt", "Plain text (.txt)", "Just the words.")}
      {onNovel && <button className="menu-item" onClick={onNovel}><strong>Visual novel (.html)</strong><span>Play the story like a game: pictures, characters, choices. One file, works offline.</span></button>}
      {onComic && <button className="menu-item" onClick={onComic}><strong>Comic pages (.pdf)</strong><span>The story's pictures as comic pages, with narration boxes.</span></button>}
      {onAudio && <button className="menu-item" onClick={onAudio}><strong>Audiobook (.mp3)</strong><span>The story read out loud, as one file to listen to anywhere.</span></button>}
      <a className="menu-item" href={`/api/${kind}/${id}/storypack/file`} download="" onClick={onPick}>
        <strong>Share the whole story (.burrowstory)</strong><span>Everything in one file: the chats, characters, lore and pictures. Open it in Burrow on another PC.</span></a>
      <a className="menu-item" href={`/api/${kind}/${id}/storypack/file?loras=true`} download="" onClick={onPick}>
        <strong>…with trained looks</strong><span>Also packs the characters' LoRA files, so their pictures match there too (a bigger file).</span></a>
      {onWrite && <button className="menu-item" onClick={onWrite}><strong>Open in Write</strong><span>Turns the story into a manuscript you can edit, with the AI's help.</span></button>}
    </div>
  );
}

/** v0.85.1 one list per chat: the story facts Burrow suggested (kept until you add or dismiss them) and the
 * ones already saved in the project's Story facts note. */
export function StoryFactsDialog({ conv, ready, look, onClose, onChanged }: {
  conv: Conversation; ready: boolean; look: boolean; onClose: () => void; onChanged: (s: FactsState) => void;
}) {
  const [st, setSt] = useState<FactsState | null>(null);
  const [wait, setWait] = useState<{ text: string; on: boolean }[]>([]);
  const [saved, setSaved] = useState<string[]>([]);
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [found, setFound] = useState<number | null>(null);
  const take = (s: FactsState) => {
    setSt(s); setWait(s.pending.map((t) => ({ text: t, on: true }))); setSaved(s.saved); setDirty(false); onChanged(s);
  };
  const lookNow = async () => {
    if (!ready) { setErr("Pick a chat model first (the button next to Send): it reads the chat for you."); return; }
    setBusy("look"); setErr("");
    try { const r = await api.suggestFacts(conv.id); take(r); setFound(r.found); }
    catch (e) { setErr((e as Error).message); }
    setBusy("");
  };
  useEffect(() => {
    api.facts(conv.id).then((s) => {
      take(s);
      if (look && s.in_project && s.new_messages > 0 && ready) lookNow();
    }).catch((e) => setErr((e as Error).message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [conv.id]);
  const ticked = wait.filter((f) => f.on);
  const handle = async (add: boolean) => {
    setBusy(add ? "add" : "drop"); setErr("");
    try {
      const picked = ticked.map((f) => f.text);
      const original = st?.pending || [];
      // edited wording: drop the original text by its position, add the edited text
      const drop = wait.map((f, i) => f.on ? original[i] : "").filter(Boolean);
      take(await api.saveFacts(conv.id, add ? picked : [], drop));
      toast(add ? `Added ${picked.length} to Story facts` : `Dismissed ${picked.length}`);
    } catch (e) { setErr((e as Error).message); }
    setBusy("");
  };
  const saveSaved = async () => {
    setBusy("saved"); setErr("");
    try { take(await api.setSavedFacts(conv.id, saved)); toast("Story facts updated"); }
    catch (e) { setErr((e as Error).message); }
    setBusy("");
  };
  return (
    <Modal title="Story facts" onClose={onClose}>
      {!st && !err && <div className="row muted"><span className="spinner" /> Loading…</div>}
      {err && <ErrorNote>{err}</ErrorNote>}
      {st && <>
        <p className="hint" style={{ marginTop: 0 }}>{st.in_project
          ? <>Facts from this chat (names, looks, places, events) that every chat in <strong>{st.project_name || "this project"}</strong> should remember.</>
          : <>Facts from this chat (names, looks, places, events) that the AI should keep true. They're kept with this chat.
            Put the chat in a project to share them with other chats.</>}</p>

        <h3 className="facts-h">Waiting for you {wait.length > 0 && <span className="badge accent">{wait.length}</span>}</h3>
        {wait.length === 0
          ? <p className="faint small">Nothing waiting. {found === 0 ? "Burrow found nothing new worth saving." : ""}</p>
          : <>
            <p className="faint small" style={{ marginTop: 0 }}>Burrow suggested these. Tick the ones you want, fix the wording if you like, then
              Add or Dismiss. They stay here until you do.</p>
            <div className="facts">
              {wait.map((f, i) => (
                <label key={i} className={"fact" + (f.on ? "" : " off")}>
                  <input type="checkbox" checked={f.on} onChange={() => setWait(wait.map((x, j) => j === i ? { ...x, on: !x.on } : x))} />
                  <input type="text" value={f.text} onChange={(e) => setWait(wait.map((x, j) => j === i ? { ...x, text: e.target.value } : x))} />
                </label>
              ))}
            </div>
            <div className="row" style={{ marginTop: 10 }}>
              <button className="btn primary" disabled={!ticked.length || !!busy} onClick={() => handle(true)}>Add {ticked.length} to Story facts</button>
              <button className="btn ghost" disabled={!ticked.length || !!busy} onClick={() => handle(false)}>Dismiss {ticked.length}</button>
            </div>
          </>}

        <div className="row facts-look">
          <span className="faint small">{busy === "look" ? <><span className="spinner" /> Reading the new part of this chat… (this can take a minute)</>
            : st.new_messages > 0 ? `${st.new_messages} new messages since Burrow last looked.` : "Burrow has read every message so far."}</span>
          <button className="btn small" disabled={!!busy || st.new_messages === 0} onClick={lookNow}
            title={ready ? "Read the newest messages for facts" : "Pick a chat model first"}>Look for new facts</button>
        </div>

        <h3 className="facts-h">{st.in_project ? "Saved in this project" : "Saved for this chat"} {saved.length > 0 && <span className="badge">{saved.length}</span>}</h3>
        {saved.length === 0
          ? <p className="faint small">None saved yet.</p>
          : <div className="facts">
            {saved.map((f, i) => (
              <div key={i} className="fact">
                <input type="text" value={f} onChange={(e) => { setSaved(saved.map((x, j) => j === i ? e.target.value : x)); setDirty(true); }} />
                <button className="icon-btn" aria-label="Remove this fact" title="Remove this fact"
                  onClick={() => { setSaved(saved.filter((_, j) => j !== i)); setDirty(true); }}><IconX className="ico" /></button>
              </div>
            ))}
          </div>}
        {dirty && <div className="row" style={{ marginTop: 10 }}>
          <button className="btn primary" disabled={!!busy} onClick={saveSaved}>Save changes</button>
          <button className="btn ghost" onClick={() => { setSaved(st.saved); setDirty(false); }}>Undo changes</button>
        </div>}
        {st.in_project && <p className="faint small">These are also the project's <strong>Story facts</strong> note (open the project, then Notes).</p>}
      </>}
    </Modal>
  );
}

export function MessageAttachments({ m }: { m: Message }) {
  const list = attachmentsOf(m);
  if (!list.length) return null;
  const cid = (m as Message & { conversation_id?: string }).conversation_id || "";
  return (
    <div className="msg-atts">
      {list.map((a) => a.kind === "video" || a.kind === "audio" ? <MediaPlayer key={a.id} cid={cid} a={a} /> : a.kind === "image" ? (
        <img key={a.id} className="msg-att-img" src={attachmentUrl(cid, a.id)} alt={a.name} title={a.name}
          onClick={() => openSide({ title: a.name, kind: "image", url: attachmentUrl(cid, a.id) })} />
      ) : (
        <FileCard key={a.id} cid={cid} id={a.id} name={a.name} sub={a.pages ? `${a.pages} pages` : fmtBytes(a.bytes)} />
      ))}
    </div>
  );
}


/** v0.97.0 a video or recording in the chat: a player, and how far Burrow got watching it. [m:ss] buttons in
 *  replies jump the newest player to that moment. */
export function MediaPlayer({ cid, a }: { cid: string; a: Attachment }) {
  const [st, setSt] = useState<{ state?: string; status?: string; saw?: number; heard?: number }>({ state: a.state, status: a.status });
  const ref = useRef<HTMLVideoElement & HTMLAudioElement>(null);
  useEffect(() => {
    if (st.state !== "watching") return;
    const t = setInterval(() => fetch(`${mediaUrl(cid, a.id)}/state`).then((r) => r.json()).then(setSt).catch(() => {}), 3000);
    return () => clearInterval(t);
  }, [cid, a.id, st.state]);
  useEffect(() => {
    const seek = (e: Event) => {
      const el = ref.current;
      const all = document.querySelectorAll(".burrow-media");
      if (!el || all[all.length - 1] !== el) return;  // only the newest player in the chat
      el.currentTime = (e as CustomEvent<number>).detail;
      el.scrollIntoView({ block: "center", behavior: "smooth" });
      el.play().catch(() => {});
    };
    window.addEventListener("burrow-seek", seek);
    return () => window.removeEventListener("burrow-seek", seek);
  }, []);
  return (
    <div className="msg-media">
      {a.kind === "video"
        ? <video ref={ref} className="burrow-media" src={mediaUrl(cid, a.id)} controls preload="metadata" style={{ maxWidth: "100%", maxHeight: 360, borderRadius: 8 }} />
        : <audio ref={ref} className="burrow-media" src={mediaUrl(cid, a.id)} controls preload="metadata" style={{ width: "100%" }} />}
      <div className="hint" style={{ marginTop: 4 }}>{a.name}
        {st.state === "watching" ? <> · <span className="spinner" /> {st.status || "Watching…"}</>
          : st.state === "error" ? ` · ${st.status}`
          : st.state === "ready" ? ` · Burrow ${a.kind === "video" && st.saw ? "watched and " : ""}listened to it` : ""}</div>
    </div>
  );
}


/** v0.49.0 next-step buttons: two or three short next messages, suggested by the small helper model. */
export function NextSteps({ cid, after, onPick }: { cid: string; after: string; onPick: (t: string) => void }) {
  const [steps, setSteps] = useState<string[]>([]);
  useEffect(() => {
    let gone = false;
    setSteps([]);
    work.nextSteps(cid).then((r) => { if (!gone) setSteps(r.steps); }).catch(() => {});
    return () => { gone = true; };
  }, [cid, after]);
  if (!steps.length) return null;
  return (
    <div className="picks next-steps" role="group" aria-label="Suggested next steps">
      {steps.map((t) => <button key={t} className="pick" onClick={() => onPick(t)}>{t}</button>)}
    </div>
  );
}
