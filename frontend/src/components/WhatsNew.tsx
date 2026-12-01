import { useEffect, useState } from "react";
import { ChangeEntry, api } from "../api";
import { Markdown } from "./Markdown";
import { Modal } from "./Modal";

const SEEN_KEY = "burrow.seenVersion";

function read(): string | null { try { return localStorage.getItem(SEEN_KEY); } catch { return null; } }
function write(v: string) { try { localStorage.setItem(SEEN_KEY, v); } catch { /* private window */ } }

function newer(a: string, b: string): boolean {
  const p = (v: string) => (v.match(/\d+/g) ?? []).slice(0, 3).map(Number);
  const x = p(a), y = p(b);
  for (let i = 0; i < 3; i++) if ((x[i] ?? 0) !== (y[i] ?? 0)) return (x[i] ?? 0) > (y[i] ?? 0);
  return false;
}

/** The versions of Burrow newer than the one this browser last saw, once per update. A first visit just remembers. */
export function useWhatsNew(version: string | undefined): [ChangeEntry[], () => void] {
  const [items, setItems] = useState<ChangeEntry[]>([]);
  useEffect(() => {
    if (!version) return;
    const seen = read();
    if (!seen) { write(version); return; }
    if (!newer(version, seen)) return;
    api.changelog(seen, 8).then((r) => { if (r.versions.length) setItems(r.versions); else write(version); })
      .catch(() => {});
  }, [version]);
  return [items, () => { if (version) write(version); setItems([]); }];
}

function Versions({ items }: { items: ChangeEntry[] }) {
  return (
    <div className="change-list">
      {items.map((v) => (
        <div key={v.version}>
          <h3>{v.version}</h3>
          {v.date && <div className="when">{new Date(v.date + "T12:00:00").toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" })}</div>}
          <Markdown text={v.notes.replace(/^This update takes about[^\n]*\n*/m, "")} />
        </div>
      ))}
    </div>
  );
}

/** Shown once after Burrow updated: what changed since you last opened it. */
export function WhatsNew({ items, onClose }: { items: ChangeEntry[]; onClose: () => void }) {
  return (
    <Modal title={`What's new in Burrow ${items[0]?.version ?? ""}`} onClose={onClose} wide>
      <div className="stack">
        <div className="muted">Burrow was updated. Here's what changed since you last used it.</div>
        <div className="card" style={{ maxHeight: "55vh", overflowY: "auto" }}><Versions items={items} /></div>
        <div className="row" style={{ justifyContent: "space-between" }}>
          <span className="hint">You can read every change again in Settings → Updates and help.</span>
          <button className="btn primary" onClick={onClose}>Got it</button>
        </div>
      </div>
    </Modal>
  );
}

/** Settings → "See every change": the change list that came with this copy of Burrow. */
export function ChangeList({ onClose }: { onClose: () => void }) {
  const [items, setItems] = useState<ChangeEntry[] | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { api.changelog().then((r) => setItems(r.versions)).catch((e) => setErr((e as Error).message)); }, []);
  return (
    <Modal title="Every change in Burrow" onClose={onClose} wide>
      <div className="stack">
        <div className="card" style={{ maxHeight: "65vh", overflowY: "auto" }}>
          {err ? <div className="notice bad">{err}</div>
            : !items ? <span className="muted"><span className="spinner" /> Loading…</span>
            : items.length ? <Versions items={items} />
            : <span className="faint">The change list isn't included in this copy. It comes with the next update.</span>}
        </div>
        <div className="row" style={{ justifyContent: "flex-end" }}><button className="btn" onClick={onClose}>Close</button></div>
      </div>
    </Modal>
  );
}
