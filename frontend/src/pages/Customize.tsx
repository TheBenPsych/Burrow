import { useEffect, useState } from "react";
import { req } from "../api";
import { AddonsCard } from "../components/Bridges";
import { saveDraft } from "../components/ChatKit";
import { ConnectorsCard } from "../components/Connectors";
import { PromptsDialog, SavedPrompt } from "../components/Prompts";
import { SkillsCard } from "../components/Skills";
import { StylesDialog, useStyles } from "../components/Styles";
import { IconEdit } from "../components/icons";
import { CharactersPage } from "./Characters";

/** v0.77.0 one Customize page, like Claude's: skills, connectors, reply styles, saved prompts and characters in tabs. */
const TABS = [
  ["skills", "Skills", "Instructions and add-ons the AI picks up by itself when a message needs them."],
  ["connectors", "Connectors", "Tools and apps the AI can use in a chat."],
  ["styles", "Styles", "How replies sound: short, explained, formal, or your own voice."],
  ["prompts", "Prompts", "Messages you saved to use again."],
  ["characters", "Characters", "The people the AI can play, with their looks and voices."],
] as const;
type Tab = typeof TABS[number][0];
const TAB_KEY = "burrow.customizeTab";

export function CustomizePage({ tab: start, go, onChat }: { tab?: string | null; go: (page: string, id?: string) => void; onChat: (id: string) => void }) {
  const [tab, setTabState] = useState<Tab>(() => {
    const t = start || (() => { try { return localStorage.getItem(TAB_KEY) || ""; } catch { return ""; } })();
    return (TABS.some((x) => x[0] === t) ? t : "skills") as Tab;
  });
  useEffect(() => { if (start && TABS.some((x) => x[0] === start)) setTabState(start as Tab); }, [start]);
  const setTab = (t: Tab) => { setTabState(t); try { localStorage.setItem(TAB_KEY, t); } catch { /* private window */ } };
  const cur = TABS.find((x) => x[0] === tab)!;
  return (
    <div className="page calm-page customize-page">
      <div className={"calm-inner" + (tab === "characters" ? " wide" : "")}>
        <div className="calm-head"><h1>Customize</h1></div>
        <p className="calm-lead">Make Burrow yours. Everything here works in every chat.</p>
        <div className="tabs" role="tablist" aria-label="Customize">
          {TABS.map(([id, name]) => <button key={id} role="tab" aria-selected={tab === id} className={tab === id ? "on" : ""} onClick={() => setTab(id)}>{name}</button>)}
        </div>
        <p className="hint cz-blurb">{cur[2]}</p>
        <div className="stack" style={{ gap: 16 }}>
          {tab === "skills" && <><SkillsCard /><AddonsCard /></>}
          {tab === "connectors" && <ConnectorsCard />}
          {tab === "styles" && <StylesTab />}
          {tab === "prompts" && <PromptsTab go={go} />}
        </div>
      </div>
      {tab === "characters" && <div className="cz-embed"><CharactersPage onChat={onChat} /></div>}
    </div>
  );
}

function StylesTab() {
  const info = useStyles();
  const [open, setOpen] = useState(false);
  return <div className="card">
    <div className="cz-rows">
      {(info?.styles || []).map((s) => <div key={s.id} className="cz-row">
        <div className="grow"><b>{s.name}</b>{info?.default === s.id && <span className="badge accent" style={{ marginLeft: 8 }}>Default</span>}
          <small>{s.blurb || s.text || (s.sample ? "Copies a writing sample" : "")}</small></div>
      </div>)}
      {!info && <span className="spinner" />}
    </div>
    <button className="btn" style={{ marginTop: 12 }} onClick={() => setOpen(true)}><IconEdit className="ico" /> Change styles or make your own</button>
    {open && <StylesDialog onClose={() => setOpen(false)} />}
  </div>;
}

function PromptsTab({ go }: { go: (page: string) => void }) {
  const [items, setItems] = useState<SavedPrompt[] | null>(null);
  const [open, setOpen] = useState(false);
  const load = () => req<SavedPrompt[]>("GET", "/api/prompts").then(setItems).catch(() => setItems([]));
  useEffect(() => { load(); }, []);
  const use = (text: string) => { saveDraft("home", text); go("chat"); };
  return <div className="card">
    <div className="cz-rows">
      {(items || []).map((p) => <div key={p.id} className="cz-row">
        <div className="grow"><b>{p.title}</b><small>{p.text.slice(0, 160)}{p.text.length > 160 ? "…" : ""}</small></div>
        <button className="btn small" onClick={() => use(p.text)}>Use in a new chat</button>
      </div>)}
      {items && items.length === 0 && <div className="hint">No saved prompts yet. Click the button below to save your first one.</div>}
      {!items && <span className="spinner" />}
    </div>
    <button className="btn" style={{ marginTop: 12 }} onClick={() => setOpen(true)}><IconEdit className="ico" /> Add or change prompts</button>
    {open && <PromptsDialog onPick={use} onClose={() => { setOpen(false); load(); }} />}
  </div>;
}
