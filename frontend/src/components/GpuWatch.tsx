import { useEffect, useState } from "react";
import { Gpu, fmtGB, req } from "../api";
import { Modal } from "./Modal";

type Point = { t: number; temp_c: number; power_w: number; used_mb: number; util_pct: number };
type Watch = { now: Gpu & { power_w?: number; power_limit_w?: number; fan_pct?: number; clock_mhz?: number; hot?: boolean }; hot_c: number; history: Point[] };

/** v0.45.0 graphics card watcher: heat, power, memory and how busy the card is, live, with a warning when it runs hot. */
export function GpuWatch({ onClose }: { onClose: () => void }) {
  const [w, setW] = useState<Watch | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    const load = () => req<Watch>("GET", "/api/gpu/watch").then(setW).catch((e) => setErr(e.message));
    load();
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
  }, []);
  const n = w?.now;
  return (
    <Modal title="Graphics card watcher" onClose={onClose} wide>
      {err && <p className="warn-text">{err}</p>}
      {n && !n.available && <p className="hint">Burrow can't read the graphics card right now: {n.reason}</p>}
      {n?.available && <>
        <p className="hint" style={{ marginTop: 0 }}>{n.name}. Updates every 2 seconds while this is open. The graphs show the last few minutes.</p>
        {n.hot && <div className="card" style={{ padding: 10, borderColor: "var(--warn, #e0a040)", marginBottom: 10 }}>
          <b>It's running hot ({n.temp_c}°C).</b> The card slows itself down to cool off. Check that the fans spin and the case
          has air, or give it a rest: Burrow waits, nothing is lost.</div>}
        <div className="gw-grid">
          <Tile label="Temperature" value={`${n.temp_c ?? 0}°C`} warn={!!n.hot} hint={`Slows down around ${w!.hot_c}°C`} />
          <Tile label="Power" value={n.power_w ? `${Math.round(n.power_w)} W` : "–"} hint={n.power_limit_w ? `of ${Math.round(n.power_limit_w)} W` : ""} />
          <Tile label="Memory (VRAM)" value={fmtGB(n.used_mb || 0)} hint={`of ${fmtGB(n.total_mb || 0)}`} />
          <Tile label="Busy" value={`${n.util_pct ?? 0}%`} hint={n.fan_pct ? `Fans ${n.fan_pct}%` : ""} />
        </div>
        <Graph title="Temperature (°C)" pts={w!.history.map((p) => p.temp_c)} max={Math.max(95, ...w!.history.map((p) => p.temp_c))} line={w!.hot_c} />
        <Graph title="Power (W)" pts={w!.history.map((p) => p.power_w)} max={Math.max(n.power_limit_w || 0, ...w!.history.map((p) => p.power_w), 50)} />
        <Graph title="Memory used (GB)" pts={w!.history.map((p) => p.used_mb / 1024)} max={(n.total_mb || 1) / 1024} />
      </>}
    </Modal>
  );
}

function Tile({ label, value, hint, warn }: { label: string; value: string; hint?: string; warn?: boolean }) {
  return <div className="gw-tile"><span className="hint">{label}</span><strong className={warn ? "warn-text" : ""}>{value}</strong>{hint && <span className="faint small">{hint}</span>}</div>;
}

function Graph({ title, pts, max, line }: { title: string; pts: number[]; max: number; line?: number }) {
  const W = 600, H = 90;
  const y = (v: number) => H - 4 - (Math.min(v, max) / (max || 1)) * (H - 8);
  const step = pts.length > 1 ? W / (pts.length - 1) : W;
  const d = pts.map((v, i) => `${(i * step).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  return (
    <div style={{ marginTop: 12 }}>
      <div className="row" style={{ justifyContent: "space-between" }}><span className="hint">{title}</span>
        <span className="faint small">{pts.length ? `now ${Math.round(pts[pts.length - 1] * 10) / 10}` : ""}</span></div>
      <svg viewBox={`0 0 ${W} ${H}`} className="gw-graph" preserveAspectRatio="none" role="img" aria-label={title}>
        {line !== undefined && <line x1={0} x2={W} y1={y(line)} y2={y(line)} className="gw-hot" />}
        {pts.length > 1 && <polyline points={d} className="gw-line" />}
      </svg>
    </div>
  );
}
