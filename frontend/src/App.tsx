import { StudioPage } from "./pages/Studio";
import { PageGuard } from "./components/PageGuard";
import { AvPage } from "./pages/AvStudio";
import { DesignPage } from "./pages/Design";
import { ThreeDPage } from "./pages/ThreeD";
import { ColorizerPage } from "./pages/Colorizer";
import { MinecraftPage } from "./pages/Minecraft";
import { GameMakerPage } from "./pages/GameMaker";
import { AppsPage } from "./pages/Apps";
import { LearnPage } from "./pages/Learn";
import { HelpersPage } from "./pages/Helpers";
import { SendPage } from "./components/Bridges";
import { ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { JobWindow } from "./components/JobWindow";
import { playingId, speak, stopSpeaking } from "./voice";
import { Conversation, Project, SystemInfo, UpdateInfo, api } from "./api";
import { ChatPeekHost, Sidebar } from "./components/Sidebar";
import { CustomizePage } from "./pages/Customize";
import { InboxPage } from "./pages/Inbox";
import { LibraryPage } from "./pages/Library";
import { work } from "./work";
import { initLanguage } from "./i18n";
import { ShortcutsDialog } from "./components/Shortcuts";
import { Toasts, toast, isHidden, onHiddenChange, setOpenChat } from "./components/Toast";
import { auto } from "./auto";
import { ChatsPage } from "./pages/Chats";
import { ArtifactsPage } from "./pages/Artifacts";
import { AllToolsPage } from "./pages/AllTools";
import { SwapBanner } from "./components/SwapBanner";
import { Goodbye, ShutdownDialog, UpdateDialog, Updating } from "./components/Lifecycle";
import { WhatsNew, useWhatsNew } from "./components/WhatsNew";
import { CarryOn } from "./components/CarryOn";
import { SearchDialog } from "./components/SearchDialog";
import { IconSidebar, IconX } from "./components/icons";
import { threadsApi } from "./threads";
import { AskHost } from "./components/Ask";
import { TipHost } from "./components/Tips";
import { CodePanelHost } from "./components/CodePanel";
import { PictureViewerHost, SidePanelHost } from "./components/Viewers";
import { getZoom, setZoom } from "./theme";
import { CharactersPage } from "./pages/Characters";
import { ChatHome, ChatPage } from "./pages/Chat";
import { ProjectPage, ProjectsPage } from "./pages/Projects";
import { VideoPage } from "./pages/Video";
import { SoundsPage } from "./pages/Sounds";
import { GameArtPage } from "./pages/GameArt";
import { DesignerPage } from "./pages/Designer";
import { BrowserPage } from "./pages/Browser";
import { ImagesPage } from "./pages/Images";
import { ModelsPage } from "./pages/Models";
import { SettingsPage } from "./pages/Settings";
import { TrainingPage } from "./pages/Training";
import { CodePage } from "./pages/Code";
import { WritePage } from "./pages/Write";
import { ComparePage } from "./pages/Compare";
import { recApi } from "./recommend";
import { HelpPage, TutorialModal, markSeen as markTutSeen, seen } from "./tutorials";
import { Welcome } from "./components/Welcome";
import { LockScreen } from "./components/LockScreen";
import { DesktopSetup } from "./components/DesktopSetup";
import { DesktopStatus, desktopApi } from "./api";
import { markSeen, markUnseen, replyDone } from "./components/Done";

// v0.77.0 back where you left off: opening Burrow with no page in the address goes back to the last page
const LAST_KEY = "burrow.lastRoute";
if (!window.location.hash.replace(/^#\/?/, "")) {
  try { const last = localStorage.getItem(LAST_KEY); if (last && last.startsWith("#/")) window.history.replaceState(null, "", last); } catch { /* private window */ }
}

function parseHash(): { page: string; id: string | null } {
  // v0.90.2: "#/page/id" and "#page/id" both work (tab buttons on nine tool pages wrote the second and landed on home)
  const [page = "chat", id = null] = window.location.hash.replace(/^#\/?/, "").split("/");
  return { page: page || "chat", id };
}

const KEEP_PAGES = ["image", "models", "characters", "chats", "artifacts", "setups", "sounds"];
const SIDE_KEY = "burrow.sidebar";
const narrow = () => window.matchMedia?.("(max-width: 760px)").matches ?? false;
function readCollapsed(): boolean {
  if (narrow()) return true;
  try { return localStorage.getItem(SIDE_KEY) === "closed"; } catch { return false; }
}

export function App() {
  const [route, setRoute] = useState(parseHash);
  const [kept, setKept] = useState<string[]>([]);
  useEffect(() => {  // v0.58.0 read aloud anywhere: select any text and press Alt+R (again to stop)
    const onKey = (e: KeyboardEvent) => {
      if (!e.altKey || e.key.toLowerCase() !== "r" || e.ctrlKey || e.metaKey) return;
      e.preventDefault();
      if (playingId() === "selection") { stopSpeaking(); return; }
      const text = window.getSelection()?.toString().trim() || "";
      if (text) speak("selection", text);
      else toast("Select some text first, then press Alt+R to hear it.");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  useEffect(() => {
    if (KEEP_PAGES.includes(route.page)) setKept((k) => [route.page, ...k.filter((x) => x !== route.page)].slice(0, 4));
  }, [route.page]);
  const [collapsed, setCollapsed] = useState(readCollapsed);
  const [zoomNote, setZoomNote] = useState("");
  const zoomTimer = useRef(0);
  // v0.74.0 sidebar peek (Claude style): rest the mouse on the closed sidebar and it slides open over the page
  const [peek, setPeek] = useState(false);
  useEffect(() => {
    if (!collapsed) { setPeek(false); return; }
    let t = 0;
    const move = (e: MouseEvent) => {
      if (document.documentElement.dataset.ui !== "claude" || narrow()) return;
      const z = getZoom(), x = e.clientX / (z || 1);
      if (!peek && x < 60) { if (!t) t = window.setTimeout(() => setPeek(true), 450); }
      else if (!peek) { window.clearTimeout(t); t = 0; }
      else if (x > 300 && !document.querySelector(".side .dd.open")) setPeek(false);
    };
    window.addEventListener("mousemove", move);
    return () => { window.removeEventListener("mousemove", move); window.clearTimeout(t); };
  }, [collapsed, peek]);
  useEffect(() => setPeek(false), [route.page, route.id]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [searching, setSearching] = useState(false);
  const [keys, setKeys] = useState(false);
  const toggleSideRef = useRef(() => {});
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setSearching(true); }
      // Ctrl+Shift+O: new chat (same as Claude's shortcut)
      if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === "o") { e.preventDefault(); window.location.hash = "/chat"; }
      if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === "s") { e.preventDefault(); toggleSideRef.current(); }
      // v1.0 Ctrl+B hides or shows the sidebar, like Claude
      if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "b") { e.preventDefault(); toggleSideRef.current(); }
      if ((e.ctrlKey || e.metaKey) && e.key === "/") { e.preventDefault(); setKeys((k) => !k); }
      // v0.74.0 zoom: Ctrl + / Ctrl - / Ctrl 0 make everything bigger or smaller, remembered on this computer
      if ((e.ctrlKey || e.metaKey) && !e.altKey && ["=", "+", "-", "_", "0"].includes(e.key)) {
        e.preventDefault();
        const z = setZoom(e.key === "0" ? 1 : getZoom() + (e.key === "-" || e.key === "_" ? -0.1 : 0.1));
        setZoomNote(`Zoom ${Math.round(z * 100)}%`);
        window.clearTimeout(zoomTimer.current); zoomTimer.current = window.setTimeout(() => setZoomNote(""), 1400);
      }
    };
    const showKeys = () => setKeys(true);
    window.addEventListener("keydown", k);
    window.addEventListener("burrow-shortcuts", showKeys);
    return () => { window.removeEventListener("keydown", k); window.removeEventListener("burrow-shortcuts", showKeys); };
  }, []);
  const toggleSide = () => setCollapsed((c) => {
    if (!narrow()) { try { localStorage.setItem(SIDE_KEY, c ? "open" : "closed"); } catch { /* private window */ } }
    return !c;
  });
  toggleSideRef.current = toggleSide;
  const [sys, setSys] = useState<SystemInfo | null>(null);
  const [convs, setConvs] = useState<Conversation[]>([]);
  const [update, setUpdate] = useState<UpdateInfo | null>(null);
  const [dialog, setDialog] = useState<"update" | "shutdown" | null>(null);
  const [phase, setPhase] = useState<"running" | "updating" | "off">("running");
  const [updateFail, setUpdateFail] = useState("");
  const [tour, setTour] = useState(() => !seen("welcome"));
  // v0.77.0 the Claude-style welcome comes first, on a brand-new Burrow only (then the tour, as before)
  const [hello, setHello] = useState(() => !seen("welcome") && !seen("hello"));
  const [locked, setLocked] = useState(false);
  const [desk, setDesk] = useState<DesktopStatus | null>(null);  // v0.33.0: the desktop app's first start
  useEffect(() => {  // keep asking until Burrow answers (it can still be starting when the page opens)
    let stop = false;
    const ask = () => desktopApi.status().then((d) => { if (!stop) setDesk(d); }).catch(() => { if (!stop) setTimeout(ask, 1500); });
    ask();
    return () => { stop = true; };
  }, []);
  useEffect(() => {  // v0.43.0: the health check runs when Burrow opens; a real problem gets one quiet note
    const t = setTimeout(() => auto.checkup().then((c) => {
      const bad = c.problems.find((p) => p.level === "bad");
      if (bad) toast(`Burrow found a problem: ${bad.title}`, { action: { label: "See it", run: () => { window.location.hash = "#/settings/updates"; } }, ms: 12000 });
    }).catch(() => {}), 45000);
    return () => clearTimeout(t);
  }, []);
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
    const on = () => {
      setRoute(parseHash());
      try { localStorage.setItem(LAST_KEY, window.location.hash || "#/chat"); } catch { /* private window */ }
    };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);

  // v0.37.1: the whole app redraws only when the numbers really changed
  const sysKey = useRef("");
  const refreshSys = useCallback(() => {
    api.system().then((s) => { const k = JSON.stringify(s); if (k !== sysKey.current) { sysKey.current = k; setSys(s); } }).catch(() => {});
  }, []);
  // An update started somewhere else (another tab, the phone, or by itself at night): show its progress screen here too.
  useEffect(() => { if (sys?.updating && phase === "running") setPhase("updating"); }, [sys?.updating, phase]);
  // Tell Burrow this computer's time zone (Docker's clock is UTC), so night-time updates happen at night.
  useEffect(() => { api.setClock(-new Date().getTimezoneOffset()).catch(() => {}); }, []);
  const [whatsNew, closeWhatsNew] = useWhatsNew(sys?.version);
  // v0.45.0: say so (at most every 10 minutes) when the graphics card runs hot
  const hotSaid = useRef(0);
  useEffect(() => {
    if (sys?.gpu.hot && Date.now() - hotSaid.current > 600_000) {
      hotSaid.current = Date.now();
      toast(`Your graphics card is running hot (${sys.gpu.temp_c}°C). It slows itself down to cool off. Check the fans and airflow.`, { ms: 12000 });
    }
  }, [sys?.gpu.hot, sys?.gpu.temp_c]);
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
  // v0.46.0: questions and OKs waiting in the Inbox show as a count on "Inbox".
  const [inboxOpen, setInboxOpen] = useState(0);
  useEffect(() => { initLanguage(); }, []);
  // v0.49.0: Windows pop-ups when a long job finishes and Burrow isn't the window you're looking at.
  useEffect(() => {
    let after = Date.now() / 1000;
    const check = () => work.notes(after).then((r) => {
      after = Math.max(after, r.now);
      if (!r.on || typeof Notification === "undefined" || Notification.permission !== "granted" || !document.hidden) return;
      for (const n of r.notes) {
        const pop = new Notification(n.title, { body: n.body, tag: n.id });
        pop.onclick = () => { window.focus(); if (n.link) window.location.hash = n.link; pop.close(); };
      }
    }).catch(() => {});
    const t = setInterval(check, 10000);
    return () => clearInterval(t);
  }, []);
  useEffect(() => {
    const check = () => work.inbox().then((b) => setInboxOpen(b.open)).catch(() => {});
    check();
    const t = setInterval(check, 30000);
    return () => clearInterval(t);
  }, []);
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
    api.conversations().then((l) => {
      // One long chat: a chat that goes on in a newer part is shown inside that part, not on its own in the list
      const goesOn = new Set(l.map((c) => c.settings?.continued_from).filter((x): x is string => typeof x === "string"));
      setConvs(l.filter((c) => !isHidden(c.id) && !goesOn.has(c.id)));
    }).catch(() => {});
    api.projects().then(setProjects).catch(() => {});
  }, []);
  useEffect(() => { refreshConvs(); return onHiddenChange(refreshConvs); }, [refreshConvs]);
  // v0.77.0 chats still replying: keep the list fresh while any is busy; a chat that finishes while you're elsewhere
  // gets a dot (and the done sound, if it's on)
  const wasBusy = useRef<Set<string>>(new Set());
  const anyBusy = convs.some((c) => c.busy);
  useEffect(() => {
    const now = new Set(convs.filter((c) => c.busy).map((c) => c.id));
    wasBusy.current.forEach((id) => {
      if (!now.has(id) && convs.some((c) => c.id === id)) {
        replyDone(id);
        if (!(route.page === "chat" && route.id === id)) markUnseen(id);
      }
    });
    wasBusy.current = now;
  }, [convs]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!anyBusy) return;
    const t = setInterval(() => { if (!document.hidden) refreshConvs(); }, 3000);
    return () => clearInterval(t);
  }, [anyBusy, refreshConvs]);
  useEffect(() => { if (route.page === "chat" && route.id) markSeen(route.id); }, [route.page, route.id]);
  useEffect(() => {  // v0.30.0: chats added from elsewhere (an import)
    window.addEventListener("burrow-chats-changed", refreshConvs);
    return () => window.removeEventListener("burrow-chats-changed", refreshConvs);
  }, [refreshConvs]);

  const go = (page: string, id?: string) => {
    window.location.hash = `/${page}${id ? "/" + id : ""}`;
    if (narrow()) setCollapsed(true);
  };
  const openConv = (id: string) => go("chat", id);
  setOpenChat(openConv);
  const newChatWith = async (characterId?: string) => {
    const c = await api.createConversation(characterId);
    refreshConvs();
    openConv(c.id);
  };


  // v1.0 Settings opens as a window over the page you were on; closing it goes back there
  const behind = useRef<{ page: string; id: string | null }>({ page: "chat", id: null });
  if (route.page !== "settings") behind.current = route;
  const closeSettings = () => {
    const b = behind.current;
    window.location.hash = `/${b.page}${b.id ? "/" + b.id : ""}`;
  };
  // v1.0 All tools opens as a drawer from the right (the All tools page still works from a link)
  const [toolsOpen, setToolsOpen] = useState(false);
  useEffect(() => {
    const on = () => setToolsOpen(true);
    window.addEventListener("burrow-tools-drawer", on);
    return () => window.removeEventListener("burrow-tools-drawer", on);
  }, []);
  useEffect(() => setToolsOpen(false), [route.page, route.id]);
  const pageFor = (route: { page: string; id: string | null }): ReactNode => {
  let body: ReactNode;
  switch (route.page) {
    case "setups": body = <ModelsPage sys={sys} refreshSys={refreshSys} section="setups" go={go} />; break;  // v1.1.0: now inside Models
    case "models": body = <ModelsPage sys={sys} refreshSys={refreshSys} section={route.id} go={go} />; break;
    case "characters": body = <CharactersPage onChat={(id) => newChatWith(id)} />; break;
    case "projects": body = <ProjectsPage go={go} onChanged={refreshConvs} />; break;
    // v1.0 (Ben): opening a project shows its coordinator chat with all its threads beside it, like Claude's projects.
    // The project's notes, instructions and cast are on "project-info" (Context → Edit the project).
    case "project": body = route.id ? <OpenProject key={route.id} id={route.id} onChanged={refreshConvs} />
      : <ProjectsPage go={go} onChanged={refreshConvs} />; break;
    case "project-info": body = route.id ? <ProjectPage key={route.id} id={route.id} sys={sys} refreshSys={refreshSys} go={go} onChanged={refreshConvs} />
      : <ProjectsPage go={go} onChanged={refreshConvs} />; break;
    case "settings": body = <SettingsPage sys={sys} update={update} checkUpdate={checkUpdate}
      onUpdate={() => setDialog("update")} updateFail={updateFail} section={route.id} />; break;
    case "artifacts": body = <ArtifactsPage go={go} />; break;
    case "library": body = <LibraryPage />; break;
    case "customize": body = <CustomizePage tab={route.id} go={go} onChat={(id) => newChatWith(id)} />; break;
    case "inbox": body = <InboxPage go={go} onCount={setInboxOpen} />; break;
    case "chats": body = <ChatsPage convs={convs} projects={projects} go={go} refreshConvs={refreshConvs} />; break;
    case "help": body = <HelpPage />; break;
    case "tools": body = <AllToolsPage go={go} inboxOpen={inboxOpen} modelUpdates={modelUpdates} newerSetups={newerSetups} />; break;
    case "image": body = <ImagesPage sys={sys} refreshSys={refreshSys} go={go} />; break;
    case "video": body = <VideoPage key={route.id || "new"} id={route.id} sys={sys} go={go} />; break;
    case "sounds": body = <SoundsPage />; break;
    case "gameart": body = <GameArtPage go={go} />; break;
    case "designer": body = <DesignerPage key={route.id || "list"} id={route.id} go={go} />; break;
    case "browser": body = <BrowserPage go={go} />; break;
    case "training": body = <TrainingPage key={route.id || "all"} id={route.id} go={go} />; break;
    case "compare": body = <ComparePage go={go} />; break;
    case "modeltest": body = <ComparePage go={go} start="test" />; break;
    case "write": body = <WritePage key={route.id || "all"} id={route.id} go={go} />; break;
    case "send": body = <SendPage />; break;
    case "studio": body = <StudioPage key={route.id || "photo"} id={route.id} go={go} />; break;
    case "av": body = <AvPage key={route.id || "edit"} id={route.id} go={go} />; break;
    case "design": body = <DesignPage key={route.id || "logo"} id={route.id} go={go} />; break;
    case "apps": body = <AppsPage key={route.id || "windows"} id={route.id} go={go} />; break;
    case "games": body = <GameMakerPage key={route.id || "make"} id={route.id} go={go} />; break;
    case "minecraft": body = <MinecraftPage key={route.id || "pack"} id={route.id} go={go} />; break;
    case "colorize": body = <ColorizerPage id={route.id} go={go} />; break;
    case "3d": body = <ThreeDPage key={route.id || "props"} id={route.id} go={go} />; break;
    case "learn": body = <LearnPage key={route.id || "tutor"} id={route.id} go={go} />; break;
    case "helpers": body = <HelpersPage key={route.id || "today"} id={route.id} />; break;
    case "code": body = <CodePage key={route.id || "all"} id={route.id} go={go} />; break;
    default:
      body = route.id
        ? <ChatPage key={route.id} convId={route.id} sys={sys} refreshSys={refreshSys} onConvsChanged={refreshConvs} go={go} />
        : <ChatHome sys={sys} refreshSys={refreshSys} onConvsChanged={refreshConvs} onOpen={openConv} go={go} />;
  }
  return <PageGuard key={route.page} at={route.page + "/" + (route.id || "")}>{body}</PageGuard>;
  };
  // v0.57.0 snappy pages: the big list pages you opened lately stay ready (hidden), so going back is instant.
  const shown = route.page === "settings" ? behind.current : route;
  const keptPages = Array.from(new Set([...kept, ...(KEEP_PAGES.includes(shown.page) ? [shown.page] : [])])).sort();
  const body: ReactNode = KEEP_PAGES.includes(shown.page)
    ? keptPages.map((p) => <div key={p} style={{ display: p === shown.page ? "contents" : "none" }}>
        {pageFor(p === shown.page ? shown : { page: p, id: null })}</div>)
    : pageFor(shown);

  if (locked) return <LockScreen onUnlocked={() => window.location.reload()} />;
  if (desk?.desktop && !desk.setup_done) return <DesktopSetup status={desk} onDone={() => setDesk({ ...desk, setup_done: true })} />;
  return (
    <div className={"app" + (collapsed && !peek ? " collapsed" : "") + (collapsed && peek ? " peeking" : "")}>
      {!collapsed && <div className="side-scrim" onClick={toggleSide} />}
      <Sidebar route={route} go={go} collapsed={collapsed && !peek} toggleSide={() => { setPeek(false); toggleSide(); }} convs={convs} projects={projects}
        refreshConvs={refreshConvs} sys={sys} refreshSys={refreshSys} update={update} onUpdate={() => setDialog("update")}
        onShutdown={() => setDialog("shutdown")} pinSet={pinSet} onLock={() => api.lockNow().finally(() => setLocked(true))}
        onSearch={() => setSearching(true)} modelUpdates={modelUpdates} newerSetups={newerSetups} inboxOpen={inboxOpen} />
      <main className="main">
        {collapsed && <button className="icon-btn side-open" onClick={toggleSide} aria-label="Show sidebar" title="Show sidebar (Ctrl+B)"><IconSidebar /></button>}
        <SwapBanner sys={sys} />
        {body}
      </main>
      {route.page === "settings" && <SettingsWindow onClose={closeSettings}>
        <PageGuard at={"settings/" + (route.id || "")}><SettingsPage sys={sys} update={update} checkUpdate={checkUpdate}
          onUpdate={() => setDialog("update")} updateFail={updateFail} section={route.id} /></PageGuard></SettingsWindow>}
      {toolsOpen && <ToolsDrawer onClose={() => setToolsOpen(false)}>
        <AllToolsPage go={(pg, id) => { setToolsOpen(false); go(pg, id); }} inboxOpen={inboxOpen} modelUpdates={modelUpdates} newerSetups={newerSetups} /></ToolsDrawer>}
      {!locked && <JobWindow go={go} />}
      {searching && <SearchDialog projects={projects} onClose={() => setSearching(false)} onOpen={(id) => { setSearching(false); openConv(id); }} />}
      {whatsNew.length > 0 && phase === "running" && !locked && !tour && <WhatsNew items={whatsNew} onClose={closeWhatsNew} />}
      <CarryOn ready={phase === "running" && !locked && !tour && whatsNew.length === 0} />
      {dialog === "update" && update && <UpdateDialog info={update} onClose={() => setDialog(null)}
        onStarted={() => { setDialog(null); setUpdateFail(""); setPhase("updating"); }} />}
      {dialog === "shutdown" && <ShutdownDialog onClose={() => setDialog(null)} onDone={() => { setDialog(null); setPhase("off"); }} />}
      {phase === "updating" && sys && <Updating from={sys.version} minutes={update?.minutes}
        onDone={() => { setPhase("running"); checkUpdate().catch(() => {}); }}
        onFailed={(log) => { setUpdateFail(log); setPhase("running"); window.location.hash = "/settings"; }} />}
      {phase === "off" && <Goodbye />}
      <Toasts />
      <AskHost />
      <TipHost />
      <CodePanelHost />
      <ChatPeekHost />
      <PictureViewerHost />
      <SidePanelHost />
      {zoomNote && <div className="zoom-note" role="status">{zoomNote}</div>}
      {keys && <ShortcutsDialog onClose={() => setKeys(false)} />}
      {hello && desk && phase === "running" && <Welcome onDone={() => { markTutSeen("hello"); setHello(false); }} />}
      {tour && !hello && desk && phase === "running" && <TutorialModal id="welcome" onClose={() => setTour(false)} />}
    </div>
  );
}

/** v1.0 Settings as a window over the chat. Esc or the close button takes you back to where you were. */
function SettingsWindow({ onClose, children }: { onClose: () => void; children: ReactNode }) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented) return;
      // let a menu or a dialog inside Settings close first
      if (document.querySelector(".settings-window .dd.open, .settings-window .overlay, .overlay .modal")) return;
      const t = e.target as HTMLElement | null;
      if (t && t.matches("input[type=search]") && (t as HTMLInputElement).value) return;
      onClose();
    };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  return <div className="settings-back" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
    <div className="settings-window" role="dialog" aria-modal="true" aria-label="Settings">
      <button className="icon-btn settings-close" onClick={onClose} aria-label="Close settings" title="Close (Esc)"><IconX className="ico" /></button>
      {children}
    </div>
  </div>;
}

/** v1.0 All tools as a drawer from the right, so the chat stays where it is. */
function ToolsDrawer({ onClose, children }: { onClose: () => void; children: ReactNode }) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  return <div className="tools-back" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
    <aside className="tools-drawer" role="dialog" aria-modal="true" aria-label="All tools">
      <button className="icon-btn settings-close" onClick={onClose} aria-label="Close All tools" title="Close (Esc)"><IconX className="ico" /></button>
      {children}
    </aside>
  </div>;
}

/** v1.0 a project opens on its coordinator chat (made the first time), with the threads on the right. */
function OpenProject({ id, onChanged }: { id: string; onChanged: () => void }) {
  const [err, setErr] = useState("");
  useEffect(() => {
    threadsApi.coordinator(id).then((c) => { onChanged(); window.location.replace(`#/chat/${c.id}`); })
      .catch((e) => setErr((e as Error).message));
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  return <div className="page narrow">{err ? <div className="notice warn">{err}</div> : <div className="empty"><span className="spinner" /></div>}</div>;
}
