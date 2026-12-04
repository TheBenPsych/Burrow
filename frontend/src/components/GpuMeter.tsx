import { useState } from "react";
import { SystemInfo, api, fmtGB } from "../api";
import { GpuWatch } from "./GpuWatch";

/** Always-on memory bar in the sidebar: graphics memory (VRAM) and normal memory (RAM), plus a button that unloads
 * everything Burrow is holding so a game or another app gets the whole PC back. */
export function GpuMeter({ sys, refresh }: { sys: SystemInfo | null; refresh?: () => void }) {
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const [watch, setWatch] = useState(false);
  if (!sys) return <div className="gpu">Connecting…</div>;
  const g = sys.gpu;
  const holding = ["ready", "loading", "error"].includes(sys.llm.state) || ["ready", "starting"].includes(sys.image?.state || "");
  const free = async () => {
    setBusy(true); setNote("");
    try {
      const r = await api.freeMemory();
      const gained = Math.max(r.ram_after_mb - r.ram_before_mb, 0);
      setNote(r.freed.length ? `${r.message}${gained > 256 ? ` ${fmtGB(gained)} of RAM back.` : ""}` : r.message);
    } catch (e) { setNote((e as Error).message); }
    finally { setBusy(false); refresh?.(); setTimeout(() => setNote(""), 8000); }
  };
  const ram = sys.ram;
  const ramUsed = ram?.total_mb ? ram.total_mb - ram.available_mb : 0;
  const ramLow = !!ram?.total_mb && ram.available_mb < (sys.ram_floor_mb || 0) * 1.5;
  const using = [sys.llm.state === "ready" || sys.llm.state === "loading" ? `Chat: ${sys.llm.model_name}` : "",
    sys.image?.state === "ready" || sys.image?.state === "starting" ? "Image engine" : ""].filter(Boolean).join(" + ");

  let vram = null;
  if (!g.available) {
    vram = <><div className="row"><span>GPU</span><span className="faint">not detected</span></div>
      <div className="hint" style={{ marginTop: 4 }}>{g.reason}</div></>;
  } else {
    const total = g.total_mb || 1;
    const ours = Math.min(sys.llm.est_mb + (sys.image?.vram_mb || 0), g.used_mb || 0);
    const other = Math.max((g.used_mb || 0) - ours, 0);
    vram = <>
      <div className="row"><span>{g.name?.replace("NVIDIA GeForce ", "")}</span>
        <span>{fmtGB(g.used_mb || 0)} / {fmtGB(total)}</span></div>
      <div className="meter">
        <div className="ours" style={{ width: `${(ours / total) * 100}%` }} />
        <div className="other" style={{ width: `${(other / total) * 100}%` }} />
      </div>
      <div className="legend">
        <span><i className="dot" style={{ background: "var(--accent)" }} />Burrow</span>
        <span><i className="dot" style={{ background: "var(--meter-other)" }} />Other apps</span>
        <span style={{ marginLeft: "auto" }}
          title="The graphics chip's own (core) temperature. The memory chips run hotter, but the driver doesn't share that number.">
          <span className={g.hot ? "warn-text" : ""}>{g.temp_c ? `Core ${g.temp_c}°C` : ""}</span></span>
      </div>
      <button className="btn small ghost" style={{ marginTop: 6 }} onClick={() => setWatch(true)}
        title="Live heat, power and memory graphs, with a warning when the card runs hot">Watch the card</button>
      {watch && <GpuWatch onClose={() => setWatch(false)} />}
    </>;
  }
  return (
    <div className="gpu" title={g.available ? `${g.name}\nUsed ${fmtGB(g.used_mb || 0)} of ${fmtGB(g.total_mb || 0)}${using ? "\nLoaded: " + using : ""}` : ""}>
      {vram}
      {!!ram?.total_mb && <>
        <div className="row" style={{ marginTop: 8 }}><span>RAM</span>
          <span className={ramLow ? "warn-text" : ""}>{fmtGB(ramUsed)} / {fmtGB(ram.total_mb)}</span></div>
        <div className="meter ram"><div className={ramLow ? "low" : "ours"} style={{ width: `${(ramUsed / ram.total_mb) * 100}%` }} /></div>
      </>}
      <button className="btn small ghost free-mem" onClick={free} disabled={busy || !holding}
        title={holding ? "Unload the chat model and the image engine so other apps (like games) get your GPU and RAM back"
          : "Nothing is loaded right now"}>
        {busy ? <><span className="spinner" /> Freeing…</> : "Free memory now"}</button>
      {note && <div className="hint" style={{ marginTop: 4 }}>{note}</div>}
    </div>
  );
}
