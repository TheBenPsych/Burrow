import { useEffect, useState } from "react";
import { AutoAction, Checkup, DoctorTip, Safety, ago, auto } from "../auto";
import { toast } from "./Toast";

// v0.43.0 Settings → Updates and help: Burrow looks after itself.

/** Switches for fixing itself and auto tidy, the health check, and the settings doctor. */
export function SelfCareCard() {
  const [on, setOn] = useState<{ self_heal: boolean; auto_tidy: boolean; gpu_cooldown: boolean } | null>(null);
  const [check, setCheck] = useState<Checkup | null>(null);
  const [tips, setTips] = useState<DoctorTip[]>([]);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  useEffect(() => {
    auto.setting({}).then((s) => setOn({ self_heal: s.self_heal !== false, auto_tidy: s.auto_tidy !== false, gpu_cooldown: s.gpu_cooldown !== false })).catch(() => {});
    auto.checkup().then(setCheck).catch(() => {});
    auto.doctor().then((d) => setTips(d.findings)).catch(() => {});
  }, []);
  const flip = async (k: "self_heal" | "auto_tidy" | "gpu_cooldown", v: boolean) => {
    const s = await auto.setting({ [k]: v });
    setOn({ self_heal: s.self_heal !== false, auto_tidy: s.auto_tidy !== false, gpu_cooldown: s.gpu_cooldown !== false });
    toast("Saved");
  };
  const run = async (what: string, f: () => Promise<void>) => {
    setBusy(what); setErr("");
    try { await f(); } catch (e) { setErr((e as Error).message); } finally { setBusy(""); }
  };
  return (
    <div className="card">
      <h2>Burrow looks after itself</h2>
      {on && <>
        <label className="toggle">
          <input type="checkbox" checked={on.self_heal} onChange={(e) => flip("self_heal", e.target.checked)} />
          Fix problems by itself (recommended)</label>
        <p className="hint">If the chat engine stops mid-reply, Burrow starts it again with safer settings and carries on. A picture
          that runs out of graphics memory is made again, smaller. A reply that starts repeating itself is cut and finished.
          Dropped or damaged downloads try again by themselves.</p>
        <label className="toggle" style={{ marginTop: 8 }}>
          <input type="checkbox" checked={on.auto_tidy} onChange={(e) => flip("auto_tidy", e.target.checked)} />
          Clear temporary files when the disk runs low</label>
        <p className="hint">Only unfinished downloads, the picture engine's scratch files and caches. Never your models, pictures,
          chats or characters.</p>
        <label className="toggle" style={{ marginTop: 8 }}>
          <input type="checkbox" checked={on.gpu_cooldown} onChange={(e) => flip("gpu_cooldown", e.target.checked)} />
          Cool-down mode (recommended)</label>
        <p className="hint">When the graphics card gets hot (83°C or more), Burrow waits a little before the next picture or clip
          until it's cooler (at most 4 minutes), so long jobs don't keep it hot for hours.</p>
      </>}

      <h3 style={{ marginTop: 18 }}>Health check</h3>
      <p className="hint" style={{ marginTop: 0 }}>Runs when Burrow opens and every half hour while it's open: disk space, model
        files, the engines and your chats file.{check?.checked_at ? ` Last checked ${ago(check.checked_at)}.` : ""}</p>
      {check && !check.problems.length && check.checked_at > 0 && <p className="ok-note">Everything looks good.</p>}
      {check?.fixed.map((f) => <p key={f} className="hint">Fixed by itself: {f}.</p>)}
      {check?.problems.map((p) => (
        <div key={p.key} className={"notice " + (p.level === "bad" ? "bad" : "warn")} style={{ marginBottom: 8 }}>
          <b>{p.title}</b><div>{p.detail}</div>
          {p.fix && <button className="btn small" style={{ marginTop: 8 }} disabled={!!busy}
            onClick={() => run(p.key, async () => { const r = await auto.fixProblem(p.key); setCheck(r); toast(r.message); })}>
            {busy === p.key ? "Fixing…" : p.fix.label}</button>}
        </div>
      ))}
      <button className="btn small ghost" disabled={!!busy}
        onClick={() => run("check", async () => setCheck(await auto.runCheckup()))}>{busy === "check" ? "Checking…" : "Check now"}</button>

      <h3 style={{ marginTop: 18 }}>Settings doctor</h3>
      {!tips.length ? <p className="hint" style={{ marginTop: 0 }}>Your settings look right for this PC.</p> : <>
        <p className="hint" style={{ marginTop: 0 }}>These settings slow Burrow down or waste memory. Each fix can be undone below.</p>
        {tips.map((t) => (
          <div key={t.key} className="notice warn" style={{ marginBottom: 8 }}>
            <b>{t.title}</b><div>{t.why}</div>
            <button className="btn small" style={{ marginTop: 8 }} disabled={!!busy}
              onClick={() => run(t.key, async () => { setTips((await auto.doctorFix(t.key)).findings); toast("Fixed"); })}>
              {busy === t.key ? "Fixing…" : "Fix it"}</button>
          </div>
        ))}
      </>}
      {err && <div className="notice bad">{err}</div>}
    </div>
  );
}

/** Safety copies before updates and the self-test after them. */
export function SafeUpdatesCard() {
  const [s, setS] = useState<Safety | null>(null);
  useEffect(() => { auto.safety().then(setS).catch(() => {}); }, []);
  if (!s) return null;
  const t = s.selftest;
  return (
    <div className="card">
      <h2>Safe updates</h2>
      <p className="hint" style={{ marginTop: 0 }}>Right before an update, Burrow copies your chats, characters and settings to a safety
        file (the newest three are kept). The first time a new version opens, it tests itself; if it's broken, the Windows app goes
        back to the version you had and doesn't offer the broken one again.</p>
      {t && <p className={t.ok ? "ok-note" : "notice bad"}>
        {t.ok ? `Last update (${t.from} to ${t.to}) passed its self-test.`
          : `Version ${t.to} failed its self-test: ${t.problems.join("; ")}.${t.rolled_back ? ` Burrow is ${t.rolled_back}.` : ""}`}</p>}
      {s.skip_version && <p className="hint">Version {s.skip_version} won't be offered again; a newer one will be.</p>}
      <p className="hint">{s.copies.length ? `${s.copies.length} safety ${s.copies.length === 1 ? "copy" : "copies"}, newest ${ago(s.copies[0].at)}.`
        : "No safety copies yet: the first one is made with your next update."}</p>
    </div>
  );
}

/** "What Burrow did by itself": every automatic action, newest first, with Undo where it can be undone. */
export function AutoTimeline({ kind = "", title = "What Burrow did by itself", limit = 50 }: { kind?: string; title?: string; limit?: number }) {
  const [items, setItems] = useState<AutoAction[] | null>(null);
  const [err, setErr] = useState("");
  const load = () => auto.log(kind, limit).then((r) => setItems(r.items)).catch((e) => setErr((e as Error).message));
  useEffect(() => { load(); }, [kind]);
  const undo = async (a: AutoAction) => {
    setErr("");
    try { await auto.undo(a.id); toast("Undone"); load(); } catch (e) { setErr((e as Error).message); }
  };
  return (
    <div className="card">
      <h2>{title}</h2>
      <p className="hint" style={{ marginTop: 0 }}>Everything Burrow did without asking, newest first. Undo puts it back where it can.</p>
      {items && !items.length && <p className="hint">Nothing yet.</p>}
      <ul className="auto-timeline">
        {items?.map((a) => (
          <li key={a.id} className={a.undone ? "undone" : ""}>
            <span className="auto-when">{ago(a.at)}</span>
            <span className="auto-kind">{a.label}</span>
            <span className="auto-text">{a.text}{a.undone ? " (undone)" : ""}</span>
            {a.can_undo && <button className="btn small ghost" onClick={() => undo(a)}>Undo</button>}
          </li>
        ))}
      </ul>
      {err && <div className="notice bad">{err}</div>}
    </div>
  );
}
