import { useState } from "react";

import { Custom, contrast, customVars, fixContrast, getCustom, setCustom } from "../theme";

/** v0.60.0 theme maker: pick three colours, see it right away, and a contrast check makes sure text stays easy to read. */
export function ThemeMaker({ onSaved }: { onSaved: () => void }) {
  const [c, setC] = useState<Custom>(() => getCustom() || { bg: "#22262b", text: "#eef1f4", accent: "#e6a15c" });
  const v = customVars(c);
  const checks = [
    { what: "Text on the background", fg: "text" as const, ratio: contrast(c.text, c.bg), need: 4.5 },
    { what: "Accent (buttons, links) on the background", fg: "accent" as const, ratio: contrast(c.accent, c.bg), need: 3 },
    { what: "Softer text on the background", fg: null, ratio: contrast(v["--faint"], c.bg), need: 4.5 },
  ];
  const fix = (k: "text" | "accent", need: number) => setC((x) => ({ ...x, [k]: fixContrast(x[k], x.bg, need) }));
  const allOk = checks.every((k) => k.ratio >= k.need);
  const field = (k: keyof Custom, label: string) => (
    <label className="tm-col">{label}<input type="color" value={c[k]} onChange={(e) => setC({ ...c, [k]: e.target.value })} /></label>
  );
  return (
    <div className="theme-maker">
      <div className="tm-row">{field("bg", "Background")}{field("text", "Text")}{field("accent", "Accent")}</div>
      <div className="tm-preview" style={{ background: c.bg, color: c.text, borderColor: v["--line"] }}>
        <div>This is how a reply will look.</div>
        <div style={{ color: v["--faint"], fontSize: 13 }}>Softer text, like hints and times.</div>
        <span className="pv-btn" style={{ background: c.accent, color: v["--accent-ink"] }}>A button</span>
      </div>
      <div className="tm-checks" aria-live="polite">
        {checks.map((k) => (
          <div key={k.what} className="tm-check">
            <span className={k.ratio >= k.need ? "ok" : "bad"}>{k.ratio >= k.need ? "✓" : "✗"}</span>
            <span>{k.what}: {k.ratio} to 1 {k.ratio >= k.need ? "(easy to read)" : `(needs ${k.need})`}</span>
            {k.ratio < k.need && k.fg && <button className="btn small" onClick={() => fix(k.fg!, k.need + 0.3)}>Fix it</button>}
            {k.ratio < k.need && !k.fg && <button className="btn small" onClick={() => fix("text", 7)}>Fix it</button>}
          </div>
        ))}
      </div>
      <button className="btn primary small" onClick={() => { setCustom(c); onSaved(); }}>
        {allOk ? "Use this theme" : "Use it anyway"}</button>
      {!allOk && <span className="hint" style={{ marginLeft: 8 }}>Some text may be hard to read. Fix it picks the closest colour that reads easily.</span>}
    </div>
  );
}
