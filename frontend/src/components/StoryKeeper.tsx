import { useEffect, useState } from "react";
import { KeeperPerson, KeeperSheet, api } from "../api";
import { Modal } from "./Modal";
import { ErrorNote } from "./CopyForClaude";

const FIELDS: [keyof KeeperPerson, string][] = [["wearing", "Wearing now"], ["condition", "Condition"], ["feelings", "Feelings"]];

/** Story keeper: what each person wears, how they are and how they feel, plus what has happened. Burrow keeps it up
 *  to date by itself every few replies and the AI reads it before every reply. Everything here can be changed by hand. */
export function StoryKeeperDialog({ convId, onClose }: { convId: string; onClose: () => void }) {
  const [s, setS] = useState<KeeperSheet | null>(null);
  const [people, setPeople] = useState<KeeperPerson[]>([]);
  const [events, setEvents] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [dirty, setDirty] = useState(false);
  const take = (r: KeeperSheet) => { setS(r); setPeople(r.people); setEvents(r.events); setDirty(false); };
  useEffect(() => { api.keeper(convId).then(take).catch((e) => setErr((e as Error).message)); }, [convId]);

  const run = async (f: () => Promise<KeeperSheet>) => {
    setBusy(true); setErr("");
    try { take(await f()); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const setField = (i: number, k: keyof KeeperPerson, v: string) => {
    setPeople(people.map((p, j) => (j === i ? { ...p, [k]: v } : p))); setDirty(true);
  };

  return (
    <Modal title="Story keeper" onClose={onClose} wide>
      <p className="hint" style={{ marginTop: 0 }}>Burrow keeps track of where the story stands: what each person is wearing,
        how they are, and how they feel about the others. It updates by itself every couple of replies, and the AI reads it
        before writing, so it doesn't forget. Pictures use the clothes listed here. You can fix anything by hand.</p>
      {!s && !err && <div className="row muted"><span className="spinner" /> Loading…</div>}
      {s && <>
        <label className="row" style={{ gap: 8, margin: "4px 0 14px" }}>
          <input type="checkbox" checked={s.enabled} disabled={busy}
            onChange={(e) => run(() => api.saveKeeper(convId, { on: e.target.checked }))} />
          Keep this up to date by itself in this chat
        </label>
        {people.length === 0 && events.length === 0 && <p className="muted">Nothing written down yet. It fills in after a
          couple of replies, or press <b>Update now</b>.</p>}
        {people.map((p, i) => (
          <div className="keeper-person" key={i}>
            <div className="row" style={{ justifyContent: "space-between" }}>
              <input className="keeper-name" aria-label="Name" value={p.name} onChange={(e) => setField(i, "name", e.target.value)} />
              <button className="btn small ghost" onClick={() => { setPeople(people.filter((_, j) => j !== i)); setDirty(true); }}>Remove</button>
            </div>
            {FIELDS.map(([k, label]) => (
              <label className="keeper-field" key={k}><span>{label}</span>
                <input value={(p[k] as string) || ""} maxLength={160} onChange={(e) => setField(i, k, e.target.value)} /></label>
            ))}
          </div>
        ))}
        {events.length > 0 && <>
          <h3 className="keeper-h">What has happened</h3>
          <ol className="keeper-events">
            {events.map((e, i) => <li key={i}><span>{e}</span>
              <button className="icon-btn" aria-label="Remove" title="Remove" onClick={() => { setEvents(events.filter((_, j) => j !== i)); setDirty(true); }}>×</button></li>)}
          </ol>
        </>}
        {err && <ErrorNote>{err}</ErrorNote>}
        <div className="row" style={{ marginTop: 14, gap: 8 }}>
          {dirty && <button className="btn primary" disabled={busy} onClick={() => run(() => api.saveKeeper(convId, { people, events }))}>Save changes</button>}
          <button className="btn" disabled={busy || dirty} onClick={() => run(() => api.updateKeeper(convId))}
            title="Read the newest part of the story now">{busy ? <><span className="spinner" /> Reading the story…</> : "Update now"}</button>
          <button className="btn ghost" onClick={onClose}>Close</button>
        </div>
      </>}
      {!s && err && <ErrorNote>{err}</ErrorNote>}
    </Modal>
  );
}
