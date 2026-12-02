import { useEffect, useState } from "react";
import { canInstall, inAppWindow, install, onInstallChange } from "../appwindow";
import { toast } from "./Toast";

/** Settings → Look and feel (v0.29.0): Burrow in its own app window, and notes when a reply is ready. */
export function AppWindowCard() {
  const [, redraw] = useState(0);
  useEffect(() => onInstallChange(() => redraw((n) => n + 1)), []);
  const notify = "Notification" in window ? Notification.permission : "denied";
  const [perm, setPerm] = useState(notify);
  return (
    <div className="card">
      <h2>Burrow in its own window</h2>
      {inAppWindow()
        ? <p className="hint" style={{ marginTop: 0 }}>You're using Burrow in its own window. It has its own taskbar icon and Start menu entry.</p>
        : <>
          <p className="hint" style={{ marginTop: 0 }}>Install Burrow as an app, like the Claude desktop app: its own window with no tabs or
            address bar, a taskbar icon, and a Start menu entry. Nothing is downloaded; it still runs on your PC.</p>
          {canInstall()
            ? <button className="btn small primary" onClick={async () => { if (await install()) toast("Burrow is installed. Find it in your Start menu"); }}>Install Burrow as an app</button>
            : <ol className="plain-steps">
              <li>Open Burrow in <b>Microsoft Edge</b> or <b>Chrome</b>.</li>
              <li>Click the <b>three dots</b> at the top right, then <b>Apps</b> (Edge) or <b>Cast, save and share</b> (Chrome).</li>
              <li>Click <b>Install Burrow</b>, then <b>Install</b>.</li>
            </ol>}
        </>}
      <h3 className="sub-h">When a reply is ready</h3>
      <p className="hint" style={{ marginTop: 0 }}>If you leave a chat while the AI is writing, the reply keeps going and a note tells you
        when it's ready. Burrow can also show a Windows notification when you're in another program.</p>
      {perm === "granted"
        ? <span className="faint small">Windows notifications are on. You can turn them off in your browser's site settings.</span>
        : perm === "denied"
          ? <span className="faint small">Notifications are blocked for Burrow in this browser (site settings → Notifications).</span>
          : <button className="btn small" onClick={async () => setPerm(await Notification.requestPermission())}>Allow Windows notifications</button>}
    </div>
  );
}
