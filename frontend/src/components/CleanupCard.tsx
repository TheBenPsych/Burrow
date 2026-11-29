import { useEffect, useState } from "react";
import { CleanupInfo, CleanupModel, api, fmtBytes } from "../api";

/** Settings → Disk cleanup: leftover download pieces (safe to delete) and the biggest models with when you last used them. */
export function CleanupCard() {
  const [info, setInfo] = useState<CleanupInfo | null>(null);
  const [pick, setPick] = useState<Set<string>>(new Set());
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState<CleanupModel | null>(null);
  const load = () => api.cleanup().then((i) => { setInfo(i); setPick(new Set(i.leftovers.map((f) => f.path))); }).catch((e) => setMsg(e.message));
  useEffect(() => { load(); }, []);

  const clean = async () => {
    setBusy(true); setMsg("");
    try { const r = await api.cleanFiles([...pick]); setMsg(`Removed ${r.removed} file${r.removed === 1 ? "" : "s"} and freed ${fmtBytes(r.freed_bytes)}.`); }
    catch (e) { setMsg((e as Error).message); }
    finally { setBusy(false); load(); }
  };
  const remove = async (m: CleanupModel) => {
    setBusy(true);
    try { await api.deleteModel(m.id); setMsg(`Deleted ${m.name} and freed ${fmtBytes(m.size_bytes)}.`); }
    catch (e) { setMsg((e as Error).message); }
    finally { setBusy(false); setConfirm(null); load(); }
  };
  const chosen = info ? info.leftovers.filter((f) => pick.has(f.path)).reduce((n, f) => n + f.size_bytes, 0) : 0;
  const used = (m: CleanupModel) => m.last_used ? `last used ${ago(m.idle_days)}` : `not used since it was added ${ago(m.idle_days)}`;

  return (
    <div className="card">
      <h2>Disk cleanup</h2>
      <p className="hint" style={{ marginTop: 0 }}>Free up space. Burrow never deletes anything here unless you press a button.</p>
      {!info ? <div className="muted">Checking…</div> : <>
        <h3 style={{ margin: "6px 0" }}>Leftover pieces</h3>
        {info.leftovers.length === 0 ? <div className="hint">Nothing left over. 👍</div> : <>
          <p className="hint">Pieces of downloads that were cancelled or failed. Downloads that are paused or still running are never listed here.</p>
          <div className="list clean-list">
            {info.leftovers.map((f) => (
              <label key={f.path} className="item">
                <input type="checkbox" checked={pick.has(f.path)} onChange={(e) => {
                  const n = new Set(pick); if (e.target.checked) n.add(f.path); else n.delete(f.path); setPick(n);
                }} />
                <div className="grow"><div className="title">{f.name}</div><div className="sub">{f.why}</div></div>
                <span className="sub">{fmtBytes(f.size_bytes)}</span>
              </label>))}
          </div>
          <div className="row" style={{ marginTop: 8 }}>
            <button className="btn primary" disabled={busy || !pick.size} onClick={clean}>Delete selected ({fmtBytes(chosen)})</button>
          </div>
        </>}
        <h3 style={{ margin: "16px 0 6px" }}>Your models, biggest first</h3>
        {info.models.length === 0 ? <div className="hint">No models installed.</div> : <>
          {info.unused_bytes > 0 && <p className="hint">Models marked <b>unused</b> haven't been used for {info.old_days} days or more
            ({fmtBytes(info.unused_bytes)} in total). You can always download them again later.</p>}
          <div className="list clean-list">
            {info.models.map((m) => (
              <div key={m.id} className="item">
                <div className="grow"><div className="title">{m.name}</div>
                  <div className="sub">{m.kind === "llm" ? "Chat model" : "Image " + m.kind} · {used(m)}</div></div>
                {m.unused && <span className="badge tight">Unused</span>}
                <span className="sub">{fmtBytes(m.size_bytes)}</span>
                <button className="btn small ghost" disabled={busy} onClick={() => setConfirm(m)}>Delete…</button>
              </div>))}
          </div>
        </>}
      </>}
      {confirm && (
        <div className="notice warn" style={{ marginTop: 10 }}>
          Delete <b>{confirm.name}</b> ({fmtBytes(confirm.size_bytes)}) from your disk?
          <div className="row" style={{ marginTop: 8, gap: 8 }}>
            <button className="btn small danger" disabled={busy} onClick={() => remove(confirm)}>Yes, delete it</button>
            <button className="btn small ghost" onClick={() => setConfirm(null)}>Keep it</button>
          </div>
        </div>)}
      {msg && <div className="hint" style={{ marginTop: 8 }}>{msg}</div>}
    </div>
  );
}

function ago(days: number): string {
  if (days <= 0) return "today";
  if (days === 1) return "yesterday";
  if (days < 60) return `${days} days ago`;
  return `${Math.round(days / 30)} months ago`;
}
