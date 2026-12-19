import { useEffect, useState } from "react";
import { askYes } from "./Ask";
import { fmtBytes } from "../api";
import { Autopilot, TasteTest, ago, pilot } from "../auto";
import { Markdown } from "./Markdown";
import { toast } from "./Toast";

// v0.44.0 Models on autopilot: offers of better models, blind taste tests, what each model fits, unused models.

function Taste({ t, onChange }: { t: TasteTest; onChange: (t: TasteTest | null) => void }) {
  const [i, setI] = useState(() => Math.max(0, t.items.findIndex((x) => !x.pick)));
  const [busy, setBusy] = useState(false);
  if (t.state === "running") return <p className="hint">Taste test running: both models are answering a few of your messages…</p>;
  if (t.state === "error") return <div className="notice bad">The taste test stopped: {t.error}</div>;
  if (t.state === "done") {
    const won = t.verdict === "new" ? t.new_name : t.verdict === "old" ? t.old_name : "";
    return <div className="notice">
      <b>Taste test: {t.new_name} against {t.old_name}</b>
      <div>{won ? `You preferred ${won} (${t.verdict === "new" ? t.new_wins : t.old_wins} of ${t.items.length}).` : "It was a tie."}</div>
      <div className="row" style={{ marginTop: 8 }}>
        {t.verdict === "new" && <button className="btn small primary" onClick={async () => { const r = await pilot.switchTo(t.new); toast(`Switched to ${r.name}`); }}>
          Switch to {t.new_name}</button>}
        <button className="btn small ghost" onClick={async () => { await pilot.dropTest(t.new); onChange(null); }}>Done</button>
      </div>
    </div>;
  }
  const it = t.items[i];
  const pick = async (p: "a" | "b" | "tie") => {
    setBusy(true);
    try { const n = await pilot.vote(t.new, i, p); onChange(n); setI(Math.min(i + 1, t.items.length - 1)); }
    finally { setBusy(false); }
  };
  return (
    <div className="taste">
      <b>Blind taste test {i + 1} of {t.items.length}</b>
      <p className="hint" style={{ marginTop: 4 }}>Your message: “{it.prompt.slice(0, 240)}{it.prompt.length > 240 ? "…" : ""}”. Which reply is better?
        You'll see which model wrote which at the end.</p>
      <div className="taste-pair">
        <div className="taste-reply"><div className="taste-label">Reply A</div><Markdown text={it.a} /></div>
        <div className="taste-reply"><div className="taste-label">Reply B</div><Markdown text={it.b} /></div>
      </div>
      <div className="row" style={{ marginTop: 8 }}>
        <button className="btn small" disabled={busy} onClick={() => pick("a")}>A is better</button>
        <button className="btn small" disabled={busy} onClick={() => pick("b")}>B is better</button>
        <button className="btn small ghost" disabled={busy} onClick={() => pick("tie")}>About the same</button>
      </div>
    </div>
  );
}

/** Things waiting for you (an offer, a taste test, unused models). Shows nothing when there's nothing to do. */
export function AutopilotNotes() {
  const [a, setA] = useState<Autopilot | null>(null);
  useEffect(() => { pilot.get().then(setA).catch(() => {}); }, []);
  if (!a) return null;
  const tests = a.tests.filter((t) => t.state !== "running");
  const offers = a.offers.filter((o) => o.state === "ready" || o.state === "downloading" || o.state === "testing");
  if (!tests.length && !offers.length) return null;
  return (
    <div className="card">
      <h2>From the model autopilot</h2>
      {offers.map((o) => (
        <div key={o.id} className="notice" style={{ marginBottom: 8 }}>
          <b>A better model for your {o.label} setup: {o.names.join(", ")}</b>
          <div>{o.state === "downloading" ? "Downloading while you're away." : o.state === "testing" ? "Downloaded. Burrow is testing it."
            : "Ready. Your current model stays until you switch."}</div>
          {o.state === "ready" && <div className="row" style={{ marginTop: 8 }}>
            {/* v1.2.3 (Ben: "a quick way to press yes"): a clear yes button on every ready offer */}
            {o.new ? <button className="btn small primary" onClick={async () => {
              try { const r = await pilot.switchTo(o.new!); toast(`Switched to ${r.name}`); setA(await pilot.get()); }
              catch (e) { toast((e as Error).message); } }}>Switch now</button>
              : <button className="btn small primary" onClick={() => { location.hash = "#/models"; }}>Open Models</button>}
            <button className="btn small ghost" onClick={async () => { await pilot.dismiss(o.id); setA(await pilot.get()); }}>Not now</button>
          </div>}
        </div>
      ))}
      {tests.map((t) => <Taste key={t.new} t={t} onChange={() => pilot.get().then(setA)} />)}
    </div>
  );
}

/** Settings → Graphics card and memory: the switches, what each model fits, and unused models. */
export function AutopilotCard() {
  const [a, setA] = useState<Autopilot | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { pilot.get().then(setA).catch(() => {}); }, []);
  if (!a) return null;
  const set = async (b: { on?: boolean; downloads?: boolean }) => { setA(await pilot.set(b)); toast("Saved"); };
  const remove = async (id: string, name: string) => {
    if (!(await askYes(`Remove ${name}?`, "Its files are deleted from your PC.", { yes: "Remove", danger: true }))) return;
    setErr("");
    try { const r = await pilot.remove(id); setA({ ...a, unused: r.unused }); toast(`Removed ${r.removed}`); }
    catch (e) { setErr((e as Error).message); }
  };
  return (
    <div className="card">
      <h2>Models on autopilot</h2>
      <label className="toggle"><input type="checkbox" checked={a.on} onChange={(e) => set({ on: e.target.checked })} />
        Look after my models by themselves (recommended)</label>
      <p className="hint">Measures each chat model for your graphics card, learns when you usually make pictures so the picture model is
        ready sooner, and lists models you haven't used in a month.</p>
      <label className="toggle" style={{ marginTop: 8 }}><input type="checkbox" checked={a.downloads} disabled={!a.on}
        onChange={(e) => set({ downloads: e.target.checked })} />
        Download better models while I'm away</label>
      <p className="hint">When a better model comes out for a setup you installed, Burrow downloads it while you're away (Burrow open,
        untouched for 10 minutes), gives it a blind taste test against yours, and asks before switching. Your old model stays.</p>
      {a.tuning.length > 0 && <>
        <h3 style={{ marginTop: 16 }}>What fits your graphics card</h3>
        <ul className="plain-list">
          {a.tuning.map((t) => <li key={t.id}><b>{t.name}</b>: up to {Math.round(t.ctx / 1024)}K chat memory on its own
            {t.ctx_with_pictures ? `, ${Math.round(t.ctx_with_pictures / 1024)}K with room for pictures` : ""}
            {t.tok_s ? ` · writes about ${Math.round(t.tok_s * 0.75)} words a second` : ""}</li>)}
        </ul>
      </>}
      <h3 style={{ marginTop: 16 }}>Not used in 30 days</h3>
      {!a.unused.length ? <p className="hint" style={{ marginTop: 0 }}>Every model was used recently.</p> :
        <ul className="plain-list">
          {a.unused.map((u) => <li key={u.id} className="row" style={{ justifyContent: "space-between" }}>
            <span><b>{u.name}</b> · {fmtBytes(u.bytes)} · {u.last_used ? `last used ${ago(u.last_used)}` : "never used"}</span>
            <button className="btn small ghost" onClick={() => remove(u.id, u.name)}>Remove</button>
          </li>)}
        </ul>}
      {err && <div className="notice bad">{err}</div>}
    </div>
  );
}
