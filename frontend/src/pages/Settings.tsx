import { useEffect, useState } from "react";
import { Settings, SystemInfo, UpdateInfo, api, fmtBytes } from "../api";
import { THEMES, getBookText, getTheme, setBookText, setTheme } from "../theme";

export function SettingsPage({ sys, update, checkUpdate, onUpdate, updateFail }: {
  sys: SystemInfo | null; update: UpdateInfo | null; checkUpdate: () => Promise<UpdateInfo>;
  onUpdate: () => void; updateFail: string;
}) {
  const [checking, setChecking] = useState(false);
  const [s, setS] = useState<Settings | null>(null);
  const [token, setToken] = useState("");
  const [ckey, setCkey] = useState("");
  const [msg, setMsg] = useState("");
  const [theme, setThemeState] = useState(getTheme);
  const [book, setBook] = useState(getBookText);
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
            <h2>Appearance</h2>
            <p className="hint" style={{ marginTop: 0 }}>Pick a color scheme. It changes right away and is remembered on this computer.</p>
            <div className="themes" role="radiogroup" aria-label="Color scheme">
              {THEMES.map((t) => (
                <button key={t.id} role="radio" aria-checked={theme === t.id} className={"theme-opt" + (theme === t.id ? " on" : "")}
                  onClick={() => { setTheme(t.id); setThemeState(t.id); }}>
                  <span className="sw">{t.swatch.map((c) => <i key={c} style={{ background: c }} />)}</span>
                  <span className="nm">{t.name}</span><span className="bl">{t.blurb}</span>
                </button>
              ))}
            </div>
            <label className="toggle" style={{ marginTop: 14 }}>
              <input type="checkbox" checked={book} onChange={(e) => { setBookText(e.target.checked); setBook(e.target.checked); }} />
              Book-style text for the AI's replies (easier on the eyes for long stories)</label>
          </div>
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
            <h2>Civitai API key (optional)</h2>
            <p className="hint" style={{ marginTop: 0 }}>Many Civitai models need a free account to download. Log in at civitai.com, open{" "}
              <a href="https://civitai.com/user/account" target="_blank" rel="noreferrer">civitai.com/user/account</a>, scroll to
              {" "}<b>API Keys</b>, click <b>Add API key</b>, and paste it here. Burrow only ever sends it to Civitai.</p>
            <div className="row">
              <input type="password" placeholder={s.civitai_token_set ? `Saved (${s.civitai_token_hint})` : "Paste your Civitai key"} value={ckey} onChange={(e) => setCkey(e.target.value)} />
              <button className="btn primary" disabled={!ckey.trim()} onClick={() => { save({ civitai_token: ckey }); setCkey(""); }}>Save</button>
              {s.civitai_token_set && <button className="btn ghost" onClick={() => save({ civitai_token: "" })}>Remove</button>}
            </div>
            <label className="toggle" style={{ marginTop: 12 }}>
              <input type="checkbox" checked={s.civitai_nsfw} onChange={(e) => save({ civitai_nsfw: e.target.checked })} />
              Include adult (NSFW) models in Civitai search</label>
          </div>
          <div className="card">
            <h2>Graphics card sharing</h2>
            <label className="toggle">
              <input type="checkbox" checked={s.auto_swap} onChange={(e) => save({ auto_swap: e.target.checked })} />
              Swap models automatically (recommended)</label>
            <p className="hint" style={{ marginBottom: 0 }}>When a picture needs more room than is free, Burrow puts the chat model away while it
              draws, then brings it back when you chat again. You'll see "Unloading… Loading…" at the top while it swaps. This lets each
              model use the whole graphics card, so you can run bigger, better models. If you turn it off, Burrow refuses instead of swapping.</p>
          </div>
          <div className="card">
            <h2>Long chats</h2>
            <label className="toggle">
              <input type="checkbox" checked={s.auto_compact} onChange={(e) => save({ auto_compact: e.target.checked })} />
              Summarize older messages automatically (recommended)</label>
            <p className="hint" style={{ marginBottom: 0 }}>The AI can only keep so much in its memory at once. When a chat gets close to
              that limit, Burrow asks the loaded model to write a short summary of the oldest messages, and the AI reads that summary instead.
              Your messages all stay on screen. The ring next to the Think button shows how full the memory is; click it to see or edit the summary.
              If you turn this off, the oldest messages are simply left out once the memory is full.</p>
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
