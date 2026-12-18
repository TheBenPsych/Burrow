import { ReadingSide } from "./Learn";
import { ThinkBox } from "../components/ThinkSteps";
import { learnApi } from "../learning";
import { HandoffDialog } from "../components/Bridges";
import { PromptsDialog, fillComposer } from "../components/Prompts";
import { FlowCard } from "../components/FlowCard";
import { FirstRun } from "../components/FirstRun";
import { ChatOutline } from "../components/ChatOutline";
import { ThreadSide, ThreadsPanel } from "../components/ThreadsPanel";
import { threadsApi } from "../threads";
import { useSwapWhileTyping } from "../faster";
import { StylesDialog, useStyles } from "../components/Styles";
import { deleteChatsWithUndo, toast, watchReply } from "../components/Toast";
import { work } from "../work";
import { memo, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AboutYou, Attachment, Character, InstalledModel, ContextInfo, Conversation, FactsState, Message, Project, SystemInfo, VersionInfo, api, attachMedia, attachmentUrl, attachmentsOf, isMedia, mediaUrl, exportUrl, fmtBytes, req, streamChat } from "../api";
import type { PicClip } from "../components/ChatPicture";
import { Artifact, Version, collectVersions, parse } from "../artifacts";
import { ArtifactPanel } from "../components/ArtifactPanel";
import { Composer, SlashItem } from "../components/Composer";
import { FileCard, openSide } from "../components/Viewers";
import { CopyMenu, ErrorCard, FoldLong, draftKey, loadDraft, saveDraft } from "../components/ChatKit";
import { RememberDialog } from "../components/AboutYou";
import { replyDone } from "../components/Done";
import { ChatLooks } from "../components/ChatLooks";
import { StoryKeeperDialog } from "../components/StoryKeeper";
import { AudiobookDialog } from "../components/Audiobook";
import { ComicDialog } from "../components/ComicPages";
import { StoryMapDialog } from "../components/StoryMap";
import { NovelDialog } from "../components/VisualNovel";
import { PictureHandlers, ReplyBody } from "../components/ReplyBody";
import { ChatPicture, ChatPictures, PENDING } from "../pictures";
import { TutorialModal, seen } from "../tutorials";
import { ContextMeter } from "../components/ContextMeter";
import { DirectorBox, directorNote } from "../components/DirectorNote";
import { MicButton, SpeakButton } from "../components/VoiceButtons";
import { speak, speakLive, stopSpeaking, voiceApi, voiceStatus } from "../voice";
import { GroupPicker, NextSpeaker, groupIds } from "../components/GroupScene";
import { FirstTime } from "../tutorials";
import { ReadyNote } from "../components/ReadyNote";
import { IconBook, IconBulb, IconCheck, IconClip, IconHeart, IconWand, IconCode, IconCopy, IconDownload, IconEdit, IconFile, IconFolder, IconImage, IconNote, IconPlay, IconRefresh, IconSliders, IconTrash, IconUsers, IconX, Logo, IconStar, IconChevronDown, IconChevronRight, IconClapper, IconGlobe, IconChevronLeft, IconChat, IconGhost, IconSearch, IconMusic, IconSpeaker, IconThumbDown, IconPlus } from "../components/icons";
import { StoryMusicDialog } from "../components/StoryMusic";
import { TalkDialog } from "../components/Talk";
import { ConfirmDialog, Modal } from "../components/Modal";
import { Dropdown, MenuItem, MenuLine } from "../components/Menu";
import { RenameInput } from "../components/Sidebar";
import { Lettering } from "../components/Lettering";
import { Glyph, GlyphName, GlyphSvg } from "../components/glyphs";
import { Markdown } from "../components/Markdown";
import { ModelMenu, describe } from "../components/ModelMenu";
import { PlusMenu, Tri, triOf, withMode } from "../components/Plus";
import { ErrorNote } from "../components/CopyForClaude";
import { FolderSources } from "../components/FolderSources";
import { ActionCards, ArtCard, BuildCard, BuildRef, DesignCard, ReplyStats } from "../components/BuildCard";

type Step = { id: string; text: string; state: "active" | "done" | "error" };
type Live = { content: string; reasoning: string; steps: Step[]; thinkStart?: number; thinkEnd?: number;
  speaker?: { name: string; avatar: string } } | null;

/** A first message typed on the home screen or a project page, sent as soon as the new chat opens. */
export const pendingFirst = new Map<string, string>();
/** v0.23.0: chats started from home with Research on. */
export const pendingResearch = new Set<string>();
export const pendingBrowser = new Set<string>();
/** v0.51.2: files added on the home screen, sent with the first message of the new chat. */
export const pendingFiles = new Map<string, File[]>();
const ATTACH_ACCEPT = "image/*,.pdf,.docx,.xlsx,.pptx,.odt,.epub,.txt,.md,.csv,.tsv,.json,.html,.htm,.xml,.yaml,.yml,.log,.srt,.rtf,.py,.js,.ts,.java,.c,.cpp,.cs,.go,.rs,.lua,.sql,.css";
/** The Artifacts page asks the chat to open one artifact: { cid, id } in sessionStorage. */
export const OPEN_ART_KEY = "burrow.openArtifact";
/** v0.22.0: opened from search: scroll to the message that matched and light it up for a moment. */
export const JUMP_KEY = "burrow.jumpTo";

const PICTURES_NOTE = "Pictures is on: the AI can draw scenes right in the chat, by itself at big moments or whenever you " +
  "ask (\"show me…\", \"draw…\"). Pictures are made after the reply is written. Characters with a saved look keep their look.";

const THINK_NOTE = "Think first is on: the AI plans before it writes. Replies start slower (often 20 to 60 seconds) and the " +
  "thinking counts toward the reply length, so long stories may need Continue. Plots and logic stay more careful.";

const PROMPTS_ROW = (onClick: () => void) => ({ key: "prompts", icon: <IconBook />, label: "Prompt library",
  hint: "Messages you use often, ready to drop in", onClick });

const BROWSER_ROW = (on: boolean, onClick: () => void) => ({ key: "browser", icon: <IconGlobe />, label: "Browser", on, onClick,
  hint: on ? "On: the AI clicks through web pages for this message, in a locked browser" : "The AI clicks through web pages for you, in a locked browser" });

const RESEARCH_ROW = (on: boolean, onClick: () => void) => ({ key: "research", icon: <IconSearch />, label: "Research", on, onClick,
  hint: on ? "On: each message gets a full report with sources (a few minutes)" : "Many searches and pages, then a report with sources" });

/** v0.41.0: a reply with real code in it (a fenced block of a few lines) gets a "Build and check" button. */
function hasCode(text: string): boolean {
  let lines = 0;
  for (const m of (text || "").matchAll(/```[^\n]*\n([\s\S]*?)```/g)) lines += m[1].split("\n").length - 1;
  // v0.52.0: code written inside a code artifact counts too (not pages: those run in the preview)
  for (const m of (text || "").matchAll(/<artifact\b[^>]*type=["']?code[^>]*>([\s\S]*?)<\/artifact>/gi)) lines += m[1].split("\n").length - 1;
  return lines >= 6;
}

/** v0.52.0: a Minecraft mod (a test in the game makes sense). */
function isMod(text: string): boolean {
  return /fabric\.mod\.json|neoforge\.mods\.toml|mods\.toml|net\.fabricmc|net\.neoforged|net\.minecraft/.test(text || "");
}

/** v0.52.0: "build and check", "compile it", "build and test it" typed as a message: press the button instead. */
const BUILD_ASK = /^\s*(?:(?:please|can you|could you|now)\s+)*(?:build|compile)(?:\s+(?:it|this|the mod|that))?(?:\s+(?:and|then|&)\s+(check|test|run)(?:\s+(?:it|this|in minecraft|in game|in the game))*)?\s*(?:please)?[.!?]*\s*$/i;

// v0.74.0 a greeting that changes: picks one for the time of day, a new one each visit (Claude-style).
const GREETINGS: Record<string, string[]> = {
  night: ["Burning the midnight oil", "Up late", "Night owl mode", "Hello, night owl"],
  morning: ["Good morning", "Morning", "Coffee and Burrow", "Fresh start"],
  afternoon: ["Good afternoon", "Afternoon", "How's the day going", "Back at it"],
  evening: ["Good evening", "Evening", "Winding down", "Hello again"],
};
const WEEKDAY = ["Happy Sunday", "Happy Monday", "Happy Tuesday", "Happy Wednesday", "Happy Thursday", "Happy Friday", "Happy Saturday"];
function greeting(seed: number) {
  const now = new Date(), h = now.getHours();
  const list = [...GREETINGS[h < 5 ? "night" : h < 12 ? "morning" : h < 18 ? "afternoon" : "evening"], ...(h >= 5 ? [WEEKDAY[now.getDay()]] : [])];
  return list[seed % list.length];
}

// v0.80.0 the home screen's idea buttons are gone: just type, Burrow works out what you want.
/** v0.80.0 chat-first: "chat with Mira", "talk to Mira", "a story with Mira", "@Mira" starts a chat with that character. */
export function namedCharacter(text: string, chars: { id: string; name: string }[]): string | null {
  const t = text.toLowerCase();
  for (const c of [...chars].sort((a, b) => b.name.length - a.name.length)) {
    const n = c.name.trim().toLowerCase().replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    if (!n) continue;
    if (new RegExp(`(^|\\s)@${n}\\b|\\b(chat|talk|speak|roleplay|rp|story|play|hang out)\\s+(with|to|as)\\s+${n}\\b`).test(t)) return c.id;
  }
  return null;
}

/** Home screen: Claude-style blank chat, ready to type, with your name (v0.80.0: no idea buttons; a character only when asked). */
export function ChatHome({ sys, refreshSys, onConvsChanged, onOpen, go }: {
  sys: SystemInfo | null; refreshSys: () => void; onConvsChanged: () => void; onOpen: (id: string) => void;
  go: (page: string, id?: string) => void;
}) {
  const [seed] = useState(() => Math.floor(Math.random() * 1000));
  const [chars, setChars] = useState<Character[]>([]);
  const [pick, setPick] = useState<string | null>(null);
  const [group, setGroup] = useState<string[] | null>(null);  // null = one character; a list = group scene picks
  const [text, setText] = useState(() => loadDraft("home"));
  useEffect(() => { const t = setTimeout(() => saveDraft("home", text), 300); return () => clearTimeout(t); }, [text]);
  const [error, setError] = useState("");
  const [picInfo, setPicInfo] = useState<{ on: boolean; model: { id: string; name: string } | null } | null>(null);
  const [picsMode, setPicsMode] = useState<Tri>("auto");
  const [webMode, setWebMode] = useState<Tri>("auto");
  const [thinkMode, setThinkMode] = useState<Tri>("auto");
  const [showWho, setShowWho] = useState(false);  // v0.80.0 the character picker hides until asked for
  const [incog, setIncog] = useState(false);
  const [researchOn, setResearchOn] = useState(false);
  const [browserOn, setBrowserOn] = useState(false);
  const [styleId, setStyleId] = useState<string | null>(null);  // null = the default style
  const [stylesOpen, setStylesOpen] = useState(false);
  const [promptsOpen, setPromptsOpen] = useState(false);
  const [homeFiles, setHomeFiles] = useState<File[]>([]);
  const homePick = useRef<HTMLInputElement>(null);
  const styles = useStyles();
  const [name, setName] = useState("");
  const ready = sys?.llm.state === "ready" || sys?.llm.state === "loading" || !!sys?.chat_swapped_out || !!sys?.chat_autoload;
  useSwapWhileTyping(text, !!sys?.chat_swapped_out && sys?.llm.state !== "ready");
  useEffect(() => { api.characters().then(setChars).catch(() => {}); }, []);
  useEffect(() => { api.picturesStatus().then((p) => { setPicInfo(p); if (!p.on) setPicsMode("off"); }).catch(() => {}); }, []);
  useEffect(() => {
    api.you().then((y) => setName((y.personas.find((x) => x.id === y.persona_default) || y.personas[0])?.name || "")).catch(() => {});
  }, []);
  const chosen = chars.find((c) => c.id === pick);
  const groupNames = (group || []).map((id) => chars.find((c) => c.id === id)?.name).filter(Boolean).join(", ");

  const start = async () => {
    const t = text.trim() || (homeFiles.length ? "Have a look at this." : "");
    if (!t) return;
    if (!ready) { setError("Pick a chat model first (the button next to Send)."); return; }
    try {
      const crew = group && group.length >= 2 ? group : null;
      if (group && !crew) { setError("Pick at least two characters for a group scene."); return; }
      const who = pick || (!crew ? namedCharacter(t, chars) : null);  // v0.80.0 "chat with Mira" picks Mira by itself
      let c = await api.createConversation(crew ? crew[0] : who, null, incog);
      saveDraft("home", "");
      if (crew) c = await api.setGroup(c.id, crew);
      let settings: Record<string, unknown> = { ...c.settings };
      settings = withMode(settings, "web", webMode);
      settings = withMode(settings, "think", thinkMode);
      if (styleId) settings.style = styleId;
      if (picInfo?.model && (picsMode !== "auto" || !picInfo.on)) {
        settings.pictures = picsMode !== "off"; settings.pictures_auto = picsMode !== "on";
      }
      if (JSON.stringify(settings) !== JSON.stringify(c.settings)) c = { ...c, ...(await api.patchConversation(c.id, { settings })) };
      pendingFirst.set(c.id, t);
      if (homeFiles.length) { pendingFiles.set(c.id, homeFiles); setHomeFiles([]); }
      if (researchOn) pendingResearch.add(c.id);
      if (browserOn) pendingBrowser.add(c.id);
      if (!incog) onConvsChanged();
      onOpen(c.id);
    } catch (e) { setError((e as Error).message); }
  };

  const who = group ? (group.length ? `Group: ${groupNames}` : "Group: pick two or more") : chosen ? chosen.name : "Blank chat";
  return (
    <>
      <div className="topbar"><h1 />
        <button className={"icon-btn incog-btn" + (incog ? " on" : "")} aria-pressed={incog} onClick={() => setIncog(!incog)}
          title={incog ? "Leave incognito" : "Incognito chat: not saved, not in search, no memories"}><IconGhost /></button></div>
      {stylesOpen && <StylesDialog onClose={() => setStylesOpen(false)} />}
      {promptsOpen && <PromptsDialog onClose={() => setPromptsOpen(false)} onPick={(t) => fillComposer(t, setText)} />}
      <div className={"home" + (incog ? " incog" : "")}>
        <div className="home-inner">
          {incog
            ? <div className="home-hello incog-hello"><IconGhost className="ico" />You're incognito
              <small>This chat won't be saved, won't show up in search, and uses no memories. It's deleted when you leave it.</small></div>
            : <div className="home-hello"><span className="logo-slot"><Logo /></span>{greeting(seed)}{name ? `, ${name}` : ""}</div>}
          {!incog && <FirstRun onSetups={() => go("setups")} onReady={refreshSys} />}
          <input ref={homePick} type="file" multiple hidden accept={ATTACH_ACCEPT}
            onChange={(e) => { const f = [...(e.target.files || [])]; e.target.value = ""; if (f.length) setHomeFiles((x) => [...x, ...f].slice(0, 10)); }} />
          <Composer big value={text} onChange={setText} onSend={start} autoFocus main status={loadingNote(sys)}
            slash={[
              { key: "prompts", label: "Saved prompts", hint: "Pick one to fill the box", run: () => setPromptsOpen(true) },
              { key: "styles", label: "Reply styles", hint: "Change how replies sound", run: () => setStylesOpen(true) },
              { key: "files", label: "Add files or pictures", run: () => homePick.current?.click() },
              { key: "incognito", label: incog ? "Leave incognito" : "Incognito chat", hint: "Not saved, no memories", run: () => setIncog(!incog) },
              { key: "shortcuts", label: "Keyboard shortcuts", hint: "Ctrl /", run: () => window.dispatchEvent(new Event("burrow-shortcuts")) },
            ]}
            onFiles={(f) => setHomeFiles((x) => [...x, ...f].slice(0, 10))} canSend={homeFiles.length > 0}
            above={homeFiles.length > 0 && (
              <div className="att-row">
                {homeFiles.map((f, i) => (
                  <span key={i} className="att-chip" title={f.name}><IconFile className="ico" /><span className="att-name">{f.name}</span>
                    <button className="icon-btn" aria-label={`Remove ${f.name}`} onClick={() => setHomeFiles((x) => x.filter((_, j) => j !== i))}><IconX className="ico" /></button>
                  </span>
                ))}
              </div>
            )}
            right={<ModelMenu sys={sys} refresh={refreshSys} onGoModels={() => go("models")} think={thinkMode} onThink={(on) => setThinkMode(on ? "on" : "auto")} />}
            left={<>
              <PlusMenu add={{ onClick: () => homePick.current?.click(), hint: "Add files or pictures for the AI to look at" }}
                actions={[PROMPTS_ROW(() => setPromptsOpen(true)),
                  ...(chars.length ? [{ key: "who", icon: <IconUsers />, label: "Talk to a character", hint: "Or just say \"chat with Mira\"",
                    onClick: () => setShowWho(true) }] : [])]}
                modes={[
                  { key: "think", icon: <IconBulb />, label: "Think first", value: thinkMode, onChange: setThinkMode,
                    hint: "Plans before writing. Auto: only for harder questions.", chip: { on: "Think", off: "No thinking" } },
                  { key: "web", icon: <IconGlobe />, label: "Web search", value: webMode, onChange: setWebMode,
                    hint: "Every search shows up in the reply.", chip: { on: "Web", off: "No web" } },
                  { key: "pictures", icon: <IconImage />, label: "Pictures", value: picsMode, onChange: setPicsMode,
                    names: { auto: "Auto", on: "When asked", off: "Off" }, chip: { on: "Pictures when asked", off: "No pictures" },
                    hint: "Auto: drawn at big moments or when you ask.",
                    disabled: picInfo && !picInfo.model ? "No picture model yet. Ask in a chat for one, or open All tools → Models." : undefined },
                ]} after={[RESEARCH_ROW(researchOn, () => { setResearchOn(!researchOn); setBrowserOn(false); }),
                  BROWSER_ROW(browserOn, () => { setBrowserOn(!browserOn); setResearchOn(false); })]}
                style={styles ? { value: styleId || styles.default, styles: styles.styles, onChange: setStyleId, onManage: () => setStylesOpen(true) } : undefined} />
              {chars.length > 0 && (showWho || pick || group) && <Dropdown up className="who-dd" btnClass={"who-btn" + (pick || group ? " on" : "")} title="Who you're talking to"
                trigger={<>{chosen && !group ? <Glyph v={chosen.avatar} label={chosen.name} /> : group ? <IconUsers className="ico" /> : <GlyphSvg name="sparkles" />}
                  <span className="who-name">{who}</span><IconChevronDown className="ico" /></>}>
                {(close) => <div className="who-menu">
                  {!group && <button className={"mi" + (pick === null ? " picked" : "")} onClick={() => { setPick(null); close(); }}>
                    <span className="mi-ico"><GlyphSvg name="sparkles" /></span><span className="mi-txt">Blank chat<small>A helpful assistant</small></span></button>}
                  {chars.map((c) => {
                    const on = group ? group.includes(c.id) : pick === c.id;
                    return <button key={c.id} className={"mi" + (on ? " picked" : "")} title={c.description}
                      onClick={() => { if (group) setGroup(on ? group.filter((x) => x !== c.id) : [...group, c.id]); else { setPick(c.id); close(); } }}>
                      <span className="mi-ico">{group ? (on ? <IconCheck /> : <span className="box" />) : <Glyph v={c.avatar} label={c.name} />}</span>
                      <span className="mi-txt">{c.name}{c.description && <small className="one-line">{c.description}</small>}</span></button>;
                  })}
                  {chars.length >= 2 && <><MenuLine />
                    <button className={"mi" + (group ? " picked" : "")} onClick={() => setGroup(group ? null : (pick ? [pick] : []))}>
                      <span className="mi-ico"><IconUsers /></span><span className="mi-txt">{group ? "Back to one character" : "Group scene"}
                        <small>{group ? "" : "Several characters take turns, each in their own voice"}</small></span></button></>}
                </div>}
              </Dropdown>}
              <MicButton onText={(t) => setText((x) => (x ? x + " " : "") + t)} />
            </>}
            placeholder={!ready ? "Pick a chat model to start (next to Send)"
              : group ? (group.length >= 2 ? `Set the scene for ${groupNames}…` : "Pick two or more characters, then set the scene…")
              : chosen ? `Message ${chosen.name}…` : "How can I help today?"} />
          <ReadyNote sys={sys} center />
          {picInfo?.model && <FirstTime id="pictures" />}
          {!group && chosen?.greeting && <div className="hint center">{chosen.name} will open with: "{chosen.greeting}"</div>}
          {error && <ErrorNote style={{ marginTop: 16 }}>{error}</ErrorNote>}
        </div>
      </div>
    </>
  );
}

export function ChatPage({ convId, sys, refreshSys, onConvsChanged, go }: {
  convId: string; sys: SystemInfo | null; refreshSys: () => void;
  onConvsChanged: () => void; go: (page: string, id?: string) => void;
}) {
  const [conv, setConv] = useState<Conversation | null>(null);
  const styles = useStyles();
  const [stylesOpen, setStylesOpen] = useState(false);
  const [promptsOpen, setPromptsOpen] = useState(false);
  const [research, setResearch] = useState(() => pendingResearch.has(convId));
  const [browser, setBrowser] = useState(() => pendingBrowser.has(convId));
  const incog = !!conv?.settings?.incognito;
  // v0.22.0: an incognito chat is deleted when you leave it (and when Burrow restarts).
  const incogRef = useRef(false);
  incogRef.current = incog;
  useEffect(() => () => { if (incogRef.current) api.deleteConversation(convId).catch(() => {}); }, [convId]);
  useEffect(() => {
    if (!incog) return;
    const bye = () => navigator.sendBeacon?.(`/api/conversations/${convId}/delete`);
    window.addEventListener("pagehide", bye);
    return () => window.removeEventListener("pagehide", bye);
  }, [incog, convId]);
  const [chars, setChars] = useState<Character[]>([]);
  const [project, setProject] = useState<Project | null>(null);
  const [ctxInfo, setCtxInfo] = useState<ContextInfo | null>(null);
  const [text, setText] = useState(() => loadDraft(convId));  // v0.75.0 unsent text is kept per chat
  useEffect(() => { const t = setTimeout(() => saveDraft(convId, text), 300); return () => clearTimeout(t); }, [convId, text]);
  const [queued, setQueued] = useState("");  // v0.75.0 send while it's still replying
  const putBack = useRef<Message | null>(null);  // v0.75.0 Stop before any words: your message goes back in the box
  const [atts, setAtts] = useState<(Attachment & { uploading?: boolean })[]>([]);
  const attPick = useRef<HTMLInputElement>(null);
  const [lettering, setLettering] = useState<ChatPicture | null>(null);  // "Add words" open for this picture
  const [live, setLive] = useState<Live>(null);
  const [error, setError] = useState("");
  const [drawer, setDrawer] = useState(false);
  const [renaming, setRenaming] = useState(false);
  const [atBottom, setAtBottom] = useState(true);
  // Select text in a reply → "Ask about this" quotes it into the message box (like Claude).
  const [sel, setSel] = useState<{ text: string; x: number; y: number; mid: string } | null>(null);
  const onSelectEnd = () => setTimeout(() => {
    const s = window.getSelection();
    const t = s?.toString().trim() || "";
    const node = s?.anchorNode instanceof Element ? s.anchorNode : s?.anchorNode?.parentElement;
    if (!t || t.length < 2 || !s?.rangeCount || !node?.closest(".msg.assistant .md")) { setSel(null); return; }
    const r = s.getRangeAt(0).getBoundingClientRect();
    const mid = node.closest<HTMLElement>(".msg")?.dataset.mid || "";
    setSel({ text: t.slice(0, 2000), x: Math.min(Math.max(r.left + r.width / 2, 190), window.innerWidth - 190), y: r.top, mid });
  }, 0);
  // v0.60.0 highlight to act: Ask, Explain, Rewrite, Draw, Save to notes, Read aloud
  const selDone = () => { setSel(null); window.getSelection()?.removeAllRanges(); };
  const selQuote = (t: string) => t.split("\n").map((l) => "> " + l).join("\n");
  const selAct = async (what: "explain" | "rewrite" | "draw" | "save" | "read" | "thread") => {
    if (!sel || !conv) return;
    const t = sel.text, mid = sel.mid;
    selDone();
    if (what === "explain") sendText(`${selQuote(t)}\n\nExplain this part in simple words.`);
    else if (what === "rewrite") sendText(`${selQuote(t)}\n\nRewrite just this part so it reads better. Show only the new version.`);
    else if (what === "read") speak("sel-" + mid, t, conv.character_id || "");
    else if (what === "thread" && conv.project_id) {  // v0.61.0 new thread from anything
      const ask = window.prompt("What should the new thread do with this?", "Work on this:") ?? "";
      if (!ask.trim()) return;
      try { const th = await threadsApi.start(conv.project_id, `${ask.trim()}\n\n${selQuote(t)}`, "", `chat:${conv.id}:${mid}`);
        toast(`Started the thread "${th.title}"`); } catch (e) { setError((e as Error).message); }
    }
    else if (what === "save") {
      try { toast((await api.saveNote(conv.id, t)).message); } catch (e) { setError((e as Error).message); }
    } else if (what === "draw" && mid) {
      try { const p = await api.drawThis(conv.id, mid, "", undefined, t); setPics((x) => x && { ...x, items: [...x.items, p] }); refreshPics(); }
      catch (e) { setError((e as Error).message); }
    }
  };
  const askAbout = () => {
    if (!sel) return;
    const quote = sel.text.split("\n").map((l) => "> " + l).join("\n");
    setText((x) => `${quote}\n\n${x}`);
    setSel(null); window.getSelection()?.removeAllRanges();
    setTimeout(() => document.querySelector<HTMLTextAreaElement>(".composer-box textarea")?.focus(), 0);
  };
  const [exporting, setExporting] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const [contId, setContId] = useState<string | null>(null);
  const [thinkNote, setThinkNote] = useState(false);
  // v0.58.0: read aloud is a switch right in the chat (null = the reading voice isn't installed yet)
  const [readAloud, setReadAloud] = useState<boolean | null>(false);
  useEffect(() => { voiceStatus().then((v) => setReadAloud(v?.tts.installed ? !!v.auto_read : null)).catch(() => {}); }, []);
  const toggleReadAloud = async () => {
    if (readAloud === null) { go("settings", "chat"); return; }
    const on = !readAloud;
    setReadAloud(on);
    if (!on) stopSpeaking();
    try { await voiceApi.save({ auto_read: on }); await voiceStatus(true); } catch { setReadAloud(!on); }
  };
  const [directorOpen, setDirectorOpen] = useState(false);
  const [outline, setOutline] = useState(false);
  const [filesOpen, setFilesOpen] = useState(false);  // v0.76.0 files in this chat
  const [handoffOpen, setHandoffOpen] = useState(false);
  const [sideHidden, setSideHidden] = useState(false);  // v0.61.0 threads / checklist panel
  const [groupOpen, setGroupOpen] = useState(false);
  const [nextSpeaker, setNextSpeaker] = useState("");
  const [chapterBusy, setChapterBusy] = useState(false);
  const [factsOpen, setFactsOpen] = useState(false);
  const [factsLook, setFactsLook] = useState(false);  // v0.85.1 opened from "Review": look for new facts right away
  const [keeperOpen, setKeeperOpen] = useState(false);
  const [mapOpen, setMapOpen] = useState(false);
  const [musicOpen, setMusicOpen] = useState(false);
  const [talking, setTalking] = useState<{ pic: ChatPicture; imageId: string } | null>(null);
  const [novelOpen, setNovelOpen] = useState(false);
  const [audioOpen, setAudioOpen] = useState(false);
  const [comicOpen, setComicOpen] = useState(false);
  const [rememberOpen, setRememberOpen] = useState(false);
  const [you, setYou] = useState<AboutYou | null>(null);
  const [lineBusy, setLineBusy] = useState(false);
  useEffect(() => { api.you().then(setYou).catch(() => {}); }, [convId]);
  const [factsLater, setFactsLater] = useState(false);
  const [words, setWords] = useState(0);
  const [art, setArt] = useState<{ id: string; index: number | null } | null>(null);
  const [tut, setTut] = useState(false);
  const [pics, setPics] = useState<ChatPictures | null>(null);
  const [picNote, setPicNote] = useState(false);
  const artClosed = useRef(false);
  const autoKey = useRef("");  // closed by hand during this reply: don't pop it open again
  const abortRef = useRef<(() => void) | undefined>(undefined);
  const scroller = useRef<HTMLDivElement>(null);
  const stick = useRef(true);
  const [, tick] = useState(0);
  // A chat model that was put away to make room for pictures counts as ready: Burrow swaps it back in.
  const ready = sys?.llm.state === "ready" || sys?.llm.state === "loading" || !!sys?.chat_swapped_out || !!sys?.chat_autoload;
  useSwapWhileTyping(text, !!sys?.chat_swapped_out && sys?.llm.state !== "ready");

  useEffect(() => { api.characters().then(setChars).catch(() => {}); }, []);
  const refreshCtx = useCallback(() => {
    api.context(convId).then(setCtxInfo).catch(() => {});
    api.stats(convId).then((s) => setWords(s.words_story)).catch(() => {});
  }, [convId]);
  useEffect(() => {
    setError(""); setLive(null); setDrawer(false); setEditing(null); setThinkNote(false); setCtxInfo(null);
    setFactsOpen(false); setFactsLater(false); setWords(0); setArt(null);
    // Opened from the Artifacts page: show that artifact in the side panel.
    try {
      const want = JSON.parse(sessionStorage.getItem(OPEN_ART_KEY) || "null");
      if (want?.cid === convId) { sessionStorage.removeItem(OPEN_ART_KEY); setArt({ id: want.id, index: null }); }
    } catch { /* nothing to open */ }
    let jump: string | null = null;
    try {
      const want = JSON.parse(sessionStorage.getItem(JUMP_KEY) || "null");
      if (want?.cid === convId && want.mid) { sessionStorage.removeItem(JUMP_KEY); jump = want.mid; }
    } catch { /* nothing to find */ }
    api.conversation(convId).then((c) => {
      setConv(c);
      if (jump) setTimeout(() => {
        const el = document.querySelector<HTMLElement>(`.msg[data-mid="${CSS.escape(jump!)}"]`);
        if (!el) return;
        el.scrollIntoView({ block: "center" });
        el.classList.add("found");
        setTimeout(() => el.classList.remove("found"), 2600);
      }, 350);
    }).catch((e) => setError(e.message));
    refreshCtx();
    setPics(null); setPicNote(false);
    api.chatPictures(convId).then(setPics).catch(() => {});
  }, [convId, refreshCtx]);
  const [clips, setClips] = useState<Record<string, PicClip>>({});
  const refreshClips = useCallback(() => {
    req<Record<string, PicClip>>("GET", `/api/conversations/${convId}/clips`).then(setClips).catch(() => {});
  }, [convId]);
  const refreshPics = useCallback(() => { api.chatPictures(convId).then(setPics).catch(() => {}); refreshClips(); }, [convId, refreshClips]);
  const clipsMoving = Object.values(clips).some((c) => c.state === "running");
  useEffect(() => {  // v0.40.0: follow pictures that are being made to move
    if (!clipsMoving) return;
    const t = setInterval(refreshClips, 3000);
    return () => clearInterval(t);
  }, [clipsMoving, refreshClips]);
  // While pictures are being drawn, follow their progress.
  const picsPending = !!pics?.items.some((p) => PENDING.includes(p.state));
  useEffect(() => {
    if (!picsPending) return;
    const t = setInterval(refreshPics, 1500);
    return () => clearInterval(t);
  }, [picsPending, refreshPics]);
  // v0.83.0 when a picture or clip finishes, a "tried again" or "didn't work" line may have been added under the reply
  const wasBusy = useRef(false);
  useEffect(() => {
    const busy = picsPending || clipsMoving;
    if (wasBusy.current && !busy && convId) {
      const t = window.setTimeout(() => api.conversation(convId).then((c) => setConv((x) => x && x.id === c.id ? { ...x, settings: c.settings } : x)).catch(() => {}), 1200);
      wasBusy.current = busy;
      return () => window.clearTimeout(t);
    }
    wasBusy.current = busy;
  }, [picsPending, clipsMoving, convId]);
  useEffect(() => { refreshCtx(); }, [sys?.llm.ctx, sys?.llm.state, refreshCtx]);
  useEffect(() => {
    if (conv?.project_id) api.project(conv.project_id).then(setProject).catch(() => setProject(null));
    else setProject(null);
  }, [conv?.project_id]);

  // v0.77.0 a project remembers the model its chats used last
  useEffect(() => {
    const mid = sys?.llm.state === "ready" ? sys.llm.model_id : "";
    if (project && mid && project.defaults?.model_id !== mid && !conv?.settings?.incognito) {
      api.patchProject(project.id, { defaults: { model_id: mid } }).then((p) => setProject((x) => x && x.id === p.id ? { ...x, defaults: p.defaults } : x)).catch(() => {});
    }
  }, [sys?.llm.model_id, sys?.llm.state, project?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const restored = useRef(false);
  useEffect(() => {
    const el = scroller.current;
    if (el && !restored.current && conv?.messages?.length) {  // v0.77.0 back where you left off in this chat
      restored.current = true;
      const y = readScroll(conv.id);
      if (y != null && y < el.scrollHeight - el.clientHeight - 80) { stick.current = false; el.scrollTop = y; setAtBottom(false); return; }
    }
    if (el && stick.current) el.scrollTop = el.scrollHeight;
  }, [conv?.messages, live]); // eslint-disable-line react-hooks/exhaustive-deps

  // A reply that is still being written although this page isn't following it (the page was reloaded, or the
  // connection dropped): show that, and pick the reply up when it's done.
  const orphan = !!conv?.busy && live === null;
  useEffect(() => {
    if (!orphan) return;
    const t = setInterval(() => {
      api.conversation(convId).then((c) => { setConv(c); if (!c.busy) { refreshCtx(); refreshPics(); onConvsChanged(); refreshSys(); } }).catch(() => {});
    }, 2000);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orphan, convId]);
  // v0.29.0: leaving while it's still writing: the reply carries on, and a note says when it's ready.
  const leaving = useRef({ live: false, title: "", incog: false });
  leaving.current = { live: live !== null, title: conv?.title || "", incog: !!conv?.settings?.incognito };
  useEffect(() => () => {
    if (leaving.current.live && !leaving.current.incog) { abortRef.current?.(); watchReply(convId, leaving.current.title); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [convId]);
  const stopReply = () => {
    const ms = conv?.messages || [];
    const lastM = ms[ms.length - 1];
    putBack.current = live && !contId && !live.content && lastM?.role === "user" && !text.trim() ? lastM : null;
    api.stopChat(convId).catch(() => {}).finally(() => abortRef.current?.());
  };

  // While thinking, update the "Thinking… 12s" counter.
  useEffect(() => {
    if (!live?.thinkStart || live.thinkEnd) return;
    const t = setInterval(() => tick((n) => n + 1), 1000);
    return () => clearInterval(t);
  }, [live?.thinkStart, live?.thinkEnd]);

  const character = chars.find((c) => c.id === conv?.character_id);
  const members = groupIds(conv).map((id) => chars.find((c) => c.id === id)).filter((c): c is Character => !!c);
  const speakerOf = (m: Message) => (m.speaker ? chars.find((c) => c.id === m.speaker) : undefined) ?? character;
  const liveWho = live?.speaker ?? character;
  const streaming = live !== null;

  const addFiles = async (files: File[]) => {
    if (!conv) return;
    setError("");
    for (const f of files.slice(0, 10)) {
      if (f.size > 25 * 1024 * 1024 && !isMedia(f)) { setError(`${f.name} is ${fmtBytes(f.size)}. Files up to 25 MB can be attached.`); continue; }
      const tmp = "up-" + Math.random().toString(36).slice(2);
      setAtts((a) => [...a, { id: tmp, kind: f.type.startsWith("image/") ? "image" : "file", name: f.name, bytes: f.size, uploading: true }]);
      try {
        if (isMedia(f)) {  // v0.97.0 Burrow watches and listens to it while you type
          const att = await attachMedia(conv.id, f);
          setAtts((a) => a.map((x) => (x.id === tmp ? att : x)));
          continue;
        }
        const data = await new Promise<string>((ok, bad) => {
          const r = new FileReader(); r.onload = () => ok(String(r.result)); r.onerror = () => bad(new Error("Couldn't read that file")); r.readAsDataURL(f);
        });
        const att = await api.attach(conv.id, f.name, data, f.type);
        setAtts((a) => a.map((x) => (x.id === tmp ? att : x)));
      } catch (e) {
        setAtts((a) => a.filter((x) => x.id !== tmp));
        setError((e as Error).message);
      }
    }
  };

  const run = (body: { content?: string; regenerate?: boolean; cont?: boolean; speaker?: string | null; nudge?: boolean; attachments?: string[]; research?: boolean; browser?: boolean; retry?: string; feedback?: string }, continuing?: string, c = conv) => {
    if (!c) return;
    setContId(continuing ?? null);
    setError("");
    stick.current = true;
    setLive({ content: "", reasoning: "", steps: [] });
    artClosed.current = false;
    autoKey.current = "";
    // v0.58.0 read aloud starts at once (only with "Read replies aloud" on): each finished sentence is spoken while
    // the rest is still being written.
    let soFar = "";
    let reader: ReturnType<typeof speakLive> | null = null;
    voiceStatus().then((vs) => {
      if (vs?.auto_read && vs.tts.installed) {
        reader = speakLive(`live-${c.id}`, c.character_id || "");
        if (soFar) reader.push(soFar);
      }
    }).catch(() => {});
    const s = streamChat(c.id, body, (ev) => {
      if (ev.type === "speaker") setLive((l) => l && { ...l, speaker: { name: ev.name, avatar: ev.avatar } });
      else if (ev.type === "user") setConv((x) => x && ((x.messages || []).some((m) => m.id === ev.message.id) ? x  // v0.83.6: the same message sent again
        : { ...x, messages: [...(x.messages || []), ev.message] }));
      else if (ev.type === "content") {
        soFar += ev.text;
        reader?.push(soFar);
        setLive((l) => l && { ...l, content: l.content + ev.text, thinkEnd: l.thinkStart && !l.thinkEnd ? Date.now() : l.thinkEnd });
      }
      else if (ev.type === "replace") setLive((l) => l && { ...l, content: ev.text }); // v0.41.0: the self-checked code
      else if (ev.type === "reasoning") setLive((l) => l && { ...l, reasoning: l.reasoning + ev.text, thinkStart: l.thinkStart ?? Date.now() });
      else if (ev.type === "step") setLive((l) => l && { ...l, steps: [...l.steps.filter((x) => x.id !== ev.id), { id: ev.id, text: ev.text, state: ev.state }],
        // Burrow cut the thinking short: stop the "Thinking… Ns" timer there.
        thinkEnd: ev.id === "thinklong" && l.thinkStart && !l.thinkEnd ? Date.now() : l.thinkEnd });
      else if (ev.type === "pictures") refreshPics();
      else if (ev.type === "error") setError(ev.detail);
    });
    abortRef.current = s.abort;
    s.done.finally(async () => {
      abortRef.current = undefined;
      let firstTitle = "";
      const back = putBack.current;
      putBack.current = null;
      if (back) {  // stopped before it wrote anything: take the message back out and put it in the box
        try { await api.deleteFrom(c.id, back.id); setText(back.content); } catch { /* keep it in the chat */ }
      }
      try {
        const fresh = await api.conversation(c.id);
        setConv(fresh);
        if ((fresh.messages || []).filter((x) => x.role === "user").length === 1) firstTitle = fresh.title;
        const vs = await voiceStatus();
        const last = [...(fresh.messages || [])].reverse().find((x) => x.role === "assistant");
        if (reader) {
          const r = reader as ReturnType<typeof speakLive>;
          if (last) r.retarget(last.id);
          r.end(soFar);
          reader = null;
        } else if (vs?.auto_read && vs.tts.installed && last && last.content) speak(last.id, last.content, last.speaker || fresh.character_id || "");
      } catch { /* ignore */ }
      (reader as ReturnType<typeof speakLive> | null)?.end(soFar);
      if (!back) replyDone(c.id);  // v0.77.0 soft done sound (if it's on)
      setLive(null);
      setContId(null);
      refreshCtx();
      refreshPics();
      onConvsChanged();
      refreshSys();
      // v0.27.0: a better title is written just after the first reply; pick it up when it's ready.
      if (firstTitle) setTimeout(() => {
        api.conversation(c.id).then((x) => { if (x.title !== firstTitle) { setConv((p) => p && p.id === x.id ? { ...p, title: x.title } : p); onConvsChanged(); } }).catch(() => {});
      }, 6000);
    });
  };

  // Send the first message typed on the home screen / project page.
  useEffect(() => {
    if (!conv || conv.id !== convId) return;
    const first = pendingFirst.get(conv.id);
    if (!first) return;
    pendingFirst.delete(conv.id);
    const files = pendingFiles.get(conv.id) || [];
    pendingFiles.delete(conv.id);
    const research = pendingResearch.delete(conv.id) || undefined, browserNow = pendingBrowser.delete(conv.id) || undefined;
    (async () => {  // v0.51.2: files added on the home screen go with the first message
      const ids: string[] = [];
      for (const f of files) {
        try {
          if (isMedia(f)) { ids.push((await attachMedia(conv.id, f)).id); continue; }
          const data = await new Promise<string>((ok, bad) => {
            const r = new FileReader(); r.onload = () => ok(String(r.result)); r.onerror = () => bad(new Error("Couldn't read that file")); r.readAsDataURL(f);
          });
          ids.push((await api.attach(conv.id, f.name, data, f.type)).id);
        } catch (e) { setError((e as Error).message); }
      }
      run({ content: first, research, browser: browserNow, attachments: ids.length ? ids : undefined }, undefined, conv);
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [conv?.id, convId]);

  const writeMyLine = async () => {
    if (!conv || lineBusy || streaming) return;
    if (!ready) { setError("Pick a chat model first (the button next to Send)."); return; }
    setLineBusy(true); setError("");
    try { const r = await api.writeMyLine(conv.id, text.trim()); setText(r.text); }
    catch (e) { setError((e as Error).message); } finally { setLineBusy(false); }
  };
  // v0.45.1: the server says (assistant projects, and project chats Burrow decided aren't stories, are not)
  const storyChat = conv?.story ?? !!(conv?.character_id || conv?.project_id || groupIds(conv).length);
  // v0.39.1: story buttons (Keep going, Plot twist…) stay away after a code or mod request
  const lastAsk = [...(conv?.messages || [])].reverse().find((m) => m.role === "user")?.content || "";
  const lastReply = [...(conv?.messages || [])].reverse().find((m) => m.role === "assistant")?.content || "";
  const techAsk = /\b(minecraft|fabric|neoforge|modding|gradle|java|python|javascript|typescript|html|css|svg|json|sql|coding|source code|loot table|item model|check online|search the web|three\.?js|webgl|web ?page|website|web app|3d|interactive)\b/i.test(lastAsk)
    || /<artifact\b|```/.test(lastReply);
  const quickShown = you && you.quick_replies.length > 0 && !(techAsk && you.quick_on === "stories")
    && (you.quick_on === "all" || (you.quick_on === "stories" && storyChat));

  const send = () => {
    const t = text.trim();
    const lastA = [...(conv?.messages || [])].reverse().find((m) => m.role === "assistant");
    if (lastA && BUILD_ASK.test(t) && hasCode(lastA.content) && !streaming) {  // v0.52.0: do it, don't rewrite the code
      const m = BUILD_ASK.exec(t);
      setText("");
      buildInCode(lastA, true, !!m?.[1] && /test|run/i.test(m[1]) && isMod(lastA.content) && canTest);
      return;
    }
    const ready_atts = atts.filter((a) => !a.uploading);
    if (t && (streaming || conv?.busy) && !ready_atts.length && !queued) { setQueued(t); setText(""); return; }  // sent when this reply ends
    if ((!t && !ready_atts.length) || streaming || !conv || conv.busy) return;
    if (atts.some((a) => a.uploading)) { setError("Wait a moment: a file is still being added."); return; }
    if (!ready) { setError("Pick a chat model first (the button next to Send)."); return; }
    setText(""); saveDraft(convId, "");
    setAtts([]);
    run({ content: t, speaker: nextSpeaker || null, attachments: ready_atts.map((a) => a.id), research: research || undefined, browser: browser || undefined });
  };

  useEffect(() => {  // v0.75.0 the queued message goes as soon as the reply ends
    if (!queued || streaming || orphan || !conv || conv.busy || !ready) return;
    const t = queued;
    setQueued("");
    run({ content: t, speaker: nextSpeaker || null });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [queued, streaming, orphan, conv?.busy, ready]);

  const sendText = useCallback((t: string) => {
    if (streaming || !conv) return;
    if (!ready) { setError("Pick a chat model first (the button next to Send)."); return; }
    run({ content: t, speaker: nextSpeaker || null });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [streaming, conv, ready, nextSpeaker]);

  // ---------- artifacts: every version in this chat, the open panel, popping it open while the AI writes ----------
  const allMsgs = conv?.messages;
  const versions = useMemo(() => {
    const base = allMsgs || [];
    const msgs2 = contId && live ? base.map((m) => (m.id === contId ? { ...m, content: m.content + live.content } : m)) : base;
    return collectVersions(msgs2, live && !contId ? { id: "live", content: live.content } : null);
  }, [allMsgs, live?.content, contId]);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!live?.content || artClosed.current) return;
    const text = contId ? ((allMsgs || []).find((m) => m.id === contId)?.content ?? "") + live.content : live.content;
    const arts = parse(text).artifacts;
    const last = arts[arts.length - 1];
    if (!last) return;
    const key = `${arts.length}:${last.id}`;  // a new artifact (or a new version) started: show it
    if (key !== autoKey.current) { autoKey.current = key; setArt({ id: last.id, index: null }); }
  }, [live?.content]);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!streaming && art && !seen("artifacts")) setTut(true);  // the guide pops up the first time
  }, [streaming]);  // eslint-disable-line react-hooks/exhaustive-deps
  const mine = (msgId: string, a: Artifact, occ: number): [Version[], number] => {
    const list = versions.get(a.id) ?? [];
    const v = list.filter((x) => x.msgId === msgId)[occ];
    return [list, v ? list.indexOf(v) : list.length - 1];
  };
  const versionOf = (msgId: string) => (a: Artifact, occ: number) => {
    const [list, i] = mine(msgId, a, occ);
    return { n: i + 1, total: list.length };
  };
  const openArt = (msgId: string) => (a: Artifact, occ: number) => {
    const [list, i] = mine(msgId, a, occ);
    setArt({ id: a.id, index: i >= list.length - 1 ? null : i });
  };
  const artList = art ? versions.get(art.id) : undefined;
  // v0.37.1: each message only redraws when its own things change, not on every word of a reply being written
  const rowProps = useRef(new Map<string, MessageViewProps>());
  const verEpoch = `${versions.size}:${[...versions.values()].reduce((n, l) => n + l.length, 0)}`;

  const regenerate = async (retry?: string, feedback?: string, remember?: boolean) => {
    if (!ready || streaming) return;
    let c = conv;
    if (c && feedback && remember) {  // v0.77.0 thumbs down teaches: kept for the rest of this chat
      const lessons = [...((c.settings.lessons as string[] | undefined) || []), feedback].slice(-5);
      try { c = { ...c, ...(await api.patchConversation(c.id, { settings: { ...c.settings, lessons } })), messages: c.messages }; setConv(c); } catch { /* still retry */ }
    }
    run({ regenerate: true, speaker: nextSpeaker || null, retry, feedback }, undefined, c);
  };
  // v0.75.0 continue in a new chat: a fresh chat that starts with a short summary of this one
  const [contBusy, setContBusy] = useState(false);
  const continueNew = async () => {
    if (!conv || contBusy) return;
    setContBusy(true); setError("");
    try { const r = await req<{ conversation: Conversation }>("POST", `/api/conversations/${conv.id}/continue-new`, {}); onConvsChanged(); go("chat", r.conversation.id); }
    catch (e) { setError((e as Error).message); } finally { setContBusy(false); }
  };
  // v0.77.0 a new chat from inside a project
  const newInProject = async () => {
    if (!conv?.project_id) return;
    try { const c = await api.createConversation(null, conv.project_id); onConvsChanged(); go("chat", c.id); } catch (e) { setError((e as Error).message); }
  };
  // Retry with another model: load it (Burrow swaps models safely), then write the reply again.
  const retryWith = async (modelId: string) => {
    if (streaming) return;
    setError("");
    try { await api.load(modelId, sys?.llm.ctx || 8192); refreshSys(); run({ regenerate: true, speaker: nextSpeaker || null }); }
    catch (e) { setError((e as Error).message); refreshSys(); }
  };
  // Group scenes: let a character speak without you writing anything.
  const letSpeak = () => { if (ready && !streaming && conv) run({ nudge: true, speaker: nextSpeaker || null }); };
  const [longHidden, setLongHidden] = useState(() => { try { return sessionStorage.getItem("burrow.longNote." + convId) === "1"; } catch { return false; } });
  const nextChapter = async () => {
    if (!conv || chapterBusy) return;
    setChapterBusy(true); setError("");
    try {
      const r = await api.nextChapter(conv.id);
      onConvsChanged();
      go("chat", r.conversation.id);
    } catch (e) { setError((e as Error).message); } finally { setChapterBusy(false); }
  };
  const keepGoing = (m: Message) => {
    if (streaming) return;
    if (!ready) { setError("Pick a chat model first (the button next to Send)."); return; }
    run({ cont: true }, m.id);
  };

  const resendEdited = async (m: Message, content: string) => {
    if (!conv) return;
    setEditing(null);
    const r = await api.branchFrom(conv.id, m.id);  // the old version stays, flip back with the arrows
    setConv({ ...conv, ...r });
    if (ready) run({ content }); else setError("Pick a chat model first (the button next to Send).");
  };

  const saveAssistantEdit = async (m: Message, content: string) => {
    if (!conv) return;
    setEditing(null);
    const r = await api.editMessage(conv.id, m.id, content);
    setConv({ ...conv, messages: r.messages });
    refreshCtx();
  };

  const deleteFrom = async (m: Message) => {
    if (!conv) return;
    const r = await api.deleteFrom(conv.id, m.id);
    setConv({ ...conv, ...r });
    refreshCtx();
  };

  // v0.59.0 rewind to here: everything after this message is put aside (Undo brings it back)
  const rewindTo = async (m: Message) => {
    if (!conv) return;
    try {
      const r = await req<{ messages: Message[]; versions: Conversation["versions"]; undo: string }>("POST", `/api/conversations/${conv.id}/messages/${m.id}/rewind`, {});
      setConv({ ...conv, messages: r.messages, versions: r.versions });
      refreshCtx();
      if (r.undo) toast("Rewound. The chat carries on from here.", { undo: () => switchTo(r.undo) });
    } catch (e) { setError((e as Error).message); }
  };

  const switchTo = async (vid: string) => {
    if (!conv || streaming) return;
    try { const r = await api.switchVersion(conv.id, vid); setConv({ ...conv, ...r }); refreshCtx(); onConvsChanged(); }
    catch (e) { setError((e as Error).message); }
  };

  const togglePin = async () => {
    if (!conv) return;
    const c = await api.patchConversation(conv.id, { pinned: !conv.pinned });
    setConv({ ...conv, pinned: c.pinned }); onConvsChanged();
  };

  const [building, setBuilding] = useState(false);
  const buildInCode = async (m: Message, build = false, test = false) => {
    if (!conv) return;
    setBuilding(true);
    try {
      const r = await api.codeFromChat(conv.id, m.id, build, test);
      if (!build) { go("code", r.project.id); return; }
      // v0.52.0: the build stays in the chat: its card shows up under the reply
      const builds = { ...((conv.settings.builds as Record<string, BuildRef>) || {}), [m.id]: { task: r.task, project: r.project.id, test } };
      setConv((c) => c && { ...c, settings: { ...c.settings, builds } });
    }
    catch (e) { setError((e as Error).message); }
    finally { setBuilding(false); }
  };
  const [canTest, setCanTest] = useState(false);
  useEffect(() => { api.codeSettings().then((s) => setCanTest(!!s.test_in_game)).catch(() => {}); }, []);


  const picturesOn = !!pics?.on && !!pics.model;
  const setMode = async (key: "think" | "web", t: Tri) => {
    if (!conv) return;
    const c = await api.patchConversation(conv.id, { settings: withMode(conv.settings, key, t) });
    setConv({ ...conv, ...c, messages: conv.messages });
    if (key === "think") setThinkNote(t === "on");
    refreshCtx();
  };
  const setStyle = async (id: string) => {
    if (!conv) return;
    const settings = { ...conv.settings, style: id };
    const c = await api.patchConversation(conv.id, { settings });
    setConv({ ...conv, ...c, messages: conv.messages });
  };
  const setPicturesMode = async (t: Tri) => {
    if (!conv || !pics) return;
    const settings = { ...conv.settings, pictures: t !== "off", pictures_auto: t !== "on" };
    const c = await api.patchConversation(conv.id, { settings });
    setConv({ ...conv, ...c, messages: conv.messages });
    setPics({ ...pics, on: t !== "off", own: t !== "on" });
    refreshPics(); refreshCtx();
  };
  // Pictures are on in this chat: start the image engine quietly now, so the first picture doesn't wait for it.
  // The server only does it when there's room next to the chat model, and never swaps anything.
  useEffect(() => {
    if (!picturesOn) return;
    const t = setTimeout(() => { api.prepareImages().catch(() => {}); }, 1500);
    return () => clearTimeout(t);
  }, [picturesOn, convId]);
  const setPicturesOn = async (on: boolean) => {
    if (!conv || !pics) return;
    const c = await api.patchConversation(conv.id, { settings: { ...conv.settings, pictures: on } });
    setConv({ ...conv, ...c, messages: conv.messages });
    setPics({ ...pics, on });
    setPicNote(on);
    refreshCtx();
  };
  const pickPictureModel = async (id: string) => {
    if (!conv) return;
    const c = await api.patchConversation(conv.id, { settings: { ...conv.settings, picture_model: id || undefined } });
    setConv({ ...conv, ...c, messages: conv.messages });
    refreshPics();
  };
  const setPicturesOwn = async (own: boolean) => {
    if (!conv) return;
    const c = await api.patchConversation(conv.id, { settings: { ...conv.settings, pictures_auto: own } });
    setConv({ ...conv, ...c, messages: conv.messages });
    refreshPics(); refreshCtx();
  };
  const saveLooks = async (looks: Record<string, string>) => {
    if (!conv) return;
    const c = await api.patchConversation(conv.id, { settings: { ...conv.settings, picture_looks: looks } });
    setConv({ ...conv, ...c, messages: conv.messages });
    refreshPics();
  };
  const drawThis = async (m: Message, index?: number) => {
    if (!conv) return;
    setError("");
    try {
      const p = await api.drawThis(conv.id, m.id, "", index);
      setPics((x) => x && { ...x, items: [...x.items, p] });
      refreshPics();
    } catch (e) { setError((e as Error).message); }
  };
  const picHandlers: PictureHandlers = {
    story: storyChat,
    onRedo: async (p: ChatPicture, opts?: { batch?: number; layout?: string; swap?: boolean }) => {
      try { await api.redoPicture(p.id, opts); } catch (e) { setError((e as Error).message); } refreshPics();
    },
    onChoose: async (p: ChatPicture, imageId: string) => {
      try { await api.choosePicture(p.id, imageId); } catch (e) { setError((e as Error).message); } refreshPics();
    },
    onCancel: async (p: ChatPicture) => { await api.cancelPicture(p.id).catch(() => {}); refreshPics(); },
    onLetter: (p: ChatPicture) => setLettering(p),
    onTalk: (p: ChatPicture, imageId: string) => setTalking({ pic: p, imageId }),
    clips,
    onAnimate: async (p: ChatPicture) => {
      try { const c = await req<PicClip>("POST", `/api/pictures/${p.id}/animate`, {}); setClips((cs) => ({ ...cs, [p.id]: c })); }
      catch (e) { setError((e as Error).message); }
    },
    onStill: async (p: ChatPicture) => { await req("DELETE", `/api/pictures/${p.id}/clip`).catch(() => {}); refreshClips(); },
    onGoImages: () => go("models", "get-image"),
  };


  const chatSlash: SlashItem[] = [
    { key: "new", label: "New chat", hint: "Ctrl Shift O", run: () => go("chat") },
    { key: "continue", label: "Continue in a new chat", hint: "Starts fresh with a short summary", run: continueNew },
    { key: "prompts", label: "Saved prompts", hint: "Pick one to fill the box", run: () => setPromptsOpen(true) },
    { key: "styles", label: "Reply styles", hint: "Change how replies sound", run: () => setStylesOpen(true) },
    { key: "files", label: "Add files or pictures", run: () => attPick.current?.click() },
    { key: "research", label: research ? "Research off" : "Research", hint: "Many searches, then a report", run: () => { setResearch(!research); setBrowser(false); } },
    { key: "retry", label: "Try again", hint: "A new version of the last reply", run: () => regenerate() },
    { key: "shorter", label: "Shorter", hint: "Write the last reply shorter", run: () => regenerate("shorter") },
    { key: "longer", label: "Longer", hint: "Write the last reply longer", run: () => regenerate("longer") },
    { key: "outline", label: "Chat outline", hint: "Jump around a long chat", run: () => setOutline(true) },
    { key: "shortcuts", label: "Keyboard shortcuts", hint: "Ctrl /", run: () => window.dispatchEvent(new Event("burrow-shortcuts")) },
  ];

  if (!conv) {
    return (<><div className="topbar"><h1 /></div>
      <div className="page narrow">{error ? <ErrorNote>{error}</ErrorNote> : <div className="empty"><span className="spinner" /></div>}</div></>);
  }

  const msgs = conv.messages || [];
  const lastAssistant = [...msgs].reverse().find((m) => m.role === "assistant");
  const thinkSecs = live?.thinkStart ? Math.max(1, Math.round(((live.thinkEnd ?? Date.now()) - live.thinkStart) / 1000)) : 0;
  const liveSteps: Step[] = live ? [
    ...live.steps,
    ...(live.content ? [{ id: "write", text: contId ? "Continuing the reply" : "Writing the reply", state: "active" as const }] : []),
  ] : [];
  // The thinking timer lives in the reply bubble, so only fall back to "Reading the conversation" before anything streams.
  if (live && liveSteps.length === 0 && !live.reasoning) liveSteps.push({ id: "wait", text: "Reading the conversation", state: "active" });

  return (
    <>
      {lettering && <Lettering imageId={lettering.image_ids[0]} chatPicture={lettering.id} onClose={() => setLettering(null)}
        onSaved={() => { setLettering(null); refreshPics(); }} />}
      {stylesOpen && <StylesDialog onClose={() => setStylesOpen(false)} />}
      {promptsOpen && <PromptsDialog onClose={() => setPromptsOpen(false)} onPick={(t) => fillComposer(t, setText)} />}
      <div className={"topbar chat-top" + (incog ? " incog" : "")}>
        {incog && <span className="incog-tag" title="This chat isn't saved: it's not in your chat list or search, uses no memories, and is deleted when you leave it."><IconGhost className="ico" />Incognito</span>}
        <h1 title={conv.title}>
          {project && <><button className="crumb" onClick={() => go("project", project.id)}><IconFolder className="ico" />{project.name}</button>
            <button className="icon-btn crumb-new" title={`New chat in ${project.name}`} aria-label={`New chat in ${project.name}`} onClick={newInProject}><IconPlus /></button>
            <span className="crumb-sep">/</span></>}
          {renaming
            ? <RenameInput className="rename title-rename" value={conv.title} onDone={async (t) => {
                setRenaming(false);
                if (t && t !== conv.title) { const c = await api.patchConversation(conv.id, { title: t }); setConv({ ...conv, title: c.title }); onConvsChanged(); }
              }} />
            : <Dropdown className="title-dd" btnClass="title-btn" title="Chat options" onOpenChange={(o) => { if (!o) setExporting(false); }} trigger={<>
                {character && <span className="title-glyph"><Glyph v={character.avatar} label={character.name} /></span>}
                <span className="title-t" onDoubleClick={() => setRenaming(true)} title="Double-click to rename">{conv.title}</span>{conv.pinned && <IconStar className="ico star" />}<IconChevronDown className="ico chev" /></>}>
              {(close) => exporting
                ? <ExportOptions kind="conversations" id={conv.id} onPick={() => { setExporting(false); close(); }}
                    onWrite={async () => { close(); setExporting(false); const m = await api.newManuscript({ from_chat: conv.id }); go("write", m.id); }}
                    onAudio={() => { close(); setExporting(false); setAudioOpen(true); }}
                    onComic={() => { close(); setExporting(false); setComicOpen(true); }}
                    onNovel={() => { close(); setExporting(false); setNovelOpen(true); }} />
                : <>
                  <MenuItem icon={<IconStar />} onClick={() => { close(); togglePin(); }}>{conv.pinned ? "Unstar" : "Star"}</MenuItem>
                  <MenuItem icon={<IconEdit />} onClick={() => { close(); setRenaming(true); }}>Rename</MenuItem>
                  <MenuItem icon={<IconSliders />} onClick={() => { close(); setDrawer(!drawer); }}>{drawer ? "Hide chat settings" : "Chat settings"}</MenuItem>
                  {sideHidden && (conv.settings?.coordinator === true || typeof conv.settings?.thread === "string") &&
                    <MenuItem icon={<IconUsers />} onClick={() => { close(); setSideHidden(false); }}>{conv.settings?.coordinator ? "Show threads" : "Show the checklist"}</MenuItem>}
                  <MenuItem icon={<IconCopy />} onClick={() => { close(); setHandoffOpen(true); }} hint="The whole chat as one message to paste into another AI">Continue in another AI</MenuItem>
                  {sideHidden && typeof conv.settings?.reading === "string" &&
                    <MenuItem icon={<IconFile />} onClick={() => { close(); setSideHidden(false); }}>Show the document</MenuItem>}
                  <MenuItem icon={<IconBulb />} onClick={async () => {
                    close();
                    try { const r = await learnApi.cardsFromChat(conv.id); setError(""); toast(`Made ${r.added} flashcards in "${r.deck}" (Learn → Flashcards).`); }
                    catch (e) { setError((e as Error).message); }
                  }} hint="Turn what this chat taught into flashcards">Make flashcards</MenuItem>
                  <MenuItem icon={<IconBook />} onClick={() => { close(); setOutline(!outline); }} hint="Jump to any question in this chat">{outline ? "Hide outline" : "Outline"}</MenuItem>
                  <MenuItem icon={<IconFile />} onClick={() => { close(); setFilesOpen(true); }} hint="Every file, picture and page in this chat">Files in this chat</MenuItem>
                  {project && <MenuItem icon={<IconPlus />} onClick={() => { close(); newInProject(); }} hint="Starts with the project's instructions, notes and cast">New chat in {project.name}</MenuItem>}
                  <MenuItem icon={<IconChat />} onClick={() => { close(); continueNew(); }} hint="A fresh chat that starts with a short summary of this one">Continue in a new chat</MenuItem>
                  <MenuItem icon={<IconHeart />} onClick={() => { close(); setRememberOpen(true); }} hint="Pick things for the AI to remember about you">Remember</MenuItem>
                  {(conv.character_id || conv.project_id || ((conv.settings?.group as string[] | undefined) || []).length > 0) &&
                    <MenuItem icon={<IconUsers />} onClick={() => { close(); setKeeperOpen(true); }} hint="What everyone is wearing, how they are, and what has happened">Story keeper</MenuItem>}
                  {(conv.character_id || conv.project_id || ((conv.settings?.group as string[] | undefined) || []).length > 0) &&
                    <MenuItem icon={<IconPlay />} onClick={async () => {
                      close();
                      const on = !conv.settings?.keep_writing_goal;
                      try {
                        await work.keepWriting(conv.id, on);
                        const c = await api.conversation(conv.id);
                        setConv({ ...conv, ...c, messages: conv.messages });
                        toast(on ? "It carries on by itself next time you're away (see Inbox)" : "Stopped writing by itself");
                      } catch (e) { toast((e as Error).message); }
                    }} hint="The story carries on by itself while Burrow is open and you're away">
                      {conv.settings?.keep_writing_goal ? "Stop writing by itself" : "Keep writing while I'm away"}</MenuItem>}
                  {!incog && <MenuItem icon={<IconNote />} onClick={() => { close(); setFactsLook(false); setFactsOpen(true); }} hint="Facts Burrow suggested from this chat, and the ones already saved">Story facts</MenuItem>}
                  <MenuItem icon={<IconGlobe />} onClick={() => { close(); setMapOpen(true); }} hint="Paths, timeline, who feels what, and a map of the world">Story map</MenuItem>
                  <MenuItem icon={<IconMusic />} onClick={() => { close(); setMusicOpen(true); }} hint="The AI writes a theme that fits the story">Music for this story</MenuItem>
                  {conv.project_id && <>
                    <MenuLine />
                    <MenuItem icon={<IconBook />} disabled={chapterBusy || streaming} onClick={() => { close(); nextChapter(); }}
                      hint="Write a recap into the project's notes and start the next chapter">Next chapter</MenuItem>
                  </>}
                  <MenuLine />
                  <MenuItem icon={<IconDownload />} onClick={() => setExporting(true)} right={<IconChevronRight className="ico" />}>Export or open in Write</MenuItem>
                  {words > 0 && <div className="mi-note">{words.toLocaleString()} words written by the AI</div>}
                  <MenuLine />
                  <MenuItem icon={<IconTrash />} danger onClick={() => { close(); deleteChatsWithUndo([conv.id], "Chat moved to Trash", onConvsChanged); onConvsChanged(); go("chat"); }}>Delete</MenuItem>
                </>}
            </Dropdown>}
        </h1>
        {(conv.project_id || storyChat || (conv.facts_pending?.length || 0) > 0) && !incog && <button className="btn small ghost facts-btn" onClick={() => { setFactsLook(false); setFactsOpen(true); }}
          title="Facts Burrow suggested from this chat, and the ones already saved">
          <IconNote className="ico" /> Story facts{(conv.facts_pending?.length || 0) > 0 &&
            <span className="badge accent">{conv.facts_pending!.length} waiting</span>}</button>}
        {chapterBusy && <span className="faint small"><span className="spinner" /> Writing recap…</span>}
        {drawer && <button className="btn small ghost" onClick={() => setDrawer(false)}>Close settings</button>}
      </div>
      {rememberOpen && <RememberDialog conv={conv} ready={sys?.llm.state === "ready"} onClose={() => { setRememberOpen(false); refreshCtx(); }} />}
      {audioOpen && <AudiobookDialog kind="conversations" id={conv.id} onClose={() => setAudioOpen(false)} />}
      {comicOpen && <ComicDialog kind="conversations" id={conv.id} onClose={() => setComicOpen(false)} />}
      {novelOpen && <NovelDialog kind="conversations" id={conv.id} onClose={() => setNovelOpen(false)} />}
      {talking && <TalkDialog imageId={talking.imageId} who={talking.pic.who} messageId={talking.pic.message_id}
        conversationId={conv.id} onClose={() => setTalking(null)} />}
      {musicOpen && <StoryMusicDialog convId={conv.id} onClose={() => setMusicOpen(false)} />}
      {mapOpen && <StoryMapDialog convId={conv.id} onClose={() => setMapOpen(false)}
        onChanged={() => { api.conversation(conv.id).then(setConv).catch(() => {}); refreshCtx(); refreshPics(); onConvsChanged(); }}
        onOpenMessage={(mid) => {
          setMapOpen(false);
          setTimeout(() => {
            const el = document.querySelector<HTMLElement>(`.msg[data-mid="${CSS.escape(mid)}"]`);
            if (!el) return;
            el.scrollIntoView({ block: "center" }); el.classList.add("found");
            setTimeout(() => el.classList.remove("found"), 2600);
          }, 60);
        }} />}
      {keeperOpen && <StoryKeeperDialog convId={conv.id} onClose={() => { setKeeperOpen(false); refreshCtx(); }} />}
      {factsOpen && <StoryFactsDialog conv={conv} ready={sys?.llm.state === "ready"} look={factsLook} onClose={() => setFactsOpen(false)}
        onChanged={(f) => setConv((c) => c && c.id === conv.id ? { ...c, facts_upto: f.upto, facts_pending: f.pending } : c)} />}
      {drawer && <ChatSettings conv={conv} onSaved={(c) => { setConv({ ...conv, ...c }); onConvsChanged(); refreshCtx(); }} />}
      {tut && <TutorialModal id="artifacts" onClose={() => setTut(false)} />}
      <div className={"chat-split" + (artList?.length ? " with-art" : "")}>
      <div className="chat">
        <div className="msgs" ref={scroller} onMouseUp={onSelectEnd} onKeyUp={onSelectEnd}
          onScroll={(e) => { const el = e.currentTarget; stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80; setAtBottom(stick.current); if (sel) setSel(null);
            if (restored.current) keepScroll(conv.id, stick.current ? null : Math.round(el.scrollTop)); }}>
          <div className="msgs-inner">
            {msgs.length === 0 && !live && (
              <div className="empty"><div className="big">{character ? <Glyph v={character.avatar} label={character.name} /> : <GlyphSvg name="chat" />}</div>Say hello to start.</div>
            )}
            {msgs.map((m, i) => {
              const rp: MessageViewProps = {
                  m: m,
                  avatar: speakerOf(m)?.avatar,
                  name: speakerOf(m)?.name,
                  voiceChar: speakerOf(m)?.id,
                  versionOf: versionOf(m.id),
                  onOpen: openArt(m.id),
                  openId: art?.id,
                  onPick: m.id === msgs[msgs.length - 1]?.id && !streaming ? sendText : undefined,
                  versions: versionList(conv.versions?.[msgs[i - 1]?.id ?? ""], m),
                  onSwitch: switchTo,
                  extra: contId === m.id && live ? live.content : undefined,
                  onContinue: i === msgs.length - 1 && m.role === "assistant" && !streaming ? () => keepGoing(m) : undefined,
                  editing: editing === m.id,
                  onEdit: () => setEditing(m.id),
                  onCancelEdit: () => setEditing(null),
                  onSaveEdit: (t) => (m.role === "user" ? resendEdited(m, t) : saveAssistantEdit(m, t)),
                  onRegenerate: m.id === lastAssistant?.id && msgs[msgs.length - 1]?.id === m.id && !streaming ? regenerate : undefined,
                  onDelete: streaming ? undefined : () => deleteFrom(m),
                  onRewind: streaming || i === msgs.length - 1 ? undefined : () => rewindTo(m),
                  last: i === msgs.length - 1 && m.role === "assistant" && !streaming,
                  onRetryWith: retryWith,
                  pictures: pics?.items.filter((p) => p.message_id === m.id),
                  picHandlers: { ...picHandlers, onDrawTag: streaming ? undefined : (i) => drawThis(m, i) },
                  onDraw: m.role === "assistant" && !streaming ? () => drawThis(m) : undefined,
                  onCode: m.role === "assistant" && !streaming ? () => buildInCode(m) : undefined,
                  onBuild: m.role === "assistant" && !streaming && hasCode(m.content) && i !== msgs.length - 1
                    && !(conv.settings.builds as Record<string, BuildRef> | undefined)?.[m.id] ? () => buildInCode(m, true) : undefined,
                  folderPid: m.role === "assistant" && conv.project_id ? conv.project_id : undefined };
              rowProps.current.set(m.id, rp);
              return (
              <div key={m.id} style={{ display: "contents" }}>
                <MessageRow store={rowProps} epoch={verEpoch} {...rp} />
                {((conv.settings.flows as Record<string, string[]> | undefined)?.[m.id] || []).map((fid) =>
                  <FlowCard key={fid} fid={fid} onOpen={go} onSend={sendText} />)}
                {m.role === "assistant" && (conv.settings.art as Record<string, string> | undefined)?.[m.id] &&
                  <ArtCard aid={(conv.settings.art as Record<string, string>)[m.id]} onOpen={() => go("gameart")} />}
                {m.role === "assistant" && (conv.settings.designs as Record<string, string> | undefined)?.[m.id] &&
                  <DesignCard did={(conv.settings.designs as Record<string, string>)[m.id]} onOpen={(id) => go("designer", id)} />}
                {m.role === "assistant" && (conv.settings.builds as Record<string, BuildRef> | undefined)?.[m.id]
                  ? <BuildCard build={(conv.settings.builds as Record<string, BuildRef>)[m.id]} onOpen={(pid) => go("code", pid)} />
                  : m.role === "assistant" && i === msgs.length - 1 && !streaming && hasCode(m.content) &&
                    <ActionCards minecraft={isMod(m.content)} canTest={canTest} busy={building}
                      onBuild={(test) => buildInCode(m, true, test)} onTalk={() => buildInCode(m)} />}
                {conv.summary_upto === m.id && conv.summary && (
                  <div className="fold-line" title="The AI now reads a summary of everything above instead of the full text">
                    <span>Everything above is summarized for the AI</span></div>
                )}
              </div>
            ); })}
            {!streaming && !live && msgs[msgs.length - 1]?.role === "assistant" &&
              <NextSteps cid={conv.id} after={msgs[msgs.length - 1].id} onPick={sendText} />}
            {live && liveSteps.length > 0 && (
              <div className="steps" role="status" aria-live="polite">
                {liveSteps.filter((x) => x.state !== "active").length >= 2 && (
                  <details className="steps-fold"><summary>Used {liveSteps.filter((x) => x.state !== "active").length} tools<IconChevronDown className="ico" /></summary>
                    {liveSteps.filter((x) => x.state !== "active").map((st) => (
                      <div key={st.id} className={"step " + st.state}>{st.state === "done" ? <IconCheck className="ico" /> : <IconX className="ico" />}<span>{st.text}</span></div>))}
                  </details>)}
                {liveSteps.filter((x) => liveSteps.filter((y) => y.state !== "active").length < 2 || x.state === "active").map((st) => (
                  <div key={st.id} className={"step " + st.state}>
                    {st.state === "active" ? <span className="spinner" /> : st.state === "done" ? <IconCheck className="ico" /> : <IconX className="ico" />}
                    <span>{st.text}</span>
                  </div>
                ))}
              </div>
            )}
            {live && !contId && (live.content || live.reasoning) && (
              <div className="msg assistant">
                {liveWho && <div className="av"><Glyph v={liveWho.avatar} label={liveWho.name} /></div>}
                <div className="bubble">
                  {liveWho && <div className="who">{liveWho.name}</div>}
                  {live.reasoning && <ThinkBox text={live.reasoning} live={!live.thinkEnd} now={live.thinkEnd ? "" : lastLine(live.reasoning)}
                    head={live.thinkEnd ? `Thought for ${thinkSecs} second${thinkSecs === 1 ? "" : "s"}` : `Thinking… ${thinkSecs}s`} />}
                  {live.content && <ReplyBody text={live.content} streaming versionOf={versionOf("live")} onOpen={openArt("live")}
                    pickable={false} openId={art?.id} />}
                  <div className="writing" aria-label="Writing"><span className="logo-slot"><Logo small /></span></div>
                </div>
              </div>
            )}
            {orphan && (
              <div className="steps" role="status" aria-live="polite">
                <div className="step active"><span className="spinner" /><span>Burrow is still writing the reply to this chat. It shows up here when it's done.</span></div>
              </div>
            )}
            {!streaming && !orphan && msgs.length > 0 && msgs[msgs.length - 1].role === "user" && (
              <div className="think-note" style={{ alignSelf: "flex-start" }}><IconRefresh className="ico" />
                <span>This message didn't get a reply.</span>
                <button className="btn small primary" disabled={!ready} onClick={() => run({ regenerate: true, speaker: nextSpeaker || null })}>Get a reply</button></div>
            )}
            {error && <ErrorCard detail={error} onDismiss={() => setError("")}
              onRetry={ready && !streaming ? () => { setError(""); run({ regenerate: true, speaker: nextSpeaker || null }); } : undefined} />}
            {sys?.llm.state === "error" && sys.llm.error && <ErrorCard detail={sys.llm.error} model onOpenModels={() => go("models")} />}
          </div>
        </div>
        {handoffOpen && <HandoffDialog cid={conv.id} onClose={() => setHandoffOpen(false)} />}
        {outline && <ChatOutline msgs={msgs} onClose={() => setOutline(false)} />}
        {filesOpen && <ChatFiles cid={conv.id} msgs={msgs} pics={pics?.items || []} pages={[...versions.values()].map((l) => l[l.length - 1])}
          onPage={(id) => { setArt({ id, index: null }); setFilesOpen(false); }} onClose={() => setFilesOpen(false)} />}
        {sel && <div className="ask-about sel-bar" role="toolbar" aria-label="Do something with the highlighted words" style={{ left: sel.x, top: sel.y }}
          onMouseDown={(e) => e.preventDefault()}>
          <button onClick={askAbout} title="Quote it in your message"><IconChat className="ico" /> Ask</button>
          <button onClick={() => selAct("explain")} title="Explain it in simple words"><IconBulb className="ico" /> Explain</button>
          {!streaming && <button onClick={() => selAct("rewrite")} title="Write just this part again"><IconEdit className="ico" /> Rewrite</button>}
          {!streaming && sel.mid && <button onClick={() => selAct("draw")} title="Make a picture of this part"><IconImage className="ico" /> Draw</button>}
          <button onClick={() => selAct("save")} title={conv.project_id ? "Save to this project's notes" : "Save to what Burrow remembers"}><IconNote className="ico" /> Save</button>
          <button onClick={() => selAct("read")} title="Read it aloud"><IconSpeaker className="ico" /> Read</button>
          {conv.project_id && <button onClick={() => selAct("thread")} title="Start a thread in this project that works on this"><IconUsers className="ico" /> Thread</button>}
        </div>}
        <div className="composer">
          {!atBottom && msgs.length > 0 && <button className="to-bottom" aria-label="Jump to the newest message" title="Jump to the newest message"
            onClick={() => { const el = scroller.current; if (el) el.scrollTo({ top: el.scrollHeight, behavior: "smooth" }); }}><IconChevronDown /></button>}

          {(conv.project_id || storyChat) && !incog && !factsLater && !streaming && newSinceFacts(conv) >= FACTS_EVERY && (
            <div className="think-note"><IconNote className="ico" />
              <span>{newSinceFacts(conv)} new messages since Burrow last looked for story facts. Want it to pick out new ones?</span>
              <button className="btn small primary" onClick={() => { setFactsLook(true); setFactsOpen(true); }}>Review</button>
              <button className="icon-btn" onClick={() => setFactsLater(true)} aria-label="Not now" title="Not now"><IconX className="ico" /></button></div>
          )}
          {members.length >= 2 ? <FirstTime id="group" /> : <FirstTime id="chat" />}
          {groupOpen && <GroupPicker conv={conv} chars={chars} onClose={() => setGroupOpen(false)}
            onSaved={(c) => { setConv({ ...conv, ...c, messages: conv.messages }); setNextSpeaker(""); refreshCtx(); }} />}
          {members.length >= 2 && !streaming && <div className="next-row"><NextSpeaker members={members} value={nextSpeaker} onChange={setNextSpeaker} />
            <button className="btn small" disabled={!ready} onClick={letSpeak} title="Let the next character talk without you writing anything">Let them talk</button></div>}
          {directorOpen && <DirectorBox conv={conv} onClose={() => setDirectorOpen(false)}
            onSaved={(c) => { setConv({ ...conv, ...c, messages: conv.messages }); refreshCtx(); }} />}
          {picNote && (
            <div className="think-note"><IconImage className="ico" />
              {pics?.model ? (
                <span>{PICTURES_NOTE} Picture model:{" "}
                  <select value={pics.chosen} onChange={(e) => pickPictureModel(e.target.value)} style={{ width: "auto", display: "inline-block" }}>
                    <option value="">Automatic ({pics.model.name})</option>
                    {pics.models.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
                  </select>
                  <label className="toggle" style={{ marginTop: 6 }}>
                    <input type="checkbox" checked={pics.own} onChange={(e) => setPicturesOwn(e.target.checked)} />
                    Let the AI add pictures by itself. Untick to get pictures only when you ask (each picture pauses the chat model for a moment, so this keeps a long story quick).</label>
                  <button className="btn small" style={{ display: "block", marginTop: 8 }} onClick={() => setPicturesOn(false)}>Turn pictures off in this chat</button>
                  <ChatLooks convId={conv.id} pics={pics} onSave={saveLooks} onChanged={refreshPics} go={go} /></span>
              ) : (
                <span>To draw pictures in chat you need an image model first.{" "}
                  <button className="linkish" onClick={() => go("models", "get-image")}>Get one in Image models</button></span>
              )}
              <button className="icon-btn" onClick={() => setPicNote(false)} aria-label="Dismiss"><IconX className="ico" /></button></div>
          )}
          {thinkNote && (
            <div className="think-note"><IconBulb className="ico" /><span>{THINK_NOTE}</span>
              <button className="icon-btn" onClick={() => setThinkNote(false)} aria-label="Dismiss"><IconX className="ico" /></button></div>
          )}
          {quickShown && !streaming && (
            <div className="quick-row">
              {you!.quick_replies.map((q, i) => (
                <button key={i} className="btn small ghost" title={q.text} disabled={!ready && q.send}
                  onClick={() => (q.send ? sendText(q.text) : setText((x) => (x ? x + " " : "") + q.text))}>{q.label}</button>
              ))}
            </div>
          )}
          {ctxInfo && !longHidden && (ctxInfo.messages_summarized > 0 || ctxInfo.percent >= 85) && (
            <div className="long-note" role="note">
              <span>This chat is getting long. Burrow sums up the older parts so the AI keeps up, but a fresh chat is faster
                {conv.project_id ? " (Next chapter writes a recap first)." : "."}</span>
              {conv.project_id
                ? <button className="btn small" disabled={chapterBusy || streaming} onClick={nextChapter}>Next chapter</button>
                : <button className="btn small" disabled={contBusy} onClick={continueNew}>{contBusy ? "Summing up…" : "Continue in a new chat"}</button>}
              <button className="icon-btn" aria-label="Hide this note" title="Hide" onClick={() => {
                setLongHidden(true); try { sessionStorage.setItem("burrow.longNote." + conv.id, "1"); } catch { /* private */ } }}><IconX /></button>
            </div>
          )}
          <input ref={attPick} type="file" multiple hidden
            accept={ATTACH_ACCEPT}
            onChange={(e) => { const f = [...(e.target.files || [])]; e.target.value = ""; if (f.length) addFiles(f); }} />
          {queued && <div className="queued-note" role="status"><span className="spinner" /><span><b>Sends when this reply is done:</b> {queued.length > 120 ? queued.slice(0, 120) + "…" : queued}</span>
            <button className="link-btn" onClick={() => { setText(queued); setQueued(""); }}>Edit</button>
            <button className="icon-btn" aria-label="Don't send it" title="Don't send it" onClick={() => setQueued("")}><IconX /></button></div>}
          <Composer value={text} onChange={setText} onSend={send} onStop={stopReply} streaming={streaming || orphan} main
            onUpEmpty={() => { const u = [...msgs].reverse().find((m) => m.role === "user"); if (u && !streaming) setEditing(u.id); }}
            status={loadingNote(sys)}
            slash={chatSlash}
            onFiles={addFiles} canSend={atts.length > 0 && !atts.some((a) => a.uploading)}
            above={atts.length > 0 && (
              <div className="att-row">
                {atts.map((a) => (
                  <span key={a.id} className={"att-chip" + (a.uploading ? " busy" : "")} title={a.name}>
                    {a.kind === "image" && !a.uploading ? <img src={attachmentUrl(conv.id, a.id)} alt="" />
                      : a.uploading ? <span className="spinner" /> : <IconFile className="ico" />}
                    <span className="att-name">{a.name}</span>
                    {a.pages ? <span className="hint">{a.pages} pages</span> : null}
                    <button className="icon-btn" aria-label={`Remove ${a.name}`} onClick={() => setAtts((x) => x.filter((y) => y.id !== a.id))}><IconX className="ico" /></button>
                  </span>
                ))}
              </div>
            )}
            placeholder={!ready ? "Pick a chat model to start (next to Send)"
              : members.length >= 2 ? (nextSpeaker ? `Message ${members.find((c) => c.id === nextSpeaker)?.name ?? "the group"}…`
                : `Message the group (${members.map((c) => c.name).join(", ")})…`)
              : character ? `Message ${character.name}…` : "Reply…"}
            right={<ModelMenu sys={sys} refresh={refreshSys} onGoModels={() => go("models")} think={triOf(conv.settings.think)} onThink={(on) => setMode("think", on ? "on" : "auto")} />}
            left={<>
              <PlusMenu
                add={{ onClick: () => attPick.current?.click(),
                  hint: sys?.llm.can_see ? "Add files or pictures: PDF, Word, Excel, text or pictures. You can also paste or drop them." : "Add files: PDF, Word, Excel or text. Pictures need a model that can see." }}
                actions={[PROMPTS_ROW(() => setPromptsOpen(true))]}
                modes={[
                  { key: "think", icon: <IconBulb />, label: "Think first", value: triOf(conv.settings.think),
                    hint: "Plans before writing. Auto: only for harder questions.", chip: { on: "Think", off: "No thinking" },
                    onChange: (t) => setMode("think", t) },
                  { key: "web", icon: <IconGlobe />, label: "Web search", value: triOf(conv.settings.web),
                    hint: ctxInfo?.web_auto === false ? "Auto is off in Settings → Privacy, so Auto means no web." : "Every search shows up in the reply.",
                    chip: { on: "Web", off: "No web" }, onChange: (t) => setMode("web", t) },
                  { key: "pictures", icon: <IconImage />, label: "Pictures", names: { auto: "Auto", on: "When asked", off: "Off" },
                    value: !pics?.on ? "off" : pics.own ? "auto" : "on", chip: { on: "Pictures when asked", off: "No pictures" },
                    disabled: pics && !pics.model ? "No picture model yet. Ask in a chat for one, or open All tools → Models." : undefined,
                    hint: "Auto: drawn at big moments or when you ask.",
                    extra: pics?.on && pics.model ? <button className="linkish" onClick={() => setPicNote(true)}>Picture model and looks…</button> : undefined,
                    onChange: setPicturesMode },
                ]}
                after={[
                  { key: "readaloud", icon: <IconSpeaker />, label: "Read replies aloud",
                    hint: readAloud === null ? "Needs the reading voice: Settings → Chat → Voice → Install" : "Starts speaking while the reply is still being written",
                    on: !!readAloud, onClick: toggleReadAloud },
                  RESEARCH_ROW(research, () => { setResearch(!research); setBrowser(false); }),
                  BROWSER_ROW(browser, () => { setBrowser(!browser); setResearch(false); }),
                  { key: "group", icon: <IconUsers />, label: groupIds(conv).length ? `Group scene (${groupIds(conv).length})` : "Group scene",
                    hint: "More characters taking turns", on: groupOpen || groupIds(conv).length > 0, onClick: () => setGroupOpen(!groupOpen) },
                  ...(storyChat ? [{ key: "director", icon: <IconClapper />, label: "Director's note", hint: "Tell the AI where the story goes next",
                    on: directorOpen || !!directorNote(conv).trim(), onClick: () => setDirectorOpen(!directorOpen) },
                  { key: "line", icon: lineBusy ? <span className="spinner" /> : <IconWand />, label: "Write my line",
                    hint: "The AI writes your next message in your voice", disabled: lineBusy || streaming, onClick: writeMyLine }] : []),
                ]}
                style={styles ? { value: String(conv.settings.style || styles.default), styles: styles.styles, onChange: setStyle,
                  onManage: () => setStylesOpen(true) } : undefined} />
              <ContextMeter cid={conv.id} info={ctxInfo} inProject={!!conv.project_id} onChanged={setCtxInfo} />
              <MicButton onText={(t) => setText((x) => (x ? x + " " : "") + t)} />
            </>} />
          <div className="meta">
            {sys?.llm.state === "loading" && <span><span className="spinner" /> Getting {sys.llm.model_name || "your chat model"} ready. You can send now: your message waits for it.</span>}
            {sys?.chat_swapped_out && sys.llm.state !== "ready" && <span>Chat model resting while pictures are made (comes back when you send)</span>}
            {sys?.job_switch && sys.llm.state === "ready" && (
              <span className="job-note" title="Burrow switched to a better model for building things. It switches back by itself when the chat moves on.">
                Picked for building{sys.job_switch.back_name ? ` (your usual: ${sys.job_switch.back_name})` : ""}.
                <button className="linkish" disabled={streaming} onClick={async () => { await api.jobSwitchBack().catch(() => {}); refreshSys(); }}>
                  Switch back now</button></span>
            )}
          </div>
        </div>
      </div>
      {!(art && artList && artList.length > 0) && !sideHidden && conv.project_id && conv.settings?.coordinator === true &&
        <ThreadsPanel pid={conv.project_id} go={go} onClose={() => setSideHidden(true)} />}
      {!(art && artList && artList.length > 0) && !sideHidden && typeof conv.settings?.thread === "string" &&
        <ThreadSide tid={conv.settings.thread as string} go={go} onClose={() => setSideHidden(true)} />}
      {!(art && artList && artList.length > 0) && !sideHidden && typeof conv.settings?.reading === "string" &&
        <ReadingSide rid={conv.settings.reading as string} onClose={() => setSideHidden(true)} />}
      {art && artList && artList.length > 0 && (
        <ArtifactPanel versions={artList} index={art.index ?? artList.length - 1} streaming={streaming}
          onIndex={(i) => setArt({ id: art.id, index: i >= artList.length - 1 ? null : i })}
          onClose={() => { setArt(null); if (streaming) artClosed.current = true; }}
          onSend={sendText} onHelp={() => setTut(true)} appId={convId}
          onRestored={(m) => { setConv((c) => c && { ...c, messages: m }); setArt({ id: art.id, index: null }); }} />
      )}
      </div>
    </>
  );
}

type MessageViewProps = {
  last?: boolean; onRetryWith?: (modelId: string) => void; folderPid?: string;
  pictures?: ChatPicture[]; picHandlers?: PictureHandlers; onDraw?: () => void; onCode?: () => void; onBuild?: () => void;
  m: Message; avatar?: string; name?: string; voiceChar?: string; extra?: string; onContinue?: () => void;
  versionOf: (a: Artifact, occ: number) => { n: number; total: number }; onOpen: (a: Artifact, occ: number) => void;
  onPick?: (t: string) => void; openId?: string | null;
  versions?: VersionInfo[] | null; onSwitch?: (vid: string) => void;
  editing: boolean; onEdit: () => void; onCancelEdit: () => void;
  onSaveEdit: (t: string) => void; onRegenerate?: (retry?: string, feedback?: string, remember?: boolean) => void; onDelete?: () => void; onRewind?: () => void;
};

/** Same value for redrawing: functions only need to be there or not (they're called through the newest props, below),
 * arrays and plain objects are compared one level down. */
function sameProp(a: unknown, b: unknown, depth = 0): boolean {
  if (Object.is(a, b)) return true;
  if (typeof a === "function" && typeof b === "function") return true;
  if (depth > 2 || !a || !b || typeof a !== "object" || typeof b !== "object") return false;
  if (Array.isArray(a) !== Array.isArray(b)) return false;
  const ka = Object.keys(a as object), kb = Object.keys(b as object);
  return ka.length === kb.length && ka.every((k) => sameProp((a as Record<string, unknown>)[k], (b as Record<string, unknown>)[k], depth + 1));
}

type RowProps = MessageViewProps & { store: { current: Map<string, MessageViewProps> }; epoch: string };

/** v0.37.1: a message that redraws only when its own text, pictures or buttons change. Before, every word of a reply
 * being written redrew every message of the chat, which made long stories slow. The buttons always call the newest
 * handlers (kept in `store`), so skipping a redraw never leaves a button acting on old state. */
const MessageRow = memo(function MessageRow({ store, epoch: _epoch, ...props }: RowProps) {
  const id = props.m.id;
  const call = useMemo(() => {
    const now = () => store.current.get(id) as unknown as Record<string, unknown>;
    const fn = (k: string) => (...a: unknown[]) => (now()?.[k] as ((...x: unknown[]) => unknown) | undefined)?.(...a);
    const pic = (k: string) => (...a: unknown[]) =>
      ((now()?.picHandlers as Record<string, unknown> | undefined)?.[k] as ((...x: unknown[]) => unknown) | undefined)?.(...a);
    return { fn, pic };
  }, [id, store]);
  const out: Record<string, unknown> = { ...props };
  for (const [k, v] of Object.entries(props)) if (typeof v === "function") out[k] = call.fn(k);
  if (props.picHandlers) {
    const ph: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(props.picHandlers)) ph[k] = typeof v === "function" ? call.pic(k) : v;
    out.picHandlers = ph;
  }
  return <MessageView {...(out as MessageViewProps)} />;
}, (a, b) => {
  const { store: _s, ...pa } = a;
  const { store: _t, ...pb } = b;
  return sameProp(pa, pb);
});

function MessageView({ m, avatar, name, voiceChar, extra, editing, onEdit, onCancelEdit, onSaveEdit, onRegenerate, onContinue, onDelete, onRewind, versions, onSwitch,
  versionOf, onOpen, onPick, openId, pictures, picHandlers, onDraw, onCode, onBuild, last, onRetryWith, folderPid }: MessageViewProps) {
  const [draft, setDraft] = useState(m.content);
  useEffect(() => { if (editing) setDraft(m.content); }, [editing, m.content]);
  const isUser = m.role === "user";
  const [copied, setCopied] = useState(false);
  const copy = () => navigator.clipboard?.writeText(m.content).then(() => { setCopied(true); toast("Copied"); setTimeout(() => setCopied(false), 1600); }).catch(() => {});
  return (
    <div className={"msg " + m.role + (last ? " last" : "")} data-mid={m.id}>
      {!isUser && avatar && <div className="av"><Glyph v={avatar} label={name} /></div>}
      <div className="bubble" style={editing ? { flex: 1, maxWidth: "100%" } : undefined}>
        {!isUser && name && <div className="who">{name}</div>}
        {editing ? (
          <div className="stack" style={{ gap: 8 }}>
            <textarea rows={Math.min(14, draft.split("\n").length + 2)} value={draft} onChange={(e) => setDraft(e.target.value)} autoFocus />
            <div className="row">
              <button className="btn small primary" onClick={() => onSaveEdit(draft)}>{isUser ? "Save & resend" : "Save"}</button>
              <button className="btn small ghost" onClick={onCancelEdit}>Cancel</button>
            </div>
          </div>
        ) : isUser ? <><MessageAttachments m={m} /><FoldLong text={m.content} /></> : (
          <>
            {m.reasoning && <ThinkBox text={m.reasoning} head="Thought process" />}
            <ReplyBody text={extra !== undefined ? m.content + extra : m.content} streaming={extra !== undefined}
              versionOf={versionOf} onOpen={onOpen} onPick={onPick} pickable={!!onPick} openId={openId}
              pictures={pictures} picHandlers={picHandlers} convId={m.conversation_id} messageId={m.id} />
            {extra === undefined && <ReplyStats stats={m.stats} convId={m.conversation_id} />}
            {folderPid && extra === undefined && <FolderSources pid={folderPid} text={m.content} />}
            {m.truncated && onContinue ? (
              <div className="row" style={{ marginTop: 10 }}>
                <span className="hint">This reply hit the length limit.</span>
                <button className="btn small primary" onClick={onContinue}><IconPlay className="ico" /> Continue</button>
              </div>
            ) : null}
          </>
        )}
        {!editing && (
          <div className="tools" style={isUser ? { justifyContent: "flex-end" } : undefined}>
            {isUser && m.created_at > 0 && <MsgTime at={m.created_at} />}
            {versions && onSwitch && <VersionNav list={versions} onSwitch={onSwitch} />}
            {!isUser && <SpeakButton id={m.id} text={m.content} characterId={voiceChar} />}
            <button className={"icon-btn" + (copied ? " done" : "")} title={copied ? "Copied" : "Copy"} onClick={copy}>{copied ? <IconCheck /> : <IconCopy />}</button>
            {!isUser && <CopyMenu text={m.content} mid={m.id} />}
            <button className="icon-btn" title="Edit" onClick={onEdit}><IconEdit /></button>
            {!isUser && extra === undefined && looksLikeReport(m.content) && <button className="btn small" title="Read it as a tidy document beside the chat"
              onClick={() => openSide({ title: reportTitle(m.content), sub: "Research report", kind: "doc", text: m.content })}><IconBook className="ico" /> Open as a document</button>}
            {!isUser && extra === undefined && looksLikeReport(m.content) && <SaveReport text={m.content} />}
            {onDraw && <button className="icon-btn" title="Draw this: make a picture of this part of the story" onClick={onDraw}><IconImage /></button>}
            {onCode && <button className="icon-btn" title="Build this in Code: talk it through with the coding helper, then build it" onClick={onCode}><IconCode /></button>}
            {onBuild && <button className="btn small" title="Burrow writes these files into a real project, runs the build and fixes the errors until it compiles" onClick={onBuild}><IconCode className="ico" /> Build and check</button>}
            {onRegenerate && <ThumbsDown onSend={(fb, remember) => onRegenerate(undefined, fb, remember)} />}
            {onRegenerate && <button className="icon-btn" title="Write a new reply" onClick={() => onRegenerate()}><IconRefresh /></button>}
            {onRegenerate && onRetryWith && <RetryWith onPick={onRetryWith} onRetry={onRegenerate} />}
            {onContinue && !m.truncated && <button className="icon-btn" title="Keep writing" onClick={onContinue}><IconPlay /></button>}
            {onRewind && <button className="icon-btn" title="Rewind to here: carry on from this message (Undo brings the rest back)" onClick={onRewind}><IconRefresh className="ico flip-x" /></button>}
            {onDelete && <button className="icon-btn" title="Delete this and everything after it" onClick={onDelete}><IconTrash /></button>}
            {!isUser && m.created_at > 0 && <MsgTime at={m.created_at} />}
          </div>
        )}
      </div>
    </div>
  );
}

/** v0.75.0 watch it think: the newest line of its thinking, shown live next to the timer. */
function lastLine(t: string): string {
  const lines = t.trim().split(/\n+/);
  const l = (lines[lines.length - 1] || "").trim();
  return l.length > 110 ? "…" + l.slice(-110) : l;
}
/** v0.75.0 model loading shown in the box. */
function loadingNote(sys: SystemInfo | null): string {
  if (sys?.llm.state === "loading") return `Loading ${sys.llm.model_name || "the chat model"}… Your message can wait in the box.`;
  return "";
}

/** v0.74.0 time on hover: when a message was sent shows quietly next to its buttons. */
function MsgTime({ at }: { at: number }) {
  const d = new Date(at > 1e12 ? at : at * 1000), now = new Date();
  const time = d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
  const same = d.toDateString() === now.toDateString();
  const label = same ? time : d.toLocaleDateString(undefined, { month: "short", day: "numeric", ...(d.getFullYear() !== now.getFullYear() ? { year: "numeric" } : {}) }) + ", " + time;
  return <span className="msg-time" title={d.toLocaleString()}>{label}</span>;
}

/** v0.76.0 files in this chat: every file you added, picture drawn and page made, in one panel. */
function ChatFiles({ cid, msgs, pics, pages, onPage, onClose }: { cid: string; msgs: Message[]; pics: ChatPicture[]; pages: Version[];
  onPage: (id: string) => void; onClose: () => void }) {
  const atts = msgs.flatMap((m) => attachmentsOf(m));
  const imgs = pics.flatMap((p) => p.image_ids.slice(0, 1));
  const none = !atts.length && !imgs.length && !pages.length;
  return (
    <aside className="code-panel side-panel chat-files" aria-label="Files in this chat">
      <div className="cp-head"><b>Files in this chat</b>
        <span className="cp-btns"><button className="icon-btn" aria-label="Close" title="Close" onClick={onClose}><IconX /></button></span></div>
      <div className="sp-body">
        {none && <p className="hint">Nothing yet. Files you add, pictures it draws and pages it makes show up here.</p>}
        {pages.length > 0 && <><h3 className="cf-h">Pages and documents</h3>
          {pages.map((v) => <button key={v.id} className="cf-row" onClick={() => onPage(v.id)}><IconBook className="ico" />
            <span className="cf-t">{v.title}</span><span className="hint">{v.n > 1 ? `version ${v.n}` : v.type}</span></button>)}</>}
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
function reportTitle(t: string): string {
  const h = /^#{1,3}\s+(.+)$/m.exec(t);
  return (h ? h[1] : t.split("\n")[0]).replace(/[*_`#]/g, "").trim().slice(0, 90) || "Research report";
}

/** v0.42.0: a research report (long, with numbered web sources) can be saved as a real Word or PDF document. */
const REPORT_SOURCE = /^\s*(?:[-*]\s*)?\[\d{1,2}\]\s*.+https?:\/\//gm;
function looksLikeReport(text: string): boolean {
  return text.length > 1200 && (text.match(REPORT_SOURCE) || []).length >= 3;
}

function SaveReport({ text }: { text: string }) {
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

function ChatSettings({ conv, onSaved }: { conv: Conversation; onSaved: (c: Conversation) => void }) {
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

const FACTS_EVERY = 10;

function newSinceFacts(conv: Conversation): number {
  const msgs = (conv.messages || []).filter((m) => m.role === "user" || m.role === "assistant");
  const i = conv.facts_upto ? msgs.findIndex((m) => m.id === conv.facts_upto) : -1;
  return msgs.length - (i + 1);
}

/** All versions of the message at this spot (saved ones + the one shown), oldest first. null = only one. */
function versionList(saved: VersionInfo[] | undefined, m: Message): VersionInfo[] | null {
  if (!saved || saved.length === 0) return null;
  return [...saved, { id: "", first_at: m.created_at, preview: "" }].sort((a, b) => a.first_at - b.first_at);
}

const RETRY_KINDS: [string, string, string][] = [
  ["", "Try again", "A new version of this reply"], ["shorter", "Shorter", "Keep only what matters most"],
  ["longer", "Longer", "A fuller reply"], ["detail", "More detail", "Add specifics, examples and steps"],
  ["simpler", "Simpler words", "Explained like you're new to it"],
];
/** v0.77.0 back where you left off: where you were reading in each chat (the last 30 chats), kept in this browser. */
const SCROLL_KEY = "burrow.scrollAt";
function readScroll(id: string): number | null {
  try { const v = (JSON.parse(localStorage.getItem(SCROLL_KEY) || "{}") as Record<string, number>)[id]; return typeof v === "number" ? v : null; } catch { return null; }
}
let scrollSave = 0;
function keepScroll(id: string, y: number | null) {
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
const WRONG = ["Too long", "Too short", "Not what I asked", "Made things up", "Wrong tone", "Ignored my instructions", "Repeats itself", "Out of character"];
function ThumbsDown({ onSend }: { onSend: (feedback: string, remember: boolean) => void }) {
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

function RetryWith({ onPick, onRetry }: { onPick: (id: string) => void; onRetry?: (retry?: string) => void }) {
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

function VersionNav({ list, onSwitch }: { list: VersionInfo[]; onSwitch: (vid: string) => void }) {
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
function StoryFactsDialog({ conv, ready, look, onClose, onChanged }: {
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

function MessageAttachments({ m }: { m: Message }) {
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
function MediaPlayer({ cid, a }: { cid: string; a: Attachment }) {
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
function NextSteps({ cid, after, onPick }: { cid: string; after: string; onPick: (t: string) => void }) {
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
