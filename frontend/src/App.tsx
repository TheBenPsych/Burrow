import { ReactNode, useCallback, useEffect, useState } from "react";
import { Conversation, Project, SystemInfo, UpdateInfo, api } from "./api";
import { GpuMeter } from "./components/GpuMeter";
import { SwapBanner } from "./components/SwapBanner";
import { Goodbye, ShutdownDialog, UpdateDialog, Updating } from "./components/Lifecycle";
import { WhatsNew, useWhatsNew } from "./components/WhatsNew";
import { SearchDialog } from "./components/SearchDialog";
import { IconBook, IconBox, IconCode, IconCog, IconFolder, IconHelp, IconImage, IconLock, IconPlus, IconPower, IconSearch, IconSidebar, IconSpark, IconUsers, IconVideo, IconWand, IconX, Logo } from "./components/icons";
import { CharactersPage } from "./pages/Characters";
import { ChatHome, ChatPage } from "./pages/Chat";
import { ProjectPage, ProjectsPage } from "./pages/Projects";
import { VideoPage } from "./pages/Video";
import { ImagesPage } from "./pages/Images";
import { ModelsPage } from "./pages/Models";
import { SettingsPage } from "./pages/Settings";
import { SetupsPage } from "./pages/Setups";
import { TrainingPage } from "./pages/Training";
import { CodePage } from "./pages/Code";
import { WritePage } from "./pages/Write";
import { ComparePage } from "./pages/Compare";
import { recApi } from "./recommend";
import { Glyph } from "./components/glyphs";
import { HelpPage, TutorialModal, seen } from "./tutorials";
import { LockScreen } from "./components/LockScreen";

function parseHash(): { page: string; id: string | null } {
  const [, page = "chat", id = null] = window.location.hash.replace(/^#/, "").split("/");
  return { page: page || "chat", id };
}

const SIDE_KEY = "burrow.sidebar";
const narrow = () => window.matchMedia?.("(max-width: 760px)").matches ?? false;
function readCollapsed(): boolean {
  if (narrow()) return true;
  try { return localStorage.getItem(SIDE_KEY) === "closed"; } catch { return false; }
}

export function App() {
  const [route, setRoute] = useState(parseHash);
  const [collapsed, setCollapsed] = useState(readCollapsed);
  const [projects, setProjects] = useState<Project[]>([]);
  const [searching, setSearching] = useState(false);
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setSearching(true); } };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, []);
  const toggleSide = () => setCollapsed((c) => {
    if (!narrow()) { try { localStorage.setItem(SIDE_KEY, c ? "open" : "closed"); } catch { /* private window */ } }
    return !c;
  });
  const [sys, setSys] = useState<SystemInfo | null>(null);
  const [convs, setConvs] = useState<Conversation[]>([]);
  const [update, setUpdate] = useState<UpdateInfo | null>(null);
  const [dialog, setDialog] = useState<"update" | "shutdown" | null>(null);
  const [phase, setPhase] = useState<"running" | "updating" | "off">("running");
  const [updateFail, setUpdateFail] = useState("");
  const [tour, setTour] = useState(() => !seen("welcome"));
  const [locked, setLocked] = useState(false);
  const [pinSet, setPinSet] = useState(false);
  useEffect(() => {
    const check = () => api.lockStatus().then((l) => {
      setPinSet(l.pin_set); setLocked(l.pin_set && !l.unlocked);
      document.body.classList.toggle("blur-pics", l.blur);
    }).catch(() => {});
    check();
    const onLocked = () => setLocked(true);
    window.addEventListener("burrow-locked", onLocked);
    window.addEventListener("burrow-lock-changed", check);
    return () => { window.removeEventListener("burrow-locked", onLocked); window.removeEventListener("burrow-lock-changed", check); };
  }, []);

  // If the page was reloaded in the middle of an update, go back to the progress screen.
  // If the last update failed (in the last day), show what went wrong in Settings.
  useEffect(() => {
    api.updateStatus().then((u) => {
      if (u.state === "running" && u.quiet_s < 900) setPhase("updating");
      else if (u.state === "failed" && u.quiet_s < 86400) setUpdateFail(u.log);
    }).catch(() => {});
  }, []);

  const checkUpdate = useCallback(() => api.checkUpdate().then((u) => { setUpdate(u); return u; }), []);
  // Burrow's own hourly look (Settings → "Going online" can turn it off); the Check now button is checkUpdate.
  const autoCheckUpdate = useCallback(() => api.checkUpdate(true).then((u) => { if (!u.skipped) setUpdate(u); return u; }), []);
  useEffect(() => {
    autoCheckUpdate().catch(() => {});
    const t = setInterval(() => autoCheckUpdate().catch(() => {}), 60 * 60 * 1000);
    return () => clearInterval(t);
  }, [autoCheckUpdate]);

  useEffect(() => {
    const on = () => setRoute(parseHash());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);

  const refreshSys = useCallback(() => { api.system().then(setSys).catch(() => {}); }, []);
  // An update started somewhere else (another tab, the phone, or by itself at night): show its progress screen here too.
  useEffect(() => { if (sys?.updating && phase === "running") setPhase("updating"); }, [sys?.updating, phase]);
  // Tell Burrow this computer's time zone (Docker's clock is UTC), so night-time updates happen at night.
  useEffect(() => { api.setClock(-new Date().getTimezoneOffset()).catch(() => {}); }, []);
  const [whatsNew, closeWhatsNew] = useWhatsNew(sys?.version);
  useEffect(() => {
    refreshSys();
    // A tab nobody is looking at doesn't need live numbers; catch up the moment it's shown again.
    const t = setInterval(() => { if (!document.hidden) refreshSys(); }, 2500);
    const shown = () => { if (!document.hidden) refreshSys(); };
    document.addEventListener("visibilitychange", shown);
    return () => { clearInterval(t); document.removeEventListener("visibilitychange", shown); };
  }, [refreshSys]);

  // Look for newer versions of downloaded models now and then, and show a count on "Models".
  const [modelUpdates, setModelUpdates] = useState(0);
  // Burrow checks the recommended-setups list on GitHub daily; show a count when a better model is recommended.
  const [newerSetups, setNewerSetups] = useState(0);
  useEffect(() => {
    const check = () => recApi.overview().then((r) => setNewerSetups(r.newer.length)).catch(() => {});
    const first = setTimeout(check, 20000);
    const t = setInterval(check, 6 * 60 * 60 * 1000);
    return () => { clearTimeout(first); clearInterval(t); };
  }, [route.page]);
  useEffect(() => {
    const check = async () => {
      const [a, b] = await Promise.all([api.updates(true).catch(() => ({})), api.imageModelUpdates(true).catch(() => ({}))]);
      setModelUpdates([...Object.values(a), ...Object.values(b)].filter((u: any) => u?.update).length);
    };
    const first = setTimeout(check, 15000);
    const t = setInterval(check, 12 * 60 * 60 * 1000);
    return () => { clearTimeout(first); clearInterval(t); };
  }, []);

  const refreshConvs = useCallback(() => {
    api.conversations().then(setConvs).catch(() => {});
    api.projects().then(setProjects).catch(() => {});
  }, []);
  useEffect(() => { refreshConvs(); }, [refreshConvs]);

  const go = (page: string, id?: string) => {
    window.location.hash = `/${page}${id ? "/" + id : ""}`;
    if (narrow()) setCollapsed(true);
  };
  const openConv = (id: string) => go("chat", id);
  const newChatWith = async (characterId?: string) => {
    const c = await api.createConversation(characterId);
    refreshConvs();
    openConv(c.id);
  };
  const removeConv = async (id: string) => {
    await api.deleteConversation(id);
    refreshConvs();
    if (route.id === id) go("chat");
  };

  const nav: { key: string; label: string; icon: ReactNode; soon?: number }[] = [
    { key: "projects", label: "Projects", icon: <IconFolder /> },
    { key: "characters", label: "Characters", icon: <IconUsers /> },
    { key: "write", label: "Write", icon: <IconBook /> },
    { key: "models", label: "Models", icon: <IconBox /> },
    { key: "setups", label: "Recommended setups", icon: <IconWand /> },
    { key: "image", label: "Images", icon: <IconImage /> },
    { key: "video", label: "Video", icon: <IconVideo /> },
    { key: "training", label: "LoRA training", icon: <IconSpark /> },
    { key: "code", label: "Code", icon: <IconCode /> },
  ];
  const projOf = (c: Conversation) => projects.find((p) => p.id === c.project_id);

  let body: ReactNode;
  switch (route.page) {
    case "setups": body = <SetupsPage go={go} />; break;
    case "models": body = <ModelsPage sys={sys} refreshSys={refreshSys} section={route.id} go={go} />; break;
    case "characters": body = <CharactersPage onChat={(id) => newChatWith(id)} />; break;
    case "projects": body = <ProjectsPage go={go} onChanged={refreshConvs} />; break;
    case "project": body = route.id ? <ProjectPage key={route.id} id={route.id} sys={sys} refreshSys={refreshSys} go={go} onChanged={refreshConvs} />
      : <ProjectsPage go={go} onChanged={refreshConvs} />; break;
    case "settings": body = <SettingsPage sys={sys} update={update} checkUpdate={checkUpdate}
      onUpdate={() => setDialog("update")} updateFail={updateFail} section={route.id} />; break;
    case "help": body = <HelpPage />; break;
    case "image": body = <ImagesPage sys={sys} refreshSys={refreshSys} go={go} />; break;
    case "video": body = <VideoPage key={route.id || "new"} id={route.id} sys={sys} go={go} />; break;
    case "training": body = <TrainingPage key={route.id || "all"} id={route.id} go={go} />; break;
    case "compare": body = <ComparePage go={go} />; break;
    case "write": body = <WritePage key={route.id || "all"} id={route.id} go={go} />; break;
    case "code": body = <CodePage key={route.id || "all"} id={route.id} go={go} />; break;
    default:
      body = route.id
        ? <ChatPage key={route.id} convId={route.id} sys={sys} refreshSys={refreshSys} onConvsChanged={refreshConvs} go={go} />
        : <ChatHome sys={sys} refreshSys={refreshSys} onConvsChanged={refreshConvs} onOpen={openConv} go={go} />;
  }

  const isOn = (key: string) => route.page === key || (key === "projects" && route.page === "project") || (key === "models" && route.page === "compare");
  if (locked) return <LockScreen onUnlocked={() => window.location.reload()} />;
  return (
    <div className={"app" + (collapsed ? " collapsed" : "")}>
      {!collapsed && <div className="side-scrim" onClick={toggleSide} />}
      <aside className="side">
        <div className="side-top">
          <button className="brand" onClick={() => go("chat")} title="Home"><span className="logo-slot"><Logo /></span><span className="brand-name">Burrow</span></button>
          <button className="icon-btn side-toggle" onClick={toggleSide} title={collapsed ? "Open sidebar" : "Close sidebar"}
            aria-label={collapsed ? "Open sidebar" : "Close sidebar"}><IconSidebar /></button>
        </div>
        <button className="new-chat" onClick={() => go("chat")} title="New chat"><span className="plus"><IconPlus className="ico" /></span><span className="lbl">New chat</span></button>
        <nav className="nav">
          <button onClick={() => setSearching(true)} title="Search chats (Ctrl+K)"><IconSearch /><span className="lbl">Search</span></button>
          {nav.map((n) => (
            <button key={n.key} className={isOn(n.key) ? "on" : ""} onClick={() => go(n.key)} title={n.label}>
              {n.icon}<span className="lbl">{n.label}</span>{n.soon && <span className="soon">Soon</span>}
              {n.key === "setups" && newerSetups > 0 && <span className="dot-count" title="Better models are recommended">{newerSetups}</span>}
              {n.key === "models" && modelUpdates > 0 && <span className="dot-count" title="Model updates available">{modelUpdates}</span>}
            </button>
          ))}
        </nav>
        <div className="side-scroll">
          {convs.some((c) => c.pinned) && <>
            <div className="side-section"><span>Pinned</span></div>
            <div className="convs">
              {convs.filter((c) => c.pinned).map((c) => (
                <div key={c.id} className={"conv" + (route.page === "chat" && route.id === c.id ? " on" : "")} onClick={() => openConv(c.id)}>
                  <span className="t" title={c.title}>{c.title}</span>
                  {projOf(c) && <span className="pi small" title={projOf(c)!.name}><Glyph v={projOf(c)!.icon} fallback="folder" /></span>}
                </div>
              ))}
            </div>
          </>}
          {projects.length > 0 && <>
            <div className="side-section"><span>Projects</span></div>
            <div className="convs">
              {projects.slice(0, 5).map((p) => (
                <div key={p.id} className={"conv" + (route.page === "project" && route.id === p.id ? " on" : "")} onClick={() => go("project", p.id)}>
                  <span className="pi"><Glyph v={p.icon} fallback="folder" /></span><span className="t" title={p.name}>{p.name}</span>
                </div>
              ))}
              {projects.length > 5 && <div className="conv faint" onClick={() => go("projects")}><span className="t">All projects…</span></div>}
            </div>
          </>}
          <div className="side-section"><span>Recents</span></div>
          <div className="convs">
            {convs.length === 0 && <div className="hint" style={{ padding: "4px 12px" }}>No chats yet.</div>}
            {convs.filter((c) => !c.pinned).map((c) => (
              <div key={c.id} className={"conv" + (route.page === "chat" && route.id === c.id ? " on" : "")} onClick={() => openConv(c.id)}>
                <span className="t" title={c.title + (projOf(c) ? ` (in ${projOf(c)!.name})` : "")}>{c.title}</span>
                {projOf(c) && <span className="pi small" title={projOf(c)!.name}><Glyph v={projOf(c)!.icon} fallback="folder" /></span>}
                <button className="icon-btn x" title="Delete chat" onClick={(e) => { e.stopPropagation(); removeConv(c.id); }}><IconX className="ico" /></button>
              </div>
            ))}
          </div>
        </div>
        <GpuMeter sys={sys} refresh={refreshSys} />
        <div className="side-foot">
          <button className={"icon-btn" + (route.page === "settings" ? " on" : "")} title="Settings" aria-label="Settings" onClick={() => go("settings")}><IconCog /></button>
          {pinSet && <button className="icon-btn" title="Lock Burrow (the PIN is needed to open it again)" aria-label="Lock"
            onClick={() => api.lockNow().finally(() => setLocked(true))}><IconLock /></button>}
          <button className={"icon-btn" + (route.page === "help" ? " on" : "")} title="Help and guides" aria-label="Help and guides" onClick={() => go("help")}><IconHelp /></button>
          {update?.available
            ? <button className="btn small primary upd" onClick={() => setDialog("update")}>Update to {update.latest}</button>
            : <span className="faint ver">v{sys?.version ?? ""}</span>}
          <button className="icon-btn" title="Shut down: turn Burrow off and free your GPU" aria-label="Shut down" onClick={() => setDialog("shutdown")}>
            <IconPower /></button>
        </div>
      </aside>
      <main className="main">
        {collapsed && <button className="icon-btn side-open" onClick={toggleSide} aria-label="Open sidebar" title="Open sidebar"><IconSidebar /></button>}
        <SwapBanner sys={sys} />
        {body}
      </main>
      {searching && <SearchDialog projects={projects} onClose={() => setSearching(false)} onOpen={(id) => { setSearching(false); openConv(id); }} />}
      {whatsNew.length > 0 && phase === "running" && !locked && !tour && <WhatsNew items={whatsNew} onClose={closeWhatsNew} />}
      {dialog === "update" && update && <UpdateDialog info={update} onClose={() => setDialog(null)}
        onStarted={() => { setDialog(null); setUpdateFail(""); setPhase("updating"); }} />}
      {dialog === "shutdown" && <ShutdownDialog onClose={() => setDialog(null)} onDone={() => { setDialog(null); setPhase("off"); }} />}
      {phase === "updating" && sys && <Updating from={sys.version} minutes={update?.minutes}
        onDone={() => { setPhase("running"); checkUpdate().catch(() => {}); }}
        onFailed={(log) => { setUpdateFail(log); setPhase("running"); window.location.hash = "/settings"; }} />}
      {phase === "off" && <Goodbye />}
      {tour && phase === "running" && <TutorialModal id="welcome" onClose={() => setTour(false)} />}
    </div>
  );
}
