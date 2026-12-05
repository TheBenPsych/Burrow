import { useEffect, useMemo, useState } from "react";
import { ArtifactItem, api, fmtAgo } from "../api";
import { TYPE_LABEL } from "../artifacts";
import { frameDoc } from "../components/ArtifactPanel";
import { ErrorNote } from "../components/CopyForClaude";
import { GlyphName, GlyphSvg } from "../components/glyphs";
import { IconSearch } from "../components/icons";
import { OPEN_ART_KEY } from "./Chat";
import { saveDraft } from "../components/ChatKit";

const ICON: Record<ArtifactItem["type"], GlyphName> = { html: "globe", svg: "image", mermaid: "diagram", markdown: "page", code: "code" };
const KINDS: { key: "" | ArtifactItem["type"]; label: string }[] = [
  { key: "", label: "All" }, { key: "html", label: "Web pages" }, { key: "svg", label: "Pictures" },
  { key: "mermaid", label: "Diagrams" }, { key: "markdown", label: "Documents" }, { key: "code", label: "Code" },
];

// v0.76.0 ideas gallery: ready-made starting points. Remix puts the idea in a new chat's box to change before sending.
const IDEAS: { title: string; blurb: string; glyph: GlyphName; prompt: string }[] = [
  { title: "Focus timer", blurb: "A calm 25-minute timer with breaks", glyph: "timer", prompt: "Make a calm focus timer web page: 25 minutes of work, 5 minute breaks, a big ring that empties, start/pause/reset, and a soft sound at the end." },
  { title: "Budget tracker", blurb: "Add spending, see where it goes", glyph: "chart", prompt: "Make a simple monthly budget tracker web page: add an expense with a category, see totals per category as a bar chart, and keep the list saved." },
  { title: "Flashcards", blurb: "Flip cards to learn anything", glyph: "book", prompt: "Make a flashcard web page: I type a front and back for each card, then study them with flip animations and a 'got it / again' score." },
  { title: "Recipe card", blurb: "A printable recipe page", glyph: "page", prompt: "Make a printable recipe card page for a recipe I'll describe: ingredients with servings that scale, steps with checkboxes, and a clean print layout. Recipe: " },
  { title: "Habit grid", blurb: "Tick off each day", glyph: "clipboard", prompt: "Make a habit tracker web page: up to 5 habits, a grid of days for this month to tick, streak counts, saved between visits." },
  { title: "Trip planner", blurb: "Days, places and a packing list", glyph: "globe", prompt: "Make a trip planner page with a day-by-day plan, a map-free list of places with notes, and a packing checklist. The trip: " },
  { title: "Mini game", blurb: "A small arcade game to play", glyph: "dice", prompt: "Make a small arcade game web page: a little ship dodges falling rocks, arrow keys to move, a score, speeding up over time, and a restart button." },
  { title: "Decision helper", blurb: "Compare options side by side", glyph: "sliders", prompt: "Make a decision page that compares my options side by side with pros, cons and a score, and buttons to pick one. My options: " },
  { title: "Flowchart", blurb: "A diagram of steps", glyph: "diagram", prompt: "Draw a clear flowchart diagram of this process: " },
  { title: "Party invite", blurb: "A pretty invitation page", glyph: "sparkles", prompt: "Make a pretty one-page party invitation with the date, time, place and an RSVP button. Details: " },
  { title: "Workout plan", blurb: "A week of exercises", glyph: "heart", prompt: "Make a one-week beginner workout plan page with each day's exercises, sets, rest times and checkboxes." },
  { title: "Logo sketch", blurb: "A simple SVG logo", glyph: "image", prompt: "Draw a simple, modern SVG logo for: " },
];

/** v0.20.0: every page, picture, diagram, document and code file the AI has made, across all chats (like Claude). */
export function ArtifactsPage({ go }: { go: (page: string, id?: string) => void }) {
  const [items, setItems] = useState<ArtifactItem[] | null>(null);
  const [q, setQ] = useState("");
  const [kind, setKind] = useState<"" | ArtifactItem["type"]>("");
  const [err, setErr] = useState("");
  const [tab, setTab] = useState<"mine" | "ideas">("mine");
  const remix = (prompt: string) => { saveDraft("home", prompt); go("chat"); };
  useEffect(() => {
    api.artifacts().then(setItems).catch((e) => { setItems([]); setErr("Couldn't list your artifacts: " + ((e as Error).message || "unknown error")); });
  }, []);
  const shown = useMemo(() => (items || []).filter((a) => (!kind || a.type === kind)
    && (!q.trim() || `${a.title} ${a.chat_title}`.toLowerCase().includes(q.trim().toLowerCase()))), [items, q, kind]);
  const open = (a: ArtifactItem) => {
    try { sessionStorage.setItem(OPEN_ART_KEY, JSON.stringify({ cid: a.conversation_id, id: a.id })); } catch { /* private window */ }
    go("chat", a.conversation_id);
  };
  return (
    <div className="page calm-page">
      <div className="calm-inner wide">
        <div className="calm-head"><h1>Artifacts</h1></div>
        <p className="calm-lead">Pages, pictures, diagrams, documents and code the AI made in your chats. Click one to open it next to its chat.</p>
        <div className="tabs art-tabs">
          <button className={tab === "mine" ? "on" : ""} onClick={() => setTab("mine")}>Your artifacts</button>
          <button className={tab === "ideas" ? "on" : ""} onClick={() => setTab("ideas")}>Ideas</button>
        </div>
        {tab === "ideas" ? <div className="art-grid ideas-grid">
          {IDEAS.map((i) => (
            <div key={i.title} className="art-tile idea-tile">
              <div className="art-thumb"><span className="art-thumb-ico"><GlyphSvg name={i.glyph} /></span></div>
              <div className="art-tile-txt"><strong>{i.title}</strong><span>{i.blurb}</span></div>
              <button className="btn small primary" onClick={() => remix(i.prompt)} title="Opens a new chat with this idea in the box, so you can change it first">Remix</button>
            </div>))}
        </div> : <>
        <label className="calm-search"><IconSearch className="ico" />
          <input type="text" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search artifacts…" aria-label="Search artifacts" /></label>
        <div className="kind-row" role="tablist">
          {KINDS.map((k) => <button key={k.key} role="tab" aria-selected={kind === k.key} className={kind === k.key ? "on" : ""}
            onClick={() => setKind(k.key)}>{k.label}</button>)}
        </div>
        {err && <ErrorNote>{err}</ErrorNote>}
        {items === null ? <div className="art-grid">{[0, 1, 2, 3, 4, 5].map((i) => <div key={i} className="art-tile skel" />)}</div>
          : shown.length === 0 ? <div className="empty">{items.length ? "Nothing matches that." : <>No artifacts yet. Ask for a web page, a diagram or a
            little game in any chat, and it shows up here.</>}</div>
          : <div className="art-grid">
            {shown.map((a) => (
              <button key={a.conversation_id + a.id} className="art-tile" onClick={() => open(a)} title={`${a.title}\nfrom "${a.chat_title}"`}>
                <div className="art-thumb">
                  {a.preview && a.type === "svg"
                    ? <img alt="" loading="lazy" src={"data:image/svg+xml;charset=utf-8," + encodeURIComponent(a.preview)} />
                    : a.preview && a.type === "html"
                      ? <iframe title={a.title} tabIndex={-1} loading="lazy" sandbox="" srcDoc={frameDoc(a.preview, "html")} />
                      : <span className="art-thumb-ico"><GlyphSvg name={ICON[a.type]} /></span>}
                </div>
                <div className="art-tile-txt">
                  <strong>{a.title}</strong>
                  <span>{TYPE_LABEL[a.type]}{a.type === "code" && a.language ? ` · ${a.language}` : ""}{a.versions > 1 ? ` · ${a.versions} versions` : ""} · {fmtAgo(a.updated_at)}</span>
                  <span className="from">in {a.chat_title}</span>
                </div>
              </button>
            ))}
          </div>}
        </>}
      </div>
    </div>
  );
}
