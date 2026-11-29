import { useEffect, useRef, useState } from "react";
import { BackupEstimate, LockStatus, PhoneStatus, RestoreResult, api, fmtBytes, restoreBackup } from "../api";
import { CopyForClaude, ErrorNote } from "./CopyForClaude";
import { IconCheck, IconLock } from "./icons";

const changed = () => window.dispatchEvent(new Event("burrow-lock-changed"));

/** Settings → Privacy: PIN lock and blurred pictures. */
export function PrivacyCard() {
  const [st, setSt] = useState<LockStatus | null>(null);
  const [pin, setPin] = useState("");
  const [current, setCurrent] = useState("");
  const [mode, setMode] = useState<"" | "set" | "remove">("");
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const load = () => api.lockStatus().then(setSt).catch(() => {});
  useEffect(() => { load(); }, []);
  const save = async (newPin: string) => {
    setErr(""); setMsg("");
    try {
      const r = await api.setPin(newPin, current);
      setMsg(r.pin_set ? "PIN saved. Other devices need it from now on." : "PIN removed.");
      setPin(""); setCurrent(""); setMode(""); load(); changed();
    } catch (e) { setErr((e as Error).message); }
  };
  const blur = async (on: boolean) => { await api.setBlur(on); load(); changed(); };
  if (!st) return null;
  return (
    <div className="card">
      <h2>Privacy</h2>
      <p className="hint" style={{ marginTop: 0 }}>A PIN stops anyone else who uses this PC (or your Wi-Fi, with phone access on) from opening Burrow.
        This browser stays signed in for 30 days; press the lock button at the bottom of the sidebar to lock it right away.</p>
      <div className="row wrap" style={{ gap: 8 }}>
        <span className={"badge " + (st.pin_set ? "fits" : "")}>{st.pin_set ? <><IconLock className="ico" /> PIN is on</> : "No PIN"}</span>
        {!mode && <button className="btn small" onClick={() => setMode("set")}>{st.pin_set ? "Change PIN" : "Set a PIN"}</button>}
        {!mode && st.pin_set && <button className="btn small ghost" onClick={() => setMode("remove")}>Remove PIN</button>}
      </div>
      {mode && (
        <form className="stack" style={{ marginTop: 10, maxWidth: 320 }} onSubmit={(e) => { e.preventDefault(); save(mode === "set" ? pin : ""); }}>
          {st.pin_set && <label className="field"><span>Current PIN</span>
            <input type="password" inputMode="numeric" value={current} onChange={(e) => setCurrent(e.target.value.replace(/\D/g, ""))} autoFocus /></label>}
          {mode === "set" && <label className="field"><span>New PIN (4 to 12 numbers)</span>
            <input type="password" inputMode="numeric" value={pin} maxLength={12} onChange={(e) => setPin(e.target.value.replace(/\D/g, ""))}
              autoFocus={!st.pin_set} /></label>}
          <div className="row" style={{ gap: 8 }}>
            <button className={"btn " + (mode === "set" ? "primary" : "danger")} type="submit"
              disabled={(mode === "set" && pin.length < 4) || (st.pin_set && current.length < 4)}>
              {mode === "set" ? "Save PIN" : "Remove PIN"}</button>
            <button className="btn ghost" type="button" onClick={() => { setMode(""); setPin(""); setCurrent(""); setErr(""); }}>Cancel</button>
          </div>
          {mode === "set" && <div className="hint">Write it down somewhere safe. If you forget it, see "Forgot your PIN?" in Help.</div>}
        </form>
      )}
      {err && <div className="notice bad" style={{ marginTop: 8 }}>{err}</div>}
      {msg && <div className="hint" style={{ marginTop: 8 }}>{msg}</div>}
      <label className="toggle" style={{ marginTop: 14 }}>
        <input type="checkbox" checked={st.blur} onChange={(e) => blur(e.target.checked)} />
        Blur pictures until I point at them or open them</label>
      <p className="hint">Handy when someone might look over your shoulder. Pictures sharpen when you move the mouse over them, or tap them on a phone.</p>
    </div>
  );
}

/** Settings → Use from your phone. */
export function PhoneCard() {
  const [st, setSt] = useState<PhoneStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [restarting, setRestarting] = useState(false);
  const load = () => api.phone().then(setSt).catch(() => {});
  useEffect(() => { load(); }, []);
  const toggle = async (on: boolean) => {
    setBusy(true); setErr("");
    try {
      const r = await api.setPhone(on);
      setSt(r);
      if (r.restarting) {
        setRestarting(true);
        // Burrow restarts with the new setting; wait for it to come back, then reload.
        const t0 = Date.now();
        const wait = async () => {
          await new Promise((res) => setTimeout(res, 4000));
          for (;;) {
            try { const s = await api.phone(); if (s.on === on) { window.location.reload(); return; } } catch { /* restarting */ }
            if (Date.now() - t0 > 120000) { setRestarting(false); setErr("Burrow didn't come back with the new setting. Double-click Start Burrow, then try again."); load(); return; }
            await new Promise((res) => setTimeout(res, 2000));
          }
        };
        wait();
      }
    } catch (e) { setErr((e as Error).message); }
    finally { setBusy(false); }
  };
  if (!st) return null;
  return (
    <div className="card">
      <h2>Use from your phone</h2>
      <p className="hint" style={{ marginTop: 0 }}>Open Burrow on a phone or tablet that's on the same home Wi-Fi as this PC.
        Everything still runs on this PC. It needs a PIN first (above), so nobody else on the Wi-Fi can get in.</p>
      <label className="toggle">
        <input type="checkbox" checked={st.wanted} disabled={busy || restarting || (!st.pin_set && !st.wanted) || !st.available}
          onChange={(e) => toggle(e.target.checked)} />
        Let my phone open Burrow on my home Wi-Fi</label>
      {!st.available && <div className="hint">This works when Burrow runs in Docker Desktop with Start Burrow.bat.</div>}
      {st.available && !st.pin_set && <div className="hint">Set a PIN in Privacy above first.</div>}
      {restarting && <div className="notice" style={{ marginTop: 10 }}><span className="spinner" /> Burrow is restarting with the new setting.
        This page reloads by itself in about 20 seconds.</div>}
      {st.pending && !restarting && <div className="notice warn" style={{ marginTop: 10 }}>The change hasn't taken effect yet.
        If this stays for more than a minute, double-click <b>Stop Burrow</b> and then <b>Start Burrow</b>.</div>}
      {err && <ErrorNote style={{ marginTop: 10 }}>{err}</ErrorNote>}
      {st.on && (
        <div className="notice" style={{ marginTop: 12 }}>
          <b>Phone access is on.</b> To open Burrow on your phone:
          <ol style={{ margin: "8px 0 0", paddingLeft: 20 }}>
            <li>On this PC, click the Windows Start button, type <b>cmd</b> and press Enter. A black window opens.</li>
            <li>Type <code>ipconfig</code> and press Enter. Find the line <b>IPv4 Address</b> under your Wi-Fi or Ethernet
              adapter. It looks like <code>192.168.1.23</code>.</li>
            <li>On your phone (on the same Wi-Fi), open the web browser and go to <code>http://THAT-NUMBER:{st.port}</code>,
              for example <code>http://192.168.1.23:{st.port}</code>.</li>
            <li>Type your PIN. Tip: use your browser's "Add to Home Screen" to get an app icon.</li>
          </ol>
          <div className="hint" style={{ marginTop: 8 }}><b>Phone can't connect?</b> Windows Firewall may be blocking it. Click Start,
            type <b>Allow an app through Windows Firewall</b>, open it, press <b>Change settings</b>, find <b>Docker Desktop Backend</b>
            (or com.docker.backend) and tick <b>Private</b>, then press OK. Also make sure your Wi-Fi is set to a Private network
            in Windows settings.</div>
        </div>
      )}
    </div>
  );
}

/** Settings → Backup and restore. */
export function BackupCard() {
  const [est, setEst] = useState<BackupEstimate | null>(null);
  const [pics, setPics] = useState(true);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<RestoreResult | null>(null);
  const [err, setErr] = useState("");
  const pick = useRef<HTMLInputElement>(null);
  useEffect(() => { api.backupEstimate().then(setEst).catch(() => {}); }, []);
  const size = est ? (pics ? est.with_pictures : est.without_pictures) : null;
  const restore = async () => {
    if (!file) return;
    setBusy(true); setErr(""); setDone(null);
    try { setDone(await restoreBackup(file)); setFile(null); }
    catch (e) { setErr((e as Error).message); }
    finally { setBusy(false); }
  };
  return (
    <div className="card">
      <h2>Backup and restore</h2>
      <p className="hint" style={{ marginTop: 0 }}>Save everything you've made (chats, projects, characters, settings and pictures) in one file.
        Keep it on another drive or a USB stick. Models aren't included because they're huge, but the backup remembers
        which ones you had so you can download them again.</p>
      <label className="toggle"><input type="checkbox" checked={pics} onChange={(e) => setPics(e.target.checked)} />
        Include my pictures{est ? ` (${est.with_pictures.pictures})` : ""}</label>
      <div className="row wrap" style={{ gap: 8, marginTop: 8 }}>
        <a className="btn primary" href={`/api/backup?pictures=${pics}`} download>Download backup</a>
        {size && <span className="hint">About {fmtBytes(size.size_bytes)} before packing. Big galleries take a minute to pack.</span>}
      </div>
      <h3 style={{ margin: "18px 0 6px" }}>Restore</h3>
      <p className="hint" style={{ marginTop: 0 }}>Puts your chats, projects, characters and settings back the way they were in the backup and adds its
        pictures. Your installed models, PIN and phone setting stay as they are now. A copy of how things are right now is
        kept first, just in case.</p>
      <input ref={pick} type="file" accept=".zip,application/zip" hidden onChange={(e) => { setFile(e.target.files?.[0] || null); setDone(null); setErr(""); e.target.value = ""; }} />
      {!file ? <button className="btn" onClick={() => pick.current?.click()}>Choose a backup file…</button> : (
        <div className="notice warn">
          Restore <b>{file.name}</b> ({fmtBytes(file.size)})? Chats you made after this backup was taken will be replaced by the backup's.
          <div className="row" style={{ gap: 8, marginTop: 8 }}>
            <button className="btn small danger" disabled={busy} onClick={restore}>{busy ? <><span className="spinner" /> Restoring…</> : "Yes, restore it"}</button>
            <button className="btn small ghost" disabled={busy} onClick={() => setFile(null)}>Cancel</button>
          </div>
        </div>)}
      {err && <ErrorNote style={{ marginTop: 10 }}>{err}</ErrorNote>}
      {done && (
        <div className="notice" style={{ marginTop: 10 }}>
          <IconCheck className="ico" /> Restored a backup from {done.created_at ? new Date(done.created_at * 1000).toLocaleString() : "Burrow " + done.from_version}.
          {done.pictures_added > 0 && ` ${done.pictures_added} pictures were added.`}
          {done.missing_models.length > 0 && <div style={{ marginTop: 6 }}>Models in the backup that aren't on this PC (download them again
            from Models if you want them): <b>{done.missing_models.join(", ")}</b></div>}
          <div className="row" style={{ marginTop: 8 }}><button className="btn small primary" onClick={() => window.location.reload()}>Reload Burrow</button></div>
        </div>)}
    </div>
  );
}

/** Settings → Something wrong? */
export function ProblemCard() {
  return (
    <div className="card">
      <h2>Something not working?</h2>
      <p className="hint" style={{ marginTop: 0 }}>Press the button, then paste (Ctrl+V) into your chat with Claude. It copies a short report: Burrow's version,
        your graphics card, what was loaded, and the latest errors. It never includes your chats, pictures, tokens or PIN.
        Every red error box in Burrow has the same button.</p>
      <CopyForClaude label="Copy a problem report for Claude" className="btn" />
    </div>
  );
}
