import { useCallback, useEffect, useState } from "react";
import { req } from "../api";
import { KitCard, KitStatus } from "../components/KitCard";
import { IconDownload, IconTrash } from "../components/icons";
import { ErrorNote } from "../components/CopyForClaude";
import { BookPlayer } from "../components/Audiobook";

type Kind = "music" | "sfx";
type Book = { id: string; state: string; status: string; title?: string; error: string; done: number; total: number; file: string; minutes?: number; feeling: boolean };
type Track = { id: string; kind: Kind; title: string; prompt: string; lyrics: string; seconds: number; conversation_id: string; created_at: number; params: { ogg?: string } };
type Job = { id: string; kit: string; label: string; state: string; status: string; error: string; params: { title?: string } };
const LIVE = ["queued", "preparing", "running"];

/** v0.39.0 sidebar page "Music & sounds": songs (with singing or instrumental) and sound effects. */
export function SoundsPage() {
  const [kits, setKits] = useState<Record<Kind | "music_long", KitStatus> | null>(null);
  const [tab, setTab] = useState<Kind | "listen">("music");
  const [tracks, setTracks] = useState<Track[]>([]);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [err, setErr] = useState("");
  const reload = useCallback(() => {
    req<{ kits: Record<Kind | "music_long", KitStatus> }>("GET", "/api/music/status").then((r) => setKits(r.kits)).catch((e) => setErr(e.message));
    req<Track[]>("GET", "/api/music/tracks").then(setTracks).catch(() => {});
  }, []);
  useEffect(() => { reload(); }, [reload]);
  const live = jobs.some((j) => LIVE.includes(j.state));
  const downloading = !!kits && Object.values(kits).some((k) => k.downloading);
  useEffect(() => {
    let was = live;
    const tick = () => req<Job[]>("GET", "/api/music/jobs").then((js) => {
      const now = js.some((j) => LIVE.includes(j.state));
      if (was && !now) reload();
      was = now; setJobs(js);
    }).catch(() => {});
    tick();
    if (!live && !downloading) return;
    const t = setInterval(() => { tick(); if (downloading) reload(); }, 1500);
    return () => clearInterval(t);
  }, [live, downloading, reload]);

  const kit = tab === "listen" ? undefined : kits?.[tab];
  const mine = tracks.filter((t) => t.kind === tab);
  return (
    <>
      <div className="topbar"><h1>Music & sounds</h1></div>
      <div className="page narrow">
        <p className="muted" style={{ marginTop: 0 }}>Make songs with singing, background music for your stories, and sound
          effects (also for Minecraft mods). Everything is made on your PC with your graphics card, one thing at a time,
          and the chat model steps aside while it works.</p>
        <div className="seg" style={{ maxWidth: 520, marginBottom: 14 }}>
          <button className={tab === "music" ? "on" : ""} onClick={() => setTab("music")}>Songs and music</button>
          <button className={tab === "sfx" ? "on" : ""} onClick={() => setTab("sfx")}>Sound effects</button>
          <button className={tab === "listen" ? "on" : ""} onClick={() => setTab("listen")}>Listen to anything</button>
        </div>
        {tab === "listen" && <ListenTab />}
        {tab !== "listen" && <>
        {err && <ErrorNote>{err}</ErrorNote>}
        {kit && !kit.ready && <KitCard kit={kit} installUrl={`/api/music/install/${tab}`} onChanged={reload} primary />}
        {kit?.ready && <MakeForm kind={tab} long={tab === "music" && !!kits?.music_long?.ready} onStarted={(j) => setJobs((js) => [j, ...js])} />}
        {tab === "music" && kit?.ready && kits?.music_long && !kits.music_long.ready &&
          <KitCard kit={kits.music_long} installUrl="/api/music/install/music_long" onChanged={reload} />}
        {jobs.filter((j) => (j.kit === tab || (tab === "music" && j.kit === "music_long")) && (LIVE.includes(j.state) || j.state === "error")).map((j) => (
          <div key={j.id} className="card" style={{ padding: 12, marginTop: 10 }}>
            {LIVE.includes(j.state)
              ? <div className="row" style={{ gap: 10 }}><span className="spinner" /><span className="grow">{j.status}</span>
                <button className="btn small ghost" onClick={() => req("POST", `/api/music/jobs/${j.id}/cancel`)}>Stop</button></div>
              : <ErrorNote>{j.error}</ErrorNote>}
          </div>
        ))}
        <h3 style={{ marginTop: 22 }}>{tab === "music" ? "Your songs and music" : "Your sound effects"}</h3>
        {mine.length === 0 && <p className="muted">Nothing here yet.</p>}
        <div className="stack">
          {mine.map((t) => <TrackRow key={t.id} t={t} onDelete={() => req("DELETE", `/api/music/tracks/${t.id}`).then(reload)} />)}
        </div>
        </>}
      </div>
    </>
  );
}

function MakeForm({ kind, long, onStarted }: { kind: Kind; long?: boolean; onStarted: (j: Job) => void }) {
  const [aiWrites, setAiWrites] = useState(true);
  const [idea, setIdea] = useState("");
  const [tags, setTags] = useState("");
  const [lyrics, setLyrics] = useState("");
  const [prompt, setPrompt] = useState("");
  const [seconds, setSeconds] = useState(kind === "music" ? 60 : 6);
  const [instrumental, setInstrumental] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  useEffect(() => { setSeconds(kind === "music" ? 60 : 6); }, [kind]);
  const make = async () => {
    setBusy(true); setErr("");
    try {
      onStarted(await req<Job>("POST", "/api/music/make", { kind, idea, tags, lyrics, prompt, seconds, instrumental, ai_writes: aiWrites }));
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const can = aiWrites ? idea.trim() : kind === "music" ? tags.trim() : prompt.trim();
  return (
    <div className="card" style={{ padding: 14 }}>
      <label className="row" style={{ gap: 8, marginBottom: 10 }}>
        <input type="checkbox" checked={aiWrites} onChange={(e) => setAiWrites(e.target.checked)} />
        Let the AI write it from my idea</label>
      {aiWrites
        ? <label className="field"><span>{kind === "music" ? "What should it sound like?" : "What's the sound?"}</span>
          <textarea className="tool-box" rows={2} value={idea} onChange={(e) => setIdea(e.target.value)} placeholder={kind === "music"
            ? "A sad folk song about a fox who lost her way home, sung by a woman" : "A heavy wooden door creaking open in a stone castle"} /></label>
        : kind === "music"
          ? <label className="field"><span>Style (comma-separated)</span>
            <input type="text" value={tags} onChange={(e) => setTags(e.target.value)} placeholder="folk, acoustic guitar, female vocal, melancholic, slow" /></label>
          : <label className="field"><span>Sound description</span>
            <input type="text" value={prompt} onChange={(e) => setPrompt(e.target.value)} placeholder="footsteps on gravel, slow, outdoors, close" /></label>}
      {kind === "music" && <>
        <label className="field" style={{ marginTop: 8 }}><span>Lyrics (optional{aiWrites ? ": leave empty and the AI writes them" : ""})</span>
          <textarea rows={4} value={lyrics} disabled={instrumental} onChange={(e) => setLyrics(e.target.value)}
            placeholder={"[Verse]\nYour words here\n\n[Chorus]\n..."} /></label>
        <label className="row" style={{ gap: 8, marginTop: 6 }}>
          <input type="checkbox" checked={instrumental} onChange={(e) => setInstrumental(e.target.checked)} /> No singing (instrumental)</label>
      </>}
      <label className="field" style={{ marginTop: 8, maxWidth: 260 }}><span>Length: {seconds >= 120 ? `${Math.floor(seconds / 60)} min ${seconds % 60 ? `${seconds % 60} s` : ""}` : `${seconds} seconds`}{kind === "music" && seconds > 240 ? " (full-song model)" : ""}</span>
        <input type="range" min={kind === "music" ? 10 : 3} max={kind === "music" ? (long ? 600 : 240) : 60} step={kind === "music" ? 5 : 1}
          value={seconds} onChange={(e) => setSeconds(Number(e.target.value))} /></label>
      {err && <ErrorNote>{err}</ErrorNote>}
      <div className="row" style={{ marginTop: 10 }}>
        <button className="btn primary" disabled={busy || !can} onClick={make}>
          {busy ? <><span className="spinner" /> {aiWrites ? "The AI is writing it…" : "Starting…"}</> : kind === "music" ? "Make it" : "Make the sound"}</button>
      </div>
    </div>
  );
}

function TrackRow({ t, onDelete }: { t: Track; onDelete: () => void }) {
  const [open, setOpen] = useState(false);
  const src = `/api/music/tracks/${t.id}/file`;
  return (
    <div className="card" style={{ padding: 12 }}>
      <div className="row" style={{ gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <strong className="grow">{t.title}</strong>
        <span className="hint">{Math.round(t.seconds)} s</span>
        <a className="icon-btn" href={`${src}?download=true`} title="Download MP3"><IconDownload /></a>
        {t.kind === "sfx" && <a className="btn small ghost" href={`${src}?fmt=ogg&download=true`}
          title="An .ogg copy, the sound format Minecraft mods use">.ogg for Minecraft</a>}
        <button className="icon-btn" title="Delete" onClick={onDelete}><IconTrash /></button>
      </div>
      <audio controls preload="none" src={src} style={{ width: "100%", marginTop: 6 }} />
      {(t.prompt || t.lyrics) && <button className="btn small ghost" onClick={() => setOpen(!open)}>{open ? "Hide words" : "Show words"}</button>}
      {open && <div className="hint" style={{ whiteSpace: "pre-wrap", marginTop: 6 }}>{t.prompt}{t.lyrics && t.lyrics !== "[Instrumental]" ? `\n\n${t.lyrics}` : ""}</div>}
    </div>
  );
}

/** v0.45.0 listen to anything: an article, a web page or a document (PDF, Word, EPUB, text) read aloud as an MP3. */
function ListenTab() {
  const [from, setFrom] = useState<"file" | "url" | "text">("file");
  const [text, setText] = useState("");
  const [url, setUrl] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [feeling, setFeeling] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [books, setBooks] = useState<Book[]>([]);
  const load = useCallback(() => req<Book[]>("GET", "/api/audiobooks").then(setBooks).catch(() => {}), []);
  useEffect(() => { load(); }, [load]);
  const live = books.some((b) => b.state === "working");
  useEffect(() => {
    if (!live) return;
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
  }, [live, load]);
  const go = async () => {
    setBusy(true); setErr("");
    try {
      const body: Record<string, unknown> = { title, feeling };
      if (from === "text") body.text = text;
      if (from === "url") body.url = url;
      if (from === "file" && file) {
        const b64 = await new Promise<string>((ok, bad) => {
          const r = new FileReader();
          r.onload = () => ok(String(r.result).split(",")[1] || "");
          r.onerror = () => bad(new Error("Couldn't read the file"));
          r.readAsDataURL(file);
        });
        body.file_name = file.name; body.file_b64 = b64;
      }
      await req("POST", "/api/audiobooks/listen", body);
      setText(""); setUrl(""); setFile(null); setTitle(""); load();
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const can = from === "text" ? text.trim().length > 20 : from === "url" ? /^https?:\/\//.test(url.trim()) : !!file;
  return (
    <>
      <div className="card" style={{ padding: 14 }}>
        <p className="hint" style={{ marginTop: 0 }}>Turn an article, a web page or a document into an MP3 you can listen to anywhere:
          on a walk, in the car, on your phone.</p>
        <div className="seg" style={{ maxWidth: 420, marginBottom: 10 }}>
          <button className={from === "file" ? "on" : ""} onClick={() => setFrom("file")}>A file</button>
          <button className={from === "url" ? "on" : ""} onClick={() => setFrom("url")}>A web page</button>
          <button className={from === "text" ? "on" : ""} onClick={() => setFrom("text")}>Paste text</button>
        </div>
        {from === "file" && <label className="field"><span>PDF, Word, EPUB or text file</span>
          <input type="file" accept=".pdf,.docx,.epub,.odt,.txt,.md,.html,.htm,.rtf" onChange={(e) => setFile(e.target.files?.[0] || null)} /></label>}
        {from === "url" && <label className="field"><span>Link to the article</span>
          <input type="text" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://…" /></label>}
        {from === "text" && <label className="field"><span>The text</span>
          <textarea rows={6} value={text} onChange={(e) => setText(e.target.value)} placeholder="Paste anything you'd like to hear." /></label>}
        <label className="field" style={{ marginTop: 8 }}><span>Name (optional)</span>
          <input type="text" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Found by itself when empty" /></label>
        <label className="row" style={{ gap: 8, marginTop: 8 }}><input type="checkbox" checked={feeling} onChange={(e) => setFeeling(e.target.checked)} />
          Read with feeling (the expressive voice; uses the graphics card, slower)</label>
        {err && <ErrorNote>{err}</ErrorNote>}
        <div className="row" style={{ marginTop: 10 }}>
          <button className="btn primary" disabled={busy || !can || live} onClick={go}>{busy ? <><span className="spinner" /> Reading the text…</> : "Make the MP3"}</button>
          {live && <span className="hint" style={{ marginLeft: 10 }}>One at a time: wait for the one below to finish.</span>}
        </div>
      </div>
      <h3 style={{ marginTop: 22 }}>Your recordings</h3>
      {books.length === 0 && <p className="muted">Nothing here yet. (Finished ones stay here, and each remembers where you stopped.)</p>}
      <div className="stack">
        {books.map((b) => (
          <div key={b.id} className="card" style={{ padding: 12 }}>
            <div className="row" style={{ gap: 8, alignItems: "center" }}>
              <strong className="grow">{b.title || "Reading"}</strong>
              {b.state === "done" && <span className="hint">{b.minutes} min</span>}
              {b.state === "done" && <a className="icon-btn" href={`/api/audiobooks/${b.id}/file`} title="Download MP3"><IconDownload /></a>}
              {b.state === "done" && <button className="icon-btn" title="Delete" onClick={() => req("DELETE", `/api/audiobooks/${b.id}`).then(load)}><IconTrash /></button>}
              {b.state === "working" && <button className="btn small ghost" onClick={() => req("POST", `/api/audiobooks/${b.id}/cancel`).then(load)}>Stop</button>}
            </div>
            {b.state === "working" && <div className="row" style={{ gap: 10, marginTop: 6 }}><span className="spinner" /><span>{b.status}</span></div>}
            {b.state === "error" && <ErrorNote>{b.error}</ErrorNote>}
            {b.state === "done" && <BookPlayer book={b} />}
          </div>
        ))}
      </div>
    </>
  );
}
