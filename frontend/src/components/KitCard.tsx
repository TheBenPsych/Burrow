import { useState } from "react";
import { fmtGB, req } from "../api";

export type KitStatus = {
  key: string; label: string; about: string; ready: boolean; size_mb: number; missing_mb: number; licence: string;
  downloading: boolean; need_mb: number; min_mb: number; fit: string;
  files: { key: string; label: string; size_mb: number; installed: boolean; download: null | { state: string; downloaded: number; error: string } }[];
};

const fitText = (fit: string) => fit === "fits" ? "Fits your graphics card"
  : fit === "tight" ? "Fits, just (Burrow puts the chat model away while it works)"
  : fit === "too_big" || fit === "slow" ? "Bigger than your card: it still works, but slower" : "";

/** v0.39.0: one optional engine (music, sound effects, talking characters, 3D): what it is, its size, Get it. */
export function KitCard({ kit, installUrl, onChanged, primary }: { kit: KitStatus; installUrl: string; onChanged: () => void; primary?: boolean }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const dl = kit.files.filter((f) => f.download);
  const done = kit.files.filter((f) => f.installed).reduce((a, f) => a + f.size_mb, 0)
    + dl.reduce((a, f) => a + (f.download!.downloaded || 0) / 1048576, 0);
  const failed = dl.find((f) => f.download!.state === "error");
  const get = async () => {
    setBusy(true); setErr("");
    try { await req("POST", installUrl); onChanged(); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <div className="card" style={{ padding: 14 }}>
      <div className="row" style={{ alignItems: "baseline", gap: 8 }}>
        <strong>{kit.label}</strong><span className="grow" />
        {kit.ready && <span className="hint">Installed</span>}
      </div>
      <div className="muted" style={{ margin: "6px 0" }}>{kit.about}</div>
      <div className="hint">{[kit.ready ? "" : `Download: ${fmtGB(kit.missing_mb)}`, `needs about ${fmtGB(kit.min_mb)} of graphics memory`,
        fitText(kit.fit), kit.licence ? `Licence: ${kit.licence}` : ""].filter(Boolean).join(" · ")}</div>
      {!kit.ready && (kit.downloading || dl.length > 0) && (
        <div style={{ marginTop: 8 }}>
          <div className="progress"><div style={{ width: `${Math.min(100, 100 * done / Math.max(1, kit.size_mb))}%` }} /></div>
          <div className="hint">{fmtGB(done)} of about {fmtGB(kit.size_mb)}{failed ? ` · a file stopped: ${failed.download!.error || "try again"}` : ""}.
            You can keep using Burrow while it downloads.</div>
        </div>)}
      {!kit.ready && <div className="row" style={{ marginTop: 8 }}>
        <button className={"btn small" + (primary ? " primary" : "")} disabled={busy || (kit.downloading && !failed)} onClick={get}>
          {busy ? <><span className="spinner" /> Starting…</> : kit.downloading && !failed ? "Downloading…"
            : failed || dl.length ? "Try again" : `Get it (${fmtGB(kit.missing_mb)})`}</button>
      </div>}
      {err && <div className="hint" style={{ color: "var(--bad)" }}>{err}</div>}
    </div>
  );
}
