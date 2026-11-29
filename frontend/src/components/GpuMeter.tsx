import { SystemInfo, fmtGB } from "../api";

export function GpuMeter({ sys }: { sys: SystemInfo | null }) {
  if (!sys) return <div className="gpu">Connecting…</div>;
  const g = sys.gpu;
  if (!g.available) {
    return <div className="gpu"><div className="row"><span>GPU</span><span className="faint">not detected</span></div>
      <div className="hint" style={{ marginTop: 4 }}>{g.reason}</div></div>;
  }
  const total = g.total_mb || 1;
  const ours = Math.min(sys.llm.est_mb + (sys.image?.vram_mb || 0), g.used_mb || 0);
  const other = Math.max((g.used_mb || 0) - ours, 0);
  const using = [sys.llm.state === "ready" || sys.llm.state === "loading" ? `Chat: ${sys.llm.model_name}` : "",
    sys.image?.state === "ready" || sys.image?.state === "starting" ? "Image engine" : ""].filter(Boolean).join(" + ");
  return (
    <div className="gpu" title={`${g.name}\nUsed ${fmtGB(g.used_mb || 0)} of ${fmtGB(total)}${using ? "\nLoaded: " + using : ""}`}>
      <div className="row"><span>{g.name?.replace("NVIDIA GeForce ", "")}</span>
        <span>{fmtGB(g.used_mb || 0)} / {fmtGB(total)}</span></div>
      <div className="meter">
        <div className="ours" style={{ width: `${(ours / total) * 100}%` }} />
        <div className="other" style={{ width: `${(other / total) * 100}%` }} />
      </div>
      <div className="legend">
        <span><i className="dot" style={{ background: "var(--accent)" }} />Burrow</span>
        <span><i className="dot" style={{ background: "var(--meter-other)" }} />Other apps</span>
        <span style={{ marginLeft: "auto" }}>{g.temp_c ? `${g.temp_c}°C` : ""}</span>
      </div>
    </div>
  );
}
