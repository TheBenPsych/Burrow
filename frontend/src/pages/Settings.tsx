import { useEffect, useState } from "react";
import { InstalledModel, Settings, SystemInfo, UpdateInfo, api, fmtBytes } from "../api";
import { StorageCard } from "../components/StorageCard";
import { CleanupCard } from "../components/CleanupCard";
import { VoiceCard } from "../components/VoiceCard";
import { BackupCard, PhoneCard, PrivacyCard, ProblemCard } from "../components/PrivacyCards";
import { TutorialModal } from "../tutorials";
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
  const [models, setModels] = useState<InstalledModel[]>([]);
  const [tut, setTut] = useState(false);
  useEffect(() => { api.settings().then(setS); api.models().then(setModels).catch(() => {}); }, []);
  if (!s) return null;
  const save = async (patch: Parameters<typeof api.saveSettings>[0]) => {
    setS(await api.saveSettings(patch)); setMsg("Saved"); setTimeout(() => setMsg(""), 1500);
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
              Book-style text for the AI's replies (an old-style book font instead of Lexend)</label>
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
            <h2>Fast model swapping</h2>
            <label className="toggle">
              <input type="checkbox" checked={s.keep_warm} onChange={(e) => save({ keep_warm: e.target.checked })} />
              Keep models warm in RAM for faster swaps (recommended)</label>
            <p className="hint">When chat needs the graphics card, Burrow moves the image model into your computer's RAM instead of
              closing it, and it quietly reads the model you'll probably want next into spare RAM. Swaps then take a few seconds instead of
              loading everything from the drive again. Burrow always leaves {((sys?.ram_floor_mb ?? 3072) / 1024).toFixed(0)} GB of RAM free,
              and lets go of a warm model by itself if RAM gets low, so your PC stays responsive.</p>
            {sys && sys.ram.total_mb > 0 && <div className="muted">
              Burrow can use {(sys.ram.total_mb / 1024).toFixed(1)} GB of RAM ({(sys.ram.available_mb / 1024).toFixed(1)} GB free right now).
              {sys.warm.image_parked && " The image model is warm in RAM."}
              {!sys.warm.image_parked && sys.warm.image_engine_kept && " The image engine is kept running for the next picture."}
              {sys.last_swap && ` Last swap: ${sys.last_swap.to === "chat" ? "to chat" : "to pictures"} in ${sys.last_swap.seconds.toFixed(1)} s.`}
            </div>}
            {sys?.warm.note && <div className={"notice" + (sys.warm.image_engine_kept ? "" : " warn")} style={{ marginTop: 10 }}>{sys.warm.note}</div>}
            {sys && sys.ram.total_mb > 0 && sys.ram.total_mb < 20 * 1024 && <div className="notice" style={{ marginTop: 10 }}>
              <b>Tip: give Burrow more RAM.</b> Windows only lets Docker use half of your PC's memory unless you say otherwise, so
              Burrow often can't keep both models warm. To let it use more:
              <ol style={{ margin: "8px 0 0", paddingLeft: 20 }}>
                <li>Find the whale icon near the clock (bottom right of your screen; click the small ^ arrow if you don't see it).
                  Right-click it and choose <b>Quit Docker Desktop</b>.</li>
                <li>Click this button: <button className="btn small" onClick={() => { navigator.clipboard?.writeText(ramCommand(sys.ram.total_mb)); setMsg("Copied"); setTimeout(() => setMsg(""), 1500); }}>Copy the command</button></li>
                <li>Click the Windows Start button, type <b>PowerShell</b>, and press Enter. A blue or black window opens.</li>
                <li>Right-click inside that window to paste, then press Enter. It says <i>Done</i> when it's finished.
                  (It keeps a backup of your old setting, called .wslconfig.burrow-backup.)</li>
                <li>Double-click <b>Start Burrow.bat</b> as usual. This tip goes away once Burrow can use {ramGb(sys.ram.total_mb)} GB.</li>
              </ol></div>}
          </div>
          <StorageCard />
          <CleanupCard />
          <VoiceCard />
          <BackupCard />
          <PrivacyCard />
          <PhoneCard />
          <ProblemCard />
          <div className="card">
            <h2>Pictures in chat</h2>
            <label className="toggle">
              <input type="checkbox" checked={s.pictures} onChange={(e) => save({ pictures: e.target.checked })} />
              Let the AI draw pictures in new chats (recommended)</label>
            <p className="hint">The AI can draw a scene by itself at big moments, or whenever you ask ("show me…", "draw…").
              Every chat has its own <strong>Pictures</strong> switch under the message box, and every reply has a
              <strong> Draw this</strong> button. Needs an image model (Models → Image models).</p>
            <label className="toggle">
              <input type="checkbox" checked={s.face_fix} onChange={(e) => save({ face_fix: e.target.checked })} />
              Touch up small faces (recommended)</label>
            <p className="hint">When someone is small in a picture, their face comes out blurry or bent. With this on, Burrow
              finds small faces after a picture is drawn and redraws just the face in full detail. It adds a few seconds
              to those pictures and uses the image model that's already loaded. Big, clear faces are left alone. Under a
              chat picture, <strong>See it before</strong> shows the first drawing.
              {s.face_fix && !s.face_finder.ready && <> Burrow downloads a small face finder (about 40 MB) the first time.
                Until then it uses a simpler built-in one that misses some faces.</>}
              {s.face_fix && s.face_finder.error && <> <strong>{s.face_finder.error}</strong></>}</p>
            <label className="toggle">
              <input type="checkbox" checked={s.split_people} onChange={(e) => save({ split_people: e.target.checked })} />
              Give each person their own side of the picture (recommended)</label>
            <p className="hint">With two or three people in one picture, Burrow draws each person in their own part,
              left to right in the order they're named, with only their own look and their own trained look. That stops
              one person's scar, hair or outfit from showing up on the other. Their faces are touched up one by one, each
              as their own person. Works with SDXL models (Illustrious, Pony, NoobAI) and SD 1.5.</p>
            <label className="toggle">
              <input type="checkbox" checked={s.auto_negative} onChange={(e) => save({ auto_negative: e.target.checked })} />
              Fill in "Things to avoid" automatically (recommended)</label>
            <p className="hint">Burrow adds words to avoid based on who's in the picture, on top of anything you type. This stops
              extra strangers and two people melting into one. The words are saved with each picture. {s.auto_negative_about}</p>
            <label className="toggle">
              <input type="checkbox" checked={s.retry_people} onChange={(e) => save({ retry_people: e.target.checked })} />
              Draw again when someone is missing (recommended)</label>
            <p className="hint">After a picture of two or three people, Burrow counts the people it really drew. If someone is
              missing or cut off, it draws again by itself with a new seed (up to two more tries) and keeps the first
              picture with everybody in it. Not used when you set a seed or make several at once.
              {s.pose_reader?.ready ? " The body finder is installed." : s.pose_reader?.error ? ` ${s.pose_reader.error}`
                : " Needs the small body finder (about 335 MB, downloads by itself; until then this is skipped)."}</p>
            <label className="toggle">
              <input type="checkbox" checked={s.fix_people} onChange={(e) => save({ fix_people: e.target.checked })} />
              Fix each person after drawing (recommended)</label>
            <p className="hint">After a picture with two or three people is drawn, Burrow repaints each person on their own, with
              only their look and trained look, the person in front last. This keeps looks from mixing and fixes bodies
              that melted together. Adds about a third more time. Burrow downloads a small body finder (about 335 MB,
              runs on the processor, not the graphics card) the first time, to find each person in the picture.</p>
            <label className="toggle">
              <input type="checkbox" checked={s.chat_pose} onChange={(e) => save({ chat_pose: e.target.checked })} />
              Use the pose guide in chat pictures</label>
            <p className="hint">When a picture of two or three people says hugging, sitting, walking hand in hand, facing each other
              or one behind the other, Burrow holds the bodies in that pose. Needs the pose guide download (about 2.4 GB,
              offered the first time you pick a pose on the Images page). SDXL models only. Off by default.</p>
          </div>
          <div className="card">
            <h2>Artifacts and building</h2>
            <label className="toggle">
              <input type="checkbox" checked={s.artifacts} onChange={(e) => save({ artifacts: e.target.checked })} />
              Let the AI show pages, diagrams and documents in a side panel, and offer choices as buttons (recommended)</label>
            <p className="hint">Ask for a web page, app, mockup, diagram, idea board or long document and it appears live next to the chat.
              Pages run safely shut off from the internet and from the rest of Burrow. Each chat can turn this off in its own settings.{" "}
              <button className="linkish" onClick={() => setTut(true)}>Show me how it works</button></p>
            <label className="toggle">
              <input type="checkbox" checked={s.job_switch} disabled={!s.artifacts} onChange={(e) => save({ job_switch: e.target.checked })} />
              Switch to a better model for building things, and back afterwards</label>
            <div className="row wrap" style={{ gap: 12, marginTop: 8 }}>
              <label className="field" style={{ minWidth: 280 }}><span>Model for building</span>
                <select value={s.builder_model} disabled={!s.artifacts || !s.job_switch} onChange={(e) => save({ builder_model: e.target.value })}>
                  <option value="auto">Automatic: the recommended Coding model{s.builder_auto ? ` (${s.builder_auto.name})` : ""}</option>
                  {models.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
                </select></label>
            </div>
            <p className="hint" style={{ marginBottom: 0 }}>When you ask for a web page, app, diagram or code, Burrow loads this model for the
              reply (you'll see "Switching to…" at the top), then puts your usual model back once the chat moves on. Only one model is
              loaded at a time, and the normal memory checks still protect your PC.
              {s.builder_model === "auto" && !s.builder_auto && <> The recommended Coding model isn't installed yet, so nothing switches.
                Get it from <b>Recommended setups → Coding &amp; tech help</b>.</>}</p>
          </div>
          {tut && <TutorialModal id="artifacts" onClose={() => setTut(false)} />}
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

/** What to give WSL: three quarters of the PC's RAM (Docker gets half by default, so the PC has about twice what we see). */
function ramGb(seenMb: number): number {
  return Math.max(8, Math.round((seenMb * 2 * 0.75) / 1024));
}

/** One PowerShell line that sets memory= in %UserProfile%\.wslconfig (keeping a backup) and restarts WSL. */
function ramCommand(seenMb: number): string {
  const gb = ramGb(seenMb);
  return [
    `$f="$env:USERPROFILE\\.wslconfig"`,
    `if(Test-Path $f){Copy-Item $f "$f.burrow-backup" -Force;$t=Get-Content $f -Raw}else{$t=""}`,
    `if($t -match '(?m)^\\s*memory\\s*='){$t=$t -replace '(?m)^\\s*memory\\s*=.*$','memory=${gb}GB'}` +
      `elseif($t -match '(?m)^\\[wsl2\\]'){$t=$t -replace '(?m)^\\[wsl2\\][ \\t]*\\r?$',"[wsl2]\`r\`nmemory=${gb}GB"}` +
      `else{$t=$t+"\`r\`n[wsl2]\`r\`nmemory=${gb}GB\`r\`n"}`,
    `Set-Content $f $t -Encoding ascii`,
    `wsl --shutdown`,
    `"Done. Burrow can now use up to ${gb} GB of RAM."`,
  ].join("; ");
}
