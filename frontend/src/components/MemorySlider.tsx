// 2026-12-19 (Ben, 2026-12-19): one slider for how much memory Burrow plans with. It fills the graphics card first, then
// adds normal RAM (expert models keep part of themselves there). The file lists and Recommended setups follow it.
import { useEffect, useRef, useState } from "react";
import { MemoryLimit, api, fmtGB } from "../api";

export const MEMORY_EVENT = "burrow:memory-limit";

/** Re-run `load` whenever the slider changes. */
export function useMemoryLimitChange(load: () => void) {
  const ref = useRef(load);
  ref.current = load;
  useEffect(() => {
    const on = () => ref.current();
    window.addEventListener(MEMORY_EVENT, on);
    return () => window.removeEventListener(MEMORY_EVENT, on);
  }, []);
}

export function MemorySlider() {
  const [lim, setLim] = useState<MemoryLimit | null>(null);
  const [value, setValue] = useState(0);
  const [saving, setSaving] = useState(false);
  const timer = useRef<number | undefined>(undefined);

  useEffect(() => { api.memoryLimit().then((l) => { setLim(l); setValue(l.value_mb); }).catch(() => setLim(null)); }, []);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  if (!lim || lim.max_mb <= 0) return null;

  const save = (v: number) => {
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(async () => {
      setSaving(true);
      try {
        const l = await api.setMemoryLimit(v >= lim.max_mb ? 0 : v);
        setLim(l);
        window.dispatchEvent(new Event(MEMORY_EVENT));
      } catch { /* keep the old value */ } finally { setSaving(false); }
    }, 350);
  };
  const change = (v: number) => { setValue(v); save(v); };
  const card = Math.min(value, lim.card_max_mb);
  const ram = Math.max(value - lim.card_max_mb, 0);
  const cardShare = (lim.card_max_mb / lim.max_mb) * 100;
  const step = 512;

  return (
    <div className="mem-slider" title="How much memory Burrow plans models with. It fills your graphics card first, then adds normal RAM.">
      <div className="mem-head">
        <b>Memory for models</b>
        <span className="muted">
          {lim.card_max_mb > 0 ? `${fmtGB(card)} on the graphics card${ram > 0 ? ` + ${fmtGB(ram)} of normal RAM` : ""}`
            : `${fmtGB(ram)} of normal RAM (no graphics card found)`}
          {value >= lim.max_mb ? " (the most that's safe)" : ""}
          {saving ? " · updating…" : ""}
        </span>
        {value < lim.max_mb && <button className="btn small ghost" onClick={() => change(lim.max_mb)}>Use the most</button>}
      </div>
      <div className="mem-track" style={{ ["--card" as string]: `${cardShare}%` }}>
        <input type="range" min={lim.min_mb} max={lim.max_mb} step={step} value={value}
          aria-label="Memory for models" aria-valuetext={`${fmtGB(card)} on the card, ${fmtGB(ram)} in RAM`}
          onChange={(e) => change(Number(e.target.value))} />
      </div>
      <div className="mem-legend">
        {lim.card_max_mb > 0 && <span><i className="mem-dot mem-on-card" /> Graphics card{lim.gpu_name ? ` (${lim.gpu_name})` : ""}: up to {fmtGB(lim.card_max_mb)}</span>}
        <span><i className="mem-dot mem-in-ram" /> Normal RAM: up to {fmtGB(lim.ram_max_mb)} of your {fmtGB(lim.ram_total_mb)}</span>
      </div>
      <div className="muted mem-note">Lower it to keep room for games or other apps; raise it to try bigger models that borrow your
        normal RAM (a little slower). Burrow always keeps a safety margin, so even the top of the slider won't freeze your PC.</div>
    </div>
  );
}
