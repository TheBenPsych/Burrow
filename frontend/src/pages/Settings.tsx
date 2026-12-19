import { AddonsCard, SafetyCard } from "../components/Bridges";
import { AnimaTrialCard } from "../components/AnimaTrial";
import { StoryTestCard } from "../components/StoryTest";
import { ChatCheckCard, PictureCheckCard, ProjectCheckCard, SelfTestCard } from "../components/SelfTest";
import { ImportHistoryCard } from "../components/ImportHistory";
import { DesktopCard } from "../components/DesktopCard";
import { AutoTimeline, SafeUpdatesCard, SelfCareCard } from "../components/AutoCards";
import { AutopilotCard } from "../components/Autopilot";
import { AssistantCard, FeelCard, StoryPilotCard } from "../components/WorkCards";

import { AppWindowCard } from "../components/AppWindow";

import { MeaningCard, TeamCard } from "../components/Team";
import { ConnectorsCard } from "../components/Connectors";
import { SkillsCard } from "../components/Skills";
import { ProfileCard } from "../components/Styles";
import { toast } from "../components/Toast";
import React, { ReactNode, createContext, useContext, useEffect, useLayoutEffect, useRef, useState } from "react";
import { AboutYouCards, ImportMemoryCard } from "../components/AboutYou";
import { InstalledModel, NoRepeat, Settings, SystemInfo, UpdateInfo, api, fmtBytes } from "../api";
import { StorageCard } from "../components/StorageCard";
import { SpeedCard } from "../components/SpeedCard";
import { FasterCard } from "../components/FasterCard";
import { CleanupCard } from "../components/CleanupCard";
import { DupesCard, TidyFolderCard } from "../components/TidyCards";
import { VoiceCard } from "../components/VoiceCard";
import { AppsCard, BackupCard, OnlineCard, PhoneCard, PrivacyCard, ProblemCard } from "../components/PrivacyCards";
import { ChangeList } from "../components/WhatsNew";
import { IconChat, IconChevronRight, IconChip, IconHeart, IconImage, IconLifebuoy, IconPalette, IconSearch, IconShield, IconWand, IconX } from "../components/icons";
import { UsageCard } from "../components/Usage";
import { UsualsCard } from "../components/Usuals";
import { getDoneSound, playChime, setDoneSound } from "../components/Done";
import { TutorialModal } from "../tutorials";
import { ThemeMaker } from "../components/ThemeMaker";
import { ACCENTS, ChatWidth, Look, TEXT_SIZES, ThemeId, getCustom, getBookText, getChatWidth, getLessMotion, getLook, getTextSize, getTheme, setLook,
  setBookText, setChatWidth, setLessMotion, setTextSize, setTheme, getUiMode, setUiMode, getUiFont, setUiFont,
  UiMode, UiFont } from "../theme";

// Stage 7: Settings is split into sections (a list on the left, pills on a phone), with a search box that looks
// through every section at once. The last section you opened is remembered in this browser.
// v1.0: eight areas (was eleven). Capabilities joined Chat; graphics card, usage and storage are one "Your PC" area.
// Each area shows its main choices first; the rest sit under "More" (search always shows everything).
const SECTIONS = [
  { id: "look", name: "Look and feel", icon: IconPalette, blurb: "Colour, solid or glass, text size and how replies look. Saved on this computer." },
  { id: "chat", name: "Chat", icon: IconChat, blurb: "What the AI can do in chats, how long and creative its replies are, and how it handles long chats." },
  { id: "you", name: "You and memory", icon: IconHeart, blurb: "Who you are, what Burrow remembers about you, and bringing memory over from another AI." },
  { id: "skills", name: "Skills and connectors", icon: IconWand, blurb: "Instructions and tools the AI picks up by itself when a message needs them." },
  { id: "pictures", name: "Pictures and video", icon: IconImage, blurb: "How pictures and clips in chats and stories are made." },
  { id: "pc", name: "Your PC", icon: IconChip, blurb: "Graphics card, RAM and drive, how Burrow shares them so the PC never freezes, storage and backups." },
  { id: "privacy", name: "Privacy and online", icon: IconShield, blurb: "PIN lock, what goes online, phone access and website keys." },
  { id: "updates", name: "Updates and help", icon: IconLifebuoy, blurb: "New versions, what changed, health checks and help when something breaks." },
] as const;
type SectionId = typeof SECTIONS[number]["id"];
/** Old area names (links from chats, the Get it buttons and older versions) open the area they now live in. */
const OLD_AREA: Record<string, SectionId> = { capabilities: "chat", memory: "pc", usage: "pc", storage: "pc" };
type AnyArea = SectionId | "capabilities" | "memory" | "usage" | "storage";
const areaOf = (v: string | null | undefined): SectionId | null =>
  v ? (OLD_AREA[v] || (SECTIONS.some((s) => s.id === v) ? v as SectionId : null)) : null;
const SEC_KEY = "burrow.settingsSection";

function savedSection(): SectionId {
  try {
    const v = areaOf(localStorage.getItem(SEC_KEY));
    if (v) return v;
  } catch { /* private window */ }
  return "look";
}

// Which cards show: the open section's, or all of them while searching. A context (not a component made inside the
// page) so typing in a card never remounts it.
const Showing = createContext<{ sec: SectionId; searching: boolean; more: boolean }>({ sec: "look", searching: false, more: false });
function Item({ k, more = false, first = false, children }: { k: AnyArea; more?: boolean; first?: boolean; children: ReactNode }) {
  const { sec, searching, more: open } = useContext(Showing);
  const area = areaOf(k)!;
  if (!searching && area !== sec) return null;
  return <div data-item data-sec={area} data-more={more ? "1" : undefined}
    className={"set-item" + (more ? " set-more" : "") + (first ? " set-first" : "") + (more && !open && !searching ? " more-shut" : "")}>
    <ExplainSetting />{children}</div>;
}

/** v0.60.0 explain any setting: the ? on each card says what it does in plain words, with what it's set to now. */
function ExplainSetting() {
  const [text, setText] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const ask = async (e: React.MouseEvent<HTMLButtonElement>) => {
    if (text !== null) { setText(null); return; }
    const card = e.currentTarget.parentElement?.querySelector(".card");
    const label = card?.querySelector("h2, h3")?.textContent?.trim() || "";
    if (!card || !label) return;
    const hint = [...card.querySelectorAll(".hint, p")].map((x) => x.textContent?.trim() || "").filter(Boolean).join(" ").slice(0, 1800);
    const boxes = [...card.querySelectorAll<HTMLInputElement>("input[type=checkbox]")];
    const sels = [...card.querySelectorAll<HTMLSelectElement>("select")];
    const value = boxes.length === 1 ? (boxes[0].checked ? "On" : "Off")
      : sels.length === 1 ? (sels[0].selectedOptions[0]?.textContent || "") : "";
    setBusy(true);
    try { setText((await api.explainSetting(label, hint, value)).text); }
    catch (er) { setText((er as Error).message); } finally { setBusy(false); }
  };
  return (
    <div className="explain-wrap">
      <button className="explain-q" onClick={ask} title="Explain this setting in plain words" aria-label="Explain this setting">{busy ? "…" : "?"}</button>
      {text !== null && <div className="explain-pop" role="note">{text}</div>}
    </div>
  );
}

const MOTION_TIP = "Turns off sliding and fading. Spinners still turn slowly so you can tell Burrow is working.";

export function SettingsPage({ sys, update, checkUpdate, onUpdate, updateFail, section }: {
  sys: SystemInfo | null; update: UpdateInfo | null; checkUpdate: () => Promise<UpdateInfo>;
  onUpdate: () => void; updateFail: string; section?: string | null;
}) {
  const [checking, setChecking] = useState(false);
  const [s, setS] = useState<Settings | null>(null);
  const [token, setToken] = useState("");
  const [ckey, setCkey] = useState("");
  const [theme, setThemeState] = useState(getTheme);
  const [book, setBook] = useState(getBookText);
  const [size, setSize] = useState(getTextSize);
  const [width, setWidth] = useState(getChatWidth);
  const [motion, setMotion] = useState(getLessMotion);
  const [models, setModels] = useState<InstalledModel[]>([]);
  const [tut, setTut] = useState(false);
  const [changes, setChanges] = useState(false);
  const [sec, setSec] = useState<SectionId>(() => areaOf(section) || savedSection());
  const [moreOpen, setMoreOpen] = useState(false);
  const [moreCount, setMoreCount] = useState(0);
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<Record<string, number>>({});
  const bodyRef = useRef<HTMLDivElement>(null);
  useEffect(() => { api.settings().then(setS); api.models().then(setModels).catch(() => {}); }, []);
  useEffect(() => { const a = areaOf(section); if (a) setSec(a); }, [section]);
  useEffect(() => setMoreOpen(false), [sec]);
  const open = (id: SectionId) => {
    setSec(id); setQ("");
    try { localStorage.setItem(SEC_KEY, id); } catch { /* private window */ }
    bodyRef.current?.scrollIntoView({ block: "start" });
  };
  // Searching: every section's cards are on the page; hide the ones whose words don't match, and count per section.
  useLayoutEffect(() => {
    const root = bodyRef.current;
    if (!root) return;
    const words = q.toLowerCase().split(/\s+/).filter(Boolean);
    const count: Record<string, number> = {};
    root.querySelectorAll<HTMLElement>("[data-item]").forEach((el) => {
      const text = (el.textContent || "").toLowerCase();
      const ok = !words.length || words.every((w) => text.includes(w));
      el.classList.toggle("hidden-by-search", !ok);
      if (ok) count[el.dataset.sec || ""] = (count[el.dataset.sec || ""] || 0) + 1;
    });
    const n = root.querySelectorAll("[data-more]").length;
    if (n !== moreCount) setMoreCount(n);
    const next = words.length ? count : {};
    setHits((prev) => JSON.stringify(prev) === JSON.stringify(next) ? prev : next);
  });
  if (!s) return null;
  const save = async (patch: Parameters<typeof api.saveSettings>[0]) => {
    setS(await api.saveSettings(patch)); toast("Saved");
  };
  const g = s.generation;
  const searching = q.trim().length > 0;
  const total = Object.values(hits).reduce((a, b) => a + b, 0);
  const au = s.auto_update;
  const cur = SECTIONS.find((x) => x.id === sec)!;
  return (
    <>
      <div className="page settings-page">
        <div className="calm-head settings-title"><h1>Settings</h1></div>
        <div className="settings-wrap">
          <nav className="settings-nav" aria-label="Settings sections">
            <label className="set-search search">
              <IconSearch className="ico" />
              <input type="search" placeholder="Search settings" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search settings" />
              {q && <button className="icon-btn" title="Clear" onClick={() => setQ("")}><IconX className="ico" /></button>}
            </label>
            {SECTIONS.map((x) => {
              const I = x.icon;
              return <button key={x.id} className={!searching && x.id === sec ? "on" : ""} onClick={() => open(x.id)}>
                <I className="ico" />{x.name}{searching && hits[x.id] ? <span className="n">{hits[x.id]}</span> : null}</button>;
            })}
          </nav>
          <div className="settings-body" ref={bodyRef}>
            {searching
              ? <><h2 className="sec-head">Search</h2><p className="sec-blurb">{total ? `${total} matching ${total === 1 ? "card" : "cards"} for "${q.trim()}".`
                  : `Nothing matches "${q.trim()}". Try a shorter word, like "PIN", "backup" or "RAM".`}</p></>
              : <><h2 className="sec-head">{cur.name}</h2><p className="sec-blurb">{cur.blurb}</p></>}
            <Showing.Provider value={{ sec, searching, more: moreOpen }}>
            <div className="stack set-stack" style={{ gap: 16 }}>
          {!searching && moreCount > 0 && <button className="set-more-btn" aria-expanded={moreOpen} onClick={() => setMoreOpen((o) => !o)}>
            <span><b>{moreOpen ? "Fewer settings" : "More"}</b><small>{moreOpen ? "Hide the extra settings again" : `${moreCount} more ${moreCount === 1 ? "setting" : "settings"} in ${cur.name}`}</small></span>
            <IconChevronRight className={"ico" + (moreOpen ? " turned" : "")} /></button>}

          <Item first k="look"><LookCard onTheme={setThemeState} /></Item>
          <Item more k="look"><CustomThemeCard theme={theme} setTheme={(t) => { setTheme(t); setThemeState(t); }} /></Item>
          <Item more k="look"><AppWindowCard /></Item>
          <Item more k="look">
          <div className="card">
            <h2>Quick open from anywhere</h2>
            <p className="hint" style={{ marginTop: 0 }}>Press <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>Space</kbd> anywhere in Windows to bring Burrow to
              the front, or open it in its own window on a new chat (like Claude's quick open). It needs a tiny helper on your PC.</p>
            <ol className="plain-steps">
              <li>Click the button below. Your browser saves <b>Burrow Quick Open.bat</b>.</li>
              <li>Open your <b>Downloads</b> folder and double-click that file. If Windows shows "Windows protected your PC", click
                {" "}<b>More info</b>, then <b>Run anyway</b>.</li>
              <li>When it says <b>Done!</b>, press any key to close it. Then try <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>Space</kbd>.</li>
            </ol>
            <a className="btn small" href="/api/quick-open.bat" download="Burrow Quick Open.bat">Download the quick open helper</a>
            <p className="hint" style={{ marginBottom: 0 }}>It starts with Windows and uses no graphics card memory. To remove it, run the same file again and press <b>Y</b>.</p>
          </div>
          </Item>
          <Item k="look">
          <div className="card">
            <h2>Reading</h2>
            <div className="field"><span>Text size in chats</span></div>
            <div className="seg" role="radiogroup" aria-label="Text size in chats">
              {TEXT_SIZES.map((t) => <button key={t.id} role="radio" aria-checked={size === t.id} className={size === t.id ? "on" : ""}
                onClick={() => { setTextSize(t.id); setSize(t.id); }}>{t.name}</button>)}
            </div>
            <p className="hint">Makes the messages and the message box bigger or smaller. The rest of Burrow stays the same
              (to make everything bigger, press <b>Ctrl</b> and <b>+</b> in your browser).</p>
            <div className="field"><span>Chat width</span></div>
            <div className="seg" role="radiogroup" aria-label="Chat width">
              {([["normal", "Normal"], ["wide", "Wide"]] as [ChatWidth, string][]).map(([id, name]) =>
                <button key={id} role="radio" aria-checked={width === id} className={width === id ? "on" : ""}
                  onClick={() => { setChatWidth(id); setWidth(id); }}>{name}</button>)}
            </div>
            <p className="hint">Wide uses more of a big screen for long stories and pictures.</p>
            <div><label className="toggle">
              <input type="checkbox" checked={book} onChange={(e) => { setBookText(e.target.checked); setBook(e.target.checked); }} />
              Book-style text for the AI's replies, like Claude (untick to use Lexend everywhere)</label></div>
            <div style={{ marginTop: 10 }}><label className="toggle">
              <input type="checkbox" checked={motion} onChange={(e) => { setLessMotion(e.target.checked); setMotion(e.target.checked); }} />
              Less motion</label></div>
            <p className="hint" style={{ marginBottom: 0 }}>{MOTION_TIP}</p>
          </div>
          </Item>
          <Item more k="chat">
          <div className="card">
            <h2>Chat defaults</h2>
            <div className="row wrap" style={{ gap: 20 }}>
              <label className="field"><span>Default memory (context)</span>
                <select value={s.default_ctx} onChange={(e) => save({ default_ctx: +e.target.value })}>
                  {[4096, 8192, 16384, 32768, 65536].map((c) => <option key={c} value={c}>{c / 1024}k</option>)}
                </select></label>
              <label className="field" style={{ width: 180 }}><span>Max reply length</span>
                <input type="number" value={g.max_tokens} onChange={(e) => setS({ ...s, generation: { ...g, max_tokens: +e.target.value } })}
                  onBlur={() => save({ generation: s.generation })} /></label>
            </div>
            <p className="hint" style={{ margin: 0 }}>Each chat can override these in its own Settings panel.</p>
          </div>
          </Item>
          <Item k="chat">
          <UsualsCard on={s.learn_usuals !== false} save={save} />
          </Item>
          <Item first k="chat"><ReplyLengthCard value={g.max_tokens} set={(n) => save({ generation: { ...g, max_tokens: n } })} /></Item>
          <Item k="chat">
          <div className="card">
            <h2>Ready when you open Burrow</h2>
            <label className="toggle">
              <input type="checkbox" checked={s.auto_load_on_start !== false} onChange={(e) => save({ auto_load_on_start: e.target.checked })} />
              Load my chat model when Burrow starts (recommended)</label>
            <p className="hint" style={{ marginBottom: 0 }}>When Burrow starts, it loads the chat model you used last (or your Smart model when
              "switch by itself" is on) in the background, so it's ready by the time you've typed. You can send a message while it
              loads: it waits and then goes. It uses the same graphics card checks as loading by hand, so it never squeezes your PC.
              Turn this off if you often start your PC for games and want the graphics card left free.</p>
          </div>
          </Item>
          <Item first k="capabilities"><CapabilitiesCard s={s} save={save} go={(id) => open(id)} /></Item>
          <Item k="you"><AboutYouCards /></Item>
          <Item k="you"><ImportMemoryCard /></Item>
          <Item first k="usage"><UsageCard sys={sys} /></Item>
          <Item more k="chat"><ProfileCard /></Item>
          <Item more k="chat"><TeamCard /></Item>
          <Item more k="chat"><MeaningCard /></Item>
          <Item k="skills"><SkillsCard /></Item>
          <Item k="skills"><AddonsCard /></Item>
          <Item k="skills"><ConnectorsCard /></Item>
          <Item k="chat">
          <div className="card">
            <h2>Creativity</h2>
            <label className="toggle"><input type="radio" name="sampling_mode" checked={s.sampling_mode === "model"}
              onChange={() => save({ sampling_mode: "model" })} /> Use each model's recommended settings (recommended)</label>
            <p className="hint" style={{ marginTop: 4 }}>Every model is made to work best with its own settings. Burrow reads them from the
              model file, or uses what the model's makers recommend. Story fine-tunes get Burrow's standard story settings, and story chats are
              never set colder than 0.7.</p>
            {s.sampling_mode === "model" && s.sampling_now && (
              <p className="hint">Now: <b>{s.sampling_now.model}</b> uses {s.sampling_now.label} (creativity {s.sampling_now.temperature}
                {s.sampling_now.top_k ? `, top-k ${s.sampling_now.top_k}` : ""}{s.sampling_now.top_p != null ? `, top-p ${s.sampling_now.top_p}` : ""}
                {s.sampling_now.min_p ? `, min-p ${s.sampling_now.min_p}` : ""}).</p>)}
            <label className="toggle"><input type="radio" name="sampling_mode" checked={s.sampling_mode === "mine"}
              onChange={() => save({ sampling_mode: "mine" })} /> My own setting for every model</label>
            {s.sampling_mode === "mine" && (
              <label className="field" style={{ maxWidth: 360, marginTop: 8 }}><span>Creativity: {g.temperature.toFixed(2)}</span>
                <input type="range" min={0} max={2} step={0.05} value={g.temperature}
                  onChange={(e) => setS({ ...s, generation: { ...g, temperature: +e.target.value } })}
                  onMouseUp={() => save({ generation: s.generation })} onKeyUp={() => save({ generation: s.generation })} style={{ width: "100%" }} />
                <span className="hint">Low = focused and predictable. High = wild and creative.</span></label>)}
          </div>
          </Item>
          <Item more k="chat">
          <div className="card">
            <h2>Stop repeating phrases</h2>
            <label className="field" style={{ maxWidth: 420 }}><span>Use it in</span>
              <select value={s.no_repeat} onChange={(e) => save({ no_repeat: e.target.value as NoRepeat })}>
                <option value="stories">Story and character chats (recommended)</option>
                <option value="all">Every chat</option>
                <option value="off">No chats</option>
              </select></label>
            <p className="hint" style={{ marginBottom: 0 }}>In long stories, AI models start reusing the same phrases ("a shiver ran down
              her spine"). This gently stops the AI from repeating a run of words it already wrote. It's left off in normal chats because
              code and lists need exact repeats. Each chat can change this in its own Settings panel.</p>
          </div>
          </Item>
          <Item k="chat">
          <div className="card">
            <h2>Faster replies</h2>
            <label className="toggle"><input type="checkbox" checked={s.fast_replies} onChange={(e) => save({ fast_replies: e.target.checked })} />
              Write replies faster (recommended)</label>
            <p className="hint" style={{ marginBottom: 0 }}>The AI guesses a few words ahead and checks them all at once. The reply is exactly
              the same, only quicker. Some models (Qwen 3.5 and newer, GLM, DeepSeek) have extra "look ahead" layers built in and get the biggest
              boost; others reuse words they already wrote, which helps most with thinking, rewrites and code. If a model can't use it, Burrow
              loads it the normal way by itself. Takes effect the next time a chat model loads.
              {s.sampling_now?.speed_up ? ` Now in use: ${s.sampling_now.speed_up === "mtp" ? "built-in look-ahead layers" : "reusing earlier words"}.` : ""}</p>
          </div>
          </Item>
          <Item more k="chat">
          <div className="card">
            <h2>Long chats</h2>
            <label className="toggle">
              <input type="checkbox" checked={s.auto_compact} onChange={(e) => save({ auto_compact: e.target.checked })} />
              Summarize older messages automatically (recommended)</label>
            <p className="hint" style={{ marginBottom: 0 }}>The AI can only keep so much in its memory at once. When a chat gets close to
              that limit, Burrow asks the loaded model to write a short summary of the oldest messages, and the AI reads that summary instead.
              Your messages all stay on screen. The ring next to the Think button shows how full the memory is; click it to see or edit the summary.
              If you turn this off, the oldest messages are simply left out once the memory is full.</p>
            <label className="toggle" style={{ marginTop: 12 }}>
              <input type="checkbox" checked={s.auto_continue !== false} onChange={(e) => save({ auto_continue: e.target.checked })} />
              Never cut off long answers (they keep going by themselves)</label>
            <p className="hint" style={{ marginBottom: 0 }}>When an answer reaches the reply length, Burrow lets it carry on, up to three
              more times. Stories and role-play keep the length you set, so scenes stay short; use <b>Continue</b> there.</p>
          </div>
          </Item>
          <Item more k="chat">
          <div className="card">
            <h2>Artifacts and building</h2>
            <label className="toggle">
              <input type="checkbox" checked={s.artifacts} onChange={(e) => save({ artifacts: e.target.checked })} />
              Let the AI show pages, diagrams and documents in a side panel, and offer choices as buttons (recommended)</label>
            <p className="hint">Ask for a web page, app, mockup, diagram, idea board or long document and it appears live next to the chat.
              Pages run safely shut off from the internet and from the rest of Burrow. Each chat can turn this off in its own settings.{" "}
              <button className="linkish" onClick={() => setTut(true)}>Show me how it works</button></p>
            <label className="toggle">
              <input type="checkbox" checked={s.job_switch} disabled={!s.artifacts} onChange={(e) => save({ job_switch: e.target.checked })} />
              Switch to a better model for building things, and back afterwards</label>
            <div className="row wrap" style={{ gap: 12, marginTop: 8 }}>
              <label className="field" style={{ minWidth: 280 }}><span>Model for building</span>
                <select value={s.builder_model} disabled={!s.artifacts || !s.job_switch} onChange={(e) => save({ builder_model: e.target.value })}>
                  <option value="auto">Automatic: the recommended Coding model{s.builder_auto ? ` (${s.builder_auto.name})` : ""}</option>
                  {models.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
                </select></label>
            </div>
            <p className="hint" style={{ marginBottom: 0 }}>When you ask for a web page, app, diagram or code, Burrow loads this model for the
              reply (you'll see "Switching to…" at the top), then puts your usual model back once the chat moves on. Only one model is
              loaded at a time, and the normal memory checks still protect your PC.
              {s.builder_model === "auto" && !s.builder_auto && <> The recommended Coding model isn't installed yet, so nothing switches.
                Get it from <b>Recommended setups → Coding &amp; tech help</b>.</>}</p>
          </div>
          </Item>
          {tut && <TutorialModal id="artifacts" onClose={() => setTut(false)} />}
          <Item more k="chat"><VoiceCard /></Item>
          <Item k="pictures"><SpeedCard /></Item>
          <Item more k="pictures"><AnimaTrialCard /></Item>
          <Item k="pictures">
          <div className="card">
            <h2>Pictures in chat</h2>
            <label className="toggle">
              <input type="checkbox" checked={s.pictures} onChange={(e) => save({ pictures: e.target.checked })} />
              Let the AI draw pictures in new chats (recommended)</label>
            <p className="hint">The AI can draw a scene by itself at big moments, or whenever you ask ("show me…", "draw…").
              Every chat has its own <strong>Pictures</strong> switch under the message box, and every reply has a
              <strong> Draw this</strong> button. Needs an image model (Models → Image models).</p>
            <label className="toggle">
              <input type="checkbox" checked={s.face_fix} onChange={(e) => save({ face_fix: e.target.checked })} />
              Touch up small faces (recommended)</label>
            <p className="hint">When someone is small in a picture, their face comes out blurry or bent. With this on, Burrow
              finds small faces after a picture is drawn and redraws just the face in full detail. It adds a few seconds
              to those pictures and uses the image model that's already loaded. Big, clear faces are left alone. Under a
              chat picture, <strong>See it before</strong> shows the first drawing.
              {s.face_fix && !s.face_finder.ready && <> Burrow downloads a small face finder (about 40 MB) the first time.
                Until then it uses a simpler built-in one that misses some faces.</>}
              {s.face_fix && s.face_finder.error && <> <strong>{s.face_finder.error}</strong></>}</p>
            <label className="toggle">
              <input type="checkbox" checked={s.auto_picture_model} onChange={(e) => save({ auto_picture_model: e.target.checked })} />
              Pick the picture model by itself (recommended)</label>
            <p className="hint">With an anime model and a real-looking model installed (Recommended setups → Picture suite),
              anime, manga and comic pictures use the anime one, and photos and real-looking scenes the other. A chat's own
              picture model pick, and characters with a locked look, always win.</p>
            <label className="toggle">
              <input type="checkbox" checked={s.look_check} onChange={(e) => save({ look_check: e.target.checked })} />
              Check that people look right (recommended)</label>
            <label className="toggle">
              <input type="checkbox" checked={s.clip_check !== false} onChange={(e) => save({ clip_check: e.target.checked })} />
              Clips check themselves</label>
            <label className="toggle">
              <input type="checkbox" checked={s.scene_check !== false} onChange={(e) => save({ scene_check: e.target.checked })} />
              The chat model checks its pictures</label>
            <p className="hint">When your chat model can see pictures, it looks at each chat picture once it's back and
              checks it shows what was asked: the right number of people, the main things, the place and what they're doing.</p>
            <label className="toggle">
              <input type="checkbox" checked={s.scene_check_redraw !== false} disabled={s.scene_check === false || s.extra_draws !== true}
                onChange={(e) => save({ scene_check_redraw: e.target.checked })} />
              Draw it once more when something is missing</label>
            <label className="toggle">
              <input type="checkbox" checked={s.story_refs !== false} onChange={(e) => save({ story_refs: e.target.checked })} />
              Keep untrained characters the same with a reference picture</label>
            <p className="hint">With the picture editor installed (Qwen-Image 2.1), a character with no trained look is drawn
              from their reference picture, so their face stays the same. The first picture of them becomes the reference;
              you can pick another on their character page.</p>
            <label className="toggle">
              <input type="checkbox" checked={s.auto_character_voices !== false} onChange={(e) => save({ auto_character_voices: e.target.checked })} />
              Characters get their own voice when read aloud</label>
            <label className="toggle">
              <input type="checkbox" checked={s.voice_moods !== false} onChange={(e) => save({ voice_moods: e.target.checked })} />
              Read-aloud lines take the mood of the scene</label>
            <p className="hint">With Character voices installed (Qwen3-TTS), each character gets a voice that fits their
              description, and each line is read happy, sad, angry or quiet to match the story.</p>
            <label className="toggle">
              <input type="checkbox" checked={s.light_text_reader !== false} onChange={(e) => save({ light_text_reader: e.target.checked })} />
              Faster first picture (lighter text reader)</label>
            <p className="hint">After you draw with Z-Image, Burrow gets a lighter copy of its text reader (5.6 GB instead of
              8 GB) and draws the same test picture with both. It only switches if the two look the same. Turn this off
              to always use the full one.</p>
            <p className="hint">After a clip is made, Burrow looks at a few frames on the processor: does it move, does it
              have what you asked for, do characters still look like themselves. A Fast clip that fails is made once more
              and the better one kept; others say what's off under them.</p>
            <p className="hint">After a picture of one person with a saved look is drawn, Burrow checks their hair and eye
              colors. The drawing that matches best comes first, and if none match, it draws once more by itself. It runs
              on the processor and adds a few seconds.</p>
            <label className="toggle">
              <input type="checkbox" checked={s.face_match !== false} onChange={(e) => save({ face_match: e.target.checked })} />
              Check faces really are the same person (recommended)</label>
            <p className="hint">Every picture of a saved character gets a face match score against their portrait and locked
              look (one checker for drawn faces, one for real ones, both on the processor). A face that doesn't match is
              touched up again, or drawn again when it's a close-up. Pictures that match very well go into the character's
              look bank, which can train a steadier look later. The checkers download once (about 190 MB).</p>
            <label className="toggle">
              <input type="checkbox" checked={s.look_tune !== false} onChange={(e) => save({ look_tune: e.target.checked })} />
              Tune trained looks for each picture model (recommended)</label>
            <p className="hint">The first time a character's trained look is used with a picture model, Burrow quietly draws four
              small test pictures at different strengths afterwards and keeps the strength whose face matched best. A strength
              you set by hand on Train look always wins.</p>
            <label className="toggle">
              <input type="checkbox" checked={s.picture_check !== false} onChange={(e) => save({ picture_check: e.target.checked })} />
              Check every picture has what you asked for (recommended)</label>
            <p className="hint">On anime and tag-style models, Burrow reads each finished picture and ticks off what you asked for:
              how many people, clothes, things they hold, the place. It runs on the processor. With "Draw again when a
              check finds a problem" on, a picture that misses is drawn again (up to twice).</p>
            <label className="toggle">
              <input type="checkbox" checked={s.story_keeper} onChange={(e) => save({ story_keeper: e.target.checked })} />
              Story keeper in story chats (recommended)</label>
            <p className="hint">Keeps track of what everyone is wearing, how they are and what has happened, so long stories
              don't forget. See it in a story chat: click the chat's name → <strong>Story keeper</strong>.</p>
            <label className="toggle">
              <input type="checkbox" checked={s.chat_pick4} onChange={(e) => save({ chat_pick4: e.target.checked })} />
              Draw 4 of every chat picture, and I pick one</label>
            <p className="hint">Off: each picture in a chat or story is drawn once. On: it's drawn 4 times, the best guess
              shows big and the other 3 sit under it. Takes about 4 times as long. You can still ask for more of one
              picture from its Redo menu.</p>
            <label className="toggle">
              <input type="checkbox" checked={s.extra_draws === true} onChange={(e) => save({ extra_draws: e.target.checked })} />
              Draw again when a check finds a problem</label>
            <p className="hint">Off: each picture is drawn once. Burrow still checks it (look, face, hands, what you asked
              for) and tells you if something's off, but doesn't draw it again by itself. On: a picture that misses is drawn
              again (up to twice) and the best one is kept, and group pictures draw 4 scenes to keep the best. Slower.</p>
            <label className="toggle">
              <input type="checkbox" checked={s.people_two_pass} onChange={(e) => save({ people_two_pass: e.target.checked })} />
              Draw two or three people in two steps (recommended)</label>
            <p className="hint">This is how people who make AI comics keep characters right. First Burrow draws the scene with
              nobody's trained look in it (4 versions to keep the best one when "Draw again" is on). Then it works out who is
              who by their hair and eye colours and redraws each person on their own with only their own look and trained
              look. Last, it touches up each face. It takes longer than one drawing. The other 3 versions are kept
              hidden. Works with SDXL models (Illustrious, Pony, NoobAI) and SD 1.5. Burrow downloads a body finder
              (about 335 MB) and a picture reader (about 470 MB) the first time; both run on the processor, not the
              graphics card.</p>
            <label className="toggle">
              <input type="checkbox" checked={s.auto_negative} onChange={(e) => save({ auto_negative: e.target.checked })} />
              Fill in "Things to avoid" automatically (recommended)</label>
            <p className="hint">Burrow adds words to avoid based on who's in the picture, on top of anything you type. This stops
              extra strangers and two people melting into one. The words are saved with each picture. {s.auto_negative_about}</p>
            <label className="toggle">
              <input type="checkbox" checked={s.add_words} onChange={(e) => save({ add_words: e.target.checked })} />
              Let Burrow add its own words to pictures (recommended)</label>
            <p className="hint">Burrow adds the style's quality words in front ("masterpiece, best quality…"), who's in it
              ("1girl, 1boy"), and the automatic "things to avoid". Turn this off to draw with only your words and your
              characters' looks. The adults-only safety words are always kept. Same switch as on the Images page.</p>
            <label className="toggle">
              <input type="checkbox" checked={s.blank_bubbles} onChange={(e) => save({ blank_bubbles: e.target.checked })} />
              Empty speech bubbles on comic pages (recommended)</label>
            <p className="hint">Image models can't spell, so words they put in speech bubbles come out as scribbles. When a
              picture asks for manga, comic panels or speech bubbles, Burrow asks for empty bubbles instead. Then open the
              picture and press "Add words" to type what each person says. Burrow writes it in a clean comic font.</p>
          </div>
          </Item>
          <Item more k="memory"><FasterCard /></Item>
          <Item k="memory"><AutopilotCard /></Item>
          <Item more k="memory"><AssistantCard /></Item>
          <Item more k="memory"><StoryPilotCard /></Item>
          <Item more k="memory"><FeelCard /></Item>
          <Item k="memory">
          <div className="card">
            <h2>Graphics card sharing</h2>
            <label className="toggle">
              <input type="checkbox" checked={s.auto_swap} onChange={(e) => save({ auto_swap: e.target.checked })} />
              Swap models automatically (recommended)</label>
            <p className="hint" style={{ marginBottom: 0 }}>When a picture needs more room than is free, Burrow puts the chat model away while it
              draws, then brings it back when you chat again. You'll see "Unloading… Loading…" at the top while it swaps. This lets each
              model use the whole graphics card, so you can run bigger, better models. If you turn it off, Burrow refuses instead of swapping.</p>
          </div>
          </Item>
          <Item more k="memory">
          <div className="card">
            <h2>Fast model swapping</h2>
            <label className="toggle">
              <input type="checkbox" checked={s.keep_warm} onChange={(e) => save({ keep_warm: e.target.checked })} />
              Keep models warm in RAM for faster swaps (recommended)</label>
            <p className="hint">When chat needs the graphics card, Burrow moves the image model into your computer's RAM instead of
              closing it, and it quietly reads the model you'll probably want next into spare RAM. Swaps then take a few seconds instead of
              loading everything from the drive again. Burrow always leaves {((sys?.ram_floor_mb ?? 3072) / 1024).toFixed(0)} GB of RAM free,
              and lets go of a warm model by itself if RAM gets low, so your PC stays responsive.</p>
            {sys && sys.ram.total_mb > 0 && <div className="muted">
              Burrow can use {(sys.ram.total_mb / 1024).toFixed(1)} GB of RAM ({(sys.ram.available_mb / 1024).toFixed(1)} GB free right now).
              {sys.warm.image_parked && " The image model is warm in RAM."}
              {!sys.warm.image_parked && sys.warm.image_engine_kept && " The image engine is kept running for the next picture."}
              {sys.last_swap && ` Last swap: ${sys.last_swap.to === "chat" ? "to chat" : sys.last_swap.to === "video" ? "to video" : "to pictures"} in ${sys.last_swap.seconds.toFixed(1)} s.`}
            </div>}
            {sys?.warm.note && <div className={"notice" + (sys.warm.image_engine_kept ? "" : " warn")} style={{ marginTop: 10 }}>{sys.warm.note}</div>}
            {sys && !sys.desktop && sys.ram.total_mb > 0 && sys.ram.total_mb < 20 * 1024 && <div className="notice" style={{ marginTop: 10 }}>
              <b>Tip: give Burrow more RAM.</b> Windows only lets Docker use half of your PC's memory unless you say otherwise, so
              Burrow often can't keep both models warm. To let it use more:
              <ol style={{ margin: "8px 0 0", paddingLeft: 20 }}>
                <li>Find the whale icon near the clock (bottom right of your screen; click the small ^ arrow if you don't see it).
                  Right-click it and choose <b>Quit Docker Desktop</b>.</li>
                <li>Click this button: <button className="btn small" onClick={() => { navigator.clipboard?.writeText(ramCommand(sys.ram.total_mb)); toast("Copied"); }}>Copy the command</button></li>
                <li>Click the Windows Start button, type <b>PowerShell</b>, and press Enter. A blue or black window opens.</li>
                <li>Right-click inside that window to paste, then press Enter. It says <i>Done</i> when it's finished.
                  (It keeps a backup of your old setting, called .wslconfig.burrow-backup.)</li>
                <li>Double-click <b>Start Burrow.bat</b> as usual. This tip goes away once Burrow can use {ramGb(sys.ram.total_mb)} GB.</li>
              </ol></div>}
          </div>
          </Item>
          <Item more k="storage"><StorageCard /></Item>
          <Item k="storage"><CleanupCard /></Item>
          <Item more k="storage"><DupesCard /></Item>
          <Item more k="storage"><TidyFolderCard /></Item>
          <Item k="storage"><BackupCard /></Item>
          <Item more k="storage"><DesktopCard /></Item>
          <Item more k="storage"><ImportHistoryCard /></Item>
          <Item k="privacy"><PrivacyCard /></Item>
          <Item k="privacy"><SafetyCard /></Item>
          <Item k="privacy"><OnlineCard /></Item>
          <Item k="privacy"><PhoneCard /></Item>
          <Item more k="privacy"><AppsCard /></Item>
          <Item more k="privacy">
          <div className="card">
            <h2>Hugging Face token (optional)</h2>
            <p className="hint" style={{ marginTop: 0 }}>Only needed for "gated" models that ask you to log in and accept terms.
              Get one at <a href="https://huggingface.co/settings/tokens" target="_blank" rel="noreferrer">huggingface.co/settings/tokens</a> (choose "Read").</p>
            <div className="row">
              <input type="password" placeholder={s.hf_token_set ? `Saved (${s.hf_token_hint})` : "hf_…"} value={token} onChange={(e) => setToken(e.target.value)} />
              <button className="btn primary" disabled={!token.trim()} onClick={() => { save({ hf_token: token }); setToken(""); }}>Save</button>
              {s.hf_token_set && <button className="btn ghost" onClick={() => save({ hf_token: "" })}>Remove</button>}
            </div>
          </div>
          </Item>
          <Item more k="privacy">
          <div className="card">
            <h2>Civitai API key (optional)</h2>
            <p className="hint" style={{ marginTop: 0 }}>Many Civitai models need a free account to download. Log in at civitai.com, open{" "}
              <a href="https://civitai.com/user/account" target="_blank" rel="noreferrer">civitai.com/user/account</a>, scroll to
              {" "}<b>API Keys</b>, click <b>Add API key</b>, and paste it here. Burrow only ever sends it to Civitai.</p>
            <div className="row">
              <input type="password" placeholder={s.civitai_token_set ? `Saved (${s.civitai_token_hint})` : "Paste your Civitai key"} value={ckey} onChange={(e) => setCkey(e.target.value)} />
              <button className="btn primary" disabled={!ckey.trim()} onClick={() => { save({ civitai_token: ckey }); setCkey(""); }}>Save</button>
              {s.civitai_token_set && <button className="btn ghost" onClick={() => save({ civitai_token: "" })}>Remove</button>}
            </div>
            <label className="toggle" style={{ marginTop: 12 }}>
              <input type="checkbox" checked={s.civitai_nsfw} onChange={(e) => save({ civitai_nsfw: e.target.checked })} />
              Include adult (NSFW) models in Civitai search</label>
          </div>
          </Item>
          <Item k="updates">
          <div className="card">
            <h2>Updates</h2>
            <div className="row wrap">
              <span className="grow muted">
                {update?.available ? `Version ${update.latest} is available (you have ${update.current}).`
                  : update?.latest ? `You're up to date (version ${update.current}).` : `Version ${sys?.version ?? ""}`}
              </span>
              <button className="btn small" disabled={checking} onClick={async () => {
                setChecking(true); try { await checkUpdate(); } catch { /* shown below */ } finally { setChecking(false); }
              }}>{checking ? "Checking…" : "Check now"}</button>
              {update?.available && <button className="btn small primary" onClick={onUpdate}>Update now</button>}
            </div>
            {update?.error && <div className="notice warn" style={{ marginTop: 10 }}>{update.error}</div>}
            {updateFail && <div className="notice bad" style={{ marginTop: 10 }}>The last update didn't work, so Burrow kept the
              version you had. Copy this and send it to Claude:{"\n\n"}{updateFail}</div>}
            <label className="toggle" style={{ marginTop: 14 }}>
              <input type="checkbox" checked={au.on} onChange={(e) => save({ auto_update: e.target.checked })} />
              Install updates by themselves at night</label>
            <p className="hint">Off unless you turn it on. When it's on, Burrow installs a new version between 3 and 6 in the
              morning (your computer's time), but only if Burrow has been left alone for 45 minutes and nothing is being made
              or downloaded. It tries once a night. It's the same safe update as the button: if the new version doesn't
              start, Burrow goes back to the one you had. Next time you open Burrow, it shows what's new.
              {s.online_checks === "off" && <> <b>Right now "Going online" is set to Nothing, so this waits until you allow update checks
                (Privacy and online).</b></>}
              {au.on && au.local_time && <> Burrow thinks it's {au.local_time} on your computer.</>}</p>
            {au.last && <div className="hint">Last installed by itself: {au.last.from} → {au.last.to},{" "}
              {new Date(au.last.at * 1000).toLocaleString(undefined, { weekday: "long", hour: "numeric", minute: "2-digit" })}.</div>}
            <div className="row" style={{ marginTop: 10 }}>
              <button className="btn small" onClick={() => setChanges(true)}>See every change</button>
            </div>
          </div>
          </Item>
          <Item more k="updates"><SelfTestCard /></Item>
          <Item more k="updates"><ChatCheckCard /></Item>
          <Item more k="updates"><ProjectCheckCard /></Item>
          <Item more k="updates"><PictureCheckCard /></Item>
          <Item more k="updates"><StoryTestCard /></Item>
          <Item more k="updates"><SelfCareCard /></Item>
          <Item k="updates"><SafeUpdatesCard /></Item>
          <Item more k="updates"><AutoTimeline /></Item>
          <Item k="updates"><ProblemCard /></Item>
          <Item k="updates">
          <div className="card">
            <h2>About</h2>
            <div className="muted">Burrow {sys?.version} · {sys?.gpu.available ? sys.gpu.name : "GPU not detected"} ·
              {sys ? ` ${fmtBytes(sys.disk.free)} free for models` : ""}</div>
            <div className="hint" style={{ marginTop: 6 }}>Burrow always keeps {((sys?.safety_mb ?? 1536) / 1024).toFixed(1)} GB of VRAM free for Windows so your PC stays responsive.</div>
          </div>
          </Item>
            </div>
            </Showing.Provider>
          </div>
        </div>
      </div>
      {changes && <ChangeList onClose={() => setChanges(false)} />}
    </>
  );
}

/** What to give WSL: three quarters of the PC's RAM (Docker gets half by default, so the PC has about twice what we see). */
function ramGb(seenMb: number): number {
  return Math.max(8, Math.round((seenMb * 2 * 0.75) / 1024));
}

/** One PowerShell line that sets memory= in %UserProfile%\.wslconfig (keeping a backup) and restarts WSL. */
function ramCommand(seenMb: number): string {
  const gb = ramGb(seenMb);
  return [
    `$f="$env:USERPROFILE\\.wslconfig"`,
    `if(Test-Path $f){Copy-Item $f "$f.burrow-backup" -Force;$t=Get-Content $f -Raw}else{$t=""}`,
    `if($t -match '(?m)^\\s*memory\\s*='){$t=$t -replace '(?m)^\\s*memory\\s*=.*$','memory=${gb}GB'}` +
      `elseif($t -match '(?m)^\\[wsl2\\]'){$t=$t -replace '(?m)^\\[wsl2\\][ \\t]*\\r?$',"[wsl2]\`r\`nmemory=${gb}GB"}` +
      `else{$t=$t+"\`r\`n[wsl2]\`r\`nmemory=${gb}GB\`r\`n"}`,
    `Set-Content $f $t -Encoding ascii`,
    `wsl --shutdown`,
    `"Done. Burrow can now use up to ${gb} GB of RAM."`,
  ].join("; ");
}

/** v1.0 Look and feel: the colour, solid or quiet glass, light or dark, and the font for buttons and menus. */
function LookCard({ onTheme }: { onTheme: (t: ThemeId) => void }) {
  const [theme, setT] = useState<ThemeId>(getTheme);
  const [look, setL] = useState<Look>(getLook);
  const [mode, setMode] = useState<UiMode>(getUiMode);
  const [font, setFont] = useState<UiFont>(getUiFont);
  const dark = document.documentElement.dataset.mode !== "light";
  return (
    <div className="card look-card">
      <h2>Look</h2>
      <div className="set-row">
        <div className="set-row-t"><b>Colour</b><small>{theme === "custom" ? "My own theme" : ACCENTS.find((a) => a.id === theme)?.name}</small></div>
        <div className="swatches" role="radiogroup" aria-label="Colour">
          {ACCENTS.map((a) => <button key={a.id} role="radio" aria-checked={theme === a.id} title={a.name} aria-label={a.name}
            className={"swatch" + (theme === a.id ? " on" : "")} style={{ background: dark ? a.dark : a.light }}
            onClick={() => { setTheme(a.id); setT(a.id); onTheme(a.id); }} />)}
        </div>
      </div>
      <div className="set-row">
        <div className="set-row-t"><b>Style</b><small>Glass gives the panels a soft frosted look. Solid is plainer and the clearest.</small></div>
        <div className="seg" role="radiogroup" aria-label="Style">
          {([["glass", "Glass"], ["solid", "Solid"]] as [Look, string][]).map(([id, name]) =>
            <button key={id} role="radio" aria-checked={look === id} className={look === id ? "on" : ""} onClick={() => { setLook(id); setL(id); }}>{name}</button>)}
        </div>
      </div>
      <div className="set-row">
        <div className="set-row-t"><b>Light or dark</b></div>
        <div className="seg" role="radiogroup" aria-label="Light or dark">
          {([["dark", "Dark"], ["light", "Light"], ["auto", "Match computer"]] as [UiMode, string][]).map(([id, name]) =>
            <button key={id} role="radio" aria-checked={mode === id} className={mode === id ? "on" : ""} onClick={() => { setUiMode(id); setMode(id); }}>{name}</button>)}
        </div>
      </div>
      <div className="set-row last">
        <div className="set-row-t"><b>Font for buttons and menus</b></div>
        <div className="seg" role="radiogroup" aria-label="Font">
          {([["lexend", "Easy to read (Lexend)"], ["inter", "Compact (Inter)"]] as [UiFont, string][]).map(([id, name]) =>
            <button key={id} role="radio" aria-checked={font === id} className={font === id ? "on" : ""} onClick={() => { setUiFont(id); setFont(id); }}>{name}</button>)}
        </div>
      </div>
    </div>
  );
}

/** v1.0: making your own colours lives under More. */
function CustomThemeCard({ theme, setTheme: pick }: { theme: ThemeId; setTheme: (t: ThemeId) => void }) {
  const c = getCustom();
  return (
    <div className="card">
      <h2>Make your own theme</h2>
      <p className="hint" style={{ marginTop: 0 }}>Pick your own background, text and accent colours. Burrow checks they're easy to read.</p>
      {c && <label className="toggle"><input type="checkbox" checked={theme === "custom"}
        onChange={(e) => pick(e.target.checked ? "custom" : "teal")} /> Use my theme</label>}
      <details className="tm-details" style={{ marginTop: 8 }}>
        <summary>{c ? "Change my theme" : "Make one"}</summary>
        <ThemeMaker onSaved={() => pick("custom")} />
      </details>
    </div>
  );
}

const LENGTHS: [string, number][] = [["Short", 1024], ["Normal", 4096], ["Long", 12288]];
/** v1.0 reply length as a plain choice instead of a number (the exact number is still under More → Chat defaults). */
function ReplyLengthCard({ value, set }: { value: number; set: (n: number) => void }) {
  const hit = LENGTHS.find(([, n]) => n === value);
  return (
    <div className="card">
      <h2>Reply length</h2>
      <div className="seg" role="radiogroup" aria-label="Reply length">
        {LENGTHS.map(([name, n]) => <button key={n} role="radio" aria-checked={value === n} className={value === n ? "on" : ""} onClick={() => set(n)}>{name}</button>)}
      </div>
      <p className="hint" style={{ marginBottom: 0 }}>How long the AI's answers can get before they stop (long answers carry on by themselves when
        Never cut off is on).{!hit && ` Now: your own length, ${value} words and word-pieces.`}</p>
    </div>
  );
}

/** v0.77.0 Capabilities, like Claude's settings: one switch for each thing the AI can do in chats. */
function CapabilitiesCard({ s, save, go }: { s: Settings; save: (p: Parameters<typeof api.saveSettings>[0]) => Promise<void>; go: (id: SectionId) => void }) {
  const [mem, setMem] = useState<boolean | null>(null);
  const [sound, setSound] = useState(getDoneSound);
  useEffect(() => { api.you().then((y) => setMem(y.memory_on)).catch(() => {}); }, []);
  const rows: { name: string; about: string; on: boolean; set: (v: boolean) => void; more?: SectionId }[] = [
    { name: "Pages and apps", about: "The AI can build web pages, small apps, diagrams and documents that open beside the chat.", on: s.artifacts, set: (v) => save({ artifacts: v }), more: "chat" },
    { name: "Pictures in chats", about: "The AI can draw pictures in new chats when a picture helps.", on: s.pictures, set: (v) => save({ pictures: v }), more: "pictures" },
    { name: "Web search by itself", about: "When a chat's web search is on Auto, the AI looks things up when it needs to. Every search is shown.", on: s.web_auto !== false, set: (v) => save({ web_auto: v }), more: "privacy" },
    { name: "Research weighs both sides", about: "When a Research question has more than one fair answer (should I, A or B, does it really work), Burrow searches each side and says which the better sources back.", on: s.both_sides !== false, set: (v) => save({ both_sides: v }), more: "privacy" },
    { name: "Memory about you", about: "The AI uses what you asked Burrow to remember about you, in every chat.", on: !!mem,
      set: async (v) => { setMem(v); try { setMem((await api.saveYou({ memory_on: v })).memory_on); } catch { setMem(!v); } }, more: "you" },
    { name: "Done sound", about: "A soft sound when a reply is done, so you can look away while it writes.", on: sound,
      set: (v) => { setDoneSound(v); setSound(v); if (v) playChime(); } },
  ];
  return (
    <div className="card caps-card">
      {rows.map((r) => <div key={r.name} className="cap-row">
        <div className="grow"><b>{r.name}</b><small>{r.about}{r.more && <> <button className="link-btn" onClick={() => go(r.more!)}>More settings</button></>}</small></div>
        <label className="switch"><input type="checkbox" role="switch" aria-label={r.name} checked={r.on} disabled={r.name === "Memory about you" && mem === null}
          onChange={(e) => r.set(e.target.checked)} /><span /></label>
      </div>)}
    </div>
  );
}
