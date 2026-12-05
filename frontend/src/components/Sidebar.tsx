import { Fragment, ReactNode, useEffect, useRef, useState } from "react";
import { Conversation, Project, SystemInfo, UpdateInfo, api, fmtGB } from "../api";
import { GpuMeter } from "./GpuMeter";
import { Dropdown, MenuItem, MenuLine } from "./Menu";
import { deleteChatsWithUndo, toast } from "./Toast";
import { getUnseen } from "./Done";
import { Glyph } from "./glyphs";
import { dayGroup, useUiStyle } from "../theme";
import {
  IconBook, IconBox, IconCube, IconPad, IconBulb, IconChat, IconChevronDown, IconChevronRight, IconCode, IconCog, IconDots, IconEdit, IconFolder, IconHelp,
  IconCheck, IconImage, IconKeyboard, IconLayers, IconLock, IconPlus, IconPower, IconSearch, IconSidebar, IconSpark, IconStar, IconTrash, IconUpdate,
  IconUsers, IconVideo, IconWand, IconFilm, IconShapes, IconMusic, IconPixels, IconGlobe, IconPin, Logo,
} from "./icons";

// v0.17.0: a calm, Claude-like sidebar. A few main links, everything else folded under "More", starred chats,
// recents with a "..." menu, one quiet line for the graphics card, and your name at the bottom with a menu.

type Nav = { key: string; label: string; icon: ReactNode; badge?: number };
const MORE_KEY = "burrow.sideMore";
const PINS_KEY = "burrow.sidePins";

export type SidebarProps = {
  route: { page: string; id: string | null };
  go: (page: string, id?: string) => void;
  collapsed: boolean; toggleSide: () => void;
  convs: Conversation[]; projects: Project[]; refreshConvs: () => void;
  sys: SystemInfo | null; refreshSys: () => void;
  update: UpdateInfo | null; onUpdate: () => void; onShutdown: () => void;
  pinSet: boolean; onLock: () => void; onSearch: () => void;
  modelUpdates: number; newerSetups: number; inboxOpen?: number;
};

export function Sidebar(p: SidebarProps) {
  const { route, go, collapsed, convs, projects } = p;
  const [more, setMore] = useState(() => { try { return localStorage.getItem(MORE_KEY) === "open"; } catch { return false; } });
  // v0.50: pages under More can be pinned to the top list (kept in this browser)
  const [pins, setPins] = useState<string[]>(() => { try { return JSON.parse(localStorage.getItem(PINS_KEY) || "[]"); } catch { return []; } });
  const flipPin = (key: string) => setPins((x) => {
    const next = x.includes(key) ? x.filter((k) => k !== key) : [...x, key];
    try { localStorage.setItem(PINS_KEY, JSON.stringify(next)); } catch { /* private window */ }
    return next;
  });
  const toggleMore = () => setMore((m) => { try { localStorage.setItem(MORE_KEY, m ? "closed" : "open"); } catch { /* private */ } return !m; });
  const [name, setName] = useState("");
  useEffect(() => {
    const load = () => api.you().then((y) => {
      const d = y.personas.find((x) => x.id === y.persona_default) || y.personas[0];
      setName(d?.name || "");
    }).catch(() => {});
    load();
    window.addEventListener("burrow-you-changed", load);
    return () => window.removeEventListener("burrow-you-changed", load);
  }, []);

  const main: Nav[] = [
    { key: "chats", label: "Chats", icon: <IconChat /> },
    { key: "projects", label: "Projects", icon: <IconFolder /> },
    { key: "artifacts", label: "Artifacts", icon: <IconShapes /> },
    { key: "inbox", label: "Inbox", icon: <IconCheck />, badge: p.inboxOpen },
    { key: "characters", label: "Characters", icon: <IconUsers /> },
    { key: "write", label: "Write", icon: <IconBook /> },
    { key: "image", label: "Images", icon: <IconImage /> },
  ];
  // v0.65.0 everyday helpers live under More
  const extra: Nav[] = [
    { key: "helpers", label: "Helpers", icon: <IconCheck /> },
    { key: "learn", label: "Learn", icon: <IconBulb /> },
    { key: "studio", label: "Studio", icon: <IconWand /> },
    { key: "video", label: "Video", icon: <IconVideo /> },
    { key: "av", label: "Video & audio", icon: <IconFilm /> },
    { key: "design", label: "Design", icon: <IconShapes /> },
    { key: "3d", label: "3D", icon: <IconBox /> },
    { key: "sounds", label: "Music & sounds", icon: <IconMusic /> },
    { key: "gameart", label: "Game art", icon: <IconPixels /> },
    { key: "minecraft", label: "Minecraft", icon: <IconCube /> },
    { key: "games", label: "Game maker", icon: <IconPad /> },
    { key: "apps", label: "Apps & bots", icon: <IconGlobe /> },
    { key: "browser", label: "Browser", icon: <IconGlobe /> },
    { key: "code", label: "Code", icon: <IconCode /> },
    { key: "models", label: "Models", icon: <IconBox />, badge: p.modelUpdates },
    { key: "setups", label: "Recommended setups", icon: <IconWand />, badge: p.newerSetups },
    { key: "training", label: "LoRA training", icon: <IconSpark /> },
  ];
  const isOn = (key: string) => route.page === key || (key === "projects" && route.page === "project")
    || (key === "models" && route.page === "compare");
  // A page under "More" that is open keeps the group open, so you can see where you are.
  const pinned = extra.filter((n) => pins.includes(n.key));
  const unpinned = extra.filter((n) => !pins.includes(n.key));
  const moreOpen = more || unpinned.some((n) => isOn(n.key));
  const extraBadges = unpinned.reduce((s, n) => s + (n.badge || 0), 0);
  const link = (n: Nav) => (
    <button key={n.key} className={isOn(n.key) ? "on" : ""} onClick={() => go(n.key)} title={n.label} aria-current={isOn(n.key) ? "page" : undefined}>
      {n.icon}<span className="lbl">{n.label}</span>
      {!!n.badge && <span className="dot-count" title={n.key === "models" ? "Model updates available" : n.key === "inbox" ? "Waiting for your answer" : "Better models are recommended"}>{n.badge}</span>}
    </button>
  );
  const starred = convs.filter((c) => c.pinned);
  const recent = convs.filter((c) => !c.pinned);
  const byDate = useUiStyle() === "claude";  // v0.74.0 recents grouped by date in Claude style
  const initial = (name || "You").trim().charAt(0).toUpperCase();
  // v0.77.0 drag chats into projects: while a chat is dragged, the projects show up as places to drop it
  const [dragId, setDragId] = useState("");
  const [over, setOver] = useState("");
  const [unseen, setUnseen] = useState<string[]>(getUnseen);
  useEffect(() => {
    const on = () => setUnseen(getUnseen());
    window.addEventListener("burrow-unseen", on);
    return () => window.removeEventListener("burrow-unseen", on);
  }, []);
  const dropInto = async (pid: string, cid: string) => {
    setDragId(""); setOver("");
    const c = convs.find((x) => x.id === cid);
    if (!c || (c.project_id || "") === pid) return;
    try {
      await api.patchConversation(cid, { project_id: pid });
      p.refreshConvs();
      toast(pid ? `Moved to ${projects.find((x) => x.id === pid)?.name || "the project"}` : "Taken out of the project");
    } catch (e) { toast((e as Error).message); }
  };
  const rowProps = { dragging: (id: string) => setDragId(id), unseen };
  const targets = [...projects].sort((a, b) => Number(!!b.pinned) - Number(!!a.pinned) || b.updated_at - a.updated_at).slice(0, 8);

  return (
    <aside className="side">
      <div className="side-top">
        <button className="brand" onClick={() => go("chat")} title="Home"><span className="logo-slot"><Logo /></span><span className="brand-name">Burrow</span></button>
        <button className="icon-btn side-toggle" onClick={p.toggleSide} title={collapsed ? "Open sidebar" : "Close sidebar"}
          aria-label={collapsed ? "Open sidebar" : "Close sidebar"}><IconSidebar /></button>
      </div>
      <button className="new-chat" onClick={() => go("chat")} title="New chat (Ctrl+Shift+O)"><span className="plus"><IconPlus className="ico" /></span><span className="lbl">New chat</span></button>
      <nav className="nav">
        <button onClick={p.onSearch} title="Search chats (Ctrl+K)"><IconSearch /><span className="lbl">Search</span><kbd className="lbl-kbd">Ctrl K</kbd></button>
        {main.map(link)}
        {pinned.map((n) => <div key={n.key} className="nav-row">{link(n)}
          <button className="pin-btn on" onClick={() => flipPin(n.key)} title={`Unpin ${n.label} (back under More)`} aria-label={`Unpin ${n.label}`}><IconPin /></button></div>)}
        <button className={"more-toggle" + (moreOpen ? " open" : "")} onClick={toggleMore} aria-expanded={moreOpen} title="More pages">
          <IconLayers /><span className="lbl">More</span>
          {!moreOpen && extraBadges > 0 && <span className="dot-count">{extraBadges}</span>}
          <IconChevronRight className="ico chev" />
        </button>
        {moreOpen && <div className="nav-more">{unpinned.map((n) => <div key={n.key} className="nav-row">{link(n)}
          <button className="pin-btn" onClick={() => flipPin(n.key)} title={`Pin ${n.label} to the top`} aria-label={`Pin ${n.label} to the top`}><IconPin /></button></div>)}
          {unpinned.length === 0 && <div className="hint" style={{ padding: "4px 12px" }}>Everything is pinned.</div>}</div>}
      </nav>
      <div className="side-scroll">
        {dragId && !collapsed && <div className="drop-tray" role="list" aria-label="Drop the chat into a project">
          <div className="side-section"><span>Drop into a project</span></div>
          {targets.map((x) => <div key={x.id} role="listitem" className={"drop-t" + (over === x.id ? " over" : "")}
            onDragOver={(e) => { e.preventDefault(); e.dataTransfer.dropEffect = "move"; setOver(x.id); }} onDragLeave={() => setOver("")}
            onDrop={(e) => { e.preventDefault(); dropInto(x.id, e.dataTransfer.getData("text/burrow-chat") || dragId); }}>
            <span className="pi small"><Glyph v={x.icon} fallback="folder" /></span><span className="t">{x.name}</span></div>)}
          {convs.find((c) => c.id === dragId)?.project_id && <div role="listitem" className={"drop-t out" + (over === "-" ? " over" : "")}
            onDragOver={(e) => { e.preventDefault(); setOver("-"); }} onDragLeave={() => setOver("")}
            onDrop={(e) => { e.preventDefault(); dropInto("", e.dataTransfer.getData("text/burrow-chat") || dragId); }}><span className="t">Take it out of its project</span></div>}
          {targets.length === 0 && <div className="hint" style={{ padding: "4px 12px" }}>Make a project first on the Projects page.</div>}
        </div>}
        {starred.length > 0 && <>
          <div className="side-section"><span>Starred</span></div>
          <div className="convs">{starred.map((c) => <ConvRow key={c.id} c={c} {...p} {...rowProps} />)}</div>
        </>}
        <div className="side-section"><span>Recents</span></div>
        <div className="convs">
          {convs.length === 0 && <div className="hint" style={{ padding: "4px 12px" }}>No chats yet.</div>}
          {recent.slice(0, 30).map((c, i, a) => {
            const g = byDate && !collapsed ? dayGroup(c.updated_at) : "";
            return <Fragment key={c.id}>{g && (i === 0 || dayGroup(a[i - 1].updated_at) !== g) && <div className="conv-day">{g}</div>}
              <ConvRow c={c} {...p} {...rowProps} project={projects.find((x) => x.id === c.project_id)} /></Fragment>;
          })}
          {recent.length > 30 && <button className="conv all" onClick={() => go("chats")}><span className="t">All chats</span><IconChevronRight className="ico" /></button>}
        </div>
      </div>
      <div className="side-bottom">
        <Dropdown up className="gpu-dd" btnClass="gpu-mini" title="Graphics card and memory" trigger={<GpuMini sys={p.sys} />}>
          {() => <GpuMeter sys={p.sys} refresh={p.refreshSys} />}
        </Dropdown>
        <Dropdown up className="me-dd" btnClass="me" label="Your menu" trigger={<>
          <span className="me-av">{initial}</span>
          <span className="me-txt lbl"><b>{name || "You"}</b>
            <small className={p.update?.available ? "upd" : ""}>{p.update?.available ? `Update to ${p.update.latest} ready` : `Burrow v${p.sys?.version ?? ""}`}</small></span>
          <IconChevronDown className="ico lbl" />
        </>}>
          {(close) => <>
            <MenuItem icon={<IconCog />} onClick={() => { close(); go("settings"); }}>Settings</MenuItem>
            <MenuItem icon={<IconWand />} onClick={() => { close(); go("customize"); }} hint="Skills, connectors, styles, prompts, characters">Customize</MenuItem>
            <MenuItem icon={<IconHelp />} onClick={() => { close(); go("help"); }}>Help and guides</MenuItem>
            <MenuItem icon={<IconKeyboard />} onClick={() => { close(); window.dispatchEvent(new Event("burrow-shortcuts")); }} right={<kbd className="mi-kbd">Ctrl /</kbd>}>Keyboard shortcuts</MenuItem>
            {p.pinSet && <MenuItem icon={<IconLock />} onClick={() => { close(); p.onLock(); }} hint="The PIN is needed to open it again">Lock Burrow</MenuItem>}
            <MenuLine />
            {p.update?.available
              ? <MenuItem icon={<IconUpdate />} onClick={() => { close(); p.onUpdate(); }} right={<span className="badge accent">New</span>}>Update to {p.update.latest}</MenuItem>
              : <MenuItem icon={<IconUpdate />} onClick={() => { close(); go("settings", "updates"); }} hint={`You have v${p.sys?.version ?? ""}`}>Check for updates</MenuItem>}
            <MenuItem icon={<IconPower />} onClick={() => { close(); p.onShutdown(); }} hint="Turn Burrow off and free your GPU">Shut down</MenuItem>
          </>}
        </Dropdown>
      </div>
    </aside>
  );
}

function GpuMini({ sys }: { sys: SystemInfo | null }) {
  if (!sys) return <span className="gm-txt lbl">Connecting…</span>;
  const g = sys.gpu;
  const loaded = sys.llm.state === "ready" ? sys.llm.model_name : sys.image?.state === "ready" ? "Image engine" : "";
  const [used, total, what] = g.available ? [g.used_mb || 0, g.total_mb || 1, "GPU"] : [(sys.ram?.total_mb || 0) - (sys.ram?.available_mb || 0), sys.ram?.total_mb || 1, "RAM"];
  const pct = Math.min(100, (used / total) * 100);
  return <>
    <span className="gm-ring" style={{ ["--p" as string]: `${pct}%` }} aria-hidden />
    <span className="gm-txt lbl">{loaded ? <><i className="dot on" />{loaded}</>
      : sys.llm.state === "loading" ? <span className="faint-ok">Loading {sys.llm.model_name}…</span>
      : <span className="faint-ok">Nothing loaded</span>}</span>
    <span className="gm-num lbl">{what} {fmtGB(used).replace(" GB", "")}/{fmtGB(total)}</span>
  </>;
}

function ConvRow({ c, route, go, refreshConvs, project, dragging, unseen }: SidebarProps & { c: Conversation; project?: Project;
  dragging: (id: string) => void; unseen: string[] }) {
  const [editing, setEditing] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const peekT = useRef(0);
  const on = route.page === "chat" && route.id === c.id;
  const star = async () => { await api.patchConversation(c.id, { pinned: !c.pinned }); refreshConvs(); };
  const remove = () => { deleteChatsWithUndo([c.id], "Chat deleted", refreshConvs); refreshConvs(); if (on) go("chat"); };
  const done = !c.busy && unseen.includes(c.id);
  const unpeek = () => { clearTimeout(peekT.current); window.dispatchEvent(new CustomEvent("burrow-peek", { detail: null })); };
  return (
    <div className={"conv" + (on ? " on" : "") + (menuOpen ? " menu-open" : "")} onClick={() => !editing && go("chat", c.id)}
      draggable={!editing}
      onDragStart={(e) => { unpeek(); e.dataTransfer.setData("text/burrow-chat", c.id); e.dataTransfer.effectAllowed = "move"; dragging(c.id); }}
      onDragEnd={() => dragging("")}
      onMouseEnter={(e) => {  // v0.77.0 peek at a chat: rest the mouse on it to see how it ends
        const r = (e.currentTarget as HTMLElement).getBoundingClientRect();
        clearTimeout(peekT.current);
        peekT.current = window.setTimeout(() => window.dispatchEvent(new CustomEvent("burrow-peek", { detail: { id: c.id, x: r.right + 8, y: r.top } })), 800);
      }}
      onMouseLeave={unpeek} onMouseDown={unpeek}>
      {editing
        ? <RenameInput value={c.title} onDone={async (t) => { setEditing(false); if (t && t !== c.title) { await api.patchConversation(c.id, { title: t }); refreshConvs(); } }} />
        : <span className="t" onDoubleClick={(e) => { e.stopPropagation(); unpeek(); setEditing(true); }}
            title={project ? `In ${project.name}` : undefined}>{c.title}</span>}
      {c.busy && !editing && <span className="spinner conv-busy" title="Still replying" aria-label="Still replying" />}
      {done && !editing && <span className="conv-done" title="New reply" aria-label="New reply" />}
      {project && !editing && <span className="pi small" title={project.name}><Glyph v={project.icon} fallback="folder" /></span>}
      {!editing && <Dropdown className="conv-dd" align="right" title="More options" trigger={<IconDots />} onOpenChange={setMenuOpen}>
        {(close) => <>
          <MenuItem icon={<IconStar />} onClick={() => { close(); star(); }}>{c.pinned ? "Unstar" : "Star"}</MenuItem>
          <MenuItem icon={<IconEdit />} onClick={() => { close(); setEditing(true); }}>Rename</MenuItem>
          {project && <MenuItem icon={<IconFolder />} onClick={() => { close(); go("project", project.id); }}>Open project</MenuItem>}
          <MenuLine />
          <MenuItem icon={<IconTrash />} danger onClick={() => { close(); remove(); }}>Delete</MenuItem>
        </>}
      </Dropdown>}
    </div>
  );
}

/** v0.77.0 peek at a chat: its last two messages, shown beside the sidebar. */
export function ChatPeekHost() {
  const [at, setAt] = useState<{ id: string; x: number; y: number } | null>(null);
  const [conv, setConv] = useState<Conversation | null>(null);
  const cache = useRef(new Map<string, Conversation>());
  useEffect(() => {
    const on = (e: Event) => {
      const d = (e as CustomEvent).detail as { id: string; x: number; y: number } | null;
      setAt(d);
      if (!d) return;
      const hit = cache.current.get(d.id);
      setConv(hit || null);
      api.conversation(d.id).then((c) => { cache.current.set(d.id, c); setConv((x) => (!x || x.id === c.id || !hit) ? c : x); }).catch(() => {});
    };
    window.addEventListener("burrow-peek", on);
    return () => window.removeEventListener("burrow-peek", on);
  }, []);
  if (!at) return null;
  const msgs = (conv?.id === at.id ? conv.messages || [] : []).filter((m) => m.role === "user" || m.role === "assistant").slice(-2);
  const top = Math.max(8, Math.min(at.y, window.innerHeight - 240));
  return <div className="chat-peek" style={{ left: at.x, top }} role="tooltip">
    {conv?.id === at.id ? <>
      <b className="cp-t">{conv.title}</b>
      {msgs.length === 0 && <div className="faint small">No messages yet.</div>}
      {msgs.map((m) => <div key={m.id} className={"cp-m " + m.role}><span className="cp-who">{m.role === "user" ? "You" : "Reply"}</span>
        {(m.content || "").replace(/<artifact[\s\S]*?<\/artifact>/g, "[page]").replace(/[#*_`>]/g, "").slice(0, 220)}{(m.content || "").length > 220 ? "…" : ""}</div>)}
    </> : <span className="spinner" />}
  </div>;
}

export function RenameInput({ value, onDone, className = "rename" }: { value: string; onDone: (v: string | null) => void; className?: string }) {
  const [v, setV] = useState(value);
  const ref = useRef<HTMLInputElement>(null);
  const done = useRef(false);
  useEffect(() => { ref.current?.focus(); ref.current?.select(); }, []);
  const finish = (x: string | null) => { if (done.current) return; done.current = true; onDone(x === null ? null : x.trim()); };
  return <input ref={ref} type="text" className={className} value={v} maxLength={200} aria-label="New name"
    onClick={(e) => e.stopPropagation()} onChange={(e) => setV(e.target.value)} onBlur={() => finish(v)}
    onKeyDown={(e) => { if (e.key === "Enter") finish(v); if (e.key === "Escape") finish(null); }} />;
}
