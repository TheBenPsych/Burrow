import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { IconSend, Logo } from "./icons";
import { GlyphSvg } from "./glyphs";

/** Shown when a PIN is set and this browser hasn't typed it yet (or pressed Lock). */
export function LockScreen({ onUnlocked }: { onUnlocked: () => void }) {
  const [pin, setPin] = useState("");
  const [remember, setRemember] = useState(true);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => { input.current?.focus(); }, []);
  const go = async (p = pin) => {
    if (p.length < 4) return;
    setBusy(true); setErr("");
    try { await api.unlock(p, remember); onUnlocked(); }
    catch (e) { setErr((e as Error).message); setPin(""); input.current?.focus(); }
    finally { setBusy(false); }
  };
  const press = (d: string) => setPin((p) => (p + d).slice(0, 12));
  return (
    <div className="lock-screen">
      <form className="lock-box" onSubmit={(e) => { e.preventDefault(); go(); }}>
        <div className="lock-logo"><Logo small /></div>
        <h1>Burrow is locked</h1>
        <p className="muted">Type your PIN to open it.</p>
        <input ref={input} className="lock-input" type="password" inputMode="numeric" autoComplete="current-password"
          value={pin} onChange={(e) => setPin(e.target.value.replace(/\D/g, "").slice(0, 12))} aria-label="PIN" disabled={busy} />
        <div className="pin-pad">
          {["1", "2", "3", "4", "5", "6", "7", "8", "9"].map((d) => <button type="button" key={d} onClick={() => press(d)}>{d}</button>)}
          <button type="button" onClick={() => setPin((p) => p.slice(0, -1))} aria-label="Delete"><GlyphSvg name="backspace" /></button>
          <button type="button" onClick={() => press("0")}>0</button>
          <button type="submit" className="go" disabled={busy || pin.length < 4} aria-label="Open"><IconSend /></button>
        </div>
        <label className="toggle" style={{ justifyContent: "center" }}>
          <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
          Remember this device for 30 days</label>
        {err && <div className="notice bad" style={{ marginTop: 10 }}>{err}</div>}
      </form>
    </div>
  );
}
