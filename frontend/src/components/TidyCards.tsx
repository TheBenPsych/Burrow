import { useState } from "react";

import { fmtBytes, thumbUrl } from "../api";
import { DupeGroup, dupesApi } from "../threads";

/** v0.63.0 duplicate finder: groups of the same picture; you tick which copies go (the best one stays). */
export function DupesCard() {
  const [groups, setGroups] = useState<DupeGroup[] | null>(null);
  const [models, setModels] = useState<{ size: number; files: string[] }[]>([]);
  const [pick, setPick] = useState<Set<string>>(new Set());
  const [ok, setOk] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const find = async () => {
    setBusy(true); setMsg("");
    try {
      const r = await dupesApi.find(true);
      setGroups(r.pictures); setModels(r.models);
      setPick(new Set(r.pictures.flatMap((g) => g.items.filter((i) => i.id !== g.keep && !i.locked).map((i) => i.id))));
    } catch (e) { setMsg((e as Error).message); } finally { setBusy(false); }
  };
  const remove = async () => {
    setBusy(true);
    try { const r = await dupesApi.remove([...pick]); setMsg(`Deleted ${r.removed} extra copies.`); setOk(false); await find(); }
    catch (e) { setMsg((e as Error).message); } finally { setBusy(false); }
  };
  const flip = (id: string) => setPick((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  return <div className="card">
    <h2>Duplicate finder</h2>
    <p className="hint" style={{ marginTop: 0 }}>Finds pictures you have more than once (the same file, or so alike you can't tell them apart),
      and model files you have twice. The best copy (a favourite, else the newest) is kept. Nothing goes until you press Delete.</p>
    <button className="btn small" disabled={busy} onClick={find}>{busy && !groups ? "Looking…" : groups ? "Look again" : "Find duplicates"}</button>
    {groups && groups.length === 0 && models.length === 0 && <p className="hint">No duplicates. 🎉</p>}
    {groups && groups.length > 0 && <>
      <p className="hint">{groups.length} groups. Ticked pictures will be deleted. Untick any you want to keep.</p>
      {groups.slice(0, 60).map((g) => <div key={g.keep} className="dupe-group">
        {g.items.map((i) => <label key={i.id} title={i.prompt}>
          <img src={thumbUrl(i.id)} alt={i.prompt} loading="lazy" />
          <input type="checkbox" disabled={i.locked} checked={pick.has(i.id)} onChange={() => flip(i.id)} />
          {i.id === g.keep && <span className="keep">kept</span>}{i.locked && <span className="keep">locked look</span>}
        </label>)}</div>)}
      <label className="toggle"><input type="checkbox" checked={ok} onChange={(e) => setOk(e.target.checked)} />
        I understand the {pick.size} ticked pictures are deleted for good</label>
      <button className="btn small danger" disabled={busy || !ok || pick.size === 0} onClick={remove}>Delete {pick.size} extra copies</button>
    </>}
    {models.length > 0 && <><p className="hint">Model files you have twice (delete the extra one from Models, or with Space used and clean up):</p>
      <ul className="thr-notes">{models.map((m) => <li key={m.files[0]}>{fmtBytes(m.size)}: {m.files.join("  and  ")}</li>)}</ul></>}
    {msg && <p className="hint">{msg}</p>}
  </div>;
}

/** v0.63.0 tidy any folder: sorts loose files into folders by kind. Nothing is deleted, and Undo moves them all back. */
export function TidyFolderCard() {
  const [path, setPath] = useState("");
  const [plan, setPlan] = useState<Awaited<ReturnType<typeof dupesApi.folderPlan>> | null>(null);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const wrap = async (f: () => Promise<void>) => { setBusy(true); setMsg(""); try { await f(); } catch (e) { setMsg((e as Error).message); } finally { setBusy(false); } };
  return <div className="card">
    <h2>Tidy any folder</h2>
    <p className="hint" style={{ marginTop: 0 }}>Sorts the loose files in a folder (like Downloads) into Pictures, Videos, Music, Documents, Archives,
      Code, Programs and Other. Files are only moved, never deleted, and Undo puts every one back.</p>
    <ol className="plain-steps">
      <li>Open the folder in File Explorer, click the address bar at the top, and copy the path (Ctrl + C).</li>
      <li>Paste it below (Ctrl + V) and press <b>Show the plan</b>.</li>
    </ol>
    <div className="row" style={{ gap: 6 }}>
      <input value={path} placeholder="C:\\Users\\You\\Downloads" onChange={(e) => { setPath(e.target.value); setPlan(null); }} />
      <button className="btn small" disabled={busy || !path.trim()} onClick={() => wrap(async () => setPlan(await dupesApi.folderPlan(path)))}>Show the plan</button>
    </div>
    {plan && <>
      <p className="hint">{plan.moves.length} files would move: {Object.entries(plan.counts).map(([k, n]) => `${n} to ${k}`).join(", ") || "nothing"}.</p>
      <div className="row" style={{ gap: 6 }}>
        <button className="btn small primary" disabled={busy || plan.moves.length === 0}
          onClick={() => wrap(async () => { const r = await dupesApi.folderApply(path); setMsg(`Moved ${r.moved} files.`); setPlan(await dupesApi.folderPlan(path)); })}>Tidy it</button>
        {plan.can_undo && <button className="btn small" disabled={busy}
          onClick={() => wrap(async () => { const r = await dupesApi.folderUndo(path); setMsg(`Moved ${r.moved_back} files back.`); setPlan(await dupesApi.folderPlan(path)); })}>Undo the last tidy</button>}
      </div></>}
    {msg && <p className="hint">{msg}</p>}
  </div>;
}
