import { useEffect, useState } from "react";
import { DesktopStatus, desktopApi } from "../api";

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
    </div>
  );
}
