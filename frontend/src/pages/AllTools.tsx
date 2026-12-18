import { ReactNode, useEffect, useMemo, useState } from "react";
import { req } from "../api";
import { startChatWith } from "../components/ChatKit";
import {
  IconBook, IconBox, IconBulb, IconCheck, IconCode, IconCube, IconFilm, IconGlobe, IconImage, IconMusic, IconPad, IconPixels,
  IconSearch, IconShapes, IconSpark, IconUsers, IconVideo, IconWand, IconChart, IconSliders, IconPalette,
} from "../components/icons";

// v0.80.0 chat-first Burrow: the sidebar shows only what Claude shows (Chats, Projects, Artifacts). Every other page
// lives here, grouped, each with what you can say in a chat instead. Nothing was removed: the chat opens these
// pages for you, and this page is for when you'd rather click.

let lastReady: Record<string, boolean> = {};  // kept between openings, so the drawer doesn't change under your mouse

type Tool = { key: string; label: string; say: string; icon: ReactNode; badge?: number };

export function AllToolsPage({ go, inboxOpen = 0, modelUpdates = 0, newerSetups = 0 }: {
  go: (page: string, id?: string) => void; inboxOpen?: number; modelUpdates?: number; newerSetups?: number;
}) {
  const [q, setQ] = useState("");
  // v1.1.3 (Ben: "make sure suggestions only show if we have the model"): a tool whose model isn't installed shows
  // "Get a model first" instead of an example to ask, so an Ask never ends in something that can't work.
  const [ready, setReady] = useState<Record<string, boolean>>(lastReady);
  useEffect(() => {
    req<Record<string, boolean>>("GET", "/api/tools/ready").then((r) => { lastReady = r; setReady(r); }).catch(() => undefined);
  }, []);
  const usable = (key: string) => ready[key] !== false;
  const groups: { name: string; tools: Tool[] }[] = useMemo(() => [
    { name: "Make", tools: [
      { key: "image", label: "Pictures", say: "Draw a fox in the snow", icon: <IconImage /> },
      { key: "studio", label: "Photo studio", say: "Brighten my photo and clean up the grain", icon: <IconWand /> },
      { key: "video", label: "Video", say: "Make a 5 second clip of a campfire at night", icon: <IconVideo /> },
      { key: "av", label: "Video and audio", say: "Add subtitles to my clip", icon: <IconFilm /> },
      { key: "sounds", label: "Music and sounds", say: "Make a calm piano loop", icon: <IconMusic /> },
      { key: "design", label: "Design", say: "Make a logo for my stream", icon: <IconShapes /> },
      { key: "colorize", label: "Manga Colorizer", say: "Colour my manga chapter", icon: <IconPalette /> },
      { key: "3d", label: "3D", say: "Make a 3D treasure chest", icon: <IconBox /> },
    ] },
    { name: "Build", tools: [
      { key: "code", label: "Code", say: "Help me fix this script", icon: <IconCode /> },
      { key: "minecraft", label: "Minecraft", say: "Make a Minecraft mod that adds copper tools", icon: <IconCube /> },
      { key: "games", label: "Game maker", say: "Make a tiny platformer game", icon: <IconPad /> },
      { key: "gameart", label: "Game art", say: "Make a 16-colour tileset for a forest", icon: <IconPixels /> },
      { key: "designer", label: "Pixel Designer", say: "Build me a cozy spruce cabin in Minecraft", icon: <IconCube /> },
      { key: "apps", label: "Apps and bots", say: "Make a Discord bot that rolls dice", icon: <IconGlobe /> },
      { key: "browser", label: "Browser", say: "Read this page and sum it up for me", icon: <IconGlobe /> },
    ] },
    { name: "Everyday", tools: [
      { key: "write", label: "Write", say: "Help me tidy up my chapter", icon: <IconBook /> },
      { key: "characters", label: "Characters", say: "Make a new character for my story", icon: <IconUsers /> },
      { key: "learn", label: "Learn", say: "Teach me some Japanese", icon: <IconBulb /> },
      { key: "helpers", label: "Helpers", say: "Plan dinners for this week", icon: <IconCheck /> },
      { key: "library", label: "Library", say: "Show me everything I've made this week", icon: <IconImage /> },
      { key: "inbox", label: "Inbox", say: "Things the AI is waiting on you for", icon: <IconCheck />, badge: inboxOpen },
    ] },
    { name: "Your setup", tools: [
      { key: "models", label: "Models", say: "Get me a faster story model", icon: <IconBox />, badge: modelUpdates },
      { key: "setups", label: "Recommended setups", say: "What fits my PC best?", icon: <IconWand />, badge: newerSetups },
      { key: "training", label: "LoRA training", say: "Train Mira's look so she always looks the same", icon: <IconSpark /> },
      { key: "compare", label: "Compare models", say: "Which of my models writes better?", icon: <IconChart /> },
      { key: "modeltest", label: "Test models", say: "Which of my models is best at coding?", icon: <IconChart /> },
      { key: "customize", label: "Customize", say: "Add a reply style that sounds like a pirate", icon: <IconSliders /> },
    ] },
  ], [inboxOpen, modelUpdates, newerSetups]);
  const needle = q.trim().toLowerCase();
  const shown = groups.map((g) => ({ ...g, tools: g.tools.filter((t) => !needle || `${t.label} ${t.say}`.toLowerCase().includes(needle)) }))
    .filter((g) => g.tools.length);
  const ask = (say: string) => startChatWith(say, go);
  return (
    <div className="page calm-page">
      <div className="calm-inner wide">
        <div className="calm-head"><h1>All tools</h1></div>
        <p className="calm-lead">Every page Burrow has. You rarely need this: just ask in a chat and Burrow uses the right tool for you.
          Click a tool to open its page, or <b>Ask</b> to start a chat with an example.</p>
        <label className="calm-search"><IconSearch className="ico" />
          <input type="text" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a tool…" aria-label="Find a tool" /></label>
        {shown.length === 0 && <div className="empty">No tool matches that. Try asking in a chat instead.</div>}
        <div className="tools-groups">
          {shown.map((g) => <section key={g.name} className="tools-group">
            <h2>{g.name}</h2>
            {g.tools.map((t) => <div key={t.key} className="tool-tile">
              <button className="tool-open" onClick={() => go(t.key)} title={`Open ${t.label}`}>
                <span className="tool-ico">{t.icon}</span>
                <span className="tool-txt"><b>{t.label}{!!t.badge && <span className="dot-count">{t.badge}</span>}</b>
                  <small>{usable(t.key) ? `"${t.say}"` : "Needs a model first: open it to get one"}</small></span>
              </button>
              {t.key !== "inbox" && usable(t.key) && <button className="btn small ghost" onClick={() => ask(t.say)} title="Start a chat with this in the box">Ask</button>}
            </div>)}
          </section>)}
        </div>
      </div>
    </div>
  );
}
