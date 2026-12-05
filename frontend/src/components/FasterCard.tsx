import { useEffect, useState } from "react";
import { askYes } from "./Ask";
import { req } from "../api";

type Check = { key: string; ok: boolean | null; title: string; why: string; fix?: string | null; steps?: string[] };
type Drive = { drive: string; read_mb_s: number; rating: string; free_gb: number; models_here: boolean; fits_models: boolean };
type DriveCheck = { drives: Drive[]; models_gb: number; tip: { drive: string; times: number; folder: string } | null; at: number };
type Faster = { kv_save: boolean; kv_saves: number; kv_mb: number; swap_early: boolean; fresh_engines: boolean;
  drive_check: DriveCheck | null; windows: boolean; desktop: boolean;
  move: { state: string; done_gb: number; total_gb: number; to: string; error: string }; old_copy: { folder: string } | null };

/** v0.57.0 faster swaps and loading: instant return to long chats, swap while you type, fresh engines,
 *  the Windows speed check and the fastest drive for models. */
export function FasterCard() {
  const [f, setF] = useState<Faster | null>(null);
  const [checks, setChecks] = useState<Check[] | null>(null);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const load = () => req<Faster>("GET", "/api/faster").then(setF).catch((e) => setErr(e.message));
  useEffect(() => { load(); }, []);
  const moving = f?.move.state === "working";
  useEffect(() => { if (!moving) return; const t = setInterval(load, 2000); return () => clearInterval(t); }, [moving]);
  useEffect(() => { if (f?.windows && checks === null) req<{ checks: Check[] }>("GET", "/api/faster/windows").then((r) => setChecks(r.checks)).catch(() => setChecks([])); }, [f?.windows]);
  if (!f) return err ? <div className="card"><h2>Loading and swaps</h2><p className="warn-text">{err}</p></div> : null;
  const set = (k: string, v: boolean) => req<Faster>("POST", "/api/faster", { [k]: v }).then(setF).catch((e) => setErr(e.message));
  const drives = async () => {
    setBusy("drives"); setErr("");
    try { const d = await req<DriveCheck>("POST", "/api/faster/drives", {}); setF({ ...f, drive_check: d }); }
    catch (e) { setErr((e as Error).message); }
    setBusy("");
  };
  const power = async () => {
    setBusy("power");
    try { setChecks((await req<{ checks: Check[] }>("POST", "/api/faster/windows/power", {})).checks); }
    catch (e) { setErr((e as Error).message); }
    setBusy("");
  };
  const d = f.drive_check;
  const doMove = async (to: string) => {
    if (!(await askYes(`Copy all your models to ${to}?`, "Burrow checks every copy, then uses the new place after a restart. "
      + "The old copy stays until you delete it here, so nothing is lost if something goes wrong.", { yes: "Copy them" }))) return;
    setErr("");
    try { setF(await req<Faster>("POST", "/api/faster/move-models", { to })); } catch (e) { setErr((e as Error).message); }
  };
  const delOld = async () => {
    if (!(await askYes("Delete the old copy?", `Delete the old copy of your models in ${f.old_copy?.folder}? Burrow checked that every file is in the new place.`, { yes: "Delete", danger: true }))) return;
    try { setF(await req<Faster>("POST", "/api/faster/delete-old-models", {})); } catch (e) { setErr((e as Error).message); }
  };
  return (
    <div className="card">
      <h2>Loading and swaps</h2>
      <label className="toggle"><input type="checkbox" checked={f.kv_save} onChange={(e) => set("kv_save", e.target.checked)} />
        Instant return to long chats</label>
      <p className="hint">When the chat model is put away (for pictures, say), what it had read of a long chat is saved, so
        the next reply starts in about a second instead of reading it all again. Uses at most 6 GB of drive space; old
        saves are cleared by themselves.{f.kv_saves > 0 && ` Saved now: ${f.kv_saves} chat${f.kv_saves === 1 ? "" : "s"}, ${(f.kv_mb / 1024).toFixed(1)} GB.`}</p>
      <label className="toggle"><input type="checkbox" checked={f.swap_early} onChange={(e) => set("swap_early", e.target.checked)} />
        Swap while you type</label>
      <p className="hint">Typing in a chat while the chat model is resting brings it back straight away. Words about a picture
        get the picture model ready in spare RAM. Never stops a picture that is being made.</p>
      <label className="toggle"><input type="checkbox" checked={f.fresh_engines} onChange={(e) => set("fresh_engines", e.target.checked)} />
        Fresh engines</label>
      <p className="hint">If the chat engine gets slower after hours of use, Burrow restarts it quietly, only when nothing is
        running. Your chats are not touched.</p>

      {f.windows && checks && checks.length > 0 && <>
        <h3 style={{ margin: "14px 0 6px" }}>Windows speed check</h3>
        {checks.map((c) => <div key={c.key} style={{ marginBottom: 8 }}>
          <div><b>{c.ok === true ? "✓" : c.ok === false ? "✕" : "?"} {c.title}</b></div>
          <div className="hint">{c.why}</div>
          {c.fix && <button className="btn small" style={{ marginTop: 4 }} disabled={!!busy} onClick={power}>{c.fix}</button>}
          {!c.ok && c.steps && c.steps.length > 0 && <ol className="hint" style={{ margin: "4px 0 0 18px" }}>
            {c.steps.map((s) => <li key={s}>{s}</li>)}</ol>}
        </div>)}
      </>}

      <h3 style={{ margin: "14px 0 6px" }}>Fastest drive for models</h3>
      <button className="btn small" disabled={!!busy} onClick={drives}>{busy === "drives" ? "Measuring…" : "Measure my drives"}</button>
      <span className="hint" style={{ marginLeft: 8 }}>Writes and reads a small test file on each drive (about a minute).</span>
      {d && <>
        <table className="small" style={{ width: "100%", marginTop: 8 }}><tbody>
          {d.drives.map((r) => <tr key={r.drive}><td>{r.drive}{r.models_here ? " (models are here)" : ""}</td>
            <td>{r.read_mb_s} MB/s</td><td>{r.rating}</td><td>{r.free_gb} GB free</td></tr>)}
        </tbody></table>
        {d.tip ? <div className="notice small" style={{ marginTop: 8 }}>Models would load about <b>{d.tip.times}× faster</b> from {d.tip.drive}.
          {f.desktop ? <> <button className="btn small" disabled={moving} onClick={() => doMove(d.tip!.folder)}>Move my {d.models_gb} GB of models there</button></>
            : <> Move Burrow's Docker disk there (Settings → Storage and backups → How to move everything to a faster drive).</>}</div>
          : <p className="hint">Your models are already on your fastest drive with room for them.</p>}
      </>}
      {moving && <p className="hint">Copying models… {f.move.done_gb} of {f.move.total_gb} GB. You can keep using Burrow.</p>}
      {f.move.state === "done" && <div className="notice small">All models copied and checked. <b>Restart Burrow</b> to load them from {f.move.to}.</div>}
      {f.move.state === "error" && <p className="warn-text">{f.move.error} Nothing was changed.</p>}
      {f.old_copy && <div className="notice small">Burrow now loads models from the faster drive. The old copy is still in
        <code> {f.old_copy.folder}</code>. <button className="btn small" onClick={delOld}>Delete the old copy</button></div>}
      {err && <p className="warn-text">{err}</p>}
    </div>
  );
}
