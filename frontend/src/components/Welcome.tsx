import { useState } from "react";
import { api } from "../api";
import { Logo } from "./icons";
import { ACCENTS, Look, ThemeId, UiMode, getLook, getTheme, getUiMode, setLook, setTheme, setUiMode } from "../theme";

/** v0.77.0 a Claude-style welcome the first time Burrow opens: your name, what you'll use it for, and light or dark.
 * Three short steps; every one can be skipped. */
const USES = ["Stories and role-play", "Everyday questions", "Pictures", "Writing", "Coding", "Learning", "Work and school", "Music and video"];
export const USES_KEY = "burrow.uses";

export function Welcome({ onDone }: { onDone: () => void }) {
  const [step, setStep] = useState(0);
  const [name, setName] = useState("");
  const [uses, setUses] = useState<string[]>([]);
  const [look, setLk] = useState<Look>(getLook);
  const [accent, setAccent] = useState<ThemeId>(getTheme);
  const [mode, setMode] = useState<UiMode>(getUiMode);
  const finish = async () => {
    try { localStorage.setItem(USES_KEY, JSON.stringify(uses)); } catch { /* private window */ }
    if (name.trim()) {
      try {
        const y = await api.you();
        if (!y.personas.length) await api.saveYou({ personas: [{ id: "", name: name.trim().slice(0, 60), about: "" }] });
      } catch { /* the name can be added in Settings */ }
    }
    onDone();
  };
  const pickMode = (m: UiMode) => { setUiMode(m); setMode(m); };
  const pickLook = (l: Look) => { setLook(l); setLk(l); };
  return (
    <div className="welcome-back" role="dialog" aria-modal="true" aria-label="Welcome to Burrow">
      <div className="welcome-card">
        <div className="wc-logo"><Logo /></div>
        <div className="wc-dots" aria-hidden>{[0, 1, 2].map((i) => <i key={i} className={i === step ? "on" : ""} />)}</div>
        {step === 0 && <>
          <h1>Welcome to Burrow</h1>
          <p className="wc-sub">Your own AI that runs on this PC. Nothing you write leaves it. What should it call you?</p>
          <input type="text" className="wc-input" value={name} autoFocus maxLength={60} placeholder="Your name"
            onChange={(e) => setName(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") setStep(1); }} aria-label="Your name" />
        </>}
        {step === 1 && <>
          <h1>{name.trim() ? `Nice to meet you, ${name.trim()}` : "What will you use it for?"}</h1>
          <p className="wc-sub">Pick any. It only changes the ideas shown under the message box.</p>
          <div className="wc-chips">{USES.map((u) => <button key={u} className={"chip" + (uses.includes(u) ? " on" : "")} aria-pressed={uses.includes(u)}
            onClick={() => setUses((x) => x.includes(u) ? x.filter((y) => y !== u) : [...x, u])}>{u}</button>)}</div>
        </>}
        {step === 2 && <>
          <h1>Pick a look</h1>
          <p className="wc-sub">You can change it any time in Settings, Look and feel.</p>
          <div className="wc-looks">
            {([["dark", "Dark"], ["light", "Light"], ["auto", "Match my computer"]] as [UiMode, string][]).map(([m, n]) =>
              <button key={m} className={"wc-look " + m + (mode === m ? " on" : "")} onClick={() => pickMode(m)}><span className="wl-sw" /><b>{n}</b></button>)}
          </div>
          <div className="wc-looks two">
            <button className={"wc-look" + (look === "solid" ? " on" : "")} onClick={() => pickLook("solid")}><b>Solid</b><small>Clear and simple</small></button>
            <button className={"wc-look" + (look === "glass" ? " on" : "")} onClick={() => pickLook("glass")}><b>Glass</b><small>Soft frosted panels</small></button>
          </div>
          <div className="swatches wc-sw" role="radiogroup" aria-label="Colour">
            {ACCENTS.map((a) => <button key={a.id} role="radio" aria-checked={accent === a.id} title={a.name} aria-label={a.name}
              className={"swatch" + (accent === a.id ? " on" : "")} style={{ background: a.dark }}
              onClick={() => { setTheme(a.id); setAccent(a.id); }} />)}
          </div>
        </>}
        <div className="wc-foot">
          {step > 0 ? <button className="btn ghost" onClick={() => setStep(step - 1)}>Back</button> : <button className="btn ghost" onClick={finish}>Skip</button>}
          {step < 2 ? <button className="btn primary" onClick={() => setStep(step + 1)}>Continue</button>
            : <button className="btn primary" onClick={finish}>Start using Burrow</button>}
        </div>
      </div>
    </div>
  );
}
