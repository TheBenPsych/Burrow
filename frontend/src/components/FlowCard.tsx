import { useCallback, useEffect, useState } from "react";
import { req, thumbUrl } from "../api";
import { IconCheck } from "./icons";
import { changeAppSetting } from "../appSettings";
import { MadeCard } from "./BuildCard";

type Made = Parameters<typeof MadeCard>[0]["m"];

type Pics = { images: { id: string }[]; busy: boolean; status: string; error: string };
type Flow = {
  id: string; kind: "train_look" | "goal" | "clip" | "choice"; state: string; stage: string; error: string;
  setting?: { key: string; applied: boolean; value: string | null } | null;
  choice?: { question: string; kind: string; recommended: number; picked: number; result: string;
    groups?: { question: string; options: string[] }[]; context?: string; why?: string;
    options: { label: string; detail: string; badge: string; action: string; image?: string; gain?: string; cost?: string }[] };
  stages: { key: string; label: string }[];
  character?: { id: string; name: string; locked: boolean; trained: boolean };
  presets?: Record<string, { label: string; hint: string }>; best?: [number, number];
  portraits?: Pics; test?: Pics;
  session?: { state: string; image_ids?: string[]; picked?: string[]; pictures_left?: number; picture_status?: string;
    error?: string; progress?: { phase?: string; step?: number; steps?: number; eta_s?: number }; elapsed_s?: number };
  made?: Made | null;
  goal?: { id: string; goal: string; plan: { text: string; done: boolean }[]; state: string; summary: string; error: string } | null;
};

const minutes = (s?: number) => s == null ? "" : s < 90 ? `${Math.round(s)} s` : `${Math.round(s / 60)} min`;

/** v0.59.0 step cards: a tool that takes several stages, right in the chat, asking where a choice is needed. */
export function FlowCard({ fid, onOpen, onSend }: { fid: string; onOpen: (page: string, id?: string) => void; onSend?: (text: string) => void }) {
  const [f, setF] = useState<Flow | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => req<Flow>("GET", `/api/flows/${fid}`).then(setF).catch((e) => setErr(e.message)), [fid]);
  useEffect(() => { load(); }, [load]);
  // v0.81.0 "make the text bigger": the card changes an app-window setting the first time it shows
  useEffect(() => {
    const st = f?.setting;
    if (!st || st.applied || !st.value || f?.state !== "working") return;
    const old = changeAppSetting(st.key, st.value);
    req<Flow>("POST", `/api/flows/${fid}/act`, { action: "applied", old }).then(setF).catch(() => undefined);
  }, [f, fid]);
  // v1.1.3 a "made" card follows its job until everything is made (designs and textures follow themselves)
  const live = !!f && ((f.state === "working" && f.kind !== "choice")
    || (f.choice?.kind === "made" && !!f.made && !f.made.finished && !["design", "art"].includes(f.made.type)));
  useEffect(() => {
    if (!live) return;
    const t = window.setInterval(load, 2000);
    return () => window.clearInterval(t);
  }, [live, load]);
  const act = async (action: string, extra: Record<string, unknown> = {}) => {
    setBusy(true); setErr("");
    try { setF(await req<Flow>("POST", `/api/flows/${fid}/act`, { action, ...extra })); }
    catch (e) { setErr((e as Error).message); }
    setBusy(false);
  };
  if (!f) return err ? <div className="build-card"><span className="warn-text">{err}</span></div> : null;
  if (f.kind === "choice" && f.choice?.kind === "made" && f.made) {
    const m = f.made;
    return <MadeCard m={m} onOpen={() => m.type === "design" ? onOpen("designer", m.id) : onOpen(m.page)} />;
  }
  if (f.kind === "goal") return <GoalCard f={f} act={act} busy={busy} err={err} />;
  if (f.kind === "choice" && f.choice?.kind === "form") return <FormCard f={f} busy={busy} err={err} start={async (text, i) => {
    setBusy(true); setErr("");
    try { setF(await req<Flow>("POST", `/api/flows/${fid}/act`, { action: "pick", index: i })); onSend?.(text); }
    catch (e) { setErr((e as Error).message); }
    setBusy(false);
  }} />;
  if (f.kind === "choice" && f.choice) return <ChoiceCard f={f} busy={busy} err={err} pick={async (i) => {
    setBusy(true); setErr("");
    try {
      const r = await req<Flow & { send?: string; open?: string; chat?: string; undo_app?: { setting: string; old: string | null } }>(
        "POST", `/api/flows/${fid}/act`, { action: "pick", index: i });
      setF(r);
      if (r.undo_app?.old) changeAppSetting(r.undo_app.setting, r.undo_app.old);
      if (r.send) onSend?.(r.send);
      if (r.open) onOpen(r.open);
      if (r.chat) onOpen("chat", r.chat);
    } catch (e) { setErr((e as Error).message); }
    setBusy(false);
  }} />;
  if (f.kind !== "train_look" || !f.character) return null;
  const name = f.character.name;
  const order = f.stages.map((s) => s.key);
  const at = f.stage === "practice_ask" ? 0 : Math.max(0, order.indexOf(f.stage));
  return (
    <div className={"build-card flow-card" + (f.state === "done" ? " ok" : "")} role="group" aria-label={`Train ${name}'s look`}>
      <div className="build-head"><b className="grow">Make and train {name}'s look</b>
        {f.state === "working" && <button className="btn small ghost" onClick={() => act("cancel")}>Stop</button>}</div>
      <ul className="build-steps">{f.stages.map((s, i) => (
        <li key={s.key} className={f.state === "done" || i < at ? "done" : i === at ? "doing" : "todo"}>
          <span className="tick">{f.state === "done" || i < at ? "✓" : i === at ? "•" : ""}</span>{s.label}</li>))}</ul>
      {f.state === "cancelled" && <p className="hint">Stopped. Everything made so far is kept on the Training page.</p>}
      {f.state === "working" && <div className="flow-body">
        {f.stage === "practice_ask" && <>
          <p>{name} already has a locked look. Train that one, or draw new portraits first?</p>
          <div className="row" style={{ gap: 8 }}>
            <button className="btn small primary" disabled={busy} onClick={() => act("keep_look")}>Use the locked look</button>
            <button className="btn small" disabled={busy} onClick={() => act("draw_again")}>Draw new portraits</button></div></>}
        {f.stage === "look" && f.portraits && <>
          <p>{f.portraits.busy ? `Drawing 4 portraits of ${name}… ${f.portraits.status}` : `Pick the one that looks most like ${name}. It becomes their locked look.`}</p>
          <PicGrid ids={f.portraits.images.map((x) => x.id)} onPick={(id) => act("pick_portrait", { image_id: id })} disabled={busy} />
          {!f.portraits.busy && <button className="btn small" disabled={busy} onClick={() => act("draw_again")}>None of these: draw 4 more</button>}
          {f.portraits.error && <p className="warn-text">{f.portraits.error}</p>}</>}
        {f.stage === "practice" && <p><span className="spinner" /> Drawing practice pictures… {f.session?.pictures_left ? `${f.session.pictures_left} to go. ` : ""}{f.session?.picture_status}</p>}
        {f.stage === "pick" && f.session && <PickPractice s={f.session} best={f.best} busy={busy}
          onDone={(ids) => act("picked", { image_ids: ids })} onMore={() => act("more_practice")} />}
        {f.stage === "length" && f.presets && <>
          <p>How long should Burrow train? Training uses the whole graphics card; chat and pictures wait until it's done.</p>
          <div className="action-cards">{Object.entries(f.presets).map(([k, p], i) => (
            <button key={k} className="action-card" disabled={busy} onClick={() => act("train", { preset: k })}>
              <span className="action-letter">{String.fromCharCode(65 + i)}</span>
              <span className="action-body"><b>{p.label}{k === "normal" ? " (recommended)" : ""}</b><span>{p.hint}</span></span></button>))}</div></>}
        {f.stage === "train" && <p><span className="spinner" /> {f.session?.progress?.phase || "Getting ready…"}
          {f.session?.progress?.steps ? ` Step ${f.session.progress.step || 0} of ${f.session.progress.steps}.` : ""}
          {f.session?.progress?.eta_s ? ` About ${minutes(f.session.progress.eta_s)} left.` : ""}</p>}
        {f.stage === "test" && f.test && <>
          <p>{f.test.busy || !f.test.images.length ? `Drawing a test picture with ${name}'s trained look…` : "Does this look right?"}</p>
          <PicGrid ids={f.test.images.map((x) => x.id)} />
          {!f.test.busy && f.test.images.length > 0 && <div className="row" style={{ gap: 8 }}>
            <button className="btn small primary" onClick={() => act("keep")}><IconCheck className="ico" /> Looks right, keep it</button>
            <button className="btn small" onClick={() => act("test_again")}>Draw another test</button>
            <button className="btn small ghost" onClick={() => onOpen("training", f.character!.id)}>Compare saves on the Training page</button></div>}</>}
      </div>}
      {f.state === "done" && <p className="hint">{name}'s look is trained. Every picture of {name} now uses it.</p>}
      {(err || f.error) && <p className="warn-text">{err || f.error}</p>}
    </div>
  );
}

function PicGrid({ ids, onPick, disabled }: { ids: string[]; onPick?: (id: string) => void; disabled?: boolean }) {
  if (!ids.length) return null;
  return <div className="flow-pics">{ids.map((id) => onPick
    ? <button key={id} className="flow-pic" disabled={disabled} onClick={() => onPick(id)} title="Pick this one"><img src={thumbUrl(id)} alt="" /></button>
    : <img key={id} className="flow-pic" src={thumbUrl(id)} alt="" />)}</div>;
}

function PickPractice({ s, best, busy, onDone, onMore }: { s: NonNullable<Flow["session"]>; best?: [number, number]; busy: boolean;
  onDone: (ids: string[]) => void; onMore: () => void }) {
  const all = s.image_ids || [];
  const [kept, setKept] = useState<Set<string>>(() => new Set(s.picked || all));
  const flip = (id: string) => setKept((k) => { const n = new Set(k); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  return <>
    <p>Untick any that don't look like them (wrong face, hair or extra fingers). {best ? `${best[0]} to ${best[1]} good ones is best.` : ""}</p>
    <div className="flow-pics">{all.map((id) => (
      <button key={id} className={"flow-pic" + (kept.has(id) ? " on" : " off")} onClick={() => flip(id)} aria-pressed={kept.has(id)}>
        <img src={thumbUrl(id)} alt="" />{kept.has(id) && <span className="flow-tick">✓</span>}</button>))}</div>
    <div className="row" style={{ gap: 8, marginTop: 8 }}>
      <button className="btn small primary" disabled={busy} onClick={() => onDone(all.filter((i) => kept.has(i)))}>Use these {all.filter((i) => kept.has(i)).length}</button>
      <button className="btn small" disabled={busy} onClick={onMore}>Make 8 more</button></div>
  </>;
}

function GoalCard({ f, act, busy, err }: { f: Flow; act: (a: string, x?: Record<string, unknown>) => void; busy: boolean; err: string }) {
  const g = f.goal;
  const [steps, setSteps] = useState<string[] | null>(null);
  useEffect(() => { if (g && steps === null && g.state === "draft") setSteps(g.plan.map((s) => s.text)); }, [g, steps]);
  if (!g) return null;
  const draft = g.state === "draft" || g.state === "planning";
  return (
    <div className={"build-card flow-card" + (g.state === "done" ? " ok" : "")}>
      <div className="build-head"><b className="grow">{draft ? "The plan (change it before it starts)" : "Big goal"}: {g.goal.slice(0, 80)}</b></div>
      {g.state === "planning" && <p><span className="spinner" /> Writing the plan…</p>}
      {g.state === "draft" && steps && <>
        <ol className="flow-plan">{steps.map((t, i) => <li key={i}>
          <input value={t} aria-label={`Step ${i + 1}`} onChange={(e) => setSteps(steps.map((x, k) => k === i ? e.target.value : x))} />
          <button className="icon-btn" title="Remove this step" onClick={() => setSteps(steps.filter((_, k) => k !== i))}>✕</button></li>)}</ol>
        <div className="row" style={{ gap: 8 }}>
          <button className="btn small" onClick={() => setSteps([...steps, ""])}>Add a step</button>
          <button className="btn small primary" disabled={busy || !steps.some((s) => s.trim())} onClick={() => act("start", { steps: steps.filter((s) => s.trim()) })}>Start</button></div>
        <p className="hint">Nothing runs until you press Start. Each step costs a reply, so cutting steps you don't need saves time.</p></>}
      {!draft && <ul className="build-steps">{g.plan.map((s, i) => <li key={i} className={s.done ? "done" : "todo"}>
        <span className="tick">{s.done ? "✓" : ""}</span>{s.text}</li>)}</ul>}
      {!draft && g.state === "running" && <button className="btn small ghost" onClick={() => act("stop")}>Stop</button>}
      {g.summary && <p className="hint">{g.summary}</p>}
      {(err || g.error) && <p className="warn-text">{err || g.error}</p>}
    </div>
  );
}

/** v0.80.0 a "pick one" card: 2 to 4 options, the best one marked Recommended. A pick goes back as your next message,
 *  opens a page, or starts a download, depending on the option. */
function ChoiceCard({ f, busy, err, pick }: { f: Flow; busy: boolean; err: string; pick: (i: number) => void }) {
  const c = f.choice!;
  const done = c.picked >= 0;
  const verb = (a: string) => a === "get_model" || a === "get_video" || a === "get_music" ? "Get it" : a === "open" ? "Open"
    : a === "run" ? "Go" : a === "skip" ? "Not now" : "Pick";
  if (c.kind === "photos") {  // v0.83.0 "show me" a real thing: real photos, each linked to where it came from
    return <div className="build-card choice-card" role="group" aria-label={c.question}>
      <div className="build-head"><b className="grow">{c.question}</b></div>
      <div className="photo-grid">{c.options.map((o, i) => <a key={i} href={o.detail} target="_blank" rel="noreferrer" title={o.label}>
        <img src={o.image} alt={o.label} loading="lazy" referrerPolicy="no-referrer" /></a>)}</div>
      <p className="hint">Real photos from Wikimedia Commons. Click one to see where it came from. Want an AI picture instead? Ask me to draw it.</p>
    </div>;
  }
  if (c.kind === "plan") {  // v0.83.0 several jobs from one message, in order
    // v1.3.1 once the reply is written every job has started: the card says so instead of looking still to do
    const started = f.state === "done";
    return <div className={"build-card choice-card" + (started ? " ok" : "")} role="group" aria-label={c.question}>
      <div className="build-head"><b className="grow">{started ? "Started all of these" : c.question}</b></div>
      <ol className="plan-list">{c.options.map((o, i) => <li key={i}>{started && <IconCheck className="ico" />} {o.label}</li>)}</ol>
    </div>;
  }
  if (c.kind === "go") {  // v0.83.0 heads-up before a job that holds the graphics card for minutes
    return <div className={"build-card choice-card" + (done ? " ok" : "")} role="group" aria-label={c.question}>
      <div className="build-head"><b className="grow">{c.question}</b></div>
      {!done && <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>{c.options.map((o, i) =>
        <button key={i} className={"btn small" + (i === 0 ? " primary" : o.action === "skip" ? " ghost" : "")} disabled={busy}
          onClick={() => pick(i)}>{o.label}</button>)}</div>}
      {c.result && <p className="hint">{c.result}</p>}
      {err && <p className="warn-text">{err}</p>}
    </div>;
  }
  if (c.kind === "looks") {  // v0.96.0 three looks before a page: pick one, then it's made
    return <div className={"build-card choice-card" + (done ? " ok" : "")} role="group" aria-label={c.question}>
      <div className="build-head"><b className="grow">{c.question}</b></div>
      <div className="looks-grid" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))", gap: 10 }}>
        {c.options.map((o, i) => <button key={i} className={"look-pick" + (c.picked === i ? " on" : "")} disabled={busy || done}
          onClick={() => pick(i)} style={{ textAlign: "left", padding: 6, borderRadius: 10, border: "1px solid var(--line, #444)", background: "transparent", color: "inherit", opacity: done && c.picked !== i ? 0.5 : 1 }}>
          {o.image && <img src={o.image} alt="" style={{ width: "100%", borderRadius: 6, display: "block" }} />}
          <b style={{ display: "block", marginTop: 4 }}>{o.label}</b>
          {o.detail && <span className="hint" style={{ margin: 0 }}>{o.detail}</span>}
        </button>)}
      </div>
      {err && <p className="warn-text">{err}</p>}
    </div>;
  }
  if (c.kind === "shots") {  // v0.97.0 a shot list to OK before a longer clip starts
    const shots = (c.options[0]?.detail || "").split(" / ").filter(Boolean);
    return <div className={"build-card choice-card" + (done ? " ok" : "")} role="group" aria-label={c.question}>
      <div className="build-head"><b className="grow">{c.question}</b></div>
      <ol className="plan-list">{shots.map((t, i) => <li key={i}><b>{i * 5}-{i * 5 + 5} s</b> · {t}</li>)}</ol>
      {!done && <div className="row" style={{ gap: 8 }}>{c.options.map((o, i) =>
        <button key={i} className={"btn small" + (i === 0 ? " primary" : " ghost")} disabled={busy} onClick={() => pick(i)}>{o.label}</button>)}</div>}
      {c.result && <p className="hint">{c.result}</p>}
      {err && <p className="warn-text">{err}</p>}
    </div>;
  }
  if (c.kind === "note") {  // v0.81.2 a plain line under the reply ("this picture starts moving once it's drawn")
    return <div className="build-card choice-card one" role="status"><span className="grow">{c.question}</span></div>;
  }
  if (c.kind === "usual") {  // v0.94.0 "Using your usual: NeoForge" with a Change button
    return <div className={"build-card choice-card one" + (done ? " ok" : "")} role="group" aria-label={c.question}>
      <span className="grow">{done ? <><s>{c.question}</s> · Asking again</> : <><IconCheck className="ico" /> {c.question}</>}</span>
      {!done && <button className="btn small ghost" disabled={busy} onClick={() => pick(0)}>Change</button>}
    </div>;
  }
  if (c.kind === "setting") {
    return <div className={"build-card choice-card one" + (done ? " ok" : "")} role="group" aria-label={c.question}>
      <span className="grow">{done ? <><s>{c.question}</s> · Undone</> : <><IconCheck className="ico" /> {c.question}</>}</span>
      {!done && <button className="btn small ghost" disabled={busy} onClick={() => pick(0)}>Undo</button>}
    </div>;
  }
  if (c.kind === "open" && c.options.length === 1) {
    const o = c.options[0];
    return <div className="build-card choice-card one" role="group" aria-label={c.question}>
      <span className="grow">{c.question}</span>
      <button className="btn small primary" disabled={busy} onClick={() => pick(0)} title={o.detail}>{o.label}</button>
    </div>;
  }
  return (
    <div className={"build-card choice-card" + (done ? " ok" : "")} role="group" aria-label={c.question}>
      {c.context && <p className="choice-context">{c.context}</p>}
      <div className="build-head"><b className="grow">{c.question}</b></div>
      <div className="choice-list">{c.options.map((o, i) => {
        const rec = i === c.recommended && !done;
        return <div key={i} className={"choice-row" + (rec ? " rec" : "") + (c.picked === i ? " picked" : "") + (done && c.picked !== i ? " faded" : "")}>
          <div className="grow"><b>{o.label}</b>{rec && <span className="badge accent">Recommended</span>}
            {o.badge && <span className="badge">{o.badge}</span>}
            {o.detail && <small>{o.detail}</small>}
            {/* v0.89.0 (batch 16, 1): each option's main gain and cost, and why the recommended one fits */}
            {(o.gain || o.cost) && <small className="choice-gc">{o.gain && <span className="gain">+ {o.gain}</span>}
              {o.cost && <span className="cost">− {o.cost}</span>}</small>}
            {rec && c.why && <small className="choice-why">Why: {c.why}</small>}</div>
          {!done && <button className={"btn small" + (rec ? " primary" : "")} disabled={busy} onClick={() => pick(i)}>{verb(o.action)}</button>}
          {c.picked === i && <span className="choice-tick"><IconCheck className="ico" /></span>}
        </div>;
      })}</div>
      {c.result && <p className="hint">{c.result}</p>}
      {err && <p className="warn-text">{err}</p>}
    </div>
  );
}

/** v0.83.0 one card for a big, vague ask: 2 or 3 quick questions, then Start sends the answers as your message. */
function FormCard({ f, busy, err, start }: { f: Flow; busy: boolean; err: string; start: (text: string, first: number) => void }) {
  const c = f.choice!;
  const qs = [{ question: c.question, options: c.options.map((o) => o.label) }, ...(c.groups || [])];
  const [picks, setPicks] = useState<number[]>(qs.map((_, i) => i === 0 ? Math.max(0, c.recommended) : 0));
  const done = c.picked >= 0;
  const send = () => start(qs.map((q, i) => `${q.question.replace(/[?:]\s*$/, "")}: ${q.options[picks[i]]}`).join(". ") + ". Go ahead.", picks[0]);
  return (
    <div className={"build-card choice-card" + (done ? " ok" : "")} role="group" aria-label="A few quick choices">
      {qs.map((q, qi) => <div key={qi} className="form-q">
        <b>{q.question}</b>
        <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>{q.options.map((o, oi) =>
          <button key={oi} className={"chip" + (picks[qi] === oi ? " on" : "")} aria-pressed={picks[qi] === oi} disabled={busy || done}
            onClick={() => setPicks(picks.map((p, k) => k === qi ? oi : p))}>{o}</button>)}</div>
      </div>)}
      {!done && <button className="btn small primary" disabled={busy} onClick={send}>Start</button>}
      {c.result && <p className="hint">{c.result}</p>}
      {err && <p className="warn-text">{err}</p>}
    </div>
  );
}
