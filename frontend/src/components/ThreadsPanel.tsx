import { ReactNode, useCallback, useEffect, useMemo, useRef, useState } from "react";

import { Character, Conversation, Project, ProjectNote, api, fmtAgo, fmtBytes, req, thumbUrl } from "../api";
import { ReplyBody } from "./ReplyBody";
import { ArtifactPanel } from "./ArtifactPanel";
import { Artifact, collectVersions } from "../artifacts";
import { TEXT_FILES, readNoteFile } from "../notefiles";
import { ProjectIcon } from "./ProjectIcon";
import { Dropdown, MenuItem, MenuLine } from "./Menu";
import { CardLine, Decision, LibItem, Storage, Thread, Waiting, isActive, threadsApi, tidyApi } from "../threads";
import { toast } from "./Toast";
import { IconBook, IconCheck, IconChevronLeft, IconChevronRight, IconExpand, IconSend, IconDots, IconEdit, IconFolder, IconImage, IconLayers, IconNote, IconPin, IconPlus, IconSearch, IconUpload, IconUsers, IconWand, IconX } from "./icons";

/** v0.61.0 the right side of a coordinator chat. v1.0 (Ben): laid out like Claude's project view: tabs for Threads and
 * Context, things the threads made in a row at the top, then the threads grouped by what they're doing, each with a
 * one-line status and how long ago it changed. */
export function ThreadsPanel({ pid, go, onClose }: { pid: string; go: (page: string, id?: string) => void; onClose: () => void }) {
  const [threads, setThreads] = useState<Thread[] | null>(null);
  const [waiting, setWaiting] = useState<Waiting[]>([]);
  const [err, setErr] = useState("");
  const [ask, setAsk] = useState("");
  const [adding, setAdding] = useState(false);
  const [tab, setTab] = useState<"threads" | "context" | "library" | "ask" | "decisions">("threads");
  const [tidyOpen, setTidyOpen] = useState(false);
  const [line, setLine] = useState<CardLine | null>(null);
  const [after, setAfter] = useState("");
  const [two, setTwo] = useState(false);
  const [ways, setWays] = useState(["", ""]);
  const [q, setQ] = useState("");
  const [made, setMade] = useState<LibItem[]>([]);
  const [shut, setShut] = useState<string[]>(["done"]);
  const [openTid, setOpenTid] = useState<string | null>(null);  // v1.1.4 a thread opens right here, in this half
  const load = useCallback(() => threadsApi.list(pid).then((r) => { setThreads(r.threads); setWaiting(r.waiting); setLine(r.line); setErr(""); })
    .catch((e) => setErr(e.message)), [pid]);
  useEffect(() => { load(); const t = setInterval(load, 4000); return () => clearInterval(t); }, [load]);
  const doneCount = (threads || []).filter((t) => t.state === "done").length;
  useEffect(() => { threadsApi.library(pid).then((r) => setMade(r.items)).catch(() => {}); }, [pid, doneCount]);
  const act = async (t: Thread, a: "pause" | "resume" | "stop" | "aside" | "keep", days = 0) => {
    try { await threadsApi.act(t.id, a, "", undefined, days); load(); } catch (e) { setErr((e as Error).message); }
  };
  const newThread = async () => {
    if (!ask.trim()) return;
    try {
      if (two && ways[0].trim() && ways[1].trim()) await threadsApi.twoWays(pid, ask.trim(), ways[0].trim(), ways[1].trim());
      else await threadsApi.start(pid, ask.trim(), "", "", after);
      setAsk(""); setAdding(false); setAfter(""); setTwo(false); setWays(["", ""]); load();
    } catch (e) { setErr((e as Error).message); }
  };
  const all = threads || [];
  const words = q.trim().toLowerCase();
  const shown = words ? all.filter((t) => `${t.title} ${t.last} ${t.summary}`.toLowerCase().includes(words)) : all;
  const groups: { id: string; name: string; list: Thread[] }[] = [
    { id: "working", name: "Working", list: shown.filter((t) => ["running", "queued", "planning", "after"].includes(t.state)) },
    { id: "plans", name: "Plans waiting for Start", list: shown.filter((t) => t.state === "draft") },
    { id: "idle", name: "Idle", list: shown.filter((t) => ["paused", "stopped", "error"].includes(t.state)) },
    { id: "done", name: "Done", list: shown.filter((t) => t.state === "done") },
    { id: "aside", name: "Set aside", list: shown.filter((t) => t.state === "aside") },
    { id: "undone", name: "Undone", list: shown.filter((t) => t.state === "undone") },
  ];
  const known = new Set(groups.flatMap((g) => g.list.map((t) => t.id)));
  groups[0].list.push(...shown.filter((t) => !known.has(t.id)));  // any other state counts as working
  const nameOf = (id: string) => all.find((x) => x.id === id)?.title || "another thread";
  const flip = (id: string) => setShut((s) => s.includes(id) ? s.filter((x) => x !== id) : [...s, id]);
  const tabName = { threads: "Threads", context: "Context", library: "Library", decisions: "Decisions", ask: "Ask the project" };
  if (openTid) return <ThreadView tid={openTid} go={go} onBack={() => { setOpenTid(null); load(); }} onClose={onClose} />;
  return (
    <aside className="thr-panel prj" aria-label="Threads">
      <div className="prj-head">
        <div className="prj-tabs" role="tablist">
          {(["threads", "context"] as const).map((k) => <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "on" : ""}
            onClick={() => setTab(k)}>{k === "threads" ? <IconLayers className="ico" /> : <IconBook className="ico" />}{tabName[k]}</button>)}
          {!["threads", "context"].includes(tab) && <button role="tab" aria-selected className="on">{tabName[tab]}</button>}
          <Dropdown className="prj-more" title="More for this project" trigger={<IconPlus className="ico" />}>
            {(close) => <>
              <MenuItem icon={<IconPlus />} onClick={() => { close(); setTab("threads"); setAdding(true); }}>New thread</MenuItem>
              <MenuItem icon={<IconImage />} onClick={() => { close(); setTab("library"); }} hint="Everything the threads made">Library</MenuItem>
              <MenuItem icon={<IconCheck />} onClick={() => { close(); setTab("decisions"); }} hint="Every choice made in this project">Decisions</MenuItem>
              <MenuItem icon={<IconSearch />} onClick={() => { close(); setTab("ask"); }} hint="Answers from the notes and what threads made">Ask the project</MenuItem>
              <MenuItem icon={<IconWand />} onClick={() => { close(); setTab("threads"); setTidyOpen(true); }}>Tidy this project</MenuItem>
            </>}
          </Dropdown>
        </div>
        <button className="icon-btn" onClick={onClose} aria-label="Hide threads" title="Hide threads"><IconX className="ico" /></button>
      </div>
      {tidyOpen && tab === "threads" && <TidyBox pid={pid} onDone={load} />}
      {tab === "context" && <ProjectContext pid={pid} go={go} />}
      {tab === "decisions" && <Decisions pid={pid} />}
      {tab === "library" && <Library pid={pid} go={go} />}
      {tab === "ask" && <AskProject pid={pid} threads={all} />}
      {tab === "threads" && <>
      <label className="prj-search"><IconSearch className="ico" />
        <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search threads" aria-label="Search threads" /></label>
      {adding && <div className="thr-new">
        <textarea rows={3} value={ask} placeholder="What should this thread do?" onChange={(e) => setAsk(e.target.value)} autoFocus />
        {all.length > 0 && !two && <label className="thr-opt">Start after
          <select value={after} onChange={(e) => setAfter(e.target.value)}>
            <option value="">nothing (start now)</option>
            {all.filter((t) => t.state !== "done").map((t) => <option key={t.id} value={t.id}>{t.title} is done (gets what it made)</option>)}
          </select></label>}
        <label className="toggle thr-opt"><input type="checkbox" checked={two} onChange={(e) => setTwo(e.target.checked)} /> Try two ways and keep the better one</label>
        {two && <div className="thr-ways">
          <input value={ways[0]} placeholder="Way A, e.g. funny and light" onChange={(e) => setWays([e.target.value, ways[1]])} />
          <input value={ways[1]} placeholder="Way B, e.g. dark and serious" onChange={(e) => setWays([ways[0], e.target.value])} /></div>}
        <div className="row" style={{ gap: 6 }}><button className="btn small primary" disabled={!ask.trim() || (two && !(ways[0].trim() && ways[1].trim()))} onClick={newThread}>Start</button>
          <button className="btn small ghost" onClick={() => setAdding(false)}>Cancel</button></div></div>}
      {err && <p className="warn-text">{err}</p>}
      {made.length > 0 && !words && <div className="prj-made">
        <button className="prj-sub" onClick={() => setTab("library")}>Made in this project<IconChevronRight className="ico" /></button>
        <div className="prj-strip">{made.slice(0, 12).map((i) => <button key={i.image_id || i.message_id} className="prj-tile" title={`${i.thread}: ${i.title}`}
          onClick={() => go("chat", i.conversation_id)}>
          {i.kind === "picture" && i.image_id ? <img src={thumbUrl(i.image_id)} alt="" loading="lazy" /> : <span className="prj-doc"><IconBook className="ico" /></span>}
          <span className="prj-tile-t">{i.title}</span><span className="prj-tile-w">{fmtAgo(i.at)}</span></button>)}</div>
      </div>}
      {line && (line.now || line.next.length > 0) && <div className="thr-line" title="What is using the graphics card right now and what is next.">
        <span className="dot" />{line.now ? <>Graphics card: <b>{line.now}</b></> : "Graphics card is free"}
        {line.next.length > 0 && <span className="faint"> · next: {line.next.join(", ")}</span>}</div>}
      {waiting.length > 0 && <div className="thr-wait">
        <div className="prj-sub">Waiting on you · {waiting.length}</div>
        {waiting.map((w) => <WaitCard key={w.id} w={w} onDone={load} onOpen={() => setOpenTid(w.thread_id)} />)}
      </div>}
      {threads === null && <div className="empty"><span className="spinner" /></div>}
      {threads && threads.length === 0 && <p className="hint">No threads yet. Ask the coordinator for something that takes a while,
        like "write chapters 1 to 3" or "make the cast", and it starts threads for it here. Or press + then New thread.</p>}
      {words && shown.length === 0 && <p className="hint">No thread matches that.</p>}
      {groups.filter((g) => g.list.length > 0).map((g) => {
        const open = !shut.includes(g.id) || !!words;
        return <section key={g.id} className="prj-group">
          <button className="prj-sub" aria-expanded={open} onClick={() => flip(g.id)}>{g.name} · {g.list.length}
            <IconChevronRight className={"ico" + (open ? " turned" : "")} /></button>
          {open && g.list.sort((a, b) => b.updated_at - a.updated_at).map((t) =>
            <ThreadRow key={t.id} t={t} afterName={t.after_id ? nameOf(t.after_id) : ""} onOpen={() => setOpenTid(t.id)}
              act={(a, d) => act(t, a, d)} redo={async () => { await tidyApi.redoThread(t.id); load(); }} />)}
        </section>;
      })}
      </>}
    </aside>
  );
}

/** v1.0 one thread in the project view: a status mark, its name, one status line and how long ago it changed. */
function ThreadRow({ t, onOpen, act, afterName, redo }: { t: Thread; onOpen: () => void; afterName: string; redo: () => void;
  act: (a: "pause" | "resume" | "stop" | "aside" | "keep", days?: number) => void }) {
  const pct = t.total ? Math.round((100 * t.done) / t.total) : 0;
  const status = t.state === "after" ? `Starts when ${afterName} is done`
    : t.state === "aside" ? (t.aside_until ? `Comes back ${new Date(t.aside_until * 1000).toLocaleDateString()}` : "Until you bring it back")
    : t.state === "done" ? (t.summary || t.state_label)
    : [t.state_label, t.total > 0 ? `${t.done} of ${t.total}` : "", t.line > 1 ? `${t.line}${["", "st", "nd", "rd"][t.line] || "th"} in line` : ""].filter(Boolean).join(" · ")
      + (t.last ? `: ${t.last}` : "");
  return (
    <div className={"prj-row s-" + t.state + (t.waiting ? " wait" : "")}>
      <span className="prj-mark" aria-hidden>{t.state === "running" ? <span className="spinner sm" /> : t.state === "done" ? <IconCheck className="ico" /> : <i />}</span>
      <button className="prj-open" onClick={onOpen}>
        <span className="prj-t">{t.title}{t.way && <span className="faint"> · {t.way}</span>}</span>
        <span className="prj-s">{status}</span>
        {t.total > 0 && t.state !== "done" && <span className="thr-bar"><i style={{ width: pct + "%" }} /></span>}
      </button>
      <span className="prj-ago">{fmtAgo(t.updated_at)}</span>
      <Dropdown className="prj-dd" align="right" title="Thread options" trigger={<IconDots />}>
        {(close) => <>
          <MenuItem onClick={() => { close(); onOpen(); }}>Open</MenuItem>
          {["running", "queued"].includes(t.state) && <MenuItem onClick={() => { close(); act("pause"); }}>Pause</MenuItem>}
          {["paused", "stopped", "error", "aside"].includes(t.state) && <MenuItem onClick={() => { close(); act("resume"); }}>{t.state === "aside" ? "Bring it back" : "Carry on"}</MenuItem>}
          {!["stopped", "done", "aside", "undone"].includes(t.state) && <MenuItem onClick={() => { close(); act("stop"); }}>Stop</MenuItem>}
          {t.pair && <MenuItem onClick={() => { close(); act("keep"); }} hint="The other way is set aside">Keep this one</MenuItem>}
          {t.state === "undone" && <MenuItem onClick={() => { close(); redo(); }}>Bring back</MenuItem>}
          {!["aside", "undone"].includes(t.state) && <><MenuLine />
            <MenuItem onClick={() => { close(); act("aside", 1); }}>Set aside for a day</MenuItem>
            <MenuItem onClick={() => { close(); act("aside", 7); }}>Set aside for a week</MenuItem>
            <MenuItem onClick={() => { close(); act("aside", 0); }}>Set aside until I bring it back</MenuItem></>}
        </>}
      </Dropdown>
    </div>
  );
}

/** v1.0 (Ben): the project's context laid out like Claude's: instructions on top, pinned notes (shared with every chat
 * and thread), then everything else in the project with when it changed, and the project's storage at the bottom. */
function ProjectContext({ pid, go }: { pid: string; go: (page: string, id?: string) => void }) {
  const [p, setP] = useState<Project | null>(null);
  const [cast, setCast] = useState<Character[]>([]);
  const [items, setItems] = useState<LibItem[]>([]);
  const [folder, setFolder] = useState<{ linked: string; files: number } | null>(null);
  const [room, setRoom] = useState<Storage | null>(null);
  const [instr, setInstr] = useState<string | null>(null);
  const [q, setQ] = useState<string | null>(null);
  const [byName, setByName] = useState(false);
  const [over, setOver] = useState(false);
  const [note, setNote] = useState("");
  const reload = useCallback(async () => {
    const x = await api.project(pid); setP(x);
    api.characters().then((c) => setCast(c.filter((y) => x.character_ids.includes(y.id)))).catch(() => {});
  }, [pid]);
  useEffect(() => {
    reload().catch(() => {});
    threadsApi.library(pid).then((r) => setItems(r.items)).catch(() => {});
    req<{ files: unknown[]; linked: string }>("GET", `/api/projects/${pid}/folder`).then((r) => setFolder({ linked: r.linked || "", files: r.files.length })).catch(() => {});
    tidyApi.storage(pid).then(setRoom).catch(() => {});
  }, [pid, reload]);
  if (!p) return <div className="empty"><span className="spinner" /></div>;
  const setPinned = async (n: ProjectNote, on: boolean) => { await api.patchNote(p.id, n.id, { enabled: on }); reload(); };
  const upload = async (l: FileList | null, pin: boolean) => {
    const msgs: string[] = [];
    for (const f of Array.from(l || [])) {
      if (!/\.(txt|md|markdown|text|html?)$/i.test(f.name)) { msgs.push(`${f.name}: only text files can be added here.`); continue; }
      const text = await readNoteFile(f);
      if (text) await api.addNote(p.id, { title: f.name.replace(/\.[^.]+$/, ""), content: text.slice(0, 200000), enabled: pin });
    }
    setNote(msgs.join(" ")); reload();
  };
  const saveInstr = async () => { if (instr === null) return; await api.patchProject(p.id, { instructions: instr }); setInstr(null); reload(); };
  type Row = { key: string; icon: ReactNode; name: string; kind: string; at: number; open: () => void; pin?: () => void };
  const rows: Row[] = [
    ...(folder?.linked ? [{ key: "folder", icon: <IconFolder className="ico" />, name: folder.linked.split(/[\\/]/).filter(Boolean).pop() || folder.linked,
      kind: `Linked folder · ${folder.files} files`, at: 0, open: () => go("project-info", p.id) }] : []),
    ...p.notes.filter((n) => !n.enabled).map((n) => ({ key: n.id, icon: <IconNote className="ico" />, name: n.title || "Note", kind: "Note · not shared",
      at: n.created_at, open: () => go("project-info", p.id), pin: () => setPinned(n, true) })),
    ...items.map((i) => ({ key: i.image_id || i.message_id, icon: i.kind === "picture" && i.image_id ? <img src={thumbUrl(i.image_id)} alt="" /> : <IconBook className="ico" />,
      name: i.title, kind: `${i.kind === "picture" ? "Picture" : `Writing${i.words ? `, ${i.words.toLocaleString()} words` : ""}`} · ${i.thread}`, at: i.at,
      open: () => go("chat", i.conversation_id) })),
    ...cast.map((c) => ({ key: c.id, icon: <IconUsers className="ico" />, name: c.name, kind: "Character", at: 0, open: () => go("characters") })),
  ];
  const t = (q || "").trim().toLowerCase();
  const shown = rows.filter((r) => !t || `${r.name} ${r.kind}`.toLowerCase().includes(t))
    .sort((a, b) => byName ? a.name.localeCompare(b.name) : b.at - a.at);
  const pinned = p.notes.filter((n) => n.enabled);
  const ago = (at: number) => at ? new Date(at * 1000).toLocaleDateString(undefined, { month: "short", day: "numeric" }) : "";
  return <div className="prj-ctx">
    <div className="prj-ctx-bar"><b className="grow">All files</b>
      <Dropdown align="right" title="Add to the project" trigger={<IconPlus />}>
        {(close) => <>
          <label className="mi"><IconUpload className="ico" /><span className="mi-txt">Upload text files<small>Pinned: every chat and thread reads them</small></span>
            <input type="file" multiple hidden accept={TEXT_FILES} onChange={(e) => { close(); upload(e.target.files, true); e.target.value = ""; }} /></label>
          <MenuItem icon={<IconEdit />} onClick={() => { close(); go("project-info", p.id); }} hint="Notes, cast and a linked folder">Write a note or link a folder</MenuItem>
        </>}
      </Dropdown>
      <button className={"icon-btn" + (q !== null ? " on" : "")} title="Search" aria-label="Search the project's files" onClick={() => setQ(q === null ? "" : null)}><IconSearch /></button>
    </div>
    {q !== null && <input type="search" autoFocus value={q} placeholder="Search notes, writing, pictures…" onChange={(e) => setQ(e.target.value)} aria-label="Search" />}
    <div className="prj-instr" role={instr === null ? "button" : undefined} tabIndex={instr === null ? 0 : undefined}
      onClick={() => instr === null && setInstr(p.instructions)} onKeyDown={(e) => { if (e.key === "Enter" && instr === null) setInstr(p.instructions); }}>
      <b>Instructions</b>
      {instr === null
        ? <span className="prj-instr-t">{p.instructions.trim() || "Tell Burrow how to work in this project."}</span>
        : <><textarea rows={6} autoFocus value={instr} onChange={(e) => setInstr(e.target.value)}
            placeholder="e.g. Write in British English. Keep chapters around 2,000 words. The town is called Vell." />
          <div className="row" style={{ gap: 6 }}><button className="btn small primary" onClick={saveInstr}>Save</button>
            <button className="btn small ghost" onClick={() => setInstr(null)}>Cancel</button></div></>}
    </div>
    <div className="prj-sub2">Pinned</div>
    <div className={"prj-pins" + (over ? " over" : "") + (pinned.length ? "" : " empty")} onDragOver={(e) => { e.preventDefault(); setOver(true); }}
      onDragLeave={() => setOver(false)} onDrop={(e) => { e.preventDefault(); setOver(false); upload(e.dataTransfer.files, true); }}>
      {pinned.length === 0 ? <span>Drag a text file here to pin it. Pinned notes are read by every chat and thread.</span>
        : pinned.map((n) => <div key={n.id} className="prj-file">
          <span className="prj-file-i"><IconNote className="ico" /></span>
          <button className="prj-file-t" onClick={() => go("project-info", p.id)}><b>{n.title || "Note"}</b><small>Note · shared with every chat</small></button>
          <button className="icon-btn" title="Unpin (keeps the note, stops sharing it)" aria-label={`Unpin ${n.title}`} onClick={() => setPinned(n, false)}><IconPin /></button>
        </div>)}
    </div>
    {note && <p className="hint">{note}</p>}
    <div className="prj-cols"><span>Name</span><button onClick={() => setByName(!byName)}>{byName ? "Name ↑" : "Edited ↓"}</button></div>
    {shown.length === 0 && <p className="hint">{t ? "Nothing matches that." : "Writing and pictures the threads make show up here."}</p>}
    {shown.map((r) => <div key={r.key} className="prj-file">
      <span className="prj-file-i">{r.icon}</span>
      <button className="prj-file-t" onClick={r.open}><b>{r.name}</b><small>{r.kind}</small></button>
      {r.pin && <button className="icon-btn prj-pin-btn" title="Pin: share with every chat and thread" aria-label={`Pin ${r.name}`} onClick={r.pin}><IconPin /></button>}
      <span className="prj-ago">{ago(r.at)}</span>
    </div>)}
    {room && <div className="prj-room"><b>Project storage</b><span>{fmtBytes(room.total_bytes)}</span>
      <a className="grow" href={tidyApi.zipUrl(p.id)} download>Download everything (ZIP)</a></div>}
  </div>;
}

function TidyBox({ pid, onDone }: { pid: string; onDone: () => void }) {
  const [plan, setPlan] = useState<string[] | null>(null);
  const [last, setLast] = useState<{ done: string[]; auto: boolean } | null>(null);
  const [auto, setAuto] = useState(true);
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => tidyApi.plan(pid).then((r) => { setPlan(r.plan); setLast(r.last); setAuto(r.auto); }).catch(() => setPlan([])), [pid]);
  useEffect(() => { load(); }, [load]);
  const run = async () => {
    setBusy(true);
    try { const r = await tidyApi.apply(pid); toast(r.done.length ? `Tidied ${r.done.length} things` : "Already tidy"); load(); onDone(); }
    finally { setBusy(false); }
  };
  const undo = async () => { await tidyApi.undo(pid); toast("Put back how it was"); load(); onDone(); };
  return <div className="thr-card">
    <span className="thr-title">Tidy this project</span>
    {plan === null ? <span className="spinner sm" /> : plan.length === 0 ? <span className="thr-last">Nothing to tidy right now.</span> :
      <ul className="thr-notes">{plan.map((p, i) => <li key={i}>{p}</li>)}</ul>}
    <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
      <button className="btn small primary" disabled={busy || !plan?.length} onClick={run}>Tidy now</button>
      {last && <button className="btn small" onClick={undo} title={last.done.join("\n")}>Undo tidy ({last.done.length})</button>}
    </div>
    <label className="toggle thr-opt"><input type="checkbox" checked={auto} onChange={async (e) => { setAuto(e.target.checked); await tidyApi.auto(e.target.checked); }} />
      The coordinator tidies up by itself (you can always undo)</label>
    <span className="thr-last">Nothing is ever deleted: chats get clear names, finished threads fold into one line, old plans and stopped threads are put away, and doubled notes are switched off.</span>
  </div>;
}

function Decisions({ pid }: { pid: string }) {
  const [list, setList] = useState<Decision[] | null>(null);
  const [text, setText] = useState("");
  useEffect(() => { tidyApi.decisions(pid).then((r) => setList(r.decisions)).catch(() => setList([])); }, [pid]);
  const add = async () => { if (!text.trim()) return; setList((await tidyApi.addDecision(pid, text.trim())).decisions); setText(""); };
  const who: Record<string, string> = { answer: "You answered", plan: "You started", "two ways": "You kept", thread: "A thread decided", undo: "You undid", you: "You noted" };
  return <div className="thr-lib">
    <p className="hint">Every choice made in this project, newest first.</p>
    <div className="row" style={{ gap: 6 }}><input value={text} placeholder="Add a decision, e.g. The town is called Vell" onChange={(e) => setText(e.target.value)}
      onKeyDown={(e) => { if (e.key === "Enter") add(); }} /><button className="btn small" disabled={!text.trim()} onClick={add}>Add</button></div>
    {list === null ? <span className="spinner sm" /> : list.length === 0 ? <p className="hint">No decisions yet.</p> :
      <ul className="thr-decisions">{list.map((d) => <li key={d.id}><span className="faint small">{who[d.source] || d.source} · {new Date(d.at * 1000).toLocaleDateString()}</span><br />{d.text}</li>)}</ul>}
  </div>;
}

function Library({ pid, go }: { pid: string; go: (page: string, id?: string) => void }) {
  const [items, setItems] = useState<LibItem[] | null>(null);
  const [notes, setNotes] = useState<{ id: string; title: string }[]>([]);
  useEffect(() => { threadsApi.library(pid).then((r) => { setItems(r.items); setNotes(r.notes); }).catch(() => setItems([])); }, [pid]);
  if (items === null) return <div className="empty"><span className="spinner" /></div>;
  const pics = items.filter((i) => i.kind === "picture");
  const writing = items.filter((i) => i.kind === "writing");
  return <div className="thr-lib">
    {items.length === 0 && notes.length === 0 && <p className="hint">Everything the threads make lands here: writing, pictures and notes.</p>}
    {pics.length > 0 && <><div className="thr-sub">Pictures ({pics.length})</div>
      <div className="thr-pics">{pics.slice(0, 60).map((i) => <button key={i.image_id} title={`${i.thread}: ${i.title}`} onClick={() => go("chat", i.conversation_id)}>
        <img src={thumbUrl(i.image_id!)} alt={i.title} loading="lazy" /></button>)}</div></>}
    {writing.length > 0 && <><div className="thr-sub">Writing ({writing.length})</div>
      {writing.map((i) => <button key={i.message_id} className="thr-card thr-result" onClick={() => go("chat", i.conversation_id)}>
        <span className="thr-title">{i.title}</span><span className="thr-last">{i.thread} · {i.words?.toLocaleString()} words</span></button>)}</>}
    {notes.length > 0 && <><div className="thr-sub">Shared project memory ({notes.length} notes)</div>
      <p className="hint">Every thread reads these. Threads add to them as they decide things. Edit them on the project page.</p>
      <ul className="thr-notes">{notes.slice(0, 30).map((n) => <li key={n.id}>{n.title}</li>)}</ul></>}
  </div>;
}

function AskProject({ pid, threads }: { pid: string; threads: Thread[] }) {
  const [q, setQ] = useState("");
  const [who, setWho] = useState("");
  const [a, setA] = useState("");
  const [busy, setBusy] = useState(false);
  const go = async () => {
    if (!q.trim()) return;
    setBusy(true); setA("");
    try { setA((await threadsApi.ask(pid, q.trim(), who)).answer); } catch (e) { setA((e as Error).message); } finally { setBusy(false); }
  };
  return <div className="thr-askbox">
    <p className="hint">Ask anything about the project. It answers from the notes and what the threads made, and says where it found it.</p>
    <select value={who} onChange={(e) => setWho(e.target.value)}>
      <option value="">The whole project</option>
      {threads.map((t) => <option key={t.id} value={t.title}>Only: {t.title}</option>)}
    </select>
    <textarea rows={2} value={q} placeholder="e.g. What did we name the captain?" onChange={(e) => setQ(e.target.value)}
      onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); go(); } }} />
    <button className="btn small primary" disabled={busy || !q.trim()} onClick={go}>{busy ? "Reading…" : "Ask"}</button>
    {a && <div className="explain-pop">{a}</div>}
  </div>;
}

function WaitCard({ w, onDone, onOpen }: { w: Waiting; onDone: () => void; onOpen: () => void }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const send = async (a: string) => {
    if (!a.trim()) return;
    setBusy(true);
    try { await threadsApi.answer(w.id, a.trim()); onDone(); } finally { setBusy(false); }
  };
  return (
    <div className="thr-card wait">
      <button className="thr-open" onClick={onOpen}><span className="thr-last">{w.thread_title}</span><span className="thr-title">{w.title}</span></button>
      {w.options.length > 0 && <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
        {w.options.map((o) => <button key={o} className="btn small" disabled={busy} onClick={() => send(o)}>{o}</button>)}</div>}
      <div className="row" style={{ gap: 6, marginTop: 6 }}>
        <input value={text} placeholder="Or type an answer" onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter") send(text); }} />
        <button className="btn small primary" disabled={busy || !text.trim()} onClick={() => send(text)}>Send</button></div>
    </div>
  );
}

/** v0.61.0 the right side of a thread's chat: its live checklist, plan to check first, and pause, stop or change. */
export function ThreadSide({ tid, go, onClose }: { tid: string; go: (page: string, id?: string) => void; onClose: () => void }) {
  const { t, err, act } = useThread(tid);
  if (!t) return <aside className="thr-panel">{err ? <p className="warn-text">{err}</p> : <span className="spinner" />}</aside>;
  return (
    <aside className="thr-panel" aria-label="Thread checklist">
      <div className="thr-head"><strong className="grow">{t.title}</strong>
        <button className="icon-btn" onClick={onClose} aria-label="Hide the checklist" title="Hide"><IconX className="ico" /></button></div>
      <ThreadChecklist t={t} err={err} act={act} go={go} />
      <ChangeBox act={act} />
    </aside>
  );
}

type Act = (a: "pause" | "resume" | "stop" | "change" | "plan", text?: string, st?: string[]) => Promise<void>;

function useThread(tid: string) {
  const [t, setT] = useState<Thread | null>(null);
  const [err, setErr] = useState("");
  const load = useCallback(() => threadsApi.get(tid).then(setT).catch((e) => setErr(e.message)), [tid]);
  useEffect(() => { setT(null); load(); const i = setInterval(load, 3000); return () => clearInterval(i); }, [load]);
  const act: Act = async (a, text = "", st) => {
    try { setT(await threadsApi.act(tid, a, text, st)); setErr(""); } catch (e) { setErr((e as Error).message); }
  };
  return { t, err, act, load };
}

function ChangeBox({ act }: { act: Act }) {
  const [change, setChange] = useState("");
  return <>
    <div className="thr-sub">Change it</div>
    <textarea rows={2} value={change} placeholder="A new instruction. It reads it at its next step." onChange={(e) => setChange(e.target.value)} />
    <button className="btn small" disabled={!change.trim()} onClick={() => { act("change", change.trim()); setChange(""); }}>Send to the thread</button>
  </>;
}

/** The checklist: the plan to check and Start, then live ticks, with pause, carry on and stop. */
function ThreadChecklist({ t, err, act, go, compact }: { t: Thread; err: string; act: Act; go: (page: string, id?: string) => void; compact?: boolean }) {
  const [steps, setSteps] = useState<string[] | null>(null);
  useEffect(() => { if (t.state === "draft" && steps === null) setSteps(t.plan.map((s) => s.text)); }, [t, steps]);
  useEffect(() => { if (t.state !== "draft") setSteps(null); }, [t.state]);
  return <>
    <div className={"thr-state s-" + t.state}>{t.state === "running" && <span className="spinner sm" />}{t.state_label}
      {t.total > 0 && t.state !== "draft" && <span className="faint"> · {t.done} of {t.total}</span>}</div>
    {t.state === "planning" && <p className="hint"><span className="spinner sm" /> Writing the plan…</p>}
    {t.state === "draft" && steps && <>
      <p className="hint">Check the plan. Change, add or remove steps, then press Start. Nothing runs before that.</p>
      <ol className="flow-plan">{steps.map((s, i) => <li key={i}>
        <input value={s} aria-label={`Step ${i + 1}`} onChange={(e) => setSteps(steps.map((x, k) => k === i ? e.target.value : x))} />
        <button className="icon-btn" title="Remove this step" onClick={() => setSteps(steps.filter((_, k) => k !== i))}>✕</button></li>)}</ol>
      <div className="row" style={{ gap: 8 }}>
        <button className="btn small" onClick={() => setSteps([...steps, ""])}>Add a step</button>
        <button className="btn small primary" disabled={!steps.some((s) => s.trim())} onClick={() => act("plan", "", steps.filter((s) => s.trim()))}>Start</button></div>
    </>}
    {t.state !== "draft" && t.state !== "planning" && t.plan.length > 0 && <ul className="build-steps">{t.plan.map((s, i) => (
      <li key={i} className={s.done ? "done" : "todo"}><span className="tick">{s.done ? "✓" : ""}</span>{s.text}</li>))}</ul>}
    {t.last && t.state !== "draft" && !compact && <p className="hint">Latest: {t.last}</p>}
    {t.summary && !compact && <p>{t.summary}</p>}
    {(err || t.error) && <p className="warn-text">{err || t.error}</p>}
    <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
      {["running", "queued"].includes(t.state) && <button className="btn small" onClick={() => act("pause")}>Pause</button>}
      {["paused", "stopped", "error"].includes(t.state) && <button className="btn small" onClick={() => act("resume")}>Carry on</button>}
      {!["stopped", "done"].includes(t.state) && <button className="btn small ghost" onClick={() => act("stop")}>Stop</button>}
      {!compact && <button className="btn small ghost" onClick={() => go("project", t.project_id)}>Project</button>}
      {!compact && <button className="btn small ghost" title="Puts its chat and the notes it saved aside (nothing is deleted). Bring it back from the threads list."
        onClick={async () => { await tidyApi.undoThread(t.id); toast("Undid this thread. Bring it back from the threads list (Undone)."); go("project", t.project_id); }}>Undo this whole thread</button>}
    </div>
  </>;
}

/** v1.1.4 (Ben: "when I click a thread, don't open a whole new window: show it in that same half of the screen, like
 * Claude does"): a thread opens inside the threads side, wider, with its checklist, its own chat (its plan, the parts
 * it wrote, its questions) and a box to answer or change it. The coordinator chat stays on the left. */
function ThreadView({ tid, go, onBack, onClose }: { tid: string; go: (page: string, id?: string) => void; onBack: () => void; onClose: () => void }) {
  const { t, err, act } = useThread(tid);
  const [conv, setConv] = useState<Conversation | null>(null);
  const [waiting, setWaiting] = useState<Waiting[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [listOpen, setListOpen] = useState(true);
  const scroller = useRef<HTMLDivElement | null>(null);
  const cid = t?.conversation_id || "";
  const pid = t?.project_id || "";
  const loadChat = useCallback(() => {
    if (!cid) return;
    api.conversation(cid).then((c) => setConv((x) => x && x.id === c.id && (x.messages?.length || 0) === (c.messages?.length || 0)
      && x.messages?.[x.messages.length - 1]?.content === c.messages?.[c.messages.length - 1]?.content ? x : c)).catch(() => {});
    if (pid) threadsApi.list(pid).then((r) => setWaiting(r.waiting.filter((w) => w.thread_id === tid))).catch(() => {});
  }, [cid, pid, tid]);
  useEffect(() => { loadChat(); const i = setInterval(loadChat, 3000); return () => clearInterval(i); }, [loadChat]);
  const count = conv?.messages?.length || 0;
  useEffect(() => { const el = scroller.current; if (el) el.scrollTop = el.scrollHeight; }, [count, waiting.length]);
  const send = async () => {
    const v = text.trim();
    if (!v || busy) return;
    setBusy(true);
    try { await act("change", v); setText(""); loadChat(); } finally { setBusy(false); }
  };
  const msgs = (conv?.messages || []).filter((m) => m.role !== "system" && m.content.trim());
  // v1.2.3 (Ben: "If I click any artifact in chat it moves the thread to the main window. It's supposed to open the
  // artifact as a window like Claude does"): a page, picture or code a thread made opens right here, in this half
  const versions = useMemo(() => collectVersions(conv?.messages || []), [conv?.messages]);
  const [art, setArt] = useState<{ id: string; index: number | null } | null>(null);
  const mine = (msgId: string, a: Artifact, occ: number): [number, number] => {
    const list = versions.get(a.id) ?? [];
    const v = list.filter((x) => x.msgId === msgId)[occ];
    return [v ? list.indexOf(v) : list.length - 1, list.length];
  };
  const { width, handle } = useSideWidth();
  const artList = art ? versions.get(art.id) : undefined;
  if (art && artList && artList.length > 0) return (
    <div className="thr-art-wrap" style={width ? { flex: `0 0 ${width}px` } : undefined}>
      {handle}
      <ArtifactPanel versions={artList} index={art.index ?? artList.length - 1} streaming={false}
        onIndex={(i) => setArt({ id: art.id, index: i >= artList.length - 1 ? null : i })}
        onClose={() => setArt(null)} onHelp={() => {}} appId={cid}
        onSend={(v) => { act("change", v); setArt(null); }} onRestored={() => { setArt(null); loadChat(); }} />
    </div>
  );
  return (
    <aside className="thr-panel thr-view wide" aria-label="Thread" style={width ? { flex: `0 0 ${width}px` } : undefined}>
      {handle}
      <div className="thr-head">
        <button className="icon-btn" onClick={onBack} aria-label="Back to the threads" title="Back to the threads"><IconChevronLeft className="ico" /></button>
        <strong className="grow" title={t?.title}>{t?.title || "Thread"}</strong>
        {cid && <button className="icon-btn" onClick={() => go("chat", cid)} aria-label="Open as a full page" title="Open as a full page"><IconExpand className="ico" /></button>}
        <button className="icon-btn" onClick={onClose} aria-label="Hide threads" title="Hide threads"><IconX className="ico" /></button>
      </div>
      {!t ? (err ? <p className="warn-text">{err}</p> : <span className="spinner" />) : <>
        <div className="thr-view-list">
          <button className="prj-sub" aria-expanded={listOpen} onClick={() => setListOpen(!listOpen)}>
            {t.state === "draft" ? "Plan waiting for Start" : "Checklist"}<IconChevronRight className={"ico" + (listOpen ? " turned" : "")} /></button>
          {listOpen ? <ThreadChecklist t={t} err={err} act={act} go={go} compact />
            : <div className={"thr-state s-" + t.state}>{t.state_label}{t.total > 0 && ` · ${t.done} of ${t.total}`}</div>}
        </div>
        <div className="thr-view-chat" ref={scroller}>
          {conv === null && <span className="spinner" />}
          {msgs.map((m) => <div key={m.id} className={"thr-msg " + m.role}>
            {m.role === "user" ? <div className="thr-bubble">{m.content}</div>
              : <ReplyBody text={m.content} pickable={false} convId={cid} messageId={m.id}
                  versionOf={(a, occ) => { const [i, n] = mine(m.id, a, occ); return { n: i + 1, total: n }; }}
                  onOpen={(a, occ) => { const [i, n] = mine(m.id, a, occ); setArt({ id: a.id, index: i >= n - 1 ? null : i }); }} openId={art?.id} />}
          </div>)}
          {t.state === "running" && <div className="thr-state"><span className="spinner sm" />{t.last || "Working…"}</div>}
          {waiting.map((w) => <WaitCard key={w.id} w={w} onDone={loadChat} onOpen={() => {}} />)}
        </div>
        <div className="thr-view-reply">
          <textarea rows={2} value={text} disabled={busy}
            placeholder={t.state === "draft" ? "Tell it what to change in the plan, or press Start above" : "Reply to this thread: an answer, a change or something to add"}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }} />
          <button className="icon-btn send" disabled={busy || !text.trim()} onClick={send} aria-label="Send to the thread" title="Send to the thread"><IconSend className="ico" /></button>
        </div>
      </>}
    </aside>
  );
}

const WIDTH_KEY = "burrow.threadSideWidth";

/** v1.2.3 (Ben: "the bar separating the coordinator chat and the thread chat: I click and drag to resize, like
 * Claude"): the thread side is as wide as you drag it, and keeps that width. Double-click the bar to reset it. */
function useSideWidth(): { width: number | null; handle: ReactNode } {
  const [width, setWidth] = useState<number | null>(() => {
    const v = Number(localStorage.getItem(WIDTH_KEY) || 0);
    return v >= 320 ? v : null;
  });
  const clamp = (w: number) => Math.round(Math.max(320, Math.min(w, window.innerWidth - 420)));
  const start = (e: React.PointerEvent<HTMLDivElement>) => {
    e.preventDefault();
    const bar = e.currentTarget;
    bar.setPointerCapture(e.pointerId);
    document.body.classList.add("resizing-side");
    let last = width;
    const move = (ev: PointerEvent) => { last = clamp(window.innerWidth - ev.clientX); setWidth(last); };
    const up = () => {
      bar.removeEventListener("pointermove", move);
      bar.removeEventListener("pointerup", up);
      document.body.classList.remove("resizing-side");
      if (last) localStorage.setItem(WIDTH_KEY, String(last));
    };
    bar.addEventListener("pointermove", move);
    bar.addEventListener("pointerup", up);
  };
  const key = (e: React.KeyboardEvent) => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    const w = clamp((width || window.innerWidth / 2) + (e.key === "ArrowLeft" ? 40 : -40));
    setWidth(w); localStorage.setItem(WIDTH_KEY, String(w));
  };
  const handle = <div className="side-resize" role="separator" aria-orientation="vertical" aria-label="Drag to make the thread side wider or narrower"
    title="Drag to resize (double-click to reset)" tabIndex={0} onPointerDown={start} onKeyDown={key}
    onDoubleClick={() => { setWidth(null); localStorage.removeItem(WIDTH_KEY); }} />;
  return { width, handle };
}
