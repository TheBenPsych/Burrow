import { useEffect, useRef, useState } from "react";
import { FolderBackup, allowed, backupName, backupToFolder, chooseFolder, folderSupported, forgetFolder, listBackups, savedFolder } from "../backupFolder";
import { AppsState, TlsStatus, BackupEstimate, PcBackup, PcFolder, LockStatus, OnlineChecks, PhoneStatus, RestoreResult, api, fmtBytes, restoreBackup } from "../api";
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
        This browser stays signed in for 30 days; click your name at the bottom of the sidebar, then Lock Burrow, to lock it right away.</p>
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

const ONLINE: { key: OnlineChecks; label: string; about: string }[] = [
  { key: "updates", label: "Burrow updates only",
    about: "Burrow asks GitHub now and then whether a new version or a better recommended setup is out. Nothing about you, your chats or your models is sent." },
  { key: "off", label: "Nothing",
    about: "Burrow never goes online by itself. Press Check now (Updates, below) or Check for updates (Models) when you want to look." },
  { key: "all", label: "Updates and my models",
    about: "Also looks for newer versions of your models twice a day. That tells Hugging Face and Civitai which models you have." },
];

/** Settings → Going online: what Burrow may look up by itself, and a plain list of everything that ever goes online. */
export function OnlineCard() {
  const [mode, setMode] = useState<OnlineChecks | null>(null);
  const [webAuto, setWebAuto] = useState(true);
  const [err, setErr] = useState("");
  useEffect(() => { api.settings().then((s) => { setMode(s.online_checks ?? "updates"); setWebAuto(s.web_auto !== false); }).catch(() => {}); }, []);
  const pickWeb = async (v: boolean) => {
    setErr(""); setWebAuto(v);
    try { setWebAuto((await api.saveSettings({ web_auto: v })).web_auto !== false); } catch (e) { setErr((e as Error).message); }
  };
  const pick = async (m: OnlineChecks) => {
    setErr(""); setMode(m);
    try { setMode((await api.saveSettings({ online_checks: m })).online_checks); } catch (e) { setErr((e as Error).message); }
  };
  if (!mode) return null;
  return (
    <div className="card">
      <h2>Going online</h2>
      <p className="hint" style={{ marginTop: 0 }}>Your chats, characters, pictures and videos never leave this PC. There is no tracking or usage
        statistics of any kind. Burrow only goes online to download things you pick, and for the checks you allow here.</p>
      <div className="field"><span>What Burrow may check by itself</span></div>
      <div className="seg" role="radiogroup" aria-label="What Burrow may check by itself">
        {ONLINE.map((o) => <button key={o.key} role="radio" aria-checked={mode === o.key} className={mode === o.key ? "on" : ""}
          onClick={() => pick(o.key)}>{o.label}</button>)}
      </div>
      <p className="hint">{ONLINE.find((o) => o.key === mode)?.about}</p>
      <label className="toggle" style={{ marginTop: 10 }}>
        <input type="checkbox" checked={webAuto && mode !== "off"} disabled={mode === "off"} onChange={(e) => pickWeb(e.target.checked)} />
        Let the AI search the web by itself when a question needs it (news, prices, newest versions). Every search shows up in the
        reply. Stories and role-play only search when you ask. {mode === "off" && <b>Off while "Nothing" is picked above.</b>}</label>
      {err && <div className="notice bad" style={{ marginTop: 8 }}>{err}</div>}
      <details style={{ marginTop: 8 }}>
        <summary className="hint" style={{ cursor: "pointer" }}>Everything that can ever go online</summary>
        <ul className="hint" style={{ margin: "8px 0 0", paddingLeft: 20 }}>
          <li><b>Searching and downloading models</b> (Hugging Face, Civitai), only when you search or press Download. Searches on
            Hugging Face are sent without your token, so they aren't linked to your account. Every download is checked against
            the fingerprint the website lists.</li>
          <li><b>Small helper files</b> for face touch-up, group pictures, voice and starting from a picture (Hugging Face, once each,
            when you first use that feature).</li>
          <li><b>Updates</b> (GitHub): the version check you allow above, and the Update button when you press it.</li>
          <li><b>Model preview pictures</b> while you browse Civitai on the Models pages.</li>
          <li><b>Web search</b>, when a chat question needs it (if the box above is ticked), in chats or coding tasks where you
            set <b>Web search</b> to Always, through Burrow's own private
            search box (downloaded the first time). Pages on your PC or home network are never opened.</li>
          <li><b>The coding helper</b> (Code page): setting up its sandbox when you press Set up, a Minecraft starter when you
            make one, and a command only when you allow internet for that command. Every other command runs offline.</li>
          <li>The LoRA trainer may fetch its standard text helpers from Hugging Face the first time it runs.</li>
        </ul>
      </details>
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
            if (Date.now() - t0 > 120000) { setRestarting(false); setErr("Burrow didn't come back with the new setting. Open Burrow again, then try again."); load(); return; }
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
      {!st.available && <div className="hint">This copy of Burrow can't open itself to your Wi-Fi.</div>}
      {st.desktop && !st.on && <div className="hint">Turning this on restarts Burrow. When Windows asks whether Burrow may use
        networks, tick <b>Private networks</b> and click <b>Allow</b>.</div>}
      {st.available && !st.pin_set && <div className="hint">Set a PIN in Privacy above first.</div>}
      {restarting && <div className="notice" style={{ marginTop: 10 }}><span className="spinner" /> Burrow is restarting with the new setting.
        This page reloads by itself in about 20 seconds.</div>}
      {st.pending && !restarting && <div className="notice warn" style={{ marginTop: 10 }}>The change hasn't taken effect yet.
        If this stays for more than a minute, {st.desktop ? <>close Burrow and open it again.</> : <>double-click <b>Stop Burrow</b> and then <b>Start Burrow</b>.</>}</div>}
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
            type <b>Allow an app through Windows Firewall</b>, open it, press <b>Change settings</b>, find {st.desktop
            ? <><b>Burrow</b></> : <><b>Docker Desktop Backend</b> (or com.docker.backend)</>} and tick <b>Private</b>, then press OK. Also make sure your Wi-Fi is set to a Private network
            in Windows settings.</div>
        </div>
      )}
      {st.on && <SecureSteps />}
    </div>
  );
}

/** The backup folder on this PC that Burrow saves into by itself (works in every browser). */
function PcFolderBox({ pc, setPc, pictures, trained, onRestored }: {
  pc: PcFolder; setPc: (p: PcFolder) => void; pictures: boolean; trained: boolean; onRestored: (r: RestoreResult) => void;
}) {
  const [typing, setTyping] = useState<string | null>(null);  // the path being typed, or null when not editing
  const [list, setList] = useState<PcBackup[] | null>(null);
  const [work, setWork] = useState<"" | "check" | "save" | "restore">("");
  const [saved, setSaved] = useState("");
  const [ask, setAsk] = useState<PcBackup | null>(null);
  const [err, setErr] = useState("");
  const load = () => api.backupFolderList().then((r) => setList(r.backups)).catch(() => setList(null));
  useEffect(() => { if (pc.path) load(); else setList(null); }, [pc.path]);
  const run = async (what: "check" | "save" | "restore", f: () => Promise<void>) => {
    setWork(what); setErr(""); setSaved("");
    try { await f(); } catch (e) { setErr((e as Error).message); } finally { setWork(""); }
  };
  const useFolder = () => run("check", async () => { setPc(await api.setBackupFolder(typing || "")); setTyping(null); });
  const save = () => run("save", async () => { const r = await api.backupToPcFolder(backupName(), pictures, trained); setSaved(r.name); await load(); });
  const restore = (b: PcBackup) => run("restore", async () => { onRestored(await api.restoreFromPcFolder(b.name)); setAsk(null); });
  const editing = typing !== null || !pc.path;
  return (
    <div className="notice" style={{ marginTop: 10 }}>
      {editing ? (
        <div className="stack" style={{ gap: 8 }}>
          <div><b>Backup folder.</b> Pick one folder for all your backups (another drive or a USB stick is best). Make the folder
            in File Explorer first, click its address bar at the top, copy what it shows and paste it here.</div>
          <div className="row wrap" style={{ gap: 8 }}>
            <input style={{ flex: 1, minWidth: 220 }} placeholder="D:\Burrow backups" value={typing ?? ""} autoFocus={typing !== null}
              onChange={(e) => setTyping(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && (typing || "").trim()) useFolder(); }} />
            <button className="btn small primary" disabled={!!work || !(typing || "").trim()} onClick={useFolder}>
              {work === "check" ? <><span className="spinner" /> Checking…</> : "Use this folder"}</button>
            {pc.path && <button className="btn small ghost" disabled={!!work} onClick={() => { setTyping(null); setErr(""); }}>Cancel</button>}
          </div>
        </div>
      ) : (
        <>
          <div>Backup folder: <b>{pc.path}</b>{list ? (list.length ? <> · last backup {new Date(list[0].modified * 1000).toLocaleString()}</> : " · no backups in it yet") : ""}</div>
          {pc.cloud && <div className="notice warn" style={{ marginTop: 8 }}>This looks like a cloud folder (OneDrive, Dropbox, Google Drive…).
            Anything saved here is uploaded to that company's servers, including all your chats and pictures. For full privacy, pick a
            folder on another drive or a USB stick instead.</div>}
          <div className="row wrap" style={{ gap: 8, marginTop: 8 }}>
            <button className="btn primary" disabled={!!work} onClick={save}>
              {work === "save" ? <><span className="spinner" /> Saving the backup…</> : "Back up now"}</button>
            <button className="btn small" disabled={!!work} onClick={() => { setTyping(pc.path); setErr(""); }}>Change folder…</button>
            <button className="btn small ghost" disabled={!!work}
              onClick={() => run("check", async () => { setPc(await api.setBackupFolder("")); })}>Stop using this folder</button>
          </div>
          {saved && <div style={{ marginTop: 8 }}><IconCheck className="ico" /> Saved <b>{saved}</b> in {pc.path}.</div>}
          {!!list?.length && (
            <div className="stack" style={{ gap: 6, marginTop: 10 }}>
              <div className="faint">Backups in this folder (newest first):</div>
              {list.slice(0, 5).map((b) => (
                <div key={b.name} className="row" style={{ gap: 8 }}>
                  <span style={{ flex: 1 }}>{new Date(b.modified * 1000).toLocaleString()} <span className="faint">· {fmtBytes(b.size_bytes)}</span></span>
                  <button className="btn small" disabled={!!work} onClick={() => setAsk(b)}>Restore this one…</button>
                </div>))}
            </div>)}
          {ask && (
            <div className="notice warn" style={{ marginTop: 8 }}>
              Restore <b>{ask.name}</b>? Chats you made after this backup was taken will be replaced by the backup's.
              <div className="row" style={{ gap: 8, marginTop: 8 }}>
                <button className="btn small danger" disabled={!!work} onClick={() => restore(ask)}>
                  {work === "restore" ? <><span className="spinner" /> Restoring…</> : "Yes, restore it"}</button>
                <button className="btn small ghost" disabled={!!work} onClick={() => setAsk(null)}>Cancel</button>
              </div>
            </div>)}
        </>
      )}
      {err && <ErrorNote style={{ marginTop: 10 }}>{err}</ErrorNote>}
    </div>
  );
}

/** Settings → Backup and restore. */
export function BackupCard() {
  const [est, setEst] = useState<BackupEstimate | null>(null);
  const [pics, setPics] = useState(true);
  const [looks, setLooks] = useState(true);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<RestoreResult | null>(null);
  const [err, setErr] = useState("");
  const pick = useRef<HTMLInputElement>(null);
  // the backup folder (Chrome and Edge on this PC)
  const [folder, setFolder] = useState<any>(null);
  const [inFolder, setInFolder] = useState<FolderBackup[] | null>(null);  // null = not allowed to look yet
  const [saving, setSaving] = useState<number | null>(null);              // bytes written so far
  const [saved, setSaved] = useState("");
  const [pc, setPc] = useState<PcFolder | null>(null);  // the folder Burrow itself saves into (any browser)
  useEffect(() => { api.backupEstimate().then(setEst).catch(() => {}); api.backupFolder().then(setPc).catch(() => {}); }, []);
  const browserFolder = folderSupported() && !pc?.available;  // only offered where Burrow can't save to the PC itself
  const look = async (h: any, ask: boolean) => {
    if (h && await allowed(h, ask)) { setInFolder(await listBackups(h).catch(() => [])); return true; }
    setInFolder(null);
    return false;
  };
  useEffect(() => { savedFolder().then((h) => { setFolder(h); look(h, false); }); }, []);
  const size = est ? (pics ? est.with_pictures : est.without_pictures).size_bytes + (looks ? est.trained?.size_bytes || 0 : 0) : null;
  const url = `/api/backup?pictures=${pics}&trained=${looks}`;
  const choose = async () => {
    setErr("");
    try { const h = await chooseFolder(); if (h) { setFolder(h); setSaved(""); await look(h, true); } }
    catch (e) { setErr("Burrow couldn't use that folder: " + (e as Error).message); }
  };
  const saveToFolder = async () => {
    setErr(""); setSaved("");
    if (!(await look(folder, true))) { setErr("Your browser didn't allow Burrow to use the folder. Press the button again and choose Allow."); return; }
    setSaving(0);
    try { setSaved(await backupToFolder(folder, url, setSaving)); await look(folder, false); }
    catch (e) { setErr("The backup wasn't saved: " + (e as Error).message + " Check that the drive is plugged in and has room."); }
    finally { setSaving(null); }
  };
  const restore = async () => {
    if (!file) return;
    setBusy(true); setErr(""); setDone(null);
    try { setDone(await restoreBackup(file)); setFile(null); }
    catch (e) { setErr((e as Error).message); }
    finally { setBusy(false); }
  };
  const choosing = (f: File | null) => { setFile(f); setDone(null); setErr(""); };
  return (
    <div className="card">
      <h2>Backup and restore</h2>
      <p className="hint" style={{ marginTop: 0 }}>Save everything you've made (chats, projects, characters, settings, pictures and the looks you
        trained) in one file. Keep it on another drive or a USB stick. Models you downloaded aren't included because they're
        huge, but the backup remembers which ones you had so you can download them again.</p>
      <div className="stack" style={{ gap: 6, alignItems: "flex-start" }}>
      <label className="toggle"><input type="checkbox" checked={pics} onChange={(e) => setPics(e.target.checked)} />
        Include my pictures{est ? ` (${est.with_pictures.pictures})` : ""}</label>
      {!!est?.trained?.count && (
        <label className="toggle"><input type="checkbox" checked={looks} onChange={(e) => setLooks(e.target.checked)} />
          Include my trained looks ({est.trained.count}, {fmtBytes(est.trained.size_bytes)}). They take hours to make again.</label>)}
      </div>
      {pc?.available && <PcFolderBox pc={pc} setPc={setPc} pictures={pics} trained={looks}
        onRestored={(r) => { setDone(r); setErr(""); }} />}
      {browserFolder && (
        <div className="notice" style={{ marginTop: 10 }}>
          {folder ? <>Backup folder: <b>{folder.name}</b>{inFolder?.length ? <> · last backup {new Date(inFolder[0].modified).toLocaleString()}</> : inFolder ? " · no backups in it yet" : ""}</>
            : <>Pick a folder once (another drive or a USB stick is best) and every backup goes there with one click.</>}
          <div className="row wrap" style={{ gap: 8, marginTop: 8 }}>
            <button className="btn small" disabled={saving !== null} onClick={choose}>{folder ? "Change folder…" : "Choose a backup folder…"}</button>
            {folder && <button className="btn small ghost" disabled={saving !== null}
              onClick={async () => { await forgetFolder(); setFolder(null); setInFolder(null); setSaved(""); }}>Stop using this folder</button>}
          </div>
        </div>)}
      <div className="row wrap" style={{ gap: 8, marginTop: 10 }}>
        {browserFolder && folder && <button className="btn primary" disabled={saving !== null} onClick={saveToFolder}>
          {saving !== null ? <><span className="spinner" /> {saving ? `Saving… ${fmtBytes(saving)}` : "Packing…"}</> : "Back up now"}</button>}
        <a className={"btn" + ((browserFolder && folder) || pc?.path ? "" : " primary")} href={url} download>Download backup</a>
        {size !== null && <span className="hint">About {fmtBytes(size)} before packing. Big galleries take a minute to pack.</span>}
      </div>
      {saved && <div className="notice" style={{ marginTop: 10 }}><IconCheck className="ico" /> Saved <b>{saved}</b> in your backup folder.</div>}
      {!folderSupported() && pc && !pc.available && <div className="hint" style={{ marginTop: 8 }}>This browser can't save straight into a folder, so the backup goes to
        your Downloads folder. To pick a backup folder once and save there with one click, open Burrow in <b>Chrome</b> or <b>Edge</b> at
        http://localhost:7700 on the PC it runs on (Brave, Firefox and Opera don't offer this).</div>}
      <h3 style={{ margin: "18px 0 6px" }}>Restore</h3>
      <p className="hint" style={{ marginTop: 0 }}>Puts your chats, projects, characters and settings back the way they were in the backup and adds its
        pictures and trained looks. Your installed models, PIN and phone setting stay as they are now. A copy of how things
        are right now is kept first, just in case.</p>
      <input ref={pick} type="file" accept=".zip,application/zip" hidden onChange={(e) => { choosing(e.target.files?.[0] || null); e.target.value = ""; }} />
      {!file ? (
        <div className="stack" style={{ gap: 6 }}>
          {browserFolder && folder && inFolder === null && <div><button className="btn small" onClick={() => look(folder, true)}>Show the backups in my backup folder</button></div>}
          {browserFolder && inFolder?.slice(0, 5).map((b) => (
            <div key={b.name} className="row" style={{ gap: 8 }}>
              <span style={{ flex: 1 }}>{new Date(b.modified).toLocaleString()} <span className="faint">· {fmtBytes(b.size)}</span></span>
              <button className="btn small" onClick={() => choosing(b.file)}>Restore this one…</button>
            </div>))}
          <div><button className="btn" onClick={() => pick.current?.click()}>Choose a backup file…</button></div>
        </div>) : (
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
          {!!done.trained_added && ` ${done.trained_added} trained ${done.trained_added === 1 ? "look was" : "looks were"} put back.`}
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

/** Settings → Privacy: let other apps on this PC use Burrow's chat model (OpenAI-compatible). Off by default. */
export function AppsCard() {
  const [st, setSt] = useState<AppsState | null>(null);
  const [show, setShow] = useState(false);
  const [copied, setCopied] = useState("");
  const [err, setErr] = useState("");
  useEffect(() => { api.apps().then(setSt).catch(() => {}); }, []);
  if (!st) return null;
  const set = async (body: { on?: boolean; new_key?: boolean }) => { setErr(""); try { setSt(await api.setApps(body)); } catch (e) { setErr((e as Error).message); } };
  const url = `${window.location.protocol}//localhost:${window.location.port || "7700"}/v1`;
  const copy = (text: string, what: string) => { navigator.clipboard?.writeText(text).then(() => { setCopied(what); setTimeout(() => setCopied(""), 1500); }).catch(() => {}); };
  return (
    <div className="card">
      <h2>Let other apps use Burrow</h2>
      <p className="hint" style={{ marginTop: 0 }}>Other programs on this PC (like SillyTavern, writing apps or editor plugins) can use the chat model
        Burrow has loaded. They pick "OpenAI-compatible" and use the address and key below. Burrow stays in charge of the graphics card,
        so an app can't load a model that doesn't fit. Websites can't use it, and nothing goes to the internet.</p>
      <label className="toggle"><input type="checkbox" checked={st.on} onChange={(e) => set({ on: e.target.checked })} /> Let apps on this PC use Burrow's chat model</label>
      {st.on && (
        <div className="stack" style={{ gap: 8, marginTop: 10 }}>
          <div className="row wrap" style={{ gap: 8 }}><span style={{ width: 70 }}>Address</span><code className="grow">{url}</code>
            <button className="btn small" onClick={() => copy(url, "url")}>{copied === "url" ? <><IconCheck /> Copied</> : "Copy"}</button></div>
          <div className="row wrap" style={{ gap: 8 }}><span style={{ width: 70 }}>Key</span>
            <code className="grow">{show ? st.key : "burrow-" + "•".repeat(16)}</code>
            <button className="btn small ghost" onClick={() => setShow(!show)}>{show ? "Hide" : "Show"}</button>
            <button className="btn small" onClick={() => copy(st.key, "key")}>{copied === "key" ? <><IconCheck /> Copied</> : "Copy"}</button></div>
          <div className="hint">Model name: anything (Burrow always answers with the loaded model). Keep the key private. If it got out,
            <button className="linkish" onClick={() => set({ new_key: true })}>make a new key</button> and the old one stops working.
            Phone access (above) also opens this to your home Wi-Fi, still only with the key.</div>
        </div>
      )}
      {err && <ErrorNote>{err}</ErrorNote>}
    </div>
  );
}

/** Inside "Use from your phone": the secure (https) address, and how to make the phone trust it (once). */
function SecureSteps() {
  const [t, setT] = useState<TlsStatus | null>(null);
  useEffect(() => { api.tls().then(setT).catch(() => {}); }, []);
  if (!t) return null;
  const host = window.location.hostname;
  const onPhone = host !== "localhost" && host !== "127.0.0.1";
  const secure = window.location.protocol === "https:";
  const httpsUrl = `https://${onPhone ? host : "THAT-NUMBER"}:${t.port}`;
  return (
    <div className="notice" style={{ marginTop: 12 }}>
      <b>Secure connection (recommended).</b> Phones call plain http "not secure", and then voice typing and "Add to Home Screen"
      don't fully work. Burrow also has a secure address. Set it up once per phone:
      {!t.running && <div className="hint" style={{ marginTop: 6 }}>The secure address isn't running yet{t.error ? ` (${t.error})` : ""}. Close Burrow and
        open it again, then look here again.</div>}
      {secure ? <p style={{ margin: "8px 0 0" }}><IconCheck /> You're on the secure address now. Nothing else to do.</p> : (
        <ol style={{ margin: "8px 0 0", paddingLeft: 20 }}>
          <li>Do these steps <b>on your phone</b>: open Burrow there with the http address from above and sign in with your PIN.</li>
          <li>Come back to this card on the phone and tap <a href="/api/tls/burrow-home.crt" download="burrow-home.crt"><b>Get Burrow's certificate</b></a>.</li>
          <li><b>iPhone:</b> tap Allow. Open the <b>Settings</b> app and tap <b>Profile Downloaded</b> near the top, then <b>Install</b>.
            Then go to <b>Settings → General → About → Certificate Trust Settings</b> and switch on <b>Burrow home certificate</b>.</li>
          <li><b>Android:</b> open <b>Settings</b>, search for <b>CA certificate</b> (or go to Security → More security settings → Encryption &amp;
            credentials → Install a certificate → CA certificate), tap <b>Install anyway</b> and pick <b>burrow-home.crt</b> from Downloads.</li>
          <li>Open <code>{httpsUrl}</code>{onPhone && <> (<a href={httpsUrl}>open it now</a>)</>}. From now on, use this address and save it to your home screen.</li>
        </ol>
      )}
      <div className="hint" style={{ marginTop: 8 }}>This certificate is made on your PC and only works for home-network addresses, so it can't be
        misused for real websites. It isn't put in backups. Firewall: allow <b>Burrow</b> (or, in the Docker version, <b>Docker Desktop Backend</b>) on Private networks, as above.</div>
    </div>
  );
}
