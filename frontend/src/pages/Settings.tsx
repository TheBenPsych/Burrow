import { useEffect, useState } from "react";
import { Settings, SystemInfo, UpdateInfo, api, fmtBytes } from "../api";

export function SettingsPage({ sys, update, checkUpdate, onUpdate, updateFail }: {
  sys: SystemInfo | null; update: UpdateInfo | null; checkUpdate: () => Promise<UpdateInfo>;
  onUpdate: () => void; updateFail: string;
}) {
  const [checking, setChecking] = useState(false);
  const [s, setS] = useState<Settings | null>(null);
  const [token, setToken] = useState("");
  const [msg, setMsg] = useState("");
  useEffect(() => { api.settings().then(setS); }, []);
  if (!s) return null;
  const save = async (patch: Parameters<typeof api.saveSettings>[0]) => {
    setS(await api.saveSettings(patch)); setMsg("Saved ✓"); setTimeout(() => setMsg(""), 1500);
  };
  const g = s.generation;
  return (
    <>
      <div className="topbar"><h1>Settings</h1><span className="muted">{msg}</span></div>
      <div className="page narrow">
        <div className="stack" style={{ gap: 16 }}>
          <div className="card">
            <h2>Hugging Face token (optional)</h2>
            <p className="hint" style={{ marginTop: 0 }}>Only needed for "gated" models that ask you to log in and accept terms.
              Get one at <a href="https://huggingface.co/settings/tokens" target="_blank" rel="noreferrer">huggingface.co/settings/tokens</a> (choose "Read").</p>
            <div className="row">
              <input type="password" placeholder={s.hf_token_set ? `Saved (${s.hf_token_hint})` : "hf_…"} value={token} onChange={(e) => setToken(e.target.value)} />
              <button className="btn primary" disabled={!token.trim()} onClick={() => { save({ hf_token: token }); setToken(""); }}>Save</button>
              {s.hf_token_set && <button className="btn ghost" onClick={() => save({ hf_token: "" })}>Remove</button>}
            </div>
          </div>
          <div className="card">
            <h2>Chat defaults</h2>
            <div className="row wrap" style={{ gap: 20 }}>
              <label className="field"><span>Default memory (context)</span>
                <select value={s.default_ctx} onChange={(e) => save({ default_ctx: +e.target.value })}>
                  {[4096, 8192, 16384, 32768, 65536].map((c) => <option key={c} value={c}>{c / 1024}k</option>)}
                </select></label>
              <label className="field" style={{ minWidth: 220 }}><span>Creativity: {g.temperature.toFixed(2)}</span>
                <input type="range" min={0} max={2} step={0.05} value={g.temperature}
                  onChange={(e) => setS({ ...s, generation: { ...g, temperature: +e.target.value } })}
                  onMouseUp={() => save({ generation: s.generation })} onKeyUp={() => save({ generation: s.generation })} style={{ width: "100%" }} /></label>
              <label className="field" style={{ width: 180 }}><span>Max reply length</span>
                <input type="number" value={g.max_tokens} onChange={(e) => setS({ ...s, generation: { ...g, max_tokens: +e.target.value } })}
                  onBlur={() => save({ generation: s.generation })} /></label>
            </div>
            <p className="hint" style={{ margin: 0 }}>Each chat can override these in its own Settings panel.</p>
          </div>
          <div className="card">
            <h2>Updates</h2>
            <div className="row wrap">
              <span className="grow muted">
                {update?.available ? `Version ${update.latest} is available (you have ${update.current}).`
                  : update?.latest ? `You're up to date (version ${update.current}).` : `Version ${sys?.version ?? ""}`}
              </span>
              <button className="btn small" disabled={checking} onClick={async () => {
                setChecking(true); try { await checkUpdate(); } catch { /* shown below */ } finally { setChecking(false); }
              }}>{checking ? "Checking…" : "Check now"}</button>
              {update?.available && <button className="btn small primary" onClick={onUpdate}>Update now</button>}
            </div>
            {update?.error && <div className="notice warn" style={{ marginTop: 10 }}>{update.error}</div>}
            {updateFail && <div className="notice bad" style={{ marginTop: 10 }}>The last update didn't work, so Burrow kept the
              version you had. Copy this and send it to Claude:{"\n\n"}{updateFail}</div>}
          </div>
          <div className="card">
            <h2>About</h2>
            <div className="muted">Burrow {sys?.version} · {sys?.gpu.available ? sys.gpu.name : "GPU not detected"} ·
              {sys ? ` ${fmtBytes(sys.disk.free)} free for models` : ""}</div>
            <div className="hint" style={{ marginTop: 6 }}>Burrow always keeps {((sys?.safety_mb ?? 1536) / 1024).toFixed(1)} GB of VRAM free for Windows so your PC stays responsive.</div>
          </div>
        </div>
      </div>
    </>
  );
}
