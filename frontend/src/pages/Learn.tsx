import { useEffect, useRef, useState } from "react";

import { copy, readFileAs } from "../bridges";
import { ErrorNote } from "../components/CopyForClaude";
import { Markdown } from "../components/Markdown";
import { Card, Deck, learnApi, ListenJob, sendFile } from "../learning";
import { pendingFirst } from "./Chat";

type Go = (page: string, id?: string) => void;
type Tab = "tutor" | "teach" | "cards" | "read" | "scan" | "listen" | "pc";
const TABS: [Tab, string][] = [["tutor", "Language tutor"], ["teach", "Teach me"], ["cards", "Flashcards"], ["read", "Read with me"],
  ["scan", "Scan to text"], ["listen", "Watch or listen for me"], ["pc", "PC problem solver"]];
const err = (e: unknown) => (e as Error).message || "Something went wrong.";

/** v0.66.0 Learn page: learning and reading helpers. */
export function LearnPage({ id, go }: { id: string | null; go: Go }) {
  const [tab, setTab] = useState<Tab>(() => (TABS.some(([k]) => k === id) ? id as Tab : "tutor"));
  return <div className="page calm-page"><div className="calm-inner wide">
    <div className="calm-head"><h1>Learn</h1></div>
    <p className="calm-lead">Learn a language or anything else, read documents with the AI beside you, turn paper and recordings into
      text, and get help with PC problems. All on your own PC.</p>
    <div className="tabs" style={{ flexWrap: "wrap" }}>
      {TABS.map(([k, l]) => <button key={k} className={tab === k ? "on" : ""} onClick={() => { setTab(k); window.location.hash = `#/learn/${k}`; }}>{l}</button>)}
    </div>
    {tab === "tutor" && <Tutor go={go} />}
    {tab === "teach" && <Teach go={go} />}
    {tab === "cards" && <Cards />}
    {tab === "read" && <Read go={go} />}
    {tab === "scan" && <Scan />}
    {tab === "listen" && <Listen />}
    {tab === "pc" && <PcHelp go={go} />}
  </div></div>;
}

function Tutor({ go }: { go: Go }) {
  const [language, setLanguage] = useState("Spanish");
  const [level, setLevel] = useState("beginner");
  const [native, setNative] = useState("English");
  const [focus, setFocus] = useState("");
  const [msg, setMsg] = useState("");
  const start = async () => {
    try { const r = await learnApi.tutor(language, level, native, focus); go("chat", r.conversation.id); } catch (e) { setMsg(err(e)); }
  };
  return <div className="card">
    <p className="hint" style={{ marginTop: 0 }}>Chat in the language you're learning. It talks at your level, gently fixes mistakes and explains
      them in your own language. Afterwards, <b>Flashcards → Make cards from a chat</b> turns the new words into cards.</p>
    <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
      <label className="field"><span>Language</span><input type="text" value={language} onChange={(e) => setLanguage(e.target.value)} /></label>
      <label className="field"><span>My level</span><select value={level} onChange={(e) => setLevel(e.target.value)}>
        {["complete beginner", "beginner", "intermediate", "advanced"].map((l) => <option key={l}>{l}</option>)}</select></label>
      <label className="field"><span>My own language</span><input type="text" value={native} onChange={(e) => setNative(e.target.value)} /></label>
    </div>
    <label className="field"><span>Focus (optional)</span><input type="text" value={focus} onChange={(e) => setFocus(e.target.value)} placeholder="ordering food, a trip to Japan, past tense…" /></label>
    <button className="btn primary" disabled={!language.trim()} onClick={start}>Start practising</button>
    {msg && <ErrorNote style={{ marginTop: 8 }}>{msg}</ErrorNote>}
  </div>;
}

function Teach({ go }: { go: Go }) {
  const [topic, setTopic] = useState("");
  const [level, setLevel] = useState("");
  const [goal, setGoal] = useState("");
  const [msg, setMsg] = useState("");
  const start = async () => {
    try {
      const r = await learnApi.teach(topic, level, goal);
      if (r.first) pendingFirst.set(r.conversation.id, r.first);
      go("chat", r.conversation.id);
    } catch (e) { setMsg(err(e)); }
  };
  return <div className="card">
    <p className="hint" style={{ marginTop: 0 }}>Any topic as a short course: a plan, then one bite-sized lesson at a time with a quick quiz.
      Ask "explain it another way" whenever you like.</p>
    <label className="field"><span>What do you want to learn?</span><input type="text" value={topic} onChange={(e) => setTopic(e.target.value)} placeholder="how electricity works, Python, music theory, budgeting…" /></label>
    <label className="field"><span>What you know already (optional)</span><input type="text" value={level} onChange={(e) => setLevel(e.target.value)} placeholder="nothing yet" /></label>
    <label className="field"><span>Your goal (optional)</span><input type="text" value={goal} onChange={(e) => setGoal(e.target.value)} placeholder="fix my own lights, pass a test…" /></label>
    <button className="btn primary" disabled={!topic.trim()} onClick={start}>Start the course</button>
    {msg && <ErrorNote style={{ marginTop: 8 }}>{msg}</ErrorNote>}
  </div>;
}

function Cards() {
  const [decks, setDecks] = useState<Deck[]>([]);
  const [deck, setDeck] = useState<string | null>(null);
  const [queue, setQueue] = useState<Card[]>([]);
  const [flip, setFlip] = useState(false);
  const [newDeck, setNewDeck] = useState("");
  const [text, setText] = useState("");
  const [msg, setMsg] = useState("");
  const load = () => learnApi.decks().then(setDecks).catch(() => {});
  useEffect(() => { load(); }, []);
  const review = async (d: string) => { setDeck(d); setFlip(false); setQueue(await learnApi.review(d)); };
  const answer = async (knew: boolean) => {
    const c = queue[0];
    await learnApi.grade(c.id, knew);
    setFlip(false);
    setQueue((q) => (knew ? q.slice(1) : [...q.slice(1), c]));
    load();
  };
  if (deck !== null) {
    const c = queue[0];
    return <div className="card" style={{ textAlign: "center" }}>
      <div className="row" style={{ justifyContent: "space-between" }}><strong>{deck}</strong>
        <button className="btn small" onClick={() => { setDeck(null); load(); }}>Done</button></div>
      {!c ? <p style={{ margin: "30px 0" }}>All done for now. Cards come back when it's time to review them.</p> : <>
        <div className="flashcard" onClick={() => setFlip(!flip)} role="button" tabIndex={0}
          onKeyDown={(e) => { if (e.key === " " || e.key === "Enter") { e.preventDefault(); setFlip(!flip); } }}>
          <div className="small faint">{flip ? "Answer" : "Question"} · {queue.length} left</div>
          <div className="flashcard-text">{flip ? c.back : c.front}</div>
          {!flip && <div className="faint small">Tap to see the answer</div>}
        </div>
        {flip && <div className="row" style={{ justifyContent: "center", gap: 10 }}>
          <button className="btn" onClick={() => answer(false)}>Not yet</button>
          <button className="btn primary" onClick={() => answer(true)}>I knew it</button></div>}
      </>}
    </div>;
  }
  return <div className="stack" style={{ gap: 14 }}>
    <div className="card">
      <h2>Your decks</h2>
      <p className="hint" style={{ marginTop: 0 }}>Cards you know come back less and less often; ones you miss come back soon. In any chat, the title menu has
        <b> Make flashcards</b> to turn it into a deck.</p>
      {decks.length === 0 && <p className="hint">No cards yet.</p>}
      {decks.map((d) => <div key={d.deck} className="row" style={{ gap: 8, margin: "6px 0" }}>
        <strong style={{ flex: 1 }}>{d.deck}</strong>
        <span className="faint small">{d.cards} cards · {d.known} known · {d.due} to review</span>
        <button className="btn small primary" disabled={!d.due} onClick={() => review(d.deck)}>Review</button>
        <button className="btn ghost small" onClick={() => learnApi.delDeck(d.deck).then(load)}>Delete</button></div>)}
    </div>
    <div className="card">
      <h2>Make cards yourself</h2>
      <label className="field"><span>Deck name</span><input type="text" value={newDeck} onChange={(e) => setNewDeck(e.target.value)} placeholder="Spanish food words" /></label>
      <label className="field"><span>One card per line: front :: back</span>
        <textarea rows={5} value={text} onChange={(e) => setText(e.target.value)} placeholder={"la manzana :: the apple\nel pan :: the bread"} /></label>
      <button className="btn" disabled={!newDeck.trim() || !text.trim()} onClick={async () => {
        try { const r = await learnApi.addCards(newDeck, text); setMsg(`Added ${r.added} cards.`); setText(""); load(); } catch (e) { setMsg(err(e)); }
      }}>Add cards</button>
      {msg && <p className="small">{msg}</p>}
    </div>
  </div>;
}

function Read({ go }: { go: Go }) {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const open = async (f?: File) => {
    if (!f) return;
    setBusy(true); setMsg("");
    try {
      const r = await sendFile<{ conversation: { id: string }; scanned: boolean }>(`/api/learn/read?name=${encodeURIComponent(f.name)}`, f);
      go("chat", r.conversation.id);
    } catch (e) { setMsg(err(e)); setBusy(false); }
  };
  return <div className="card">
    <p className="hint" style={{ marginTop: 0 }}>Open a PDF and it sits beside a chat. Ask anything about it: each answer uses the pages that matter and
      says which page. Good for manuals, contracts, textbooks and papers. Scanned PDFs can be read too (needs a model that sees pictures).</p>
    <label className="btn primary">{busy ? "Opening…" : "Open a PDF"}
      <input type="file" hidden accept=".pdf,application/pdf" disabled={busy} onChange={(e) => { open(e.target.files?.[0]); e.target.value = ""; }} /></label>
    {msg && <ErrorNote style={{ marginTop: 8 }}>{msg}</ErrorNote>}
  </div>;
}

function Scan() {
  const [pics, setPics] = useState<string[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const run = async () => {
    setBusy(true); setMsg("");
    try { setText((await learnApi.scan(pics)).text); } catch (e) { setMsg(err(e)); } finally { setBusy(false); }
  };
  return <div className="card">
    <p className="hint" style={{ marginTop: 0 }}>Photos of letters, book pages, receipts or handwritten notes become text you can copy or edit. Needs a chat
      model that can see pictures. Add up to 20 pages at once.</p>
    <label className="btn">Add photos
      <input type="file" hidden multiple accept="image/*" onChange={async (e) => {
        const fs = [...(e.target.files || [])].slice(0, 20); e.target.value = "";
        const urls = await Promise.all(fs.map((f) => readFileAs(f, "url")));
        setPics((p) => [...p, ...urls].slice(0, 20));
      }} /></label>
    {pics.length > 0 && <div className="row" style={{ gap: 6, flexWrap: "wrap", margin: "10px 0" }}>
      {pics.map((u, i) => <img key={i} src={u} alt="" style={{ height: 80, borderRadius: 6 }} onClick={() => setPics(pics.filter((_, j) => j !== i))} title="Click to remove" />)}</div>}
    <div><button className="btn primary" disabled={!pics.length || busy} onClick={run}>{busy ? "Reading…" : "Turn into text"}</button></div>
    {msg && <ErrorNote style={{ marginTop: 8 }}>{msg}</ErrorNote>}
    {text && <>
      <textarea rows={14} value={text} onChange={(e) => setText(e.target.value)} style={{ width: "100%", marginTop: 10 }} />
      <button className="btn" onClick={() => copy(text)}>Copy</button></>}
  </div>;
}

function Listen() {
  const [job, setJob] = useState<ListenJob | null>(null);
  const [past, setPast] = useState<{ id: string; name: string; at: number }[]>([]);
  const [showText, setShowText] = useState(false);
  const [msg, setMsg] = useState("");
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => { learnApi.listened().then(setPast).catch(() => {}); return () => window.clearTimeout(timer.current); }, []);
  const poll = (id: string) => {
    timer.current = window.setTimeout(async () => {
      try {
        const j = await learnApi.listenJob(id); setJob(j);
        if (j.state === "running") poll(id); else learnApi.listened().then(setPast).catch(() => {});
      } catch (e) { setMsg(err(e)); }
    }, 2000);
  };
  const start = async (f?: File) => {
    if (!f) return;
    setMsg(""); setShowText(false);
    try { const j = await sendFile<ListenJob>(`/api/learn/listen?name=${encodeURIComponent(f.name)}`, f); setJob(j); poll(j.id); }
    catch (e) { setMsg(err(e)); }
  };
  return <div className="stack" style={{ gap: 14 }}>
    <div className="card">
      <p className="hint" style={{ marginTop: 0 }}>Give it a video or a recording (a lecture, a meeting, a podcast, a voice note). You get a summary, the key
        points, and the parts with times so you can jump to what matters, plus the full transcript. It runs on the processor, so the
        graphics card stays free.</p>
      <label className="btn primary">Pick a video or recording
        <input type="file" hidden accept="video/*,audio/*,.mkv,.mp4,.mp3,.m4a,.wav,.webm,.ogg,.flac" onChange={(e) => { start(e.target.files?.[0]); e.target.value = ""; }} /></label>
      {msg && <ErrorNote style={{ marginTop: 8 }}>{msg}</ErrorNote>}
      {job && job.state === "running" && <p className="small"><span className="spinner" /> {job.status}
        <button className="btn ghost small" onClick={() => learnApi.listenCancel(job.id)}>Stop</button></p>}
      {job?.state === "error" && <ErrorNote style={{ marginTop: 8 }}>{job.error || "It failed."}</ErrorNote>}
    </div>
    {job && job.state === "done" && <div className="card">
      <h2>{job.name}</h2>
      <Markdown text={job.summary} />
      <div className="row" style={{ gap: 8, marginTop: 10 }}>
        <button className="btn" onClick={() => copy(job.summary)}>Copy the summary</button>
        <button className="btn" onClick={() => setShowText(!showText)}>{showText ? "Hide" : "Show"} the transcript</button>
        <button className="btn" onClick={() => copy(job.transcript)}>Copy the transcript</button>
      </div>
      {showText && <pre className="small" style={{ whiteSpace: "pre-wrap", maxHeight: 400, overflow: "auto" }}>{job.transcript}</pre>}
    </div>}
    {past.length > 0 && <div className="card"><h2>Earlier</h2>
      {past.map((p) => <button key={p.id} className="btn ghost" style={{ display: "block" }} onClick={async () => setJob(await learnApi.listenJob(p.id))}>
        {p.name} <span className="faint small">· {new Date(p.at * 1000).toLocaleDateString()}</span></button>)}</div>}
  </div>;
}

function PcHelp({ go }: { go: Go }) {
  const [problem, setProblem] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const start = async () => {
    setBusy(true); setMsg("");
    try {
      const r = await learnApi.pcHelp(problem, error);
      if (r.first) pendingFirst.set(r.conversation.id, r.first);
      go("chat", r.conversation.id);
    } catch (e) { setMsg(err(e)); setBusy(false); }
  };
  return <div className="card">
    <p className="hint" style={{ marginTop: 0 }}>Say what's wrong, and paste any error message. Burrow looks at your PC's basic facts (Windows version,
      memory, free space, graphics card, what's using the most memory; nothing is changed) and walks you through fixing it, one
      step at a time.</p>
    <label className="field"><span>What's wrong?</span><textarea rows={3} value={problem} onChange={(e) => setProblem(e.target.value)} placeholder="My PC got really slow after an update" /></label>
    <label className="field"><span>Error message (optional)</span><textarea rows={4} value={error} onChange={(e) => setError(e.target.value)} /></label>
    <button className="btn primary" disabled={!problem.trim() || busy} onClick={start}>{busy ? "Looking at your PC…" : "Help me fix it"}</button>
    {msg && <ErrorNote style={{ marginTop: 8 }}>{msg}</ErrorNote>}
  </div>;
}

/** Shown beside a Read with me chat: the PDF itself. */
export function ReadingSide({ rid, onClose }: { rid: string; onClose: () => void }) {
  const [info, setInfo] = useState<{ name: string; pages: number; scanned: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  useEffect(() => { learnApi.readInfo(rid).then(setInfo).catch((e) => setMsg(err(e))); }, [rid]);
  return <aside className="thr-panel read-side">
    <div className="row" style={{ justifyContent: "space-between", gap: 8 }}>
      <strong className="small">{info?.name || "Document"}{info ? ` · ${info.pages} pages` : ""}</strong>
      <button className="btn ghost small" onClick={onClose}>Hide</button></div>
    {info?.scanned && <div className="notice small">This PDF is pictures of pages, so the AI can't read it yet.
      <button className="btn small" disabled={busy} onClick={async () => {
        setBusy(true);
        try { const r = await learnApi.scanPdf(rid); setMsg(`Read ${r.pages_read} pages.`); setInfo({ ...info, scanned: false }); }
        catch (e) { setMsg(err(e)); } finally { setBusy(false); }
      }}>{busy ? "Reading the pages…" : "Read the pages"}</button></div>}
    {msg && <p className="small">{msg}</p>}
    <iframe title="Document" src={`/api/learn/read/${rid}/file`} className="read-frame" />
  </aside>;
}
