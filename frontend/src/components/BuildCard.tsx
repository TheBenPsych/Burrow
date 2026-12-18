/**
 * v0.52.0: building code from a chat, without leaving the chat.
 *
 * ActionCards: big clickable cards under a reply with code in it ("Build and check", "Build and test in Minecraft",
 * "Talk it through in Code"), in the same style as the choice cards.
 * BuildCard: the build's live checklist under the reply. Every line comes from what the coding helper really does
 * (its plan, the files it writes, the builds it runs), so it costs no extra AI writing.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { CodeEvent, CodeTask, api, imageUrl, req, thumbUrl } from "../api";
import { IconCheck, IconCode, IconDownload, IconPlay, IconStop, IconX } from "./icons";

export type BuildRef = { task: string; project: string; test?: boolean };

type McRun = { state: string; status?: string; possible: boolean; reason: string; fix_task?: string;
  crash?: { title?: string; error?: string } };

const LIVE = ["running", "waiting_ok"];
const MC_LIVE = ["starting", "building", "running"];

export function ActionCards({ minecraft, canTest, busy, onBuild, onTalk }: {
  minecraft: boolean; canTest: boolean; busy: boolean; onBuild: (test: boolean) => void; onTalk: () => void;
}) {
  const cards: { key: string; title: string; text: string; run: () => void }[] = [
    { key: "build", title: "Build and check", run: () => onBuild(false),
      text: "Burrow puts these files into a real project, builds it, and fixes the errors until it compiles. You see each step here." },
  ];
  if (minecraft && canTest) {
    cards.push({ key: "test", title: "Build, then test in Minecraft", run: () => onBuild(true),
      text: "The same, then Minecraft opens with the mod. If it crashes, Burrow reads the crash and fixes it." });
  }
  cards.push({ key: "talk", title: "Talk it through in Code", run: onTalk,
    text: "Open the coding helper to plan changes with it first." });
  return (
    <div className="action-cards" role="group" aria-label="What to do with this code">
      {cards.map((c, i) => (
        <button key={c.key} className="action-card" disabled={busy} onClick={c.run}>
          <span className="action-letter">{String.fromCharCode(65 + i)}</span>
          <span className="action-body"><b>{c.title}</b><span>{c.text}</span></span>
        </button>
      ))}
    </div>
  );
}

/** What the coding helper did, as checklist lines (no AI text: its plan, files and commands). */
function linesFor(t: CodeTask): { text: string; state: "done" | "doing" | "todo" | "error" }[] {
  if (t.plan?.length) {
    return t.plan.map((s) => ({ text: s.text, state: s.done ? "done" : s.doing ? "doing" : "todo" }));
  }
  const ev = t.events || [];
  const files = ev.filter((e) => e.kind === "change" && e.state !== "skipped").length;
  const builds = ev.filter((e) => e.kind === "run" && /gradlew|gradle|build|mvn|npm|cargo|make/i.test(e.command || ""));
  const lastBuild = builds[builds.length - 1];
  const out: { text: string; state: "done" | "doing" | "todo" | "error" }[] = [];
  const starter = ev.find((e) => e.kind === "run" && /starter/i.test(e.why || ""));
  if (starter) out.push({ text: "Copy the official starter", state: starter.state === "running" ? "doing" : "done" });
  out.push({ text: files ? `Write the files (${files} so far)` : "Write the files", state: files ? (builds.length ? "done" : "doing") : "todo" });
  out.push({ text: builds.length > 1 ? `Build and fix the errors (try ${builds.length})` : "Build it",
    state: !lastBuild ? "todo" : lastBuild.state === "running" ? "doing" : lastBuild.exit === 0 ? "done" : "doing" });
  return out;
}

function nowLine(e: CodeEvent | undefined): string {
  if (!e) return "";
  if (e.kind === "run") return e.state === "running" ? `Running: ${(e.command || "").slice(0, 80)}`
    : e.exit === 0 ? `Ran: ${(e.command || "").slice(0, 80)}` : `Didn't work (${(e.command || "").slice(0, 60)}), fixing it`;
  if (e.kind === "change") return `${e.action === "create" ? "Wrote" : "Changed"} ${e.path}`;
  if (e.kind === "web") return `Looking online: ${e.target || ""}`;
  return (e.text || "").split("\n")[0].slice(0, 160);
}

export function BuildCard({ build, onOpen }: { build: BuildRef; onOpen: (pid: string) => void }) {
  const [t, setT] = useState<CodeTask | null>(null);
  const [mc, setMc] = useState<McRun | null>(null);
  const [fix, setFix] = useState<CodeTask | null>(null);
  const [err, setErr] = useState("");
  const rev = useRef(-1);
  const load = useCallback(async () => {
    try {
      const r = await api.codeTask(build.task, rev.current);
      if (r.changed) { rev.current = r.rev; setT(r as CodeTask); }
    } catch (e) { setErr((e as Error).message); }
    if (build.test) {
      const m = await req<McRun>("GET", `/api/code/projects/${build.project}/mctest`).catch(() => null);
      setMc(m);
      if (m?.fix_task) setFix(await api.codeTask(m.fix_task).then((x) => (x.changed ? (x as CodeTask) : null)).catch(() => null));
    }
  }, [build]);
  useEffect(() => { load(); }, [load]);
  const live = !!t && (LIVE.includes(t.state) || (!!mc && MC_LIVE.includes(mc.state)) || (!!fix && LIVE.includes(fix.state)));
  useEffect(() => {
    if (!live && t) return;
    const h = window.setInterval(load, 1500);
    return () => window.clearInterval(h);
  }, [live, t, load]);
  if (!t) return err ? <div className="build-card"><span className="hint">{err}</span></div> : null;

  const lines = linesFor(t);
  const ev = t.events || [];
  const waiting = t.state === "waiting_ok" ? [...ev].reverse().find((e) => e.state === "pending") : undefined;
  const done = [...ev].reverse().find((e) => e.kind === "done");
  const stuck = [...ev].reverse().find((e) => e.kind === "stuck" || e.kind === "error");
  const passed = t.state === "done" && !!done;
  const answer = (allow: boolean) => waiting && api.codeAnswer(t.id, { event: waiting.n, allow }).then(load).catch((e) => setErr(e.message));
  const head = LIVE.includes(t.state) ? "Building and checking…" : passed ? "Built and checked" : t.state === "stopped" ? "Stopped" : "Needs a look";
  return (
    <div className={"build-card" + (passed ? " ok" : "")} role="status" aria-live="polite">
      <div className="build-head">
        {LIVE.includes(t.state) ? <span className="spinner" /> : passed ? <IconCheck className="ico good" /> : <IconX className="ico" />}
        <b className="grow">{head}</b>
        {LIVE.includes(t.state) && <button className="btn small ghost" onClick={() => api.codeStop(t.id).then(load)}><IconStop className="ico" /> Stop</button>}
        <button className="btn small ghost" onClick={() => onOpen(build.project)}><IconCode className="ico" /> Open in Code</button>
      </div>
      <ul className="build-steps">
        {lines.map((l, i) => (
          <li key={i} className={l.state}>
            <span className="tick">{l.state === "done" ? "✓" : l.state === "doing" ? "●" : "○"}</span>{l.text}
          </li>
        ))}
        {build.test && <li className={mc && ["closed"].includes(mc.state) ? "done" : mc && MC_LIVE.includes(mc.state) ? "doing" : "todo"}>
          <span className="tick">{mc?.state === "closed" ? "✓" : mc && MC_LIVE.includes(mc.state) ? "●" : "○"}</span>Test it in Minecraft</li>}
      </ul>
      {LIVE.includes(t.state) && !waiting && <div className="build-now hint">{nowLine(ev[ev.length - 1])}</div>}
      {waiting && (
        <div className="build-ask">
          <div>{waiting.kind === "run" ? <>It wants to run <code>{waiting.command}</code>{waiting.why ? ` (${waiting.why})` : ""}.</>
            : waiting.kind === "web" ? <>It wants to look online: {waiting.target}</> : <>It wants to change {waiting.path}.</>}</div>
          <div className="row" style={{ gap: 8, marginTop: 6 }}>
            <button className="btn small primary" onClick={() => answer(true)}>Allow</button>
            <button className="btn small ghost" onClick={() => answer(false)}>Skip</button>
          </div>
        </div>
      )}
      {passed && done?.text && <div className="build-done">{done.text}</div>}
      {!LIVE.includes(t.state) && !passed && <div className="build-done">
        {stuck?.text && <div className="hint">{stuck.text}</div>}
        <button className="btn small" style={{ marginTop: 6 }} onClick={() => api.codeResume(t.id).then(load).catch((e) => setErr(e.message))}>
          <IconPlay className="ico" /> Pick up where it left off</button>
      </div>}
      {mc && mc.state !== "idle" && (
        <div className="build-mc">
          {MC_LIVE.includes(mc.state) && <span className="spinner" />} <span>{mc.status}</span>
          {mc.crash?.title && <div className="small"><b>{mc.crash.title}</b>{mc.crash.error ? `: ${mc.crash.error}` : ""}</div>}
          {fix && <div className="small hint">{LIVE.includes(fix.state) ? "Fixing it: " + nowLine(fix.events[fix.events.length - 1]) : fix.state === "done" ? "Fixed. Press Test again." : ""}</div>}
          {!MC_LIVE.includes(mc.state) && !(fix && LIVE.includes(fix.state)) && (
            <button className="btn small" style={{ marginTop: 6 }} onClick={() => req("POST", `/api/code/projects/${build.project}/mctest`).then(load).catch((e) => setErr(e.message))}>
              <IconPlay className="ico" /> Test again</button>)}
        </div>
      )}
      {err && <div className="hint">{err}</div>}
    </div>
  );
}

/** v0.52.0: "Took 42 s · 38 tokens a second" and the steps Burrow took, under a reply. */
type WhyFix = { label: string; action: "compact" | "setting" | "open"; key?: string; value?: unknown; to?: string };
type Why = { parts?: { what: string; seconds: number; slowest?: boolean }[]; why?: string; fix?: WhyFix | null };

export function ReplyStats({ stats, convId }: { stats?: string; convId?: string }) {
  const [open, setOpen] = useState(false);
  const [fixed, setFixed] = useState("");
  if (!stats) return null;
  let s: { secs?: number; tokens?: number; tps?: number; steps?: { text: string; state: string; secs?: number }[];
    read_s?: number; write_s?: number; why?: Why };
  try { s = JSON.parse(stats); } catch { return null; }
  const secs = s.secs || 0;
  const took = secs >= 60 ? `${Math.floor(secs / 60)} min ${Math.round(secs % 60)} s` : `${secs < 10 ? secs.toFixed(1) : Math.round(secs)} s`;
  const steps = s.steps || [];
  const parts = s.why?.parts;
  const fix = s.why?.fix;
  const doFix = async () => {
    if (!fix) return;
    try {
      if (fix.action === "compact" && convId) await req("POST", `/api/conversations/${convId}/compact`, {});
      else if (fix.action === "setting" && fix.key) await req("PUT", "/api/settings", { [fix.key]: fix.value });
      else if (fix.action === "open" && fix.to) { window.location.hash = `/${fix.to}`; return; }
      setFixed("Done. The next reply should be quicker.");
    } catch (e) { setFixed((e as Error).message); }
  };
  return (
    <div className="reply-stats">
      <span title={`About ${s.tokens || 0} tokens written. Tokens are word pieces: 100 tokens is about 75 words.`}>
        Took {took}{s.tps ? ` · ${s.tps} tokens a second` : ""}</span>
      {s.why?.why && <button className="linkish" onClick={() => setOpen(true)}>Why was that slow?</button>}
      {steps.length > 0 && <button className="linkish" onClick={() => setOpen((v) => !v)}>
        {open ? "Hide steps" : `${steps.length} step${steps.length > 1 ? "s" : ""}`}</button>}
      {open && parts && parts.length > 0 && <ul className="build-steps">{parts.map((p, i) => (
        <li key={i} className={p.slowest ? "error" : "done"}><span className="tick">{p.slowest ? "!" : "✓"}</span>
          {p.what} · {p.seconds} s{p.slowest ? " (slowest)" : ""}</li>))}</ul>}
      {open && !parts && <ul className="build-steps">{steps.map((st, i) => (
        <li key={i} className={st.state === "error" ? "error" : "done"}><span className="tick">{st.state === "error" ? "!" : "✓"}</span>{st.text}{st.secs ? ` · ${st.secs} s` : ""}</li>
      ))}</ul>}
      {open && s.why?.why && <div className="hint" style={{ marginTop: 4 }}>{s.why.why}
        {fix && !fixed && <> <button className="btn small" onClick={doFix}>{fix.label}</button></>}
        {fixed && <> {fixed}</>}</div>}
    </div>
  );
}

type Art = { id: string; state: string; status?: string; error?: string; files: string[]; title: string };

/** v0.52.0: a texture asked for in the chat, drawn by the Game art texture maker: its 4 versions under the reply. */
export function ArtCard({ aid, onOpen }: { aid: string; onOpen: () => void }) {
  const [a, setA] = useState<Art | null>(null);
  const load = useCallback(() => req<Art>("GET", `/api/gameart/${aid}`).then(setA).catch(() => {}), [aid]);
  useEffect(() => { load(); }, [load]);
  const drawing = !a || a.state === "drawing" || a.state === "making";
  useEffect(() => {
    if (!drawing) return;
    const h = window.setInterval(load, 2000);
    return () => window.clearInterval(h);
  }, [drawing, load]);
  const pics = (a?.files || []).filter((f) => /^try\d+\.png$/.test(f));
  return (
    <div className={"build-card" + (a?.state === "done" ? " ok" : "")} role="status" aria-live="polite">
      <div className="build-head">
        {drawing ? <span className="spinner" /> : a?.state === "done" ? <IconCheck className="ico good" /> : <IconX className="ico" />}
        <b className="grow">{drawing ? "Drawing the textures…" : a?.state === "done" ? "Pick the one you like" : "It didn't work"}</b>
        <button className="btn small ghost" onClick={onOpen}>Open in Game art</button>
      </div>
      {drawing && a?.status && <div className="build-now hint">{a.status}</div>}
      {a?.error && <div className="build-done hint">{a.error}</div>}
      {pics.length > 0 && (
        <div className="art-tries">
          {pics.map((f) => (
            <a key={f} className="art-try" href={`/api/gameart/${aid}/file/${f}?download=true`} download title="Download this texture">
              <img src={`/api/gameart/${aid}/file/${f}`} alt={f} />
              <span>Download</span>
            </a>
          ))}
        </div>
      )}
    </div>
  );
}

/** v0.87.0 a Pixel Designer design (a design sheet, a 3D block model or a building) started from a chat.
 * v1.0.3 (Ben: "present all materials within the chat, like Claude does"): a block shows as a 3D cube with its
 * faces, it downloads from here, and changes are asked for right in the card; the page is only a convenience. */
export function DesignCard({ did, onOpen }: { did: string; onOpen: (id: string) => void }) {
  type D = { id: string; kind: string; tex_kind?: string; name: string; state: string; status: string; error: string;
    working: boolean; updated?: number; children?: string[]; say?: string };
  const [d, setD] = useState<D | null>(null);
  const [gone, setGone] = useState(false);
  const [ask, setAsk] = useState("");
  const [err, setErr] = useState("");
  const load = useCallback(() => req<D>("GET", `/api/designer/${did}`).then(setD).catch(() => setGone(true)), [did]);
  useEffect(() => { load(); }, [load]);
  const busy = !d || d.working || d.state === "queued" || d.state === "working";
  useEffect(() => {
    if (!busy || gone) return;
    const h = window.setInterval(load, 2500);
    return () => window.clearInterval(h);
  }, [busy, gone, load]);
  if (gone) return null;
  const block = d?.kind === "texture" && d?.tex_kind === "block";
  const label = d?.kind === "sheet" ? "design sheet" : d?.kind === "build" ? "building" : d?.kind === "model" ? "3D model"
    : block ? "block" : d?.kind === "texture" ? "texture" : "design";
  const v = d?.updated || 0;
  const change = async () => {
    const text = ask.trim();
    if (!text) return;
    setErr("");
    try { await req("POST", `/api/designer/${did}/say`, { text }); setAsk(""); load(); }
    catch (e) { setErr((e as Error).message); }
  };
  const fileName = d?.kind === "texture" && !block ? `${d?.name || "texture"}.png` : undefined;
  return (
    <div className={"build-card" + (d?.state === "done" ? " ok" : "")} role="status" aria-live="polite">
      <div className="build-head">
        {busy ? <span className="spinner" /> : d?.state === "done" ? <IconCheck className="ico good" /> : <IconX className="ico" />}
        <b className="grow">{busy ? `Designing the ${label}…` : d?.state === "done" ? `Your ${label} is ready` : "It stopped"}</b>
        {d && d.kind !== "sheet" && !busy && <a className="btn small" href={`/api/designer/${did}/export`} download={fileName}
          title={block ? "Every face as a PNG, ready for a mod or resource pack" : "Download it"}><IconDownload className="ico" /> Download</a>}
        <button className="btn small ghost" onClick={() => onOpen(did)} title="Edit pixels by hand, turn it around, put it in a mod">Open in Pixel Designer</button>
      </div>
      {busy && d?.status && <div className="build-now hint">{d.status}</div>}
      {d?.error && <div className="build-done hint">{d.error}</div>}
      {d && block ? <div className="design-block">
          <img className="design-cube" src={`/api/designer/${did}/cube.png?size=320&v=${v}`} alt={`${d.name} as a block`} onClick={() => onOpen(did)} />
          <img className="design-face" src={`/api/designer/${did}/tiled.png?v=${v}`} alt={`${d.name}, nine side by side`} title="Nine of them side by side, so you can see it tiles" onClick={() => onOpen(did)} />
        </div>
        : d && <img className="design-card-img" src={`/api/designer/${did}/preview.png?size=512&v=${v}`} alt={`${d.name} ${label}`}
        onClick={() => onOpen(did)} />}
      {!busy && d?.say && <p className="hint" style={{ marginTop: 6 }}>{d.say}</p>}
      {d && d.kind !== "sheet" && !busy && <form className="row design-ask" style={{ gap: 6, marginTop: 8 }}
        onSubmit={(e) => { e.preventDefault(); change(); }}>
        <input className="grow" value={ask} onChange={(e) => setAsk(e.target.value)} maxLength={600}
          placeholder={`Change it: "more moss", "darker top", "add a glow"…`} aria-label={`Ask for a change to this ${label}`} />
        <button className="btn small primary" type="submit" disabled={!ask.trim()}>Change it</button>
      </form>}
      {err && <p className="warn-text">{err}</p>}
    </div>
  );
}

type Made = { type: string; id: string; page: string; label: string; what: string; finished: boolean; status: string;
  error: string; zip: string; items: { name: string; image?: string; audio?: string; state: string; error?: string }[] };

/** v1.0.3 what a page job made (logo ideas, icons, tiles, sounds, music, 3D props), shown right under the reply. */
export function MadeCard({ m, onOpen }: { m: Made; onOpen: () => void }) {
  if (m.type === "design") return <DesignCard did={m.id} onOpen={() => onOpen()} />;
  if (m.type === "art") return <ArtCard aid={m.id} onOpen={onOpen} />;
  const pics = m.items.filter((i) => i.image);
  const sounds = m.items.filter((i) => i.audio);
  const waiting = m.items.filter((i) => !i.image && !i.audio && !["error", "failed", "cancelled", "gone", "stopped"].includes(i.state));
  return (
    <div className={"build-card" + (m.finished && !m.error ? " ok" : "")} role="status" aria-live="polite">
      <div className="build-head">
        {!m.finished ? <span className="spinner" /> : m.error ? <IconX className="ico" /> : <IconCheck className="ico good" />}
        <b className="grow">{!m.finished ? `Making ${m.label}…` : m.error ? "It didn't work" : `${m.label.charAt(0).toUpperCase()}${m.label.slice(1)}: done`}</b>
        {m.zip && m.finished && (pics.length + sounds.length) > 1 && <a className="btn small" href={m.zip}><IconDownload className="ico" /> Download all</a>}
        <button className="btn small ghost" onClick={onOpen}>Open its page</button>
      </div>
      {m.status && <div className="build-now hint">{m.status}</div>}
      {m.error && <div className="build-done hint">{m.error}</div>}
      {pics.length > 0 && <div className="made-grid">{pics.map((i, k) =>
        <a key={k} href={imageUrl(i.image!)} target="_blank" rel="noreferrer" title={i.name || "Open full size"}>
          <img src={thumbUrl(i.image!)} alt={i.name} loading="lazy" />{i.name && <span>{i.name}</span>}</a>)}</div>}
      {sounds.length > 0 && <div className="made-sounds">{sounds.map((i, k) =>
        <div key={k} className="row" style={{ gap: 8, alignItems: "center" }}><span className="grow">{i.name}</span>
          <audio controls preload="none" src={`/api/music/tracks/${i.audio}/file`} />
          <a className="icon-btn" href={`/api/music/tracks/${i.audio}/file?download=true`} title="Download"><IconDownload /></a></div>)}</div>}
      {!m.finished && waiting.length > 0 && <p className="hint">Still to come: {waiting.map((i) => i.name || "one more").join(", ")}</p>}
    </div>
  );
}
