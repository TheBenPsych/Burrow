import { useEffect, useMemo, useState } from "react";
import { Breakdown, Yours, YourModel, YourPicture, YourFile, api, fmtBytes, thumbUrl } from "../api";

const KIND_NAME: Record<string, string> = { chat: "Chat models", picture: "Picture models", lora: "LoRAs", helper: "Picture helper files" };
const PAGE = 60;

/** Settings → Space used and clean up. Safe leftovers go together after one confirm; your own things are only ever
 *  deleted one by one, after a list of exactly what goes, a warning and an "I understand" tick. */
export function CleanupCard() {
  const [info, setInfo] = useState<Breakdown | null>(null);
  const [err, setErr] = useState("");
  const [safePick, setSafePick] = useState<Set<string>>(new Set());
  const [safeAsk, setSafeAsk] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [freedTotal, setFreedTotal] = useState(0);
  const [showYours, setShowYours] = useState(false);
  const [vhdx, setVhdx] = useState(false);

  const load = () => api.breakdown().then((b) => {
    setInfo(b); setSafePick(new Set(b.safe.filter((s) => s.bytes > 0).map((s) => s.key)));
  }).catch((e) => setErr(e.message));
  useEffect(() => { load(); }, []);

  const safeBytes = info ? info.safe.filter((s) => safePick.has(s.key)).reduce((n, s) => n + s.bytes, 0) : 0;
  const clearSafe = async () => {
    setBusy(true); setMsg("");
    try {
      const r = await api.cleanSafe([...safePick]);
      setFreedTotal((n) => n + r.freed_bytes);
      setMsg(`Cleared ${fmtBytes(r.freed_bytes)}.` + (r.problems.length ? " " + r.problems.join(" ") : ""));
    } catch (e) { setMsg((e as Error).message); }
    finally { setBusy(false); setSafeAsk(false); load(); }
  };

  const groups = info ? [...info.groups].sort((a, b) => b.bytes - a.bytes) : [];
  const total = info?.total_bytes || 1;
  const yoursBytes = groups.filter((g) => g.kind === "yours").reduce((n, g) => n + g.bytes, 0);
  const appBytes = groups.filter((g) => g.kind === "app").reduce((n, g) => n + g.bytes, 0);

  return (
    <div className="card" id="cleanup">
      <h2>Space used and clean up</h2>
      {err && <div className="notice bad">{err}</div>}
      {!info ? <div className="muted">Adding it all up… (this can take a few seconds)</div> : <>
        <p style={{ margin: "0 0 8px" }}>Burrow uses <b>{fmtBytes(info.total_bytes)}</b> in total.</p>
        <div className="use-bar" aria-hidden>
          <div className="yours" style={{ width: `${(yoursBytes / total) * 100}%` }} />
          <div className="app" style={{ width: `${(appBytes / total) * 100}%` }} />
          <div className="safe" style={{ width: `${(info.safe_bytes / total) * 100}%` }} />
        </div>
        <div className="use-legend small">
          <span><i className="dot yours" />Your things {fmtBytes(yoursBytes)}</span>
          {appBytes > 0 && <span><i className="dot app" />Burrow itself {fmtBytes(appBytes)}</span>}
          <span><i className="dot safe" />Safe to clear {fmtBytes(info.safe_bytes)}</span>
        </div>
        <div className="use-rows">
          {groups.map((g) => <div key={g.key} className="use-row small"><span className="grow">{g.name}</span><span>{fmtBytes(g.bytes)}</span></div>)}
        </div>
        {info.docker.note && <p className="hint">{info.docker.note}</p>}

        <h3 style={{ margin: "18px 0 4px" }}>Safe to clear</h3>
        <p className="hint" style={{ marginTop: 0 }}>Leftovers Burrow can rebuild or download again by itself. Your models, pictures,
          chats and characters are <b>never</b> touched here.</p>
        <div className="list clean-list">
          {info.safe.map((s) => (
            <label key={s.key} className="item">
              <input type="checkbox" checked={safePick.has(s.key)} disabled={s.bytes === 0} onChange={(e) => {
                const n = new Set(safePick); if (e.target.checked) n.add(s.key); else n.delete(s.key); setSafePick(n); }} />
              <div className="grow"><div className="title">{s.name}</div><div className="sub">{s.what}</div></div>
              <span className="sub">{s.bytes ? fmtBytes(s.bytes) : "Nothing"}</span>
            </label>))}
        </div>
        {!safeAsk ? (
          <div className="row" style={{ marginTop: 8 }}>
            <button className="btn primary" disabled={busy || !safeBytes} onClick={() => setSafeAsk(true)}>
              {safeBytes ? `Clear ${fmtBytes(safeBytes)}` : "Nothing to clear"}</button>
          </div>
        ) : (
          <div className="notice" style={{ marginTop: 8 }}>
            Clear {fmtBytes(safeBytes)} of leftovers? Nothing of yours is deleted.
            <div className="row" style={{ marginTop: 8, gap: 8 }}>
              <button className="btn small primary" disabled={busy} onClick={clearSafe}>{busy ? "Clearing…" : "Yes, clear them"}</button>
              <button className="btn small ghost" disabled={busy} onClick={() => setSafeAsk(false)}>Cancel</button>
            </div>
          </div>
        )}
        {msg && <div className="hint" style={{ marginTop: 8 }}>{msg}</div>}

        <h3 style={{ margin: "18px 0 4px" }}>Your things</h3>
        <p className="hint" style={{ marginTop: 0 }}>Models, LoRAs, pictures, backup copies and voice files. Nothing is picked for you:
          you choose each one, see the full list, and confirm before anything is deleted.</p>
        <button className="btn small" onClick={() => setShowYours(!showYours)}>{showYours ? "Hide" : "Choose things of mine to delete…"}</button>
        {showYours && <YoursPicker onDone={(freed) => { setFreedTotal((n) => n + freed); load(); }} />}

        {!info.desktop && <>
        <h3 style={{ margin: "18px 0 4px" }}>Give the space back to Windows</h3>
        <p className="hint" style={{ marginTop: 0 }}>Burrow lives inside Docker's disk, one big file on your PC. When things are deleted,
          that file keeps its size, so Windows may not show more free space yet. Docker reuses the room for new models, so this is
          only worth doing if your drive is nearly full{freedTotal > 0 ? ` (you've freed ${fmtBytes(freedTotal)} so far)` : ""}.</p>
        <button className="btn small" onClick={() => setVhdx(!vhdx)}>{vhdx ? "Hide the steps" : "Show me how (optional, about 5 minutes)"}</button>
        {vhdx && <VhdxSteps />}
        </>}
      </>}
    </div>
  );
}

function YoursPicker({ onDone }: { onDone: (freed: number) => void }) {
  const [data, setData] = useState<Yours | null>(null);
  const [tab, setTab] = useState<"models" | "pictures" | "files">("models");
  const [models, setModels] = useState<Set<string>>(new Set());
  const [pics, setPics] = useState<Set<string>>(new Set());
  const [files, setFiles] = useState<Set<string>>(new Set());
  const [review, setReview] = useState(false);
  const [understood, setUnderstood] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const load = () => api.yours().then(setData).catch((e) => setMsg(e.message));
  useEffect(() => { load(); }, []);

  const pickedModels = data ? data.models.filter((m) => models.has(m.id)) : [];
  const pickedPics = data ? data.pictures.filter((p) => pics.has(p.id)) : [];
  const pickedFiles = data ? data.files.filter((f) => files.has(f.key)) : [];
  const count = pickedModels.length + pickedPics.length + pickedFiles.length;
  const bytes = pickedModels.reduce((n, m) => n + m.size_bytes, 0) + pickedPics.reduce((n, p) => n + p.bytes, 0)
    + pickedFiles.reduce((n, f) => n + f.bytes, 0);
  const toggle = (set: Set<string>, setter: (s: Set<string>) => void, id: string, on: boolean) => {
    const n = new Set(set); if (on) n.add(id); else n.delete(id); setter(n); setReview(false); setUnderstood(false);
  };

  const del = async () => {
    setBusy(true); setMsg("");
    try {
      const r = await api.cleanYours({ model_ids: [...models], image_ids: [...pics], file_keys: [...files] });
      setMsg(`Deleted ${r.removed} thing${r.removed === 1 ? "" : "s"} and freed ${fmtBytes(r.freed_bytes)}.`
        + (r.skipped.length ? ` Kept: ${r.skipped.join("; ")}.` : ""));
      setModels(new Set()); setPics(new Set()); setFiles(new Set()); setReview(false); setUnderstood(false);
      onDone(r.freed_bytes);
    } catch (e) { setMsg((e as Error).message); }
    finally { setBusy(false); load(); }
  };

  if (!data) return <div className="muted" style={{ marginTop: 8 }}>{msg || "Loading your things…"}</div>;
  return (
    <div className="yours-box">
      <div className="notice warn">These are <b>yours</b>. Deleting them is permanent: models have to be downloaded again, and pictures,
        backup copies and anything you made can't be brought back.</div>
      <div className="tabs-row">
        <button className={"chip" + (tab === "models" ? " on" : "")} onClick={() => setTab("models")}>Models and LoRAs ({data.models.length})</button>
        <button className={"chip" + (tab === "pictures" ? " on" : "")} onClick={() => setTab("pictures")}>Pictures ({data.pictures.length})</button>
        <button className={"chip" + (tab === "files" ? " on" : "")} onClick={() => setTab("files")}>Other ({data.files.length})</button>
      </div>
      {tab === "models" && <ModelList list={data.models} picked={models} onPick={(id, on) => toggle(models, setModels, id, on)} />}
      {tab === "pictures" && <PictureGrid list={data.pictures} picked={pics} onPick={(id, on) => toggle(pics, setPics, id, on)}
        onMany={(ids) => { setPics(new Set([...pics, ...ids])); setReview(false); setUnderstood(false); }} />}
      {tab === "files" && <FileList list={data.files} picked={files} onPick={(k, on) => toggle(files, setFiles, k, on)} />}

      <div className="row" style={{ marginTop: 10, gap: 8, alignItems: "center" }}>
        <span className="grow small">{count ? `${count} picked · ${fmtBytes(bytes)}` : "Nothing picked yet."}</span>
        {count > 0 && <button className="btn small ghost" onClick={() => { setModels(new Set()); setPics(new Set()); setFiles(new Set()); setReview(false); }}>Clear picks</button>}
        <button className="btn small" disabled={!count || review} onClick={() => setReview(true)}>Review what will be deleted…</button>
      </div>

      {review && count > 0 && (
        <div className="notice bad" style={{ marginTop: 10 }}>
          <b>These {count} thing{count === 1 ? "" : "s"} will be deleted for good ({fmtBytes(bytes)}):</b>
          <ul className="review-list small">
            {pickedModels.map((m) => <li key={m.id}>{KIND_NAME[m.group]}: <b>{m.name}</b> · {fmtBytes(m.size_bytes)}
              {m.warnings.map((w) => <span key={w} className="warn-text"> · {w}</span>)}</li>)}
            {pickedPics.length > 0 && <li>Pictures: <b>{pickedPics.length}</b> · {fmtBytes(pickedPics.reduce((n, p) => n + p.bytes, 0))}
              {pickedPics.some((p) => p.in_chat) && <span className="warn-text"> · {pickedPics.filter((p) => p.in_chat).length} of them are in a chat and will disappear from it</span>}
              {pickedPics.some((p) => p.favorite) && <span className="warn-text"> · {pickedPics.filter((p) => p.favorite).length} are favorites</span>}</li>}
            {pickedFiles.map((f) => <li key={f.key}><b>{f.name}</b> · {fmtBytes(f.bytes)}</li>)}
          </ul>
          <label className="toggle" style={{ marginTop: 6 }}>
            <input type="checkbox" checked={understood} onChange={(e) => setUnderstood(e.target.checked)} />
            I understand these will be permanently deleted and can't be undone.</label>
          <div className="row" style={{ marginTop: 8, gap: 8 }}>
            <button className="btn small danger" disabled={!understood || busy} onClick={del}>
              {busy ? "Deleting…" : `Delete ${count} thing${count === 1 ? "" : "s"} (${fmtBytes(bytes)})`}</button>
            <button className="btn small ghost" disabled={busy} onClick={() => { setReview(false); setUnderstood(false); }}>Keep them</button>
          </div>
        </div>
      )}
      {msg && <div className="hint" style={{ marginTop: 8 }}>{msg}</div>}
    </div>
  );
}

function ModelList({ list, picked, onPick }: { list: YourModel[]; picked: Set<string>; onPick: (id: string, on: boolean) => void }) {
  if (!list.length) return <div className="hint">No models installed.</div>;
  const order = ["chat", "picture", "lora", "helper"] as const;
  return <>{order.filter((g) => list.some((m) => m.group === g)).map((g) => (
    <div key={g}>
      <div className="small faint" style={{ margin: "10px 0 4px" }}>{KIND_NAME[g]}</div>
      <div className="list clean-list">
        {list.filter((m) => m.group === g).map((m) => (
          <label key={m.id} className="item">
            <input type="checkbox" checked={picked.has(m.id)} onChange={(e) => onPick(m.id, e.target.checked)} />
            <div className="grow"><div className="title">{m.name}</div>
              <div className="sub">{m.last_used ? `Last used ${ago(m.idle_days)}` : `Not used since it was added ${ago(m.idle_days)}`}
                {m.favorite && " · Favorite"}</div>
              {m.warnings.map((w) => <div key={w} className="sub warn-text">{w}</div>)}</div>
            {m.unused && <span className="badge tight">Unused</span>}
            <span className="sub">{fmtBytes(m.size_bytes)}</span>
          </label>))}
      </div>
    </div>))}</>;
}

function PictureGrid({ list, picked, onPick, onMany }: { list: YourPicture[]; picked: Set<string>;
  onPick: (id: string, on: boolean) => void; onMany: (ids: string[]) => void }) {
  const [show, setShow] = useState<"all" | "hidden" | "loose">("all");
  const [n, setN] = useState(PAGE);
  const shown = useMemo(() => list.filter((p) => show === "all" ? !p.hidden : show === "hidden" ? p.hidden
    : !p.hidden && !p.in_chat && !p.favorite && !p.locked_by), [list, show]);
  const hidden = list.filter((p) => p.hidden);
  if (!list.length) return <div className="hint">No pictures yet.</div>;
  const pickable = shown.filter((p) => !p.locked_by);
  return <>
    <div className="tabs-row small">
      <button className={"chip" + (show === "all" ? " on" : "")} onClick={() => { setShow("all"); setN(PAGE); }}>Gallery, oldest first</button>
      <button className={"chip" + (show === "loose" ? " on" : "")} onClick={() => { setShow("loose"); setN(PAGE); }}>Not in a chat or favorites</button>
      {hidden.length > 0 && <button className={"chip" + (show === "hidden" ? " on" : "")} onClick={() => { setShow("hidden"); setN(PAGE); }}>
        Hidden first drawings ({hidden.length}, {fmtBytes(hidden.reduce((a, p) => a + p.bytes, 0))})</button>}
    </div>
    {show === "hidden" && <p className="hint">When face touch-up redraws a face, Burrow keeps the first drawing out of sight so you
      can compare. Deleting these keeps the touched-up pictures; you just can't see the "before" any more.</p>}
    {pickable.length > 0 && <button className="btn small ghost" onClick={() => onMany(pickable.map((p) => p.id))}>
      Pick all {pickable.length} shown here</button>}
    <div className="pic-pick">
      {shown.slice(0, n).map((p) => (
        <label key={p.id} className={"pic-tile" + (picked.has(p.id) ? " on" : "") + (p.locked_by ? " locked" : "")}
          title={p.locked_by ? `${p.locked_by}'s locked look. Unlock it in Characters first.` : new Date(p.created_at * 1000).toLocaleString()}>
          <img src={thumbUrl(p.id)} loading="lazy" decoding="async" alt="" />
          {p.locked_by ? <span className="tag">{p.locked_by}'s look</span>
            : <input type="checkbox" checked={picked.has(p.id)} onChange={(e) => onPick(p.id, e.target.checked)} />}
          <span className="size">{fmtBytes(p.bytes)}{p.favorite ? " · ★" : ""}{p.in_chat ? " · in a chat" : ""}</span>
        </label>))}
    </div>
    {!shown.length && <div className="hint">Nothing here.</div>}
    {shown.length > n && <button className="btn small" style={{ marginTop: 8 }} onClick={() => setN(n + PAGE)}>Show more ({shown.length - n} left)</button>}
  </>;
}

function FileList({ list, picked, onPick }: { list: YourFile[]; picked: Set<string>; onPick: (k: string, on: boolean) => void }) {
  if (!list.length) return <div className="hint">Nothing else of yours takes up room.</div>;
  return <div className="list clean-list" style={{ marginTop: 8 }}>
    {list.map((f) => (
      <label key={f.key} className="item">
        <input type="checkbox" checked={picked.has(f.key)} onChange={(e) => onPick(f.key, e.target.checked)} />
        <div className="grow"><div className="title">{f.name}</div><div className="sub">{f.what}</div></div>
        <span className="sub">{fmtBytes(f.bytes)}</span>
      </label>))}
  </div>;
}

const COMPACT = `wsl --shutdown; $v = Get-ChildItem "$env:LOCALAPPDATA\\Docker\\wsl" -Recurse -Filter *.vhdx -ErrorAction SilentlyContinue | Sort-Object Length -Descending | Select-Object -First 1; if (-not $v) { "Docker's disk wasn't found in the usual place. Ask Claude for help." } else { $b = [math]::Round($v.Length/1GB,1); "Shrinking $($v.FullName) ($b GB). This takes a few minutes..."; "select vdisk file=\`"$($v.FullName)\`"\`nattach vdisk readonly\`ncompact vdisk\`ndetach vdisk" | Set-Content "$env:TEMP\\burrow-compact.txt" -Encoding ascii; diskpart /s "$env:TEMP\\burrow-compact.txt"; $v.Refresh(); "Done: $b GB is now $([math]::Round($v.Length/1GB,1)) GB." }`;

function VhdxSteps() {
  const [copied, setCopied] = useState(false);
  return <ol className="steps" style={{ marginTop: 10, paddingLeft: 20 }}>
    <li>Clear things above first, so there's something to give back.</li>
    <li>Click your name at the bottom left of Burrow, then <b>Shut down</b>, and wait for the goodbye screen.</li>
    <li>Find the whale icon near the clock (click the small ^ arrow if you don't see it). Right-click it and choose
      <b> Quit Docker Desktop</b>. Wait until the whale is gone.</li>
    <li>Click this button: <button className="btn small" onClick={() => { navigator.clipboard?.writeText(COMPACT); setCopied(true); setTimeout(() => setCopied(false), 1500); }}>
      {copied ? "Copied" : "Copy the command"}</button></li>
    <li>Click the Windows Start button and type <b>PowerShell</b>. Right-click <b>Windows PowerShell</b> and choose
      <b> Run as administrator</b>, then click <b>Yes</b>.</li>
    <li>Right-click inside the blue window to paste, then press <b>Enter</b>. Wait until it says <i>Done</i> (a few minutes).
      It only shrinks the file; nothing inside it is changed.</li>
    <li>Close the window, open <b>Docker Desktop</b> again, wait for <i>Engine running</i>, then double-click <b>Start Burrow.bat</b>.</li>
  </ol>;
}

function ago(days: number): string {
  if (days <= 0) return "today";
  if (days === 1) return "yesterday";
  if (days < 60) return `${days} days ago`;
  return `${Math.round(days / 30)} months ago`;
}
