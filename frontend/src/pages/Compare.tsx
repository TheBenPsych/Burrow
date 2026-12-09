import { useEffect, useRef, useState } from "react";
import { Character, CompareScore, InstalledModel, api, streamCompare } from "../api";
import { ErrorNote } from "../components/CopyForClaude";
import { Markdown } from "../components/Markdown";
import { IconStop } from "../components/icons";
import { ModelTest } from "../components/ModelTest";

type Go = (page: string, id?: string) => void;
type Slot = { text: string; step: string; done: boolean; tps?: number };
const empty = (): Slot[] => [{ text: "", step: "", done: false }, { text: "", step: "", done: false }];

/** Models → Compare two models: one message, two replies, you pick the better one (blind if you like). */
export function ComparePage({ go, start = "two" }: { go: Go; start?: "two" | "test" }) {
  const [tab, setTab] = useState<"two" | "test">(start);
  return (
    <>
      <div className="topbar"><h1><button className="crumb" onClick={() => go("models")}>Models</button><span className="crumb-sep">/</span>Compare models</h1></div>
      <div className="page narrow">
        <div>
          <div className="tabs">
            <button className={tab === "two" ? "on" : ""} onClick={() => setTab("two")}>Two models, your message</button>
            <button className={tab === "test" ? "on" : ""} onClick={() => setTab("test")}>Test models</button>
          </div>
          {tab === "two" ? <CompareTwo /> : <ModelTest />}
        </div>
      </div>
    </>
  );
}

/** One message to two models, you vote. */
function CompareTwo() {
  const [models, setModels] = useState<InstalledModel[]>([]);
  const [chars, setChars] = useState<Character[]>([]);
  const [pick, setPick] = useState<[string, string]>(["", ""]);
  const [charId, setCharId] = useState("");
  const [message, setMessage] = useState("");
  const [blind, setBlind] = useState(true);
  const [slots, setSlots] = useState<Slot[]>(empty);
  const [names, setNames] = useState<{ id: string; name: string }[] | null>(null);
  const [running, setRunning] = useState(false);
  const [voted, setVoted] = useState<string | null>(null);
  const [scores, setScores] = useState<CompareScore[]>([]);
  const [err, setErr] = useState("");
  const [note, setNote] = useState("");
  const abort = useRef<(() => void) | null>(null);

  useEffect(() => {
    api.models().then((ms) => {
      setModels(ms);
      const loaded = ms.find((m) => m.loaded);
      const first = loaded?.id || ms[0]?.id || "";
      setPick([first, ms.find((m) => m.id !== first)?.id || ""]);
    }).catch((e) => setErr(e.message));
    api.characters().then(setChars).catch(() => {});
    api.compareScores().then((r) => setScores(r.scores)).catch(() => {});
    return () => abort.current?.();
  }, []);

  const start = () => {
    setErr(""); setNote(""); setNames(null); setVoted(null); setSlots(empty()); setRunning(true);
    const h = streamCompare({ models: pick, message, character_id: charId || undefined, blind, ctx: 8192 }, (e) => {
      if (e.type === "step") {
        if (e.slot < 0) setNote(e.text);
        else setSlots((s) => s.map((x, i) => (i === e.slot ? { ...x, step: e.text } : x)));
      } else if (e.type === "content") setSlots((s) => s.map((x, i) => (i === e.slot ? { ...x, text: x.text + e.text, step: "" } : x)));
      else if (e.type === "speed") setSlots((s) => s.map((x, i) => (i === e.slot ? { ...x, tps: e.tps } : x)));
      else if (e.type === "slot_done") setSlots((s) => s.map((x, i) => (i === e.slot ? { ...x, done: true, step: "" } : x)));
      else if (e.type === "done") setNames(e.models);
      else if (e.type === "error") setErr(e.detail);
    });
    abort.current = h.abort;
    h.done.finally(() => { setRunning(false); setNote(""); });
  };

  const vote = async (winner: string) => {
    if (!names) return;
    try { const r = await api.vote(winner, names.map((n) => n.id)); setScores(r.scores); setVoted(winner || "tie"); }
    catch (e) { setErr((e as Error).message); }
  };

  const nameOf = (id: string) => models.find((m) => m.id === id)?.name || "";
  const show = (slot: number) => (blind && !voted ? `Reply ${slot === 0 ? "A" : "B"}` : names ? names[slot].name : blind ? `Reply ${slot === 0 ? "A" : "B"}` : nameOf(pick[slot]));
  const canStart = pick[0] && pick[1] && pick[0] !== pick[1] && message.trim() && !running;

  return (
    <>
          <p className="muted" style={{ marginTop: 0 }}>Send one message to two models and pick the better reply. Burrow loads them one at
            a time (each gets the whole graphics card), then puts your chat model back. With <b>Blind test</b> on, you don't see which
            is which until you vote.</p>
          {models.length < 2 && <div className="notice">Install at least two chat models first (Models → Find models, or Recommended setups).</div>}
          <div className="card">
            <div className="row wrap" style={{ gap: 12 }}>
              {[0, 1].map((i) => (
                <label className="field grow" key={i} style={{ minWidth: 220 }}><span>Model {i + 1}</span>
                  <select value={pick[i]} disabled={running} onChange={(e) => setPick(i === 0 ? [e.target.value, pick[1]] : [pick[0], e.target.value])}>
                    {models.map((m) => <option key={m.id} value={m.id} disabled={m.id === pick[1 - i]}>{m.name}{m.loaded ? " (loaded)" : ""}{m.fit === "too_big" ? " (too big)" : ""}</option>)}
                  </select></label>
              ))}
            </div>
            <label className="field" style={{ marginTop: 10 }}><span>Talk to (optional)</span>
              <select value={charId} disabled={running} onChange={(e) => setCharId(e.target.value)}>
                <option value="">No character: a plain assistant</option>
                {chars.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </select></label>
            <textarea rows={4} style={{ marginTop: 10, width: "100%" }} value={message} maxLength={20000} disabled={running}
              placeholder="Your message, e.g. Write the opening of a mystery set on a night train."
              onChange={(e) => setMessage(e.target.value)} />
            <div className="row wrap" style={{ gap: 12, marginTop: 10 }}>
              <label className="toggle"><input type="checkbox" checked={blind} disabled={running} onChange={(e) => setBlind(e.target.checked)} /> Blind test</label>
              <span className="grow" />
              {running ? <button className="btn" onClick={() => abort.current?.()}><IconStop /> Stop</button>
                : <button className="btn primary" disabled={!canStart} onClick={start}>Compare</button>}
            </div>
          </div>
          {err && <ErrorNote>{err}</ErrorNote>}
          {note && <div className="row muted" style={{ margin: "10px 0" }}><span className="spinner" /> {note}</div>}
          {(running || names) && (
            <div className="compare-grid">
              {[0, 1].map((i) => (
                <div className={"card compare-col" + (voted && names && voted === names[i].id ? " won" : "")} key={i}>
                  <div className="row" style={{ justifyContent: "space-between" }}>
                    <strong>{show(i)}</strong>
                    {slots[i].tps && (!blind || voted) ? <span className="faint small">{slots[i].tps} tokens a second</span> : null}
                  </div>
                  {slots[i].step && <div className="row muted small" style={{ marginTop: 8 }}><span className="spinner" /> {slots[i].step}</div>}
                  {!slots[i].text && !slots[i].step && !slots[i].done && <div className="faint small" style={{ marginTop: 8 }}>Waiting for its turn…</div>}
                  <div className="compare-text"><Markdown text={slots[i].text} /></div>
                  {names && !voted && <button className="btn primary small" onClick={() => vote(names[i].id)}>This one is better</button>}
                </div>
              ))}
            </div>
          )}
          {names && !voted && <div className="row" style={{ justifyContent: "center", gap: 8 }}>
            <button className="btn ghost small" onClick={() => vote("")}>About the same</button></div>}
          {voted && <div className="notice" style={{ marginTop: 10 }}>{voted === "tie" ? "Saved as a tie." : `You picked ${names?.find((n) => n.id === voted)?.name}.`} Try another
            message to see if it holds up.</div>}
          {scores.length > 0 && (
            <div className="card" style={{ marginTop: 16 }}>
              <h2>Scoreboard</h2>
              <p className="hint" style={{ marginTop: 0 }}>How often each model won your votes (a tie counts as half).</p>
              <div className="list">
                {scores.map((s) => (
                  <div className="item" key={s.id} style={{ padding: "8px 10px" }}>
                    <div className="grow"><strong>{s.name}</strong></div>
                    <span className="faint small">{s.wins} won · {s.losses} lost · {s.ties} tie{s.ties === 1 ? "" : "s"}</span>
                    <strong style={{ minWidth: 48, textAlign: "right" }}>{s.rate}%</strong>
                  </div>
                ))}
              </div>
              <button className="btn small ghost" style={{ marginTop: 8 }} onClick={async () => setScores((await api.clearScores()).scores)}>Clear the scoreboard</button>
            </div>
          )}
    </>
  );
}
