import { useEffect, useState } from "react";
import { req } from "../api";

type Result = { what: string; seconds?: number; keep?: boolean; why?: string; gain?: number };
type Speed = {
  prefs: { cache: boolean; sage: boolean; compile: boolean; finish_upscale: boolean; quick_draw?: boolean; light_decode?: boolean; sparse_attention?: boolean };
  profiles: Record<string, { cache?: boolean; compile?: boolean; tested_at?: number; results?: Result[] }>;
  engine: { installed: boolean; sage: boolean | null; ck?: boolean | null; quick_ready?: boolean; error: string; extras_ready: boolean | null; compile_ready: boolean | null };
  sparse?: { off?: boolean; kept?: boolean; why?: string };
  install: { state: string; status: string; error: string };
  tune: { state: string; status: string; model: string; results: Result[]; error: string };
};

const NAMES: Record<string, string> = { normal: "Normal", cache: "Step caching", sage: "Faster maths", ck: "Newer faster maths (built in)", compile: "Built for your card" };

/** v0.56.0 faster pictures and clips: three speed-ups, each tested on this PC before it's used. */
export function SpeedCard() {
  const [sp, setSp] = useState<Speed | null>(null);
  const [err, setErr] = useState("");
  const load = () => req<Speed>("GET", "/api/speed").then(setSp).catch((e) => setErr(e.message));
  useEffect(() => { load(); }, []);
  const busy = sp?.install.state === "working" || sp?.tune.state === "working";
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(load, 1500);
    return () => clearInterval(t);
  }, [busy]);
  if (!sp) return err ? <div className="card"><h2>Speed</h2><p className="warn-text">{err}</p></div> : null;
  const set = (k: keyof Speed["prefs"], v: boolean) => req<Speed>("POST", "/api/speed/prefs", { [k]: v }).then(setSp).catch((e) => setErr(e.message));
  const act = (path: string) => { setErr(""); req<Speed>("POST", path, {}).then(setSp).catch((e) => setErr(e.message)); };
  const tested = Object.entries(sp.profiles);
  const res = sp.tune.state === "working" || sp.tune.results.length ? sp.tune.results : (tested[tested.length - 1]?.[1].results || []);
  const base = res.find((r) => r.what === "normal")?.seconds || 0;
  return (
    <div className="card">
      <h2>Speed</h2>
      <p className="hint" style={{ marginTop: 0 }}>Burrow can draw pictures and clips faster. Each speed-up is <b>tested on your PC
        first</b>: it's only kept if it's really faster and the picture still looks the same. Nothing changes until a test passes.</p>
      <label className="toggle"><input type="checkbox" checked={sp.prefs.cache} onChange={(e) => set("cache", e.target.checked)} />
        Step caching: skip work that barely changes between steps</label>
      <label className="toggle"><input type="checkbox" checked={sp.prefs.sage} onChange={(e) => set("sage", e.target.checked)} />
        Faster maths for the picture engine (needs a small add-on)</label>
      <label className="toggle"><input type="checkbox" checked={sp.prefs.compile} onChange={(e) => set("compile", e.target.checked)} />
        Build each picture model for your card (the first picture after loading takes longer)</label>
      <label className="toggle"><input type="checkbox" checked={!!sp.prefs.quick_draw} onChange={(e) => set("quick_draw", e.target.checked)} />
        Quick draw: Illustrious, Pony and other SDXL models draw in 8 steps instead of about 25</label>
      <p className="hint">About 3 times faster per picture. Needs a 394 MB file, fetched when you switch this on
        {sp.prefs.quick_draw && !sp.engine.quick_ready ? " (downloading now: see Downloads)" : ""}. Things to avoid in
        the prompt count for less, and pictures look a little different from the normal way. Steps or a sampler you
        set yourself always win.</p>
      <label className="toggle"><input type="checkbox" checked={sp.prefs.light_decode !== false} onChange={(e) => set("light_decode", e.target.checked)} />
        Light decoder for Fast clips: the last step of a clip takes seconds and far less graphics memory</label>
      <label className="toggle"><input type="checkbox" checked={sp.prefs.sparse_attention !== false} onChange={(e) => set("sparse_attention", e.target.checked)} />
        Spark Attention for big clips: Burrow times a few clips with and without it and keeps the faster way</label>
      {sp.sparse?.why && <p className="hint">{sp.sparse.why}.</p>}
      <label className="toggle"><input type="checkbox" checked={sp.prefs.finish_upscale} onChange={(e) => set("finish_upscale", e.target.checked)} />
        Make new pictures twice the size straight away</label>
      <p className="hint">Done right after the face touch-up, while the picture model is still loaded, so there's no
        waiting for a model swap. Off by default because it takes longer per picture.</p>

      {!sp.engine.installed && <div style={{ marginTop: 10 }}>
        <button className="btn small" disabled={busy} onClick={() => act("/api/speed/install")}>Install speed add-ons (about 300 MB)</button>
        <span className="hint" style={{ marginLeft: 8 }}>Needed for faster maths and building for your card. Then the speed test runs by itself.</span>
      </div>}
      {sp.install.state === "working" && <p className="hint">{sp.install.status}</p>}
      {sp.install.state === "error" && <p className="warn-text">{sp.install.error}</p>}
      {sp.engine.error && <p className="hint">Faster maths is off: {sp.engine.error}</p>}

      <div className="row" style={{ marginTop: 10, gap: 8 }}>
        <button className="btn small" disabled={busy} onClick={() => act("/api/speed/tune")}>
          {sp.tune.state === "working" ? "Testing…" : "Run speed test"}</button>
        {tested.length > 0 && <button className="btn small ghost" disabled={busy} onClick={() => act("/api/speed/forget")}>Back to normal speed</button>}
      </div>
      <p className="hint">The test uses the picture model you used last and takes a few minutes. Your pictures and chats are
        safe; test pictures are thrown away.</p>
      {sp.tune.state === "working" && <p className="hint"><b>{sp.tune.status}</b></p>}
      {sp.tune.state === "error" && <p className="warn-text">{sp.tune.error}</p>}
      {res.length > 0 && <table className="small" style={{ width: "100%", marginTop: 6 }}><tbody>
        {res.map((r) => <tr key={r.what}>
          <td>{NAMES[r.what] || r.what}</td>
          <td>{r.seconds ? `${r.seconds} s` : "–"}{r.what !== "normal" && base && r.seconds ? ` (${Math.round((1 - r.seconds / base) * 100)}% faster)` : ""}</td>
          <td>{r.what === "normal" ? "" : r.keep ? "✓ kept" : `not used: ${r.why || ""}`}</td>
        </tr>)}
      </tbody></table>}
      {tested.length > 0 && <p className="faint small">Tested picture models: {tested.length}. Clips use step caching only when every
        tested model kept it.</p>}
    </div>
  );
}
