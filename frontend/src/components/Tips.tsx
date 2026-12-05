import { useEffect, useState } from "react";

// v0.74.0 shortcut tooltips (Claude style): hovering a button shows a small dark label with its keyboard shortcut,
// after a short pause, instead of the browser's slow plain tooltip.
const KEYS: [RegExp, string][] = [
  [/^new chat/i, "Ctrl Shift O"], [/^search/i, "Ctrl K"], [/sidebar/i, "Ctrl Shift S"], [/^send\b/i, "Enter"],
  [/^stop\b/i, "Esc"], [/shortcuts/i, "Ctrl /"], [/^incognito/i, ""], [/^copy\b/i, ""],
];
type Tip = { text: string; keys: string; x: number; y: number; below: boolean; cite?: boolean };

export function TipHost() {
  const [tip, setTip] = useState<Tip | null>(null);
  useEffect(() => {
    let timer = 0, cur: Element | null = null;
    const hide = () => { window.clearTimeout(timer); cur = null; setTip(null); };
    const over = (e: PointerEvent) => {
      if (e.pointerType === "touch") return;
      const el = (e.target as Element | null)?.closest?.("[title],[data-tip]");
      // v0.76.0 source previews show in every style; the other labels only in Claude style
      if (document.documentElement.dataset.ui !== "claude" && !el?.classList.contains("cite")) { hide(); return; }
      if (el === cur) return;
      hide();
      if (!el || !(el instanceof HTMLElement)) return;
      if (el.hasAttribute("title")) {   // take over the plain tooltip so the browser doesn't show it too
        const t = el.getAttribute("title") || "";
        el.dataset.tip = t; el.removeAttribute("title");
        if (!el.getAttribute("aria-label") && !el.textContent?.trim()) el.setAttribute("aria-label", t);
      }
      const raw = el.dataset.tip || "";
      if (!raw || el.closest(".dd-menu, .tip-off")) return;
      cur = el;
      timer = window.setTimeout(() => {
        if (cur !== el || !el.isConnected) return;
        let text = raw, keys = "";
        const m = raw.match(/^(.*?)\s*\(((?:Ctrl|Alt|Shift|Enter|Esc)[^)]*)\)\s*$/);
        if (m) { text = m[1]; keys = m[2].replace(/\s*\+\s*/g, " "); }
        else for (const [re, k] of KEYS) if (re.test(raw)) { keys = k; break; }
        const r = el.getBoundingClientRect();
        const below = r.top < 60;
        const cite = el.classList.contains("cite");
        if (cite) keys = "";
        setTip({ cite, text, keys, x: Math.min(window.innerWidth - 12, Math.max(12, r.left + r.width / 2)), y: below ? r.bottom + 8 : r.top - 8, below });
      }, el.classList.contains("cite") ? 200 : 420);
    };
    window.addEventListener("pointerover", over);
    window.addEventListener("pointerdown", hide, true);
    window.addEventListener("keydown", hide, true);
    window.addEventListener("scroll", hide, true);
    return () => {
      window.removeEventListener("pointerover", over); window.removeEventListener("pointerdown", hide, true);
      window.removeEventListener("keydown", hide, true); window.removeEventListener("scroll", hide, true); window.clearTimeout(timer);
    };
  }, []);
  if (!tip) return null;
  if (tip.cite) {
    const [title, host] = tip.text.split("\n");
    return <div className="tip-pop tip-cite" role="tooltip" style={{ left: tip.x, top: tip.y, transform: `translate(-50%, ${tip.below ? "0" : "-100%"})` }}>
      <span className="tc-host"><span className="lc-ini">{(host || "?").slice(0, 1).toUpperCase()}</span>{host}</span><b>{title}</b></div>;
  }
  return <div className="tip-pop" role="tooltip" style={{ left: tip.x, top: tip.y, transform: `translate(-50%, ${tip.below ? "0" : "-100%"})`,
    maxWidth: 320, whiteSpace: tip.text.length > 48 ? "normal" : "nowrap" }}>
    {tip.text}{tip.keys && <kbd>{tip.keys}</kbd>}</div>;
}
