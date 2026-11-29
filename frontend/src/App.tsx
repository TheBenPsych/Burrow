import { ReactNode, useCallback, useEffect, useState } from "react";
import { Conversation, SystemInfo, UpdateInfo, api } from "./api";
import { GpuMeter } from "./components/GpuMeter";
import { Goodbye, ShutdownDialog, UpdateDialog, Updating } from "./components/Lifecycle";
import { IconBox, IconChat, IconCog, IconImage, IconPlus, IconPower, IconSpark, IconUsers, IconVideo, IconX, Logo } from "./components/icons";
import { CharactersPage } from "./pages/Characters";
import { ChatPage } from "./pages/Chat";
import { ComingSoon } from "./pages/ComingSoon";
import { ModelsPage } from "./pages/Models";
import { SettingsPage } from "./pages/Settings";

function parseHash(): { page: string; id: string | null } {
  const [, page = "chat", id = null] = window.location.hash.replace(/^#/, "").split("/");
  return { page: page || "chat", id };
}

export function App() {
  const [route, setRoute] = useState(parseHash);
  const [sys, setSys] = useState<SystemInfo | null>(null);
  const [convs, setConvs] = useState<Conversation[]>([]);
  const [update, setUpdate] = useState<UpdateInfo | null>(null);
  const [dialog, setDialog] = useState<"update" | "shutdown" | null>(null);
  const [phase, setPhase] = useState<"running" | "updating" | "off">("running");
  const [updateFail, setUpdateFail] = useState("");

  const checkUpdate = useCallback(() => api.checkUpdate().then((u) => { setUpdate(u); return u; }), []);
  useEffect(() => {
    checkUpdate().catch(() => {});
    const t = setInterval(() => checkUpdate().catch(() => {}), 60 * 60 * 1000);
    return () => clearInterval(t);
  }, [checkUpdate]);

  useEffect(() => {
    const on = () => setRoute(parseHash());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);

  const refreshSys = useCallback(() => { api.system().then(setSys).catch(() => {}); }, []);
  useEffect(() => {
    refreshSys();
    const t = setInterval(refreshSys, 2500);
    return () => clearInterval(t);
  }, [refreshSys]);

  const refreshConvs = useCallback(() => { api.conversations().then(setConvs).catch(() => {}); }, []);
  useEffect(() => { refreshConvs(); }, [refreshConvs]);

  const go = (page: string, id?: string) => { window.location.hash = `/${page}${id ? "/" + id : ""}`; };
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
    { key: "chat", label: "Chat", icon: <IconChat /> },
    { key: "characters", label: "Characters", icon: <IconUsers /> },
    { key: "models", label: "Models", icon: <IconBox /> },
    { key: "image", label: "Images", icon: <IconImage />, soon: 2 },
    { key: "video", label: "Video", icon: <IconVideo />, soon: 5 },
    { key: "training", label: "LoRA training", icon: <IconSpark />, soon: 6 },
    { key: "settings", label: "Settings", icon: <IconCog /> },
  ];

  let body: ReactNode;
  switch (route.page) {
    case "models": body = <ModelsPage sys={sys} refreshSys={refreshSys} />; break;
    case "characters": body = <CharactersPage onChat={(id) => newChatWith(id)} />; break;
    case "settings": body = <SettingsPage sys={sys} update={update} checkUpdate={checkUpdate}
      onUpdate={() => setDialog("update")} updateFail={updateFail} />; break;
    case "image": body = <ComingSoon title="Images" stage={2} text="Text-to-image and image-to-image with LoRAs." />; break;
    case "video": body = <ComingSoon title="Video" stage={5} text="Text-to-video and image-to-video." />; break;
    case "training": body = <ComingSoon title="LoRA training" stage={6} text="Train a LoRA so your characters always look the same." />; break;
    default:
      body = <ChatPage convId={route.id} sys={sys} refreshSys={refreshSys} onConvsChanged={refreshConvs}
        onOpen={openConv} go={(p) => go(p)} />;
  }

  return (
    <div className="app">
      <aside className="side">
        <div className="brand"><Logo /> Burrow</div>
        <nav className="nav">
          {nav.map((n) => (
            <button key={n.key} className={route.page === n.key ? "on" : ""} onClick={() => go(n.key)}>
              {n.icon}{n.label}{n.soon && <span className="soon">Soon</span>}
            </button>
          ))}
        </nav>
        <div className="side-section">
          <span>Chats</span>
          <button className="icon-btn" title="New chat" onClick={() => go("chat")}><IconPlus className="ico" /></button>
        </div>
        <div className="convs">
          {convs.length === 0 && <div className="hint" style={{ padding: "4px 10px" }}>No chats yet.</div>}
          {convs.map((c) => (
            <div key={c.id} className={"conv" + (route.page === "chat" && route.id === c.id ? " on" : "")} onClick={() => openConv(c.id)}>
              <span className="t" title={c.title}>{c.title}</span>
              <button className="icon-btn x" title="Delete chat" onClick={(e) => { e.stopPropagation(); removeConv(c.id); }}><IconX className="ico" /></button>
            </div>
          ))}
        </div>
        <GpuMeter sys={sys} />
        <div className="side-foot">
          {update?.available
            ? <button className="btn small primary" onClick={() => setDialog("update")}>Update to {update.latest}</button>
            : <span className="faint">v{sys?.version ?? ""}</span>}
          <button className="btn small ghost" title="Turn Burrow off and free your GPU" onClick={() => setDialog("shutdown")}>
            <IconPower className="ico" /> Shut down</button>
        </div>
      </aside>
      <main className="main">{body}</main>
      {dialog === "update" && update && <UpdateDialog info={update} onClose={() => setDialog(null)}
        onStarted={() => { setDialog(null); setUpdateFail(""); setPhase("updating"); }} />}
      {dialog === "shutdown" && <ShutdownDialog onClose={() => setDialog(null)} onDone={() => { setDialog(null); setPhase("off"); }} />}
      {phase === "updating" && sys && <Updating from={sys.version}
        onFailed={(log) => { setUpdateFail(log); setPhase("running"); window.location.hash = "/settings"; }} />}
      {phase === "off" && <Goodbye />}
    </div>
  );
}
