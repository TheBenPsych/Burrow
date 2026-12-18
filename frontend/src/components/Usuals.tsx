import { useEffect, useState } from "react";
import { req } from "../api";

type Usual = { key: string; question: string; usual: string; options: string[]; at: number };

/** v0.94.0 Settings → Chat: the answers Burrow now uses by itself (you picked the same one three times). */
export function UsualsCard({ on, save }: { on: boolean; save: (p: { learn_usuals: boolean }) => void }) {
  const [items, setItems] = useState<Usual[]>([]);
  const [err, setErr] = useState("");
  useEffect(() => { req<{ items: Usual[] }>("GET", "/api/usuals").then((r) => setItems(r.items)).catch(() => {}); }, []);
  const clear = (k: string) => req<{ items: Usual[] }>("DELETE", `/api/usuals?key=${encodeURIComponent(k)}`)
    .then((r) => { setItems(r.items); setErr(""); }).catch((e) => setErr((e as Error).message));
  return (
    <div className="card">
      <h2>Your usual answers</h2>
      <label className="toggle">
        <input type="checkbox" checked={on} onChange={(e) => save({ learn_usuals: e.target.checked })} />
        Stop asking what I always answer the same (recommended)</label>
      <p className="hint">When you pick the same option on the same kind of question three times in a row, Burrow uses it by
        itself next time and says so in one line under the reply, with a Change button.</p>
      {items.length === 0
        ? <p className="hint">No usual answers yet.</p>
        : <ul className="plain-list">{items.map((u) => (
          <li key={u.key} className="row" style={{ gap: 8 }}>
            <span className="grow"><b>{u.usual}</b> <span className="hint">for "{u.question}"</span></span>
            <button className="btn small ghost" onClick={() => clear(u.key)}>Clear</button>
          </li>))}</ul>}
      {err && <p className="warn-text">{err}</p>}
    </div>
  );
}
