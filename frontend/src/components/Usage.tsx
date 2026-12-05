import { useEffect, useState } from "react";
import { SystemInfo, fmtBytes, fmtGB, req } from "../api";

type Counts = { sent: number; replies: number; words: number; chats: number; pictures: number };

/** v0.77.0 Usage, like Claude's: how full the graphics card, RAM and drive are right now, and what Burrow did today
 * and this week (counted from your own chats and pictures, on this PC only). */
export function UsageCard({ sys }: { sys: SystemInfo | null }) {
  const [u, setU] = useState<{ today: Counts; week: Counts } | null>(null);
  useEffect(() => {
    const load = () => req<{ today: Counts; week: Counts }>("GET", `/api/usage?offset_min=${-new Date().getTimezoneOffset()}`).then(setU).catch(() => {});
    load();
    const t = setInterval(() => { if (!document.hidden) load(); }, 30000);
    return () => clearInterval(t);
  }, []);
  const g = sys?.gpu;
  const ramUsed = sys ? sys.ram.total_mb - sys.ram.available_mb : 0;
  const diskUsed = sys ? sys.disk.total - sys.disk.free : 0;
  const bars: { name: string; used: number; total: number; text: string; note: string }[] = [];
  if (g?.available && g.total_mb) bars.push({ name: "Graphics card", used: g.used_mb || 0, total: g.total_mb,
    text: `${fmtGB(g.used_mb || 0)} of ${fmtGB(g.total_mb)}`, note: sys?.llm.state === "ready" ? `${sys.llm.model_name} is loaded` : "Nothing loaded" });
  if (sys?.ram.total_mb) bars.push({ name: "RAM", used: ramUsed, total: sys.ram.total_mb, text: `${fmtGB(ramUsed)} of ${fmtGB(sys.ram.total_mb)}`, note: "Shared with everything else on your PC" });
  if (sys?.disk.total) bars.push({ name: "Drive", used: diskUsed, total: sys.disk.total, text: `${fmtBytes(diskUsed)} of ${fmtBytes(sys.disk.total)}`, note: `${fmtBytes(sys.disk.free)} free` });
  const rows: [keyof Counts, string][] = [["sent", "Messages you sent"], ["replies", "Replies"], ["words", "Words written by the AI"], ["chats", "New chats"], ["pictures", "Pictures made"]];
  return (
    <div className="card usage-card">
      <h2>Right now</h2>
      {!sys && <span className="spinner" />}
      {bars.map((b) => {
        const pct = Math.min(100, Math.round((100 * b.used) / Math.max(1, b.total)));
        return <div key={b.name} className="ug-row">
          <div className="ug-top"><b>{b.name}</b><span>{b.text}</span></div>
          <div className={"ug-bar" + (pct > 90 ? " high" : "")} role="progressbar" aria-label={b.name} aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}><i style={{ width: `${pct}%` }} /></div>
          <div className="faint small">{b.note}</div>
        </div>;
      })}
      <h2 style={{ marginTop: 22 }}>What Burrow did</h2>
      <p className="hint" style={{ marginTop: 0 }}>There are no limits: Burrow runs on your PC. These numbers are counted from your own chats and pictures and never leave this PC.</p>
      <table className="ug-table">
        <thead><tr><th /><th>Today</th><th>Last 7 days</th></tr></thead>
        <tbody>{rows.map(([k, label]) => <tr key={k}><td>{label}</td><td>{u ? u.today[k].toLocaleString() : "…"}</td><td>{u ? u.week[k].toLocaleString() : "…"}</td></tr>)}</tbody>
      </table>
    </div>
  );
}
