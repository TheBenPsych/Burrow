import { PointerEvent as RPointerEvent, ReactElement, useCallback, useEffect, useRef, useState } from "react";
import { MapBranch, MapPlace, StoryMap, api, imageUrl } from "../api";
import { Modal } from "./Modal";
import { ErrorNote } from "./CopyForClaude";

type Tab = "paths" | "timeline" | "people" | "world";
const TABS: [Tab, string][] = [["paths", "Paths"], ["timeline", "Timeline"], ["people", "People"], ["world", "World map"]];
const RUNNING = ["queued", "preparing", "running"];

/** Story map: the story's paths (every Retry keeps the old way), a timeline, how the characters feel about each
 *  other, and a drawn map of the world with the story's places pinned on it. */
export function StoryMapDialog({ convId, onClose, onOpenMessage, onChanged }: {
  convId: string; onClose: () => void; onOpenMessage: (mid: string) => void; onChanged: () => void;
}) {
  const [tab, setTab] = useState<Tab>("paths");
  const [m, setM] = useState<StoryMap | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => api.storyMap(convId).then(setM).catch((e) => setErr((e as Error).message)), [convId]);
  useEffect(() => { load(); }, [load]);
  const working = m?.job.state === "running" || RUNNING.includes(m?.map.state || "");
  useEffect(() => {
    if (!working) return;
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
  }, [working, load]);

  const run = async (f: () => Promise<StoryMap>) => {
    setBusy(true); setErr("");
    try { setM(await f()); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const read = (fresh = false) => run(() => api.readStory(convId, { fresh, world: tab === "world" && !m?.map.image_id }));
  const nothingYet = m && !m.events.length && !m.relations.length && !m.places.length;

  return (
    <Modal title="Story map" onClose={onClose} wide>
      <div className="seg smap-tabs">
        {TABS.map(([k, label]) => <button key={k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>{label}</button>)}
      </div>
      {!m && !err && <div className="row muted"><span className="spinner" /> Loading…</div>}
      {m && tab !== "paths" && <div className="row smap-read">
        {m.job.state === "running"
          ? <span className="muted"><span className="spinner" /> {m.job.status}</span>
          : <>
            <button className="btn" disabled={busy || (m.unread === 0 && !nothingYet)} onClick={() => read()}
              title="Burrow reads the new part of the story and adds it here">
              {nothingYet ? "Read the story" : m.unread > 0 ? `Read ${m.unread} new message${m.unread === 1 ? "" : "s"}` : "Up to date"}</button>
            {!nothingYet && <button className="btn ghost small" disabled={busy} onClick={() => read(true)}
              title="Forget what's here and read the whole story again">Start over</button>}
          </>}
        {m.job.state === "error" && m.job.error && <ErrorNote>{m.job.error}</ErrorNote>}
      </div>}
      {m && tab === "paths" && <Paths m={m} busy={busy} onOpen={(vid) => run(async () => { const r = await api.jumpPath(convId, vid); onChanged(); return r; })} />}
      {m && tab === "timeline" && <Timeline m={m} onOpen={onOpenMessage} />}
      {m && tab === "people" && <People m={m} />}
      {m && tab === "world" && <World m={m} busy={busy} onOpen={onOpenMessage}
        onPlan={() => run(() => api.planWorld(convId))} onRedraw={() => run(() => api.redrawWorld(convId))}
        onMove={(places) => api.editStoryMap(convId, { places }).then(setM).catch((e) => setErr((e as Error).message))} />}
      {err && <ErrorNote>{err}</ErrorNote>}
      <div className="row" style={{ marginTop: 14 }}><button className="btn ghost" onClick={onClose}>Close</button></div>
    </Modal>
  );
}

// ---------------- paths ----------------

function Paths({ m, busy, onOpen }: { m: StoryMap; busy: boolean; onOpen: (vid: string) => void }) {
  if (m.paths.count < 2) return <p className="muted">This story has one path so far. Each time you press Retry or change
    one of your messages, the old way the story went is kept, and it shows up here as a path you can go back to.</p>;
  return (
    <div className="smap-paths">
      <p className="hint" style={{ marginTop: 0 }}>{m.paths.count} paths. The line is the story as it is now; each
        branch is another way it went. Open one to continue from there (the path you leave is kept too).</p>
      {m.paths.start_forks.length > 0 && <Forks forks={m.paths.start_forks} busy={busy} onOpen={onOpen} label="At the very start" />}
      <Branch b={m.paths.current} busy={busy} onOpen={onOpen} current />
    </div>
  );
}

function Branch({ b, busy, onOpen, current }: { b: MapBranch; busy: boolean; onOpen: (vid: string) => void; current?: boolean }) {
  // Long straight runs are folded: only the first step, the steps where it splits, and the last step are shown.
  const show = new Set<number>([0, b.steps.length - 1]);
  b.steps.forEach((s, i) => { if (s.forks.length) show.add(i); });
  const out: ReactElement[] = [];
  let skipped = 0;
  b.steps.forEach((s, i) => {
    if (!show.has(i)) { skipped++; return; }
    if (skipped) { out.push(<div key={`gap${i}`} className="smap-gap">… {skipped} more message{skipped === 1 ? "" : "s"} …</div>); skipped = 0; }
    out.push(
      <div key={s.id} className={"smap-step " + s.role}>
        <span className="smap-dot" />
        <span className="smap-text">{s.role === "user" ? <b>You: </b> : null}{s.text || <i>(a picture)</i>}</span>
        {s.forks.length > 0 && <Forks forks={s.forks} busy={busy} onOpen={onOpen} />}
      </div>);
  });
  return <div className={"smap-branch" + (current ? " current" : "")}>{out}</div>;
}

function Forks({ forks, busy, onOpen, label }: { forks: MapBranch[]; busy: boolean; onOpen: (vid: string) => void; label?: string }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="smap-forks">
      <button className="btn small ghost" onClick={() => setOpen(!open)}>
        {open ? "▾" : "▸"} {label ? `${label}: ` : ""}{forks.length} other way{forks.length === 1 ? "" : "s"} it went</button>
      {open && forks.map((f) => (
        <div key={f.id} className="smap-fork">
          <div className="row" style={{ justifyContent: "space-between", gap: 8 }}>
            <span className="muted small">{f.size} message{f.size === 1 ? "" : "s"}</span>
            <button className="btn small" disabled={busy} onClick={() => onOpen(f.id)}>Open this path</button>
          </div>
          <Branch b={f} busy={busy} onOpen={onOpen} />
        </div>
      ))}
    </div>
  );
}

// ---------------- timeline ----------------

function Timeline({ m, onOpen }: { m: StoryMap; onOpen: (mid: string) => void }) {
  if (!m.events.length) return <p className="muted">Nothing on the timeline yet. Press <b>Read the story</b>.</p>;
  return (
    <ol className="smap-timeline">
      {m.events.map((e, i) => (
        <li key={i}>
          <button className="linkish" onClick={() => e.msg && onOpen(e.msg)} title="Show this part of the story">{e.text}</button>
          {e.place && <span className="smap-chip">{e.place}</span>}
        </li>
      ))}
    </ol>
  );
}

// ---------------- people ----------------

const scoreColor = (s: number) => (s >= 2 ? "#e2577f" : s === 1 ? "#5fb47a" : s === 0 ? "#9a9a9a" : s === -1 ? "#e0a03a" : "#d9453b");
const scoreWord = (s: number) => (s >= 2 ? "loves" : s === 1 ? "likes" : s === 0 ? "neutral" : s === -1 ? "dislikes" : "hates");

function People({ m }: { m: StoryMap }) {
  if (!m.relations.length) return <p className="muted">No feelings recorded yet. Press <b>Read the story</b>.</p>;
  const names: string[] = [];
  const key = (n: string) => n.toLowerCase();
  for (const r of m.relations) for (const n of [r.a, r.b]) if (!names.some((x) => key(x) === key(n))) names.push(n);
  const W = 640, H = 420, R = Math.min(W, H) / 2 - 60;
  const pos = new Map(names.map((n, i) => {
    const a = (2 * Math.PI * i) / names.length - Math.PI / 2;
    return [key(n), { x: W / 2 + R * Math.cos(a), y: H / 2 + R * Math.sin(a) }];
  }));
  return (
    <div>
      <svg className="smap-web" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="How the characters feel about each other">
        <defs>{[-2, -1, 0, 1, 2].map((s) => (
          <marker key={s} id={`arr${s + 2}`} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M0,0 L10,5 L0,10 z" fill={scoreColor(s)} /></marker>))}</defs>
        {m.relations.map((r, i) => {
          const p = pos.get(key(r.a)), q = pos.get(key(r.b));
          if (!p || !q) return null;
          // bend each line a little so A→B and B→A don't sit on top of each other
          const dx = q.x - p.x, dy = q.y - p.y, len = Math.hypot(dx, dy) || 1;
          const sx = p.x + (dx / len) * 34, sy = p.y + (dy / len) * 34, ex = q.x - (dx / len) * 38, ey = q.y - (dy / len) * 38;
          const cx = (sx + ex) / 2 - (dy / len) * 26, cy = (sy + ey) / 2 + (dx / len) * 26;
          const s = Math.max(-2, Math.min(2, r.score || 0));
          return <path key={i} d={`M${sx},${sy} Q${cx},${cy} ${ex},${ey}`} fill="none" stroke={scoreColor(s)}
            strokeWidth={1.5 + Math.abs(s)} markerEnd={`url(#arr${s + 2})`}><title>{`${r.a} → ${r.b}: ${r.feeling || scoreWord(s)}`}</title></path>;
        })}
        {names.map((n) => {
          const p = pos.get(key(n))!;
          return <g key={n}><circle cx={p.x} cy={p.y} r={30} className="smap-node" />
            <text x={p.x} y={p.y + 4} textAnchor="middle" className="smap-label">{n.length > 12 ? n.slice(0, 11) + "…" : n}</text></g>;
        })}
      </svg>
      <div className="smap-legend muted small">{[2, 1, 0, -1, -2].map((s) => <span key={s}><i style={{ background: scoreColor(s) }} />{scoreWord(s)}</span>)}</div>
      <ul className="smap-feelings">
        {m.relations.map((r, i) => <li key={i}><b>{r.a}</b> → <b>{r.b}</b>: {r.feeling || scoreWord(r.score)}</li>)}
      </ul>
    </div>
  );
}

// ---------------- world ----------------

function World({ m, busy, onOpen, onPlan, onRedraw, onMove }: {
  m: StoryMap; busy: boolean; onOpen: (mid: string) => void; onPlan: () => void; onRedraw: () => void;
  onMove: (places: MapPlace[]) => void;
}) {
  const [pick, setPick] = useState<string>("");
  const [places, setPlaces] = useState<MapPlace[]>(m.places);
  const box = useRef<HTMLDivElement>(null);
  const drag = useRef<{ name: string; moved: boolean } | null>(null);
  useEffect(() => { if (!drag.current) setPlaces(m.places); }, [m.places]);
  const drawing = RUNNING.includes(m.map.state || "");
  const placed = places.filter((p) => p.x != null && p.y != null);

  const move = (e: RPointerEvent) => {
    const d = drag.current, el = box.current;
    if (!d || !el) return;
    const r = el.getBoundingClientRect();
    const x = Math.round(((e.clientX - r.left) / r.width) * 1000) / 10, y = Math.round(((e.clientY - r.top) / r.height) * 1000) / 10;
    d.moved = true;
    setPlaces((ps) => ps.map((p) => (p.name === d.name ? { ...p, x: Math.max(2, Math.min(98, x)), y: Math.max(2, Math.min(98, y)) } : p)));
  };
  const drop = () => {
    const d = drag.current;
    drag.current = null;
    if (d?.moved) onMove(places);
    else if (d) setPick(pick === d.name ? "" : d.name);
  };

  if (!m.places.length) return <p className="muted">No places found yet. Press <b>Read the story</b>: Burrow finds the
    places, draws a map of the world and pins them on it.</p>;
  const here = places.find((p) => p.name === pick);
  const events = here ? m.events.filter((e) => e.place.toLowerCase() === here.name.toLowerCase()) : [];
  return (
    <div>
      <div className="row" style={{ gap: 8, margin: "0 0 10px", flexWrap: "wrap" }}>
        {!m.map.image_id && !drawing && <button className="btn primary" disabled={busy} onClick={onPlan}>Draw the map</button>}
        {m.map.image_id && !drawing && <>
          <button className="btn" disabled={busy} onClick={onRedraw} title="Draw a new map picture; the pins stay">Draw again</button>
          <button className="btn ghost small" disabled={busy} onClick={onPlan} title="Place the pins again and pick a new look">Place pins again</button>
        </>}
        {drawing && <span className="muted"><span className="spinner" /> {m.map.status || "Drawing the map…"}</span>}
        {busy && !drawing && <span className="muted"><span className="spinner" /> Planning…</span>}
      </div>
      {m.map.state === "error" && m.map.error && <ErrorNote>{m.map.error}</ErrorNote>}
      <div className={"smap-world" + (m.map.image_id ? "" : " blank")} ref={box}
        onPointerMove={move} onPointerUp={drop} onPointerLeave={() => { if (drag.current) drop(); }}>
        {m.map.image_id && <img src={imageUrl(m.map.image_id)} alt="Map of the story's world" draggable={false} />}
        {placed.map((p) => (
          <button key={p.name} className={"smap-pin" + (pick === p.name ? " on" : "")} style={{ left: `${p.x}%`, top: `${p.y}%` }}
            onPointerDown={(e) => { (e.target as HTMLElement).releasePointerCapture?.(e.pointerId); drag.current = { name: p.name, moved: false }; }}
            title="Click to see what happened here, drag to move">
            <span className="smap-pin-dot" /><span className="smap-pin-name">{p.name}</span>
          </button>
        ))}
      </div>
      {!m.map.image_id && placed.length === 0 && <p className="hint">Press <b>Draw the map</b>: Burrow plans where each place
        sits, then draws the map with your picture model.</p>}
      {here && <div className="smap-place">
        <h3>{here.name}</h3>
        {here.about && <p>{here.about}</p>}
        {events.length ? <ul>{events.map((e, i) => <li key={i}><button className="linkish" onClick={() => e.msg && onOpen(e.msg)}>{e.text}</button></li>)}</ul>
          : <p className="muted small">Nothing on the timeline happened here yet.</p>}
      </div>}
      {placed.length > 0 && <p className="hint small">Drag a pin to move it. Names are added by Burrow on top of the picture,
        so they're always readable.</p>}
    </div>
  );
}
