import { useEffect, useState } from "react";
import { askYes } from "./Ask";
import { DesktopStatus, desktopApi } from "../api";

/** v0.54.0: one Burrow for every Windows account: what is shared, and the button that switches it on. */
function Sharing({ st }: { st: DesktopStatus }) {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const sh = st.sharing;
  if (!sh || (!sh.on && !sh.can_share)) return null;
  const share = async () => {
    if (!(await askYes("Install for everyone?", "Install Burrow once for every Windows account on this PC?\n\n"
      + "Shared: the app, its updates, the engines and models (downloaded once).\n"
      + "Private to each account: chats, projects, characters, settings and pictures.\n\n"
      + "Windows will ask \"Do you want to allow this app to make changes?\": click Yes. "
      + "Burrow closes and opens again by itself.", { yes: "Install for everyone" }))) return;
    setBusy(true); setMsg("");
    try { await desktopApi.shareWithEveryone(); setMsg("Downloading Burrow… Watch for Windows' question and click Yes."); }
    catch (e) { setMsg((e as Error).message); setBusy(false); }
  };
  const m = sh.moved_in;
  const tidied = m && ((m.engines?.moved.length || 0) + (m.engines?.duplicates.length || 0)
    + (m.models?.moved || 0) + (m.models?.duplicates || 0) > 0 || m.old_copy);
  return (
    <div style={{ marginTop: 14 }}>
      <h3 style={{ margin: "0 0 6px" }}>Every Windows account on this PC</h3>
      {sh.on ? <>
        <p className="muted small" style={{ margin: 0 }}>Burrow is installed once for everyone. The app, its updates, the
          engines{st.chosen.models ? "" : " and models"} live in <code>{sh.folder}</code>. Chats, projects, characters,
          settings and pictures stay private to each Windows account.</p>
        {tidied && <p className="muted small">When this account first opened the shared Burrow, its own copies were tidied
          up{m?.models?.freed_mb ? ` (${(m.models.freed_mb / 1024).toFixed(1)} GB of duplicate models freed)` : ""}.
          Nothing in your chats or settings was touched.</p>}
        {sh.others_open.length > 0 && <div className="notice small">Burrow is also open in {sh.others_open.join(", ")}.
          You share one graphics card, so pictures and big models are slower (or won't fit) until it is closed there.
          Updates wait until it is closed.</div>}
      </> : <>
        <p className="muted small" style={{ margin: 0 }}>Have more than one Windows account? Install Burrow once for
          everyone: the app, updates, engines and models are downloaded once and shared. Chats, projects, characters
          and settings stay private to each account.</p>
        <button className="btn small" style={{ marginTop: 8 }} disabled={busy} onClick={share}>
          {busy ? "Getting it ready…" : "Share Burrow with every Windows account"}</button>
        {msg && <div className="notice small" style={{ marginTop: 8 }}>{msg}</div>}
      </>}
    </div>
  );
}

/** Settings → Storage (v0.33.0, desktop app only): where things live, and a way back to the first-start screen. */
export function DesktopCard() {
  const [st, setSt] = useState<DesktopStatus | null>(null);
  useEffect(() => { desktopApi.status().then(setSt).catch(() => {}); }, []);
  if (!st?.desktop) return null;
  const rows: [string, string][] = [["Models", st.folders.models], ["Chats, characters and settings", st.folders.data],
    ["Pictures", st.folders.pictures], ["Files the AI makes", st.folders.files]];
  return (
    <div className="card">
      <h2>Desktop app folders and engines</h2>
      <table className="plain"><tbody>
        {rows.map(([k, v]) => <tr key={k}><td className="muted">{k}</td><td><code>{v}</code></td></tr>)}
        <tr><td className="muted">Chat engine</td><td>{st.engines.chat.state === "done" ? "Ready" : "Not downloaded"}</td></tr>
        <tr><td className="muted">Picture engine</td><td>{st.engines.pictures.state === "done" ? "Ready" : "Not downloaded"}</td></tr>
      </tbody></table>
      <button className="btn small" style={{ marginTop: 10 }}
        onClick={async () => { await desktopApi.setupAgain(); window.location.reload(); }}>
        Change folders, get engines again, or bring things from Docker</button>
      <Sharing st={st} />
    </div>
  );
}
