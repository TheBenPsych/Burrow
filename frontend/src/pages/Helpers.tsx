import { useEffect, useMemo, useState } from "react";

import { copy, readFileAs } from "../bridges";
import { ErrorNote } from "../components/CopyForClaude";
import { Markdown } from "../components/Markdown";
import { DayEvent, everydayApi, HelperDoc, Receipt, SpendMonth, Sub, Todo } from "../everyday";

type Tab = "today" | "spending" | "meals" | "letter" | "trip" | "shopping" | "job" | "email";
const TABS: [Tab, string][] = [["today", "Calendar & to-dos"], ["spending", "Spending"], ["meals", "Fridge to meals"],
  ["letter", "Forms & letters"], ["trip", "Trip planner"], ["shopping", "Shopping helper"], ["job", "Job applications"], ["email", "Email helper"]];
const err = (e: unknown) => (e as Error).message || "Something went wrong.";
const pad = (n: number) => String(n).padStart(2, "0");
const ymd = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;

/** v0.65.0 Helpers page: the everyday helpers in one place. */
export function HelpersPage({ id }: { id: string | null }) {
  const [tab, setTab] = useState<Tab>(() => (TABS.some(([k]) => k === id) ? id as Tab : "today"));
  return <div className="page calm-page"><div className="calm-inner wide">
    <div className="calm-head"><h1>Helpers</h1></div>
    <p className="calm-lead">Everyday jobs, done with your own chat model on your own PC. Nothing is sent anywhere unless you tick
      "Look it up online", and the email helper never sends anything by itself.</p>
    <div className="tabs" style={{ flexWrap: "wrap" }}>
      {TABS.map(([k, l]) => <button key={k} className={tab === k ? "on" : ""} onClick={() => { setTab(k); window.location.hash = `#/helpers/${k}`; }}>{l}</button>)}
    </div>
    {tab === "today" && <Today />}
    {tab === "spending" && <Spending />}
    {tab !== "today" && tab !== "spending" && <Writer key={tab} kind={tab} />}
  </div></div>;
}

// ------------------------------------------------------------------------------------- calendar and to-dos

function Today() {
  const [month, setMonth] = useState(() => ymd(new Date()).slice(0, 7));
  const [events, setEvents] = useState<DayEvent[]>([]);
  const [todos, setTodos] = useState<Todo[]>([]);
  const [title, setTitle] = useState("");
  const [when, setWhen] = useState("");
  const [todo, setTodo] = useState("");
  const [list, setList] = useState("To-do");
  const [msg, setMsg] = useState("");
  const [info, setInfo] = useState("");
  const load = () => everydayApi.calendar(month).then((r) => { setEvents(r.events); setTodos(r.todos); }).catch((e) => setMsg(err(e)));
  useEffect(() => { load(); }, [month]);
  const addEvent = async () => {
    setMsg("");
    try { await everydayApi.addEvent({ title, start: when }); setTitle(""); setWhen(""); load(); } catch (e) { setMsg(err(e)); }
  };
  const addTodo = async () => {
    if (!todo.trim()) return;
    try { await everydayApi.addTodo(todo, list); setTodo(""); load(); } catch (e) { setMsg(err(e)); }
  };
  const days = useMemo(() => {
    const [y, m] = month.split("-").map(Number);
    const first = new Date(y, m - 1, 1);
    const lead = (first.getDay() + 6) % 7;
    const n = new Date(y, m, 0).getDate();
    return [...Array(lead).fill(null), ...Array.from({ length: n }, (_, i) => `${month}-${pad(i + 1)}`)];
  }, [month]);
  const shift = (d: number) => { const [y, m] = month.split("-").map(Number); const t = new Date(y, m - 1 + d, 1); setMonth(ymd(t).slice(0, 7)); };
  const today = ymd(new Date());
  const lists = [...new Set(["To-do", "Shopping", ...todos.map((t) => t.list)])];
  return <div className="stack" style={{ gap: 14 }}>
    {msg && <ErrorNote>{msg}</ErrorNote>}
    <div className="card">
      <h2>Add to the calendar</h2>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <input type="text" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Dentist" aria-label="What" style={{ flex: 2, minWidth: 160 }} />
        <input type="text" value={when} onChange={(e) => setWhen(e.target.value)} placeholder="friday 3pm, or 2026-12-24 18:00" aria-label="When"
          style={{ flex: 2, minWidth: 160 }} onKeyDown={(e) => { if (e.key === "Enter") addEvent(); }} />
        <button className="btn primary" disabled={!title.trim() || !when.trim()} onClick={addEvent}>Add</button>
      </div>
      <p className="faint small" style={{ marginBottom: 0 }}>A pop-up reminds you 15 minutes before (while Burrow is open). You can also just tell
        any chat "remind me to call mum on friday at 6".</p>
    </div>
    <div className="card">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <button className="btn small" onClick={() => shift(-1)}>‹</button>
        <strong>{new Date(month + "-01T12:00").toLocaleDateString(undefined, { month: "long", year: "numeric" })}</strong>
        <button className="btn small" onClick={() => shift(1)}>›</button>
      </div>
      <div className="cal-grid">
        {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => <div key={d} className="cal-head">{d}</div>)}
        {days.map((d, i) => <div key={i} className={"cal-day" + (d === today ? " today" : "") + (d ? "" : " empty")}>
          {d && <span className="cal-n">{Number(d.slice(8))}</span>}
          {d && events.filter((e) => e.start.startsWith(d)).map((e) => <div key={e.id} className="cal-ev" title={e.notes || e.title}>
            {!e.all_day && <b>{e.start.slice(11)} </b>}{e.title}
            <button className="cal-x" aria-label="Delete" onClick={() => everydayApi.delEvent(e.id).then(load)}>×</button></div>)}
        </div>)}
      </div>
      <div className="row" style={{ gap: 8, marginTop: 10 }}>
        <a className="btn small" href="/api/everyday/calendar.ics" download>Save as a calendar file (.ics)</a>
        <label className="btn small">Add from a calendar file
          <input type="file" hidden accept=".ics,text/calendar" onChange={async (e) => {
            const f = e.target.files?.[0]; e.target.value = "";
            if (f) { try { const r = await everydayApi.importIcs(await readFileAs(f, "text")); setMsg(""); load(); setInfo(`Added ${r.added} events.`); } catch (er) { setMsg(err(er)); } }
          }} /></label>
      </div>
      {info && <p className="small">{info}</p>}
      <p className="faint small">Google Calendar and Outlook can both save and open .ics files.</p>
    </div>
    <div className="card">
      <h2>Lists</h2>
      <div className="row" style={{ gap: 8 }}>
        <select value={list} onChange={(e) => setList(e.target.value)} aria-label="Which list">{lists.map((l) => <option key={l}>{l}</option>)}</select>
        <input type="text" value={todo} onChange={(e) => setTodo(e.target.value)} placeholder="Add something…" style={{ flex: 1 }}
          onKeyDown={(e) => { if (e.key === "Enter") addTodo(); }} aria-label="New item" />
        <button className="btn" onClick={addTodo}>Add</button>
      </div>
      {lists.map((l) => {
        const items = todos.filter((t) => t.list === l);
        if (!items.length) return null;
        return <div key={l} style={{ marginTop: 10 }}><strong className="small">{l}</strong>
          {items.map((t) => <label key={t.id} className="row small" style={{ gap: 8, opacity: t.done ? 0.55 : 1 }}>
            <input type="checkbox" checked={t.done} onChange={(e) => everydayApi.tick(t.id, e.target.checked).then(load)} />
            <span style={{ textDecoration: t.done ? "line-through" : undefined, flex: 1 }}>{t.text}{t.due && <span className="faint"> · by {t.due}</span>}</span>
            <button className="btn ghost small" onClick={() => everydayApi.delTodo(t.id).then(load)}>Remove</button></label>)}
        </div>;
      })}
      {todos.some((t) => t.done) && <button className="btn small" style={{ marginTop: 8 }} onClick={() => everydayApi.clearDone().then(load)}>Clear ticked items</button>}
    </div>
  </div>;
}

// ------------------------------------------------------------------------------------- spending

function Spending() {
  const [data, setData] = useState<SpendMonth | null>(null);
  const [month, setMonth] = useState("");
  const [r, setR] = useState<Receipt>({ shop: "", date: ymd(new Date()), total: 0, category: "Food", items: [] });
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const load = () => everydayApi.spending(month).then(setData).catch((e) => setMsg(err(e)));
  useEffect(() => { load(); }, [month]);
  const read = async (f?: File) => {
    if (!f) return;
    setBusy(true); setMsg("");
    try { const out = await everydayApi.readReceipt({ images: [await readFileAs(f, "url")] }); setR({ ...r, ...out.extra.receipt, date: out.extra.receipt.date || r.date }); }
    catch (e) { setMsg(err(e)); } finally { setBusy(false); }
  };
  const add = async () => {
    try { await everydayApi.addSpend({ day: r.date, shop: r.shop, total: Number(r.total), category: r.category, items: r.items }); setR({ ...r, shop: "", total: 0, items: [] }); load(); }
    catch (e) { setMsg(err(e)); }
  };
  const max = Math.max(1, ...Object.values(data?.by_category || {}));
  return <div className="stack" style={{ gap: 14 }}>
    <div className="card">
      <h2>Add spending</h2>
      <label className="btn">{busy ? "Reading…" : "Read a receipt photo"}
        <input type="file" hidden accept="image/*" disabled={busy} onChange={(e) => { read(e.target.files?.[0]); e.target.value = ""; }} /></label>
      <p className="faint small">Needs a chat model that can see pictures. You can always type it in below.</p>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <input type="date" value={r.date} onChange={(e) => setR({ ...r, date: e.target.value })} aria-label="Date" />
        <input type="text" value={r.shop} onChange={(e) => setR({ ...r, shop: e.target.value })} placeholder="Shop" aria-label="Shop" />
        <input type="number" step="0.01" value={r.total || ""} onChange={(e) => setR({ ...r, total: Number(e.target.value) })} placeholder="Total" aria-label="Total" style={{ width: 110 }} />
        <select value={r.category} onChange={(e) => setR({ ...r, category: e.target.value })} aria-label="Category">
          {(data?.categories || ["Other"]).map((c) => <option key={c}>{c}</option>)}</select>
        <button className="btn primary" disabled={!r.total} onClick={add}>Add</button>
      </div>
      {r.items.length > 0 && <div className="faint small" style={{ marginTop: 6 }}>{r.items.length} items read: {r.items.slice(0, 6).map((i) => i.name).join(", ")}{r.items.length > 6 ? "…" : ""}</div>}
      {msg && <ErrorNote style={{ marginTop: 8 }}>{msg}</ErrorNote>}
    </div>
    {data && <div className="card">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h2 style={{ margin: 0 }}>Spent in {new Date(data.month + "-01T12:00").toLocaleDateString(undefined, { month: "long", year: "numeric" })}: {data.total.toFixed(2)}</h2>
        {data.months.length > 1 && <select value={data.month} onChange={(e) => setMonth(e.target.value)} aria-label="Month">
          {data.months.map((m) => <option key={m}>{m}</option>)}</select>}
      </div>
      {Object.entries(data.by_category).sort((a, b) => b[1] - a[1]).map(([c, v]) => <div key={c} className="spend-bar">
        <span>{c}</span><div><i style={{ width: `${(v / max) * 100}%` }} /></div><b>{v.toFixed(2)}</b></div>)}
      <table className="spend-table"><tbody>
        {data.rows.map((x) => <tr key={x.id}><td>{x.day}</td><td>{x.shop}</td><td>{x.category}</td><td style={{ textAlign: "right" }}>{x.total.toFixed(2)}</td>
          <td><button className="btn ghost small" onClick={() => everydayApi.delSpend(x.id).then(load)}>Remove</button></td></tr>)}
      </tbody></table>
      {data.rows.length === 0 && <p className="hint">Nothing yet this month.</p>}
      <a className="btn small" href="/api/everyday/spending.csv" download style={{ marginTop: 8 }}>Save for a spreadsheet (.csv)</a>
    </div>}
    <Subscriptions onAdded={load} />
  </div>;
}

/** v0.97.0 (batch 17, 15) repeating charges found in the spending, so forgotten subscriptions stand out. */
function Subscriptions({ onAdded }: { onAdded: () => void }) {
  const [data, setData] = useState<{ subs: Sub[]; per_year: number } | null>(null);
  const [note, setNote] = useState("");
  const load = () => everydayApi.subs().then(setData).catch((e) => setNote(err(e)));
  useEffect(() => { load(); }, []);
  const statement = async (f?: File) => {
    if (!f) return;
    setNote("Reading the statement…");
    try { const r = await everydayApi.statement(await f.text()); setNote(`Read ${r.read} payments out, ${r.added} new.`); load(); onAdded(); }
    catch (e) { setNote(err(e)); }
  };
  const live = (data?.subs || []).filter((s) => !s.stopped);
  return <div className="card">
    <h2>Repeating charges</h2>
    <p className="hint">Subscriptions and other charges that come back every week, month or year, found in your spending.
      Add a bank statement (.csv from your bank's website) to find the ones you've forgotten. It stays on this PC.</p>
    <label className="btn small">Add a bank statement (.csv)
      <input type="file" hidden accept=".csv,.tsv,text/csv" onChange={(e) => { statement(e.target.files?.[0]); e.target.value = ""; }} /></label>
    {note && <p className="faint small">{note}</p>}
    {data && live.length > 0 && <p style={{ marginTop: 10 }}><b>About {data.per_year.toFixed(2)} a year</b> across {live.length} repeating charge{live.length === 1 ? "" : "s"}.</p>}
    {data && live.length === 0 && <p className="hint">None found yet. Burrow needs two or more charges from the same place.</p>}
    <table className="spend-table"><tbody>
      {(data?.subs || []).map((s) => <tr key={s.key} style={{ opacity: s.stopped ? 0.55 : 1 }}>
        <td>{s.name}{s.price_up > 0 && <span className="faint small"> · price up {s.price_up.toFixed(2)}</span>}
          {s.stopped && <span className="faint small"> · looks stopped</span>}</td>
        <td>{s.amount.toFixed(2)} every {s.every}</td>
        <td className="faint small">{s.per_year.toFixed(2)} a year · next {s.next}</td>
        <td style={{ whiteSpace: "nowrap" }}>{!s.stopped && <>
          <button className="btn ghost small" onClick={() => everydayApi.remindSub(s.key).then((r) => setNote(r.note)).catch((e) => setNote(err(e)))}>Remind me to cancel</button>
          <button className="btn ghost small" onClick={() => everydayApi.keepSub(s.key, !s.kept).then(load)}>{s.kept ? "Kept ✓" : "Keep"}</button></>}</td>
      </tr>)}
    </tbody></table>
  </div>;
}

// ------------------------------------------------------------------------------------- the writers

type Field = { k: string; label: string; ph?: string; rows?: number; check?: boolean; photo?: boolean };
const FORMS: Record<string, { about: string; go: string; fields: Field[] }> = {
  meals: { about: "Say what you've got and get three meals you can make, with steps and a list of anything missing.", go: "Suggest meals", fields: [
    { k: "have", label: "What's in your fridge and cupboards", ph: "eggs, half a pepper, rice, cheddar, a tin of tomatoes…", rows: 4 },
    { k: "photo", label: "Or a photo of your fridge (needs a model that sees pictures)", photo: true },
    { k: "people", label: "How many people", ph: "2" }, { k: "time", label: "Time to cook", ph: "30 minutes" },
    { k: "diet", label: "Diet or things you don't eat", ph: "vegetarian, no mushrooms" }] },
  letter: { about: "Letters, complaints, appeals and forms. Paste a form's questions and it answers each one. Blanks you must fill in yourself are in [square brackets].", go: "Write it", fields: [
    { k: "type", label: "What kind", ph: "complaint, refund request, letter to the council, form" },
    { k: "to", label: "Who it's to", ph: "Customer services, Acme Ltd" },
    { k: "what", label: "What it's about", ph: "My order arrived broken and I want a refund", rows: 3 },
    { k: "form", label: "The form's questions, or the letter you got (optional)", rows: 6 }] },
  trip: { about: "A day-by-day plan with travel, rough costs, a packing list and what to book ahead. Put the days on your calendar in one click.", go: "Plan my trip", fields: [
    { k: "where", label: "Where to", ph: "Edinburgh" }, { k: "from", label: "Travelling from", ph: "Manchester, by train" },
    { k: "days", label: "Dates or how long", ph: "3 days in April" }, { k: "who", label: "Who's going", ph: "two adults" },
    { k: "budget", label: "Budget", ph: "about £600" }, { k: "likes", label: "What you enjoy", ph: "castles, good food, not too much walking", rows: 2 },
    { k: "online", label: "Look it up online (searches the web for this trip)", check: true }] },
  shopping: { about: "What matters when choosing, three good options in a table, which one fits you, and what to avoid.", go: "Help me choose", fields: [
    { k: "need", label: "What you're looking for", ph: "a quiet keyboard for gaming" }, { k: "budget", label: "Budget", ph: "under £80" },
    { k: "must", label: "Must have", ph: "wireless, UK layout", rows: 2 },
    { k: "online", label: "Look it up online (for current prices and reviews)", check: true }] },
  job: { about: "Paste a job advert and your CV. You get what they want, how you match, a tailored CV, a cover letter and interview practice. It never invents experience.", go: "Make my kit", fields: [
    { k: "role", label: "Job title", ph: "Warehouse supervisor" },
    { k: "ad", label: "The job advert", rows: 6 }, { k: "cv", label: "Your CV or experience (paste it)", rows: 6 }] },
  email: { about: "Paste an email and say what you want to say back, or just describe a new one. It only writes: you copy it or open it in your own email program.", go: "Write the email", fields: [
    { k: "got", label: "The email you got (optional)", rows: 5 }, { k: "want", label: "What you want to say", ph: "say yes to Thursday, but ask to start at 10", rows: 2 },
    { k: "tone", label: "Tone", ph: "friendly, formal, firm" }, { k: "name", label: "Sign it as", ph: "Ben" }, { k: "to", label: "Their email address (optional)" }] },
};

function Writer({ kind }: { kind: string }) {
  const form = FORMS[kind];
  const [vals, setVals] = useState<Record<string, any>>({ online: true });
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [docs, setDocs] = useState<HelperDoc[]>([]);
  const [open, setOpen] = useState<HelperDoc | null>(null);
  const load = () => everydayApi.docs(kind).then(setDocs).catch(() => {});
  useEffect(() => { load(); }, [kind]);
  const go = async () => {
    setBusy(true); setMsg("");
    try {
      const { photo, ...rest } = vals;
      const d = await everydayApi.write(kind, { ...rest, images: photo ? [photo] : [] });
      setOpen(d); load();
    } catch (e) { setMsg(err(e)); } finally { setBusy(false); }
  };
  return <div className="stack" style={{ gap: 14 }}>
    <div className="card">
      <p className="hint" style={{ marginTop: 0 }}>{form.about}</p>
      {form.fields.map((f) => f.check
        ? <label key={f.k} className="row small" style={{ gap: 8, margin: "6px 0" }}>
            <input type="checkbox" checked={!!vals[f.k]} onChange={(e) => setVals({ ...vals, [f.k]: e.target.checked })} />{f.label}</label>
        : f.photo
          ? <label key={f.k} className="field"><span>{f.label}</span>
              <input type="file" accept="image/*" onChange={async (e) => { const file = e.target.files?.[0]; if (file) setVals({ ...vals, photo: await readFileAs(file, "url") }); }} /></label>
          : <label key={f.k} className="field"><span>{f.label}</span>
              {f.rows ? <textarea rows={f.rows} value={vals[f.k] || ""} placeholder={f.ph} onChange={(e) => setVals({ ...vals, [f.k]: e.target.value })} />
                : <input type="text" value={vals[f.k] || ""} placeholder={f.ph} onChange={(e) => setVals({ ...vals, [f.k]: e.target.value })} />}</label>)}
      <button className="btn primary" disabled={busy} onClick={go}>{busy ? "Writing… (the chat model loads first if it isn't ready)" : form.go}</button>
      {msg && <ErrorNote style={{ marginTop: 8 }}>{msg}</ErrorNote>}
    </div>
    {open && <DocView d={open} onGone={() => { setOpen(null); load(); }} />}
    {docs.length > 0 && <div className="card"><h2>Earlier</h2>
      {docs.map((d) => <button key={d.id} className="btn ghost" style={{ display: "block", textAlign: "left" }} onClick={() => setOpen(d)}>
        {d.title} <span className="faint small">· {new Date(d.at * 1000).toLocaleDateString()}</span></button>)}</div>}
  </div>;
}

function DocView({ d, onGone }: { d: HelperDoc; onGone: () => void }) {
  const [done, setDone] = useState("");
  const [start, setStart] = useState("");
  const shopping: string[] = d.extra?.shopping || [];
  const mailto = d.kind === "email"
    ? `mailto:${encodeURIComponent(d.extra?.to || "")}?subject=${encodeURIComponent(d.extra?.subject || "")}&body=${encodeURIComponent(d.text)}` : "";
  return <div className="card">
    <h2>{d.title}</h2>
    {d.kind === "email" && d.extra?.subject && <p><b>Subject:</b> {d.extra.subject}</p>}
    <Markdown text={d.text} />
    <div className="row" style={{ gap: 8, flexWrap: "wrap", marginTop: 12 }}>
      <button className="btn" onClick={async () => setDone((await copy(d.extra?.subject ? `Subject: ${d.extra.subject}\n\n${d.text}` : d.text)) ? "Copied." : "Select and copy it.")}>Copy</button>
      {mailto && <a className="btn primary" href={mailto}>Open in my email program</a>}
      {d.kind !== "email" && <a className="btn" href={`/api/everyday/docs/${d.id}/file?fmt=docx`} download>Word</a>}
      {d.kind !== "email" && <a className="btn" href={`/api/everyday/docs/${d.id}/file?fmt=pdf`} download>PDF</a>}
      {shopping.length > 0 && <button className="btn" onClick={async () => {
        for (const s of shopping) await everydayApi.addTodo(s, "Shopping");
        setDone(`Added ${shopping.length} to your shopping list.`);
      }}>Add missing items to my shopping list</button>}
      <button className="btn ghost" onClick={() => everydayApi.delDoc(d.id).then(onGone)}>Delete</button>
      {done && <span className="small">{done}</span>}
    </div>
    {d.kind === "email" && <p className="faint small">Burrow never sends email. "Open in my email program" fills in a new email there for you to check and send.</p>}
    {d.kind === "trip" && (d.extra?.days || 0) > 0 && <div className="row" style={{ gap: 8, marginTop: 10 }}>
      <span className="small">First day of the trip:</span>
      <input type="date" value={start} onChange={(e) => setStart(e.target.value)} aria-label="First day" />
      <button className="btn" disabled={!start} onClick={async () => {
        try { const r = await everydayApi.tripToCalendar(d.id, start); setDone(`Put ${r.added} days on your calendar.`); } catch (e) { setDone(err(e)); }
      }}>Put it on my calendar</button></div>}
  </div>;
}
