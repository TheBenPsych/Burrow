import { useCallback, useEffect, useRef, useState } from "react";

import { api, Character, req } from "../api";
import { ErrorNote } from "../components/CopyForClaude";
import { KitCard, KitStatus } from "../components/KitCard";
import "../colorize.css";

// v0.90.0 Manga Colorizer: black-and-white manga pages (one page, a folder, or a .zip/.cbz chapter) in colour.
// Page 1 first with a before/after slider, then the rest, one page at a time. Lines and lettering stay as drawn.

type Page = { n: number; name: string; w: number; h: number; state: string; error: string; colored: string; colored_at: number };
type Book = {
  id: string; title: string; created_at: number; updated?: number; pages: Page[]; refs: string[]; characters: string[];
  settings: { quality: string; bubbles: boolean; prompt: string; seed: number; size: string; chain: boolean };
  done: number; total: number; busy: boolean;
};
type Job = { id: string; state: string; status: string; error: string; page?: number; pages?: number; step: number; steps: number;
  params: { book?: string; pages?: number[] } };
type Status = { pick: "big" | "small"; kits: { big: KitStatus; small: KitStatus } };

const PAGE_RE = /\.(png|jpe?g|webp|bmp|gif|tiff?|zip|cbz)$/i;
const natural = (a: string, b: string) => a.localeCompare(b, undefined, { numeric: true, sensitivity: "base" });
const pageUrl = (b: string, n: number, which: "before" | "after", size = 0, v = 0) =>
  `/api/colorizer/books/${b}/pages/${n}?which=${which}${size ? `&size=${size}` : ""}&v=${v}`;

async function upload(path: string, file: Blob): Promise<any> {
  const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: file });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : `Error ${r.status}`);
  return data;
}

/** Every file in what was dropped, folders included (Firefox and Chrome both give folder entries). */
async function droppedFiles(dt: DataTransfer): Promise<File[]> {
  const out: File[] = [];
  const entries = Array.from(dt.items || []).map((i) => (i as any).webkitGetAsEntry?.()).filter(Boolean);
  if (!entries.length) return Array.from(dt.files || []);
  const walk = async (e: any, path: string): Promise<void> => {
    if (e.isFile) {
      const f: File = await new Promise((ok, bad) => e.file(ok, bad));
      out.push(new File([f], path + f.name, { type: f.type }));
    } else if (e.isDirectory) {
      const reader = e.createReader();
      for (;;) {
        const batch: any[] = await new Promise((ok, bad) => reader.readEntries(ok, bad));
        if (!batch.length) break;
        for (const c of batch) await walk(c, `${path}${e.name}/`);
      }
    }
  };
  for (const e of entries) await walk(e, "");
  return out;
}

export function ColorizerPage({ id, go }: { id: string | null; go: (page: string, id?: string) => void }) {
  const [status, setStatus] = useState<Status | null>(null);
  const [books, setBooks] = useState<Book[]>([]);
  const [book, setBook] = useState<Book | null>(null);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [err, setErr] = useState("");
  const loadStatus = useCallback(() => req<Status>("GET", "/api/colorizer/status").then(setStatus).catch(() => {}), []);
  const loadBooks = useCallback(() => req<Book[]>("GET", "/api/colorizer/books").then(setBooks).catch(() => {}), []);
  const loadBook = useCallback((bid: string) => req<Book>("GET", `/api/colorizer/books/${bid}`).then(setBook)
    .catch(() => { setBook(null); go("colorize"); }), [go]);
  const loadJobs = useCallback(() => req<Job[]>("GET", "/api/colorizer/jobs").then(setJobs).catch(() => {}), []);

  useEffect(() => { loadStatus(); loadBooks(); loadJobs(); }, [loadStatus, loadBooks, loadJobs]);
  useEffect(() => { if (id) loadBook(id); else setBook(null); }, [id, loadBook]);
  const job = jobs.find((j) => ["queued", "preparing", "running"].includes(j.state) && (!book || j.params.book === book.id));
  const downloading = status && (status.kits.big.downloading || status.kits.small.downloading);
  useEffect(() => {  // follow a running job (and downloads) until they finish
    if (!job && !downloading) return;
    const t = setInterval(() => { loadJobs(); if (book) loadBook(book.id); if (downloading) loadStatus(); }, 1500);
    return () => clearInterval(t);
  }, [job?.id, downloading, book?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const lastJob = useRef<string>("");
  useEffect(() => {  // a job just ended: refresh once more and show its error
    if (job) { lastJob.current = job.id; return; }
    if (!lastJob.current) return;
    const ended = jobs.find((j) => j.id === lastJob.current);
    lastJob.current = "";
    if (book) loadBook(book.id);
    loadBooks();
    if (ended?.state === "error") setErr(ended.error);
  }, [job?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const ready = status && (status.kits.big.ready || status.kits.small.ready);
  const newBook = async () => {
    setErr("");
    try { const b = await req<Book>("POST", "/api/colorizer/books", { title: "" }); loadBooks(); go("colorize", b.id); }
    catch (e) { setErr((e as Error).message); }
  };

  return <div className="page calm-page"><div className="calm-inner wide">
    <div className="calm-head"><h1>Manga Colorizer</h1></div>
    <p className="calm-lead">Drop in black-and-white manga pages (one page, a folder, or a .zip/.cbz chapter) and Burrow colours them.
      The line art and lettering stay exactly as drawn. Add a colour reference or pick your characters so everyone keeps the
      same hair, eye and outfit colours on every page.</p>
    {status && !ready && <Setup status={status} onChanged={loadStatus} />}
    {err && <ErrorNote>{err}</ErrorNote>}
    <div className="mc-layout">
      <aside className="mc-books">
        <button className="btn primary small" onClick={newBook}>New chapter</button>
        {books.length === 0 && <p className="hint">No chapters yet.</p>}
        {books.map((b) => <button key={b.id} className={"mc-book" + (book?.id === b.id ? " on" : "")} onClick={() => go("colorize", b.id)}>
          <span className="mc-book-title">{b.title}</span>
          <span className="hint">{b.total ? `${b.done} of ${b.total} coloured` : "No pages yet"}{b.busy ? " · working" : ""}</span>
        </button>)}
      </aside>
      <main className="grow">
        {!book && <div className="empty">Start a <b>New chapter</b>, then drop your pages in. Page 1 is coloured first so you can check
          it before the rest.</div>}
        {book && <Chapter key={book.id} book={book} job={job} ready={!!ready} reload={() => { loadBook(book.id); loadBooks(); }}
          onJob={() => { setErr(""); loadJobs(); }} onError={setErr} onDeleted={() => { loadBooks(); go("colorize"); }} />}
      </main>
    </div>
  </div></div>;
}

function Setup({ status, onChanged }: { status: Status; onChanged: () => void }) {
  const other = status.pick === "big" ? "small" : "big";
  const [showOther, setShowOther] = useState(false);
  return <div className="mc-setup">
    <p className="muted small">One download first. Burrow picked the version that suits your graphics card.</p>
    <KitCard kit={status.kits[status.pick]} installUrl={`/api/colorizer/install?size=${status.pick}`} onChanged={onChanged} primary />
    {!showOther ? <button className="btn ghost small" onClick={() => setShowOther(true)}>Show the other version</button>
      : <KitCard kit={status.kits[other]} installUrl={`/api/colorizer/install?size=${other}`} onChanged={onChanged} />}
  </div>;
}

function Chapter({ book, job, ready, reload, onJob, onError, onDeleted }: {
  book: Book; job?: Job; ready: boolean; reload: () => void; onJob: () => void; onError: (m: string) => void; onDeleted: () => void;
}) {
  const [title, setTitle] = useState(book.title);
  const [adding, setAdding] = useState("");
  const [drag, setDrag] = useState(false);
  const [chars, setChars] = useState<Character[]>([]);
  const [sel, setSel] = useState<number | null>(null);
  const [notes, setNotes] = useState(book.settings.prompt);
  const fileRef = useRef<HTMLInputElement>(null);
  const folderRef = useRef<HTMLInputElement>(null);
  const refRef = useRef<HTMLInputElement>(null);
  useEffect(() => { api.characters().then(setChars).catch(() => {}); }, []);

  const base = `/api/colorizer/books/${book.id}`;
  const put = (body: Record<string, unknown>) => req<Book>("PUT", base, body).then(reload).catch((e) => onError((e as Error).message));
  const addFiles = async (files: File[]) => {
    const list = files.filter((f) => PAGE_RE.test(f.name) && !/(^|\/)(\.|__MACOSX)/.test((f as any).webkitRelativePath || f.name))
      .sort((a, b) => natural((a as any).webkitRelativePath || a.name, (b as any).webkitRelativePath || b.name));
    if (!list.length) { onError("No pictures there. Pages can be PNG, JPG or WebP, or a .zip/.cbz of them."); return; }
    onError("");
    try {
      for (let i = 0; i < list.length; i++) {
        setAdding(`Adding page ${i + 1} of ${list.length}…`);
        await upload(`${base}/pages?name=${encodeURIComponent(list[i].name)}`, list[i]);
      }
    } catch (e) { onError((e as Error).message); }
    setAdding(""); reload();
  };
  const addRef = async (f?: File) => {
    if (!f) return;
    try { await upload(`${base}/refs`, f); reload(); } catch (e) { onError((e as Error).message); }
  };
  const colour = async (body: Record<string, unknown>) => {
    try { await req("POST", `${base}/color`, body); onJob(); reload(); } catch (e) { onError((e as Error).message); }
  };
  const remove = async () => {
    if (!window.confirm(`Delete "${book.title}" and its coloured pages? Your original files elsewhere aren't touched.`)) return;
    try { await req("DELETE", base); onDeleted(); } catch (e) { onError((e as Error).message); }
  };

  const done = book.pages.filter((p) => p.state === "done");
  const todo = book.pages.length - done.length;
  const first = book.pages[0];
  const shown = book.pages.find((p) => p.n === sel) || done[0] || first;
  const inJob = new Set(job?.params.pages || []);
  const picked = new Set(book.characters);

  return <div className="mc-chapter">
    <div className="row" style={{ gap: 8, alignItems: "center" }}>
      <input className="grow mc-title" value={title} onChange={(e) => setTitle(e.target.value)} aria-label="Chapter name"
        onBlur={() => title.trim() && title !== book.title && put({ title })} />
      <button className="btn ghost small" onClick={remove} disabled={!!job}>Delete</button>
    </div>

    <section className="card mc-step">
      <h3>1. Pages <span className="hint">({book.pages.length})</span></h3>
      <input ref={fileRef} type="file" hidden multiple accept="image/png,image/jpeg,image/webp,.zip,.cbz"
        onChange={(e) => { addFiles(Array.from(e.target.files || [])); e.target.value = ""; }} />
      <input ref={folderRef} type="file" hidden multiple {...{ webkitdirectory: "", directory: "" }}
        onChange={(e) => { addFiles(Array.from(e.target.files || [])); e.target.value = ""; }} />
      <div className={"dropzone" + (drag ? " on" : "")} role="button" tabIndex={0}
        onClick={() => !adding && fileRef.current?.click()} onKeyDown={(e) => { if (e.key === "Enter") fileRef.current?.click(); }}
        onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
        onDrop={async (e) => { e.preventDefault(); setDrag(false); if (!adding) addFiles(await droppedFiles(e.dataTransfer)); }}>
        {adding ? <><span className="spinner" /> {adding}</> : "Drop pages, a chapter folder, or a .zip/.cbz here, or click to pick files"}
      </div>
      <div className="row" style={{ gap: 8, marginTop: 8 }}>
        <button className="btn small ghost" disabled={!!adding} onClick={() => folderRef.current?.click()}>Pick a whole folder</button>
        <span className="hint">Pages go in name order (page 2 before page 10).</span>
      </div>
      {book.pages.length > 0 && <div className="mc-strip">
        {book.pages.map((p, i) => <button key={p.n} className={"mc-thumb" + (shown?.n === p.n ? " on" : "")} onClick={() => setSel(p.n)}
          title={`${p.name}${p.error ? ` · ${p.error}` : ""}`}>
          <img src={pageUrl(book.id, p.n, p.state === "done" ? "after" : "before", 160, p.colored_at)} alt={`Page ${i + 1}`} loading="lazy" />
          <span className={"mc-badge " + (inJob.has(p.n) && p.state !== "done" ? "working" : p.state)}>
            {p.state === "done" ? "✓" : inJob.has(p.n) ? "…" : p.state === "error" ? "!" : i + 1}</span>
        </button>)}
      </div>}
    </section>

    <section className="card mc-step">
      <h3>2. Colours <span className="hint">(optional, but it keeps everyone the same)</span></h3>
      <p className="hint">A coloured cover, a character sheet, or any colour picture of the same characters. Several are fine.</p>
      <input ref={refRef} type="file" hidden accept="image/png,image/jpeg,image/webp" onChange={(e) => { addRef(e.target.files?.[0]); e.target.value = ""; }} />
      <div className="row wrap" style={{ gap: 8 }}>
        {book.refs.map((r) => <div key={r} className="mc-ref">
          <img src={`${base}/refs/${r}`} alt="Colour reference" />
          <button className="btn ghost small" title="Remove" onClick={() => req("DELETE", `${base}/refs/${r}`).then(reload).catch(() => {})}>✕</button>
        </div>)}
        <button className="btn small" onClick={() => refRef.current?.click()}>Add a colour reference</button>
      </div>
      {chars.length > 0 && <>
        <p className="hint" style={{ marginTop: 10 }}>Or pick your saved characters: their portrait and colours are used.</p>
        <div className="row wrap" style={{ gap: 6 }}>
          {chars.map((c) => <button key={c.id} className={"chip" + (picked.has(c.id) ? " on" : "")}
            onClick={() => put({ characters: picked.has(c.id) ? book.characters.filter((x) => x !== c.id) : [...book.characters, c.id] })}>
            {c.avatar} {c.name}</button>)}
        </div>
      </>}
      <label className="mc-col" style={{ marginTop: 10, gap: 4 }}>
        <span className="hint">Colour notes (optional), like "sunset light" or "the school uniform is navy blue"</span>
        <input value={notes} maxLength={300} onChange={(e) => setNotes(e.target.value)} onBlur={() => notes !== book.settings.prompt && put({ prompt: notes })} />
      </label>
      <details className="advanced" style={{ marginTop: 10 }}>
        <summary>More options</summary>
        <div className="mc-col" style={{ gap: 8, marginTop: 8 }}>
          <label className="row" style={{ gap: 6 }}><span className="hint">Detail:</span>
            <select value={book.settings.quality} onChange={(e) => put({ quality: e.target.value })}>
              <option value="fast">Quick (about half the time)</option>
              <option value="better">Sharper colours (slower)</option>
            </select></label>
          <label className="row" style={{ gap: 6 }}><input type="checkbox" checked={book.settings.bubbles}
            onChange={(e) => put({ bubbles: e.target.checked })} /> <span className="hint">Keep speech bubbles paper-white</span></label>
          <label className="row" style={{ gap: 6 }}><input type="checkbox" checked={book.settings.chain}
            onChange={(e) => put({ chain: e.target.checked })} />
            <span className="hint">With no reference, use coloured page 1 as the guide for the rest</span></label>
          <button className="btn ghost small" style={{ alignSelf: "flex-start" }} onClick={() => put({ new_seed: true })}>
            Try different colours next time</button>
        </div>
      </details>
    </section>

    <section className="card mc-step">
      <h3>3. Colour</h3>
      {!ready && <p className="hint">Get the colorizer download above first.</p>}
      {job ? <div>
        <div className="row" style={{ gap: 8, alignItems: "center" }}>
          <span className="spinner" /><span className="grow">{job.status}</span>
          <button className="btn small ghost" onClick={() => req("POST", `/api/colorizer/jobs/${job.id}/cancel`).then(onJob).catch(() => {})}>Stop</button>
        </div>
        {!!job.pages && <div className="progress" style={{ marginTop: 8 }}>
          <div style={{ width: `${100 * (((job.page || 1) - 1) + (job.steps ? job.step / job.steps : 0)) / job.pages}%` }} /></div>}
        <p className="hint">Each finished page is saved straight away. If Burrow closes, press Colour the rest to carry on.</p>
      </div> : <div className="row wrap" style={{ gap: 8 }}>
        {first && first.state !== "done" && <button className="btn primary" disabled={!ready} onClick={() => colour({ which: "first" })}>
          Colour page 1 first</button>}
        {first?.state === "done" && todo > 0 && <button className="btn primary" disabled={!ready} onClick={() => colour({ which: "rest" })}>
          Colour the rest ({todo} page{todo === 1 ? "" : "s"})</button>}
        {first && first.state !== "done" && book.pages.length > 1 && <button className="btn" disabled={!ready} onClick={() => colour({ which: "rest" })}>
          Colour all {todo} now</button>}
        {done.length > 0 && todo === 0 && <span className="hint">Every page is coloured.</span>}
        {!first && <span className="hint">Add some pages first.</span>}
      </div>}
    </section>

    {shown && <section className="card mc-step">
      <div className="row" style={{ gap: 8, alignItems: "center" }}>
        <h3 className="grow">{shown.name}</h3>
        {shown.state === "done" && !job && <button className="btn small ghost" disabled={!ready}
          onClick={() => colour({ pages: [shown.n] })}>Redo this page</button>}
        <button className="btn small ghost" onClick={() => req("DELETE", `${base}/pages/${shown.n}`).then(() => { setSel(null); reload(); })
          .catch((e) => onError((e as Error).message))} disabled={inJob.has(shown.n)}>Remove page</button>
      </div>
      {shown.error && <p className="hint" style={{ color: "var(--bad)" }}>{shown.error}</p>}
      {shown.state === "done"
        ? <BeforeAfter before={pageUrl(book.id, shown.n, "before", 1400)} after={pageUrl(book.id, shown.n, "after", 1400, shown.colored_at)} />
        : <img className="mc-single" src={pageUrl(book.id, shown.n, "before", 1400)} alt="Original page" />}
    </section>}

    {done.length > 0 && <section className="card mc-step">
      <h3>Download</h3>
      <div className="row wrap" style={{ gap: 8 }}>
        <a className="btn small" href={`${base}/download?fmt=cbz`} download>Comic file (.cbz)</a>
        <a className="btn small" href={`${base}/download?fmt=zip`} download>Pictures (.zip)</a>
        <a className="btn small" href={`${base}/download?fmt=zip&originals=true`} download>Pictures + originals (.zip)</a>
        <a className="btn small" href={`${base}/download?fmt=pdf`} download>PDF</a>
      </div>
      <p className="hint">{done.length} of {book.pages.length} pages coloured.</p>
    </section>}
  </div>;
}

/** Drag the handle: the original on the left, the coloured page on the right. */
export function BeforeAfter({ before, after }: { before: string; after: string }) {
  const [pos, setPos] = useState(50);
  const box = useRef<HTMLDivElement>(null);
  const move = (x: number) => {
    const r = box.current?.getBoundingClientRect();
    if (r) setPos(Math.max(0, Math.min(100, (100 * (x - r.left)) / r.width)));
  };
  return <div className="mc-ba" ref={box}
    onPointerDown={(e) => { (e.target as HTMLElement).setPointerCapture?.(e.pointerId); move(e.clientX); }}
    onPointerMove={(e) => { if (e.buttons) move(e.clientX); }}>
    <img src={after} alt="Coloured page" draggable={false} />
    <img src={before} alt="Original page" draggable={false} className="mc-ba-before" style={{ clipPath: `inset(0 ${100 - pos}% 0 0)` }} />
    <div className="mc-ba-line" style={{ left: `${pos}%` }}><span>⇆</span></div>
    <span className="mc-ba-tag left">Before</span><span className="mc-ba-tag right">After</span>
    <input type="range" min={0} max={100} value={pos} onChange={(e) => setPos(Number(e.target.value))} aria-label="Before and after" />
  </div>;
}
