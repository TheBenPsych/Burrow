import { useEffect, useRef, useState } from "react";
import { UpdateInfo, UpdateStatus, api } from "../api";
import { Markdown } from "./Markdown";
import { Modal } from "./Modal";
import { GlyphSvg } from "./glyphs";
import { ErrorNote } from "./CopyForClaude";

function clock(s: number) {
  const m = Math.floor(s / 60);
  return m ? `${m} min ${String(s % 60).padStart(2, "0")} s` : `${s} s`;
}

/** Full-screen view shown while Burrow updates itself: step, progress bar, time so far and the live log.
 *  Reloads the page when the new version is up. */
export function Updating({ from, minutes, onFailed, onDone }: {
  from: string; minutes?: [number, number]; onFailed: (log: string) => void; onDone: () => void;
}) {
  const [st, setSt] = useState<UpdateStatus | null>(null);
  const [restarting, setRestarting] = useState(false);
  const [showLog, setShowLog] = useState(true);
  const [elapsed, setElapsed] = useState(0);
  const sawDown = useRef(false);
  const logRef = useRef<HTMLPreElement>(null);
  const stick = useRef(true);
  const [lo, hi] = minutes ?? [2, 5];
  // The page around this screen re-renders every few seconds. Keep the version we started from, the start time and
  // the failure callback in refs, so those re-renders never restart the polling (that bug froze the 0.2/0.3.0 screen).
  const fromRef = useRef(from);
  const failRef = useRef(onFailed);
  failRef.current = onFailed;
  const doneRef = useRef(onDone);
  doneRef.current = onDone;
  const startedRef = useRef(Date.now());

  useEffect(() => {
    const started = startedRef.current;
    const from = fromRef.current;
    const tick = setInterval(() => setElapsed(Math.round((Date.now() - started) / 1000)), 1000);
    let stop = false;
    const poll = async () => {
      try {
        const s = await api.system();
        if (s.version !== from || sawDown.current) { window.location.reload(); return; }
        const u = await api.updateStatus();
        setSt(u);
        if (u.state === "failed") { stop = true; failRef.current(u.log); }
        // The update says it finished and this page is already the new version. That happens when the tab reloaded
        // a moment before the updater wrote its last line: this screen came back with nothing left to wait for.
        else if (u.state === "ok") { stop = true; doneRef.current(); }
      } catch {
        sawDown.current = true; // Burrow is restarting into the new version
        setRestarting(true);
      }
    };
    poll();
    const t = setInterval(() => { if (!stop) poll(); }, 2000);
    return () => { clearInterval(t); clearInterval(tick); };
  }, []);

  useEffect(() => {  // keep the log scrolled to the newest line, unless you scrolled up to read
    const el = logRef.current;
    if (el && stick.current) el.scrollTop = el.scrollHeight;
  }, [st?.log, showLog]);

  const pct = restarting ? 99 : st?.percent ?? 0;
  const label = restarting ? "Restarting Burrow into the new version" : st?.label || "Starting the update";
  const step = restarting ? 4 : st?.step || 1;
  return (
    <div className="overlay" style={{ background: "var(--bg)" }}>
      <div className="modal wide" style={{ textAlign: "center" }}>
        <div className="hero-glyph"><GlyphSvg name="wrench" /></div>
        <h2>Updating Burrow…</h2>
        <p className="muted">This update takes about {lo} to {hi} minutes. Keep this tab open: it reloads by itself when
          the new version is ready. Your chats, pictures and models are safe.</p>
        <div className="update-step">
          <span className="spinner" /> <b>Step {step} of 4:</b> {label}…
        </div>
        <div className="progress" style={{ height: 10, margin: "10px 0 6px" }}><div style={{ width: `${pct}%` }} /></div>
        <div className="row hint" style={{ justifyContent: "space-between" }}>
          <span>{pct}% · {clock(elapsed)} so far</span>
          <button className="btn ghost small" onClick={() => setShowLog((v) => !v)}>{showLog ? "Hide details" : "Show details"}</button>
        </div>
        {st && st.quiet_s > 90 && !restarting && <div className="hint" style={{ marginTop: 6 }}>
          No new lines for {clock(st.quiet_s)}. That's normal while big pieces download or install; it's still working.</div>}
        {showLog && <pre ref={logRef} className="update-log"
          onScroll={(e) => { const el = e.currentTarget; stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 30; }}>
          {(st?.log || "Starting the update…") + (restarting ? "\nRestarting Burrow…" : "")}</pre>}
      </div>
    </div>
  );
}

export function UpdateDialog({ info, onClose, onStarted }: { info: UpdateInfo; onClose: () => void; onStarted: () => void }) {
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const running = useRunning();
  const [closing, setClosing] = useState(false);
  const go = async () => {
    setBusy(true); setErr("");
    try {
      await api.applyUpdate(running.length > 0);
      if (info.desktop) setClosing(true); else onStarted();  // the desktop app closes, installs and opens again
    } catch (e) { setErr((e as Error).message); setBusy(false); }
  };
  return (
    <Modal title={`Update to Burrow ${info.latest}`} onClose={onClose}>
      <div className="stack">
        <div className="muted">You have version {info.current}. Here's what's new:</div>
        {info.desktop ? <div className="hint">Burrow downloads the new version, closes, installs it and opens again by
          itself. It takes about a minute. Your chats, pictures and models are kept.</div>
          : info.minutes && <div className="hint">The update takes about {info.minutes[0]} to {info.minutes[1]} minutes.
          You'll see each step and a live log while it runs.</div>}
        <div className="card" style={{ maxHeight: 300, overflowY: "auto" }}>
          {info.notes.length ? info.notes.map((n) => (
            <div key={n.version} style={{ marginBottom: 12 }}><strong>{n.version}</strong><Markdown text={n.notes} /></div>
          )) : <span className="faint">Small fixes and improvements.</span>}
        </div>
        {!info.can_update && (info.desktop
          ? <div className="notice warn">This copy can't update itself. Download the newest Burrow-Setup.exe from
            github.com/TheBenPsych/Burrow/releases and run it.</div>
          : <div className="notice warn">This copy of Burrow can't update itself yet. Download the newest
          version from GitHub and double-click <b>Start Burrow</b> once. After that, this button does everything.</div>)}
        {closing && <div className="notice">Got the new version. Burrow is closing to install it and opens again by itself in
          about a minute.</div>}
        <StillRunning reasons={running} doing="Updating restarts Burrow" />
        {err && <ErrorNote>{err}</ErrorNote>}
        <div className="row" style={{ justifyContent: "flex-end" }}>
          <button className="btn ghost" onClick={onClose}>Later</button>
          <button className="btn primary" disabled={busy || !info.can_update} onClick={go}>
            {busy ? <><span className="spinner" /> Starting…</> : running.length ? "Update anyway" : "Update now"}</button>
        </div>
      </div>
    </Modal>
  );
}

/** What Burrow is in the middle of (asked every few seconds while a restart dialog is open). */
function useRunning(): string[] {
  const [reasons, setReasons] = useState<string[]>([]);
  useEffect(() => {
    let alive = true;
    const load = () => api.busy().then((b) => { if (alive) setReasons(b.reasons); }).catch(() => {});
    load();
    const t = setInterval(load, 3000);
    return () => { alive = false; clearInterval(t); };
  }, []);
  return reasons;
}

function StillRunning({ reasons, doing }: { reasons: string[]; doing: string }) {
  if (!reasons.length) return null;
  return (
    <div className="notice warn">
      <b>Burrow is in the middle of something.</b> {doing}, which stops it:
      <ul style={{ margin: "6px 0 0", paddingLeft: 20 }}>{reasons.map((r) => <li key={r}>{r}</li>)}</ul>
      <div style={{ marginTop: 6 }}>It's safest to wait until that is finished.</div>
    </div>
  );
}

export function ShutdownDialog({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const running = useRunning();
  return (
    <Modal title="Shut down Burrow?" onClose={onClose}>
      <p className="muted">This unloads the AI, frees your graphics card and turns Burrow off.
        Your chats and models are kept. To start again, open <b>Burrow</b> from the Start menu (or double-click <b>Start Burrow</b> in the Docker version).</p>
      <StillRunning reasons={running} doing="Shutting down turns Burrow off" />
      {err && <ErrorNote>{err}</ErrorNote>}
      <div className="row" style={{ justifyContent: "flex-end", marginTop: 12 }}>
        <button className="btn ghost" onClick={onClose}>Cancel</button>
        <button className="btn primary" disabled={busy} onClick={async () => {
          setBusy(true); setErr("");
          try { await api.shutdown(running.length > 0); }
          catch (e) {
            // "busy" means something started since the dialog opened: show it instead of pretending Burrow is off
            if ((e as Error).message.startsWith("Burrow is busy")) { setErr((e as Error).message); setBusy(false); return; }
            /* otherwise it may already be gone */
          }
          onDone();
        }}>{busy ? <><span className="spinner" /> Shutting down…</> : running.length ? "Shut down anyway" : "Shut down"}</button>
      </div>
    </Modal>
  );
}

export function Goodbye() {
  return (
    <div className="overlay" style={{ background: "var(--bg)" }}>
      <div className="empty">
        <div className="big"><GlyphSvg name="moon" /></div>
        <div style={{ color: "var(--text)", fontSize: 18 }}>Burrow is shut down</div>
        <div>Your GPU is free. Open <b>Burrow</b> from the Start menu to start it again. You can close this tab.</div>
      </div>
    </div>
  );
}
