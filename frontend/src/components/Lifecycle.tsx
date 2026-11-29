import { useEffect, useRef, useState } from "react";
import { UpdateInfo, api } from "../api";
import { Markdown } from "./Markdown";
import { Modal } from "./Modal";

/** Full-screen view shown while Burrow updates itself; reloads the page when the new version is up. */
export function Updating({ from, onFailed }: { from: string; onFailed: (log: string) => void }) {
  const [log, setLog] = useState("Starting the update…");
  const sawDown = useRef(false);
  useEffect(() => {
    const t = setInterval(async () => {
      try {
        const s = await api.system();
        if (s.version !== from || sawDown.current) { window.location.reload(); return; }
        const st = await api.updateStatus();
        setLog(st.log);
        if (st.state === "failed") { clearInterval(t); onFailed(st.log); }
      } catch {
        sawDown.current = true; // Burrow is restarting into the new version
        setLog((l) => l.includes("Restarting") ? l : l + "\nRestarting Burrow…");
      }
    }, 3000);
    return () => clearInterval(t);
  }, [from, onFailed]);
  return (
    <div className="overlay" style={{ background: "var(--bg)" }}>
      <div className="modal" style={{ textAlign: "center" }}>
        <div style={{ fontSize: 40 }}>🛠️</div>
        <h2>Updating Burrow…</h2>
        <p className="muted">This usually takes 2 to 5 minutes. Keep this tab open: it reloads by itself when the new version is ready.
          Your chats and models are safe.</p>
        <pre className="hint" style={{ textAlign: "left", whiteSpace: "pre-wrap", maxHeight: 200, overflow: "auto" }}>{log}</pre>
      </div>
    </div>
  );
}

export function UpdateDialog({ info, onClose, onStarted }: { info: UpdateInfo; onClose: () => void; onStarted: () => void }) {
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const go = async () => {
    setBusy(true); setErr("");
    try { await api.applyUpdate(); onStarted(); } catch (e) { setErr((e as Error).message); setBusy(false); }
  };
  return (
    <Modal title={`Update to Burrow ${info.latest}`} onClose={onClose}>
      <div className="stack">
        <div className="muted">You have version {info.current}. Here's what's new:</div>
        <div className="card" style={{ maxHeight: 300, overflowY: "auto" }}>
          {info.notes.length ? info.notes.map((n) => (
            <div key={n.version} style={{ marginBottom: 12 }}><strong>{n.version}</strong><Markdown text={n.notes} /></div>
          )) : <span className="faint">Small fixes and improvements.</span>}
        </div>
        {!info.can_update && <div className="notice warn">This copy of Burrow can't update itself yet. Download the newest
          version from GitHub and double-click <b>Start Burrow</b> once. After that, this button does everything.</div>}
        {err && <div className="notice bad">{err}</div>}
        <div className="row" style={{ justifyContent: "flex-end" }}>
          <button className="btn ghost" onClick={onClose}>Later</button>
          <button className="btn primary" disabled={busy || !info.can_update} onClick={go}>
            {busy ? <><span className="spinner" /> Starting…</> : "Update now"}</button>
        </div>
      </div>
    </Modal>
  );
}

export function ShutdownDialog({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const [busy, setBusy] = useState(false);
  return (
    <Modal title="Shut down Burrow?" onClose={onClose}>
      <p className="muted">This unloads the AI, frees your graphics card and turns Burrow off.
        Your chats and models are kept. To start again, double-click <b>Start Burrow</b>.</p>
      <div className="row" style={{ justifyContent: "flex-end" }}>
        <button className="btn ghost" onClick={onClose}>Cancel</button>
        <button className="btn primary" disabled={busy} onClick={async () => {
          setBusy(true);
          try { await api.shutdown(); } catch { /* it may already be gone */ }
          onDone();
        }}>{busy ? <><span className="spinner" /> Shutting down…</> : "Shut down"}</button>
      </div>
    </Modal>
  );
}

export function Goodbye() {
  return (
    <div className="overlay" style={{ background: "var(--bg)" }}>
      <div className="empty">
        <div className="big">🌙</div>
        <div style={{ color: "var(--text)", fontSize: 18 }}>Burrow is shut down</div>
        <div>Your GPU is free. Double-click <b>Start Burrow</b> to start it again. You can close this tab.</div>
      </div>
    </div>
  );
}
