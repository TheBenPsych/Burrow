import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Character, CivitaiModel, Clip, KitJob, LongClipStatus, GalleryImage, ImageModel, SystemInfo, VideoEngine, VideoEngines, VideoJob, VideoLora,
  VideoLoraPick, VideoParams, api, clipUrl, fmtGB, imageUrl, thumbUrl,
} from "../api";
import { IconDownload, IconPlus, IconStar, IconTrash, IconUpload, IconX } from "../components/icons";
import { Modal } from "../components/Modal";
import { Glyph } from "../components/glyphs";
import { ErrorNote } from "../components/CopyForClaude";
import { minutes } from "./Training";

const LIVE = ["queued", "preparing", "drawing", "running"];
const ANIME_RE = /illustrious|noob|janku|pony|anime|animagine/i;

function eta(s?: number | null) {
  if (s == null) return "";
  return ` · ${minutes(s)} left`;
}

function fitText(e: VideoEngine) {
  if (e.fit === "fits") return "Fits your graphics card";
  if (e.fit === "tight") return "Fits, just (Burrow puts the chat model away while it works)";
  if (e.fit === "too_big" || e.fit === "slow") return "Bigger than your card: it still works, but slower";
  return "";
}

/** Sidebar page "Video": animate a picture (or a description) into a short clip. `id` = a picture to start from. */
export function VideoPage({ id, sys, go }: { id: string | null; sys: SystemInfo | null; go: (page: string, id?: string) => void }) {
  const [eng, setEng] = useState<VideoEngines | null>(null);
  const [loras, setLoras] = useState<VideoLora[]>([]);
  const [jobs, setJobs] = useState<VideoJob[]>([]);
  const [clips, setClips] = useState<Clip[]>([]);
  const [err, setErr] = useState("");
  const [showModels, setShowModels] = useState(false);

  const reload = useCallback(() => {
    api.videoEngines().then(setEng).catch((e) => setErr(e.message));
    api.videoLoras().then(setLoras).catch(() => {});
    api.clips().then(setClips).catch(() => {});
  }, []);
  useEffect(() => { reload(); }, [reload]);

  // follow the jobs (and downloads) while anything is happening
  const live = jobs.some((j) => LIVE.includes(j.state));
  const downloading = !!eng?.engines.some((e) => e.downloading);
  useEffect(() => {
    let stop = false;
    const tick = async () => {
      try {
        const js = await api.videoJobs();
        if (stop) return;
        setJobs((old) => {
          if (old.some((o) => LIVE.includes(o.state) && js.find((n) => n.id === o.id && n.state === "done"))) {
            api.clips().then(setClips).catch(() => {});
          }
          return js;
        });
      } catch { /* shown next time */ }
    };
    tick();
    const t = setInterval(() => { tick(); if (downloading) api.videoEngines().then(setEng).catch(() => {}); },
      live || downloading ? 1500 : 6000);
    return () => { stop = true; clearInterval(t); };
  }, [live, downloading]);

  const ready = (eng?.engines || []).filter((e) => e.ready);
  const anyReady = ready.length > 0;

  return (
    <>
      <div className="topbar">
        <h1>Video</h1>
        {anyReady && <button className="btn small ghost" onClick={() => setShowModels(true)}>Video models</button>}
      </div>
      <div className="page narrow">
        <p className="muted" style={{ marginTop: 0 }}>Turn a picture into a short moving clip. Your characters, their trained
          looks and your picture style carry over, because the clip starts from the picture itself. Make it Fast first,
          then press HD on the clips you like.</p>
        {err && <ErrorNote>{err}</ErrorNote>}
        {eng && !anyReady && <EnginePicker eng={eng} onChanged={reload} />}
        {eng && anyReady && <MakeClip key={id || "new"} startId={id} eng={eng} loras={loras} sys={sys} go={go}
          onStarted={(j) => setJobs((x) => [j, ...x])} onLorasChanged={() => api.videoLoras().then(setLoras)} />}
        {anyReady && <LongClip onDone={() => api.clips().then(setClips).catch(() => {})} />}
        {anyReady && <SoundClip onDone={() => api.clips().then(setClips).catch(() => {})} />}
        {jobs.filter((j) => j.state !== "done").map((j) => <JobCard key={j.id} j={j} onClear={() => api.clearVideoJob(j.id).then(() => setJobs((x) => x.filter((y) => y.id !== j.id)))} />)}
        {clips.length > 0 && <>
          <div className="panel-sec" style={{ marginTop: 18 }}>Your clips</div>
          <div className="clip-grid">
            {clips.map((c) => <ClipCard key={c.id} c={c} onChange={reload} go={go}
              onStarted={(j) => setJobs((x) => [j, ...x])} />)}
          </div>
        </>}
        {eng && anyReady && clips.length === 0 && !live && <div className="hint" style={{ marginTop: 18 }}>Your clips show up here.</div>}
      </div>
      {showModels && eng && <Modal title="Video models" onClose={() => setShowModels(false)} wide>
        <EnginePicker eng={eng} onChanged={reload} />
      </Modal>}
    </>
  );
}

/** "Get a video model": what each one is for, its download size, and whether it fits. */
function EnginePicker({ eng, onChanged }: { eng: VideoEngines; onChanged: () => void }) {
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const get = async (key: string) => {
    setBusy(key); setErr("");
    try { await api.installVideo(key); onChanged(); } catch (e: any) { setErr(e.message); }
    setBusy("");
  };
  return (
    <div className="stack">
      {!eng.engines.some((e) => e.ready) && <div className="notice">First, get a video model. It's a one-time download.
        Start with <strong>Wan 2.2 Animate</strong>: it brings your pictures to life and keeps characters looking the same.</div>}
      {err && <ErrorNote>{err}</ErrorNote>}
      {eng.engines.map((e) => {
        const dl = e.files.filter((f) => f.download);
        const done = e.files.filter((f) => f.installed).reduce((a, f) => a + f.size_mb, 0)
          + dl.reduce((a, f) => a + (f.download!.downloaded || 0) / 1048576, 0);
        const failed = dl.find((f) => f.download!.state === "error");
        return (
          <div key={e.key} className="card" style={{ padding: 14 }}>
            <div className="row" style={{ alignItems: "baseline", gap: 8 }}>
              <strong>{e.label}</strong>
              {e.recommended && <span className="lock-badge">Recommended</span>}
              <span className="grow" />
              <span className="hint">{e.short}</span>
            </div>
            <div className="muted" style={{ margin: "6px 0" }}>{e.about}</div>
            <div className="hint">{[e.ready ? "Installed" : `Download: ${fmtGB(e.missing_mb)}`,
              `needs about ${fmtGB(e.need_mb)} of graphics memory`, fitText(e)].filter(Boolean).join(" · ")}</div>
            {!e.ready && (e.downloading || dl.length > 0) && (
              <div style={{ marginTop: 8 }}>
                <div className="progress"><div style={{ width: `${Math.min(100, 100 * done / e.size_mb)}%` }} /></div>
                <div className="hint">{fmtGB(done)} of {fmtGB(e.size_mb)}{failed ? ` · a file stopped: ${failed.download!.error || "try again"}` : ""}.
                  You can keep using Burrow while it downloads (Models shows every download).</div>
              </div>)}
            {!e.ready && (
              <div className="row" style={{ marginTop: 8 }}>
                <button className={"btn small" + (e.recommended ? " primary" : "")} disabled={busy === e.key || (e.downloading && !failed)}
                  onClick={() => get(e.key)}>
                  {busy === e.key ? <><span className="spinner" /> Starting…</> : e.downloading && !failed ? "Downloading…"
                    : failed || dl.length ? "Try again" : `Get it (${fmtGB(e.missing_mb)})`}</button>
              </div>)}
          </div>
        );
      })}
      <div className="hint">All of these are Wan 2.2 (free licence, no built-in content filter), the copies made for ComfyUI.
        Clips are saved on your PC only.</div>
    </div>
  );
}

type Source = "picture" | "words";

function MakeClip({ startId, eng, loras, sys, go, onStarted, onLorasChanged }: {
  startId: string | null; eng: VideoEngines; loras: VideoLora[]; sys: SystemInfo | null;
  go: (page: string, id?: string) => void; onStarted: (j: VideoJob) => void; onLorasChanged: () => void;
}) {
  const ready = eng.engines.filter((e) => e.ready);
  const canPicture = ready.some((e) => e.modes.includes("image"));
  const canWords = ready.some((e) => e.modes.includes("text"));
  const [source, setSource] = useState<Source>(startId || canPicture ? "picture" : "words");
  const [pic, setPic] = useState<GalleryImage | null>(null);
  const [upload, setUpload] = useState<string>("");
  const [picking, setPicking] = useState(false);
  const [motion, setMotion] = useState("");
  const [writing, setWriting] = useState(false);
  const [beforeMotion, setBeforeMotion] = useState<string | null>(null);
  const [seconds, setSeconds] = useState(5);
  const [then, setThen] = useState<string[]>(["", ""]);
  const [quality, setQuality] = useState<"fast" | "hd">("fast");
  const [picks, setPicks] = useState<VideoLoraPick[]>([]);
  const [findLoras, setFindLoras] = useState(false);
  // "From a description": draw a first picture (default), or go straight to video
  const [models, setModels] = useState<ImageModel[]>([]);
  const [chars, setChars] = useState<Character[]>([]);
  const [picModel, setPicModel] = useState("");
  const [picPrompt, setPicPrompt] = useState("");
  const [who, setWho] = useState<string[]>([]);
  const [shape, setShape] = useState<"tall" | "wide" | "square">("tall");
  const [straight, setStraight] = useState(!canPicture);
  // the advanced drawer
  const [anime, setAnime] = useState<"auto" | "on" | "off">("auto");
  const [speedup, setSpeedup] = useState(true);
  const [lively, setLively] = useState(true);
  const [steps, setSteps] = useState("");
  const [seed, setSeed] = useState("");
  const [negative, setNegative] = useState("");
  const [engineKey, setEngineKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (startId) api.gallery(false).then((g) => setPic(g.find((x) => x.id === startId) || null)).catch(() => {});
  }, [startId]);
  useEffect(() => {
    api.imageModels().then((ms) => {
      const mains = ms.filter((m) => (m.kind === "checkpoint" || m.kind === "diffusion_model") && m.supported);
      setModels(mains);
      setPicModel((cur) => cur || localStorage.getItem("burrow.video.picModel") || mains[0]?.id || "");
    }).catch(() => {});
    api.characters().then((cs) => setChars(cs.filter((c) => c.look))).catch(() => {});
  }, []);

  const mode: "image" | "text" = source === "picture" || !straight ? "image" : "text";
  const fitting = ready.filter((e) => e.modes.includes(mode));
  const engine = fitting.find((e) => e.key === engineKey) || fitting.find((e) => e.recommended) || fitting[0];
  const usable = loras.filter((l) => engine && l.engines.includes(engine.key));
  const model = models.find((m) => m.id === picModel);
  const speed = engine ? eng.speeds[`${engine.key}:${quality}`] : undefined;
  const picAnime = !!pic && pic.params?.style === "anime";

  const pickFile = (f: File | undefined) => {
    if (!f) return;
    const r = new FileReader();
    r.onload = async () => {
      try { const res = await api.uploadStart(String(r.result)); setUpload(res.name); setPic(null); } catch (e: any) { setErr(e.message); }
    };
    r.readAsDataURL(f);
  };

  const writeMotion = async () => {  // v0.37.1: the small helper model writes it when there is one (no model swap)
    setWriting(true); setErr("");
    try { const r = await api.motionHelper(motion); setBeforeMotion(motion); setMotion(r.prompt); }
    catch (e: any) { setErr(e.message); } finally { setWriting(false); }
  };

  const make = async () => {
    if (!engine) return;
    setBusy(true); setErr("");
    const p: VideoParams = {
      engine: engine.key, quality, prompt: motion, seconds, then: seconds > 5 ? then.slice(0, seconds === 15 ? 2 : 1) : [], loras: picks.filter((x) => usable.some((u) => u.key === x.key)),
      speedup, lively, steps: steps ? Number(steps) : null, seed: seed ? Number(seed) : -1, negative,
      anime: anime === "auto" ? null : anime === "on",
    };
    if (source === "picture") {
      if (pic) p.image_id = pic.id;
      else if (upload) p.start_image = upload;
    } else if (!straight && model) {
      const pre = (model.presets || []).find((s) => (shape === "tall" ? s.height > s.width : shape === "wide" ? s.width > s.height : s.width === s.height));
      const isAnime = ANIME_RE.test(`${model.name} ${model.meta.base_model || ""}`);
      p.picture = { model_id: model.id, prompt: picPrompt, character_ids: who, style: isAnime ? "anime" : "",
        width: pre?.width, height: pre?.height };
      localStorage.setItem("burrow.video.picModel", model.id);
    } else {
      p.shape = shape;
      p.prompt = [picPrompt, motion].filter(Boolean).join(", ");
    }
    try { onStarted(await api.startVideo(p)); } catch (e: any) { setErr(e.message); }
    setBusy(false);
  };

  const missing = source === "picture" ? !pic && !upload
    : !straight ? !model || (!picPrompt.trim() && who.length === 0) : !picPrompt.trim() && !motion.trim();

  return (
    <div className="card" style={{ padding: 16, marginBottom: 16 }}>
      <div className="row wrap" style={{ gap: 6, marginBottom: 12 }}>
        <button className={"btn small" + (source === "picture" ? " primary" : "")} onClick={() => setSource("picture")}>Animate a picture</button>
        <button className={"btn small" + (source === "words" ? " primary" : "")} onClick={() => setSource("words")}>From a description</button>
      </div>

      {source === "picture" && (
        <div className="field">
          {pic || upload
            ? <div className="row" style={{ gap: 12, alignItems: "flex-start" }}>
                <img src={pic ? thumbUrl(pic.id) : `/api/images/input/${upload}`} alt="" className="clip-start" />
                <div className="stack" style={{ gap: 6 }}>
                  <div className="hint">{pic ? (picAnime ? "Anime picture: the clip keeps the anime look." : "The clip starts from this picture.") : "Your uploaded picture."}</div>
                  <div className="row wrap" style={{ gap: 6 }}>
                    <button className="btn small" onClick={() => setPicking(true)}>Pick another</button>
                    <button className="btn small ghost" onClick={() => { setPic(null); setUpload(""); }}>Remove</button>
                  </div>
                </div>
              </div>
            : <div className="row wrap" style={{ gap: 6 }}>
                <button className="btn primary" onClick={() => setPicking(true)}>Pick a picture</button>
                <button className="btn" onClick={() => fileRef.current?.click()}><IconUpload /> Upload one</button>
                <span className="hint">Tip: every picture in a chat or in Images has an <strong>Animate</strong> button too.</span>
              </div>}
          <input ref={fileRef} type="file" accept="image/png,image/jpeg,image/webp" hidden onChange={(e) => pickFile(e.target.files?.[0])} />
        </div>
      )}

      {source === "words" && (
        <>
          {canPicture && (
            <label className="toggle" style={{ marginBottom: 8 }}>
              <input type="checkbox" checked={!straight} onChange={(e) => setStraight(!e.target.checked)} disabled={!canWords} />
              Draw a first picture, then animate it (keeps characters the same)</label>)}
          {!straight && (
            <>
              <label className="field"><span>Picture model for the first picture</span>
                {models.length
                  ? <select value={picModel} onChange={(e) => setPicModel(e.target.value)}>
                      {models.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select>
                  : <div className="hint">No picture model yet. <a href="#/models/get-image">Get one</a>.</div>}
              </label>
              {chars.length > 0 && <div className="field"><span className="lbl">Characters</span>
                <div className="row wrap" style={{ gap: 6 }}>
                  {chars.map((c) => {
                    const on = who.includes(c.id);
                    return <button key={c.id} className={"btn small" + (on ? " primary" : "")} title={c.look}
                      onClick={() => setWho(on ? who.filter((x) => x !== c.id) : [...who, c.id].slice(-3))}>
                      <Glyph v={c.avatar} label={c.name} /> {c.name}</button>;
                  })}
                </div></div>}
            </>
          )}
          {straight && !canWords && <div className="notice">Making a clip from words alone needs a text-to-video model.
            Open <strong>Video models</strong> (top right) to get one.</div>}
          <label className="field"><span>{straight ? "Describe the clip" : "Describe the first picture"}</span>
            <textarea rows={3} value={picPrompt} onChange={(e) => setPicPrompt(e.target.value)}
              placeholder={straight ? "A neon street at night in the rain, a woman with an umbrella walks towards the camera"
                : "Same words as on the Images page, e.g. 1girl, red scarf, snowy street, night, smile"} /></label>
          <div className="field"><span className="lbl">Shape</span>
            <div className="row wrap" style={{ gap: 6 }}>
              {(["tall", "wide", "square"] as const).map((s) => <button key={s} className={"btn small" + (shape === s ? " primary" : "")}
                onClick={() => setShape(s)}>{s === "tall" ? "Tall (phone)" : s === "wide" ? "Wide" : "Square"}</button>)}
            </div></div>
        </>
      )}

      <label className="field"><span>What should move? (optional)</span>
        <textarea className="tool-box" rows={2} value={motion} onChange={(e) => setMotion(e.target.value)}
          placeholder={`Plain words work best, e.g. "she turns her head and smiles, wind in her hair, the camera slowly moves closer". Empty: ${eng.default_motion}.`} /></label>
      <div className="row wrap" style={{ gap: 6, marginTop: -6, marginBottom: 12 }}>
        <button className="btn small" disabled={writing || motion.trim().length < 2} onClick={writeMotion}
          title="Say what should happen in a few words, then press this: the helper model (or the chat model) writes a motion prompt the video model follows well">
          {writing ? <><span className="spinner" /> Writing…</> : "Turn into a motion prompt"}</button>
        {beforeMotion !== null && <button className="btn small ghost" onClick={() => { setMotion(beforeMotion); setBeforeMotion(null); }}>Undo</button>}
      </div>

      {seconds > 5 && [0, 1].slice(0, seconds === 15 ? 2 : 1).map((i) => (
        <label key={i} className="field"><span>Then, seconds {5 * (i + 1)} to {5 * (i + 2)} (optional)</span>
          <input value={then[i]} maxLength={4000} onChange={(e) => setThen(then.map((t, k) => (k === i ? e.target.value : t)))}
            placeholder="What happens next, e.g. &quot;she turns and walks away&quot;. Empty: the same as above." /></label>
      ))}

      <div className="row wrap" style={{ gap: 16 }}>
        <div className="field"><span className="lbl">Length</span>
          <div className="row" style={{ gap: 6 }}>
            {[2, 3, 5, 10, 15].map((s) => <button key={s} className={"btn small" + (seconds === s ? " primary" : "")} onClick={() => setSeconds(s)}
              title={s > 5 ? `${s / 5} clips of 5 seconds, each starting where the one before ended. Takes about ${s / 5} times as long.` : undefined}>{s} s</button>)}
          </div></div>
        <div className="field"><span className="lbl">Quality</span>
          <div className="row" style={{ gap: 6 }}>
            <button className={"btn small" + (quality === "fast" ? " primary" : "")} onClick={() => setQuality("fast")}
              title="480p. The quickest way to try an idea.">Fast</button>
            <button className={"btn small" + (quality === "hd" ? " primary" : "")} onClick={() => setQuality("hd")}
              title="720p with more steps. Several times slower: best for clips you already like.">HD</button>
          </div></div>
      </div>

      {usable.length > 0 || engine
        ? <div className="field"><span className="lbl">Video LoRAs (moves, styles)</span>
            {usable.map((l) => {
              const on = picks.find((x) => x.key === l.key);
              return (
                <div key={l.key} className="row" style={{ gap: 8, marginBottom: 4 }}>
                  <label className="toggle" style={{ flex: 1 }}>
                    <input type="checkbox" checked={!!on} onChange={(e) => setPicks(e.target.checked
                      ? [...picks, { key: l.key, strength: 1, enabled: true }] : picks.filter((x) => x.key !== l.key))} />
                    {l.name}{l.trained_words.length ? <span className="hint"> · adds "{l.trained_words.slice(0, 3).join(", ")}"</span> : null}</label>
                  {on && <input type="range" min={0.2} max={1.5} step={0.05} value={on.strength} title={`Strength ${on.strength}`}
                    onChange={(e) => setPicks(picks.map((x) => x.key === l.key ? { ...x, strength: Number(e.target.value) } : x))} />}
                  {on && <span className="hint" style={{ width: 34 }}>{on.strength.toFixed(2)}</span>}
                </div>);
            })}
            <button className="btn small ghost" onClick={() => setFindLoras(true)}><IconPlus /> Find video LoRAs</button>
          </div>
        : null}

      <details className="advanced">
        <summary>Advanced</summary>
        <div className="stack" style={{ gap: 10, marginTop: 10 }}>
          {fitting.length > 1 && <label className="field"><span>Video model</span>
            <select value={engine?.key} onChange={(e) => setEngineKey(e.target.value)}>
              {fitting.map((e) => <option key={e.key} value={e.key}>{e.label}</option>)}</select></label>}
          <div className="field"><span className="lbl">Anime look</span>
            <div className="row" style={{ gap: 6 }}>
              {(["auto", "on", "off"] as const).map((a) => <button key={a} className={"btn small" + (anime === a ? " primary" : "")}
                onClick={() => setAnime(a)}>{a === "auto" ? "Same as the picture" : a === "on" ? "Always" : "Never"}</button>)}
            </div>
            <div className="hint">Adds "anime style, 2d animation, cel shading" so the clip doesn't drift towards a real-life look.</div></div>
          {engine && !engine.key.includes("5b") && !engine.baked && <label className="toggle">
            <input type="checkbox" checked={speedup} onChange={(e) => setSpeedup(e.target.checked)} />
            Speed-up LoRAs (4 steps instead of 20; turn off only for the slowest, most careful clips)</label>}
          {engine && !engine.key.includes("5b") && !engine.baked && speedup && <label className="toggle">
            <input type="checkbox" checked={lively} onChange={(e) => setLively(e.target.checked)} />
            Livelier motion (2 extra careful steps first, so movement isn't slow-motion and every action happens; about a minute longer)</label>}
          <label className="field"><span>Steps (empty = automatic)</span>
            <input type="number" min={1} max={60} value={steps} onChange={(e) => setSteps(e.target.value)} placeholder="automatic" /></label>
          <label className="field"><span>Seed (empty = random)</span>
            <input type="number" value={seed} onChange={(e) => setSeed(e.target.value)} placeholder="random" /></label>
          <label className="field"><span>Things to avoid (empty = Burrow's list)</span>
            <textarea rows={2} value={negative} onChange={(e) => setNegative(e.target.value)} placeholder={eng.negative} />
            <span className="hint">With the speed-up LoRAs on, the model ignores this list (that's how they get fast).</span></label>
        </div>
      </details>

      {err && <ErrorNote>{err}</ErrorNote>}
      <div className="row" style={{ alignItems: "center", gap: 10 }}>
        <button className="btn primary" disabled={busy || missing || !engine} onClick={make}>
          {busy ? <><span className="spinner" /> Starting…</> : `Make ${quality === "hd" ? "HD " : ""}clip`}</button>
        <span className="hint">{engine ? `${engine.label}` : "No video model for this yet"}
          {speed ? ` · the last one took ${minutes(speed * seconds / 5)}` : quality === "fast" ? " · about 1 to 3 minutes (the first one also loads the model)" : " · HD takes several times longer"}
          {sys?.llm.state === "ready" ? " · your chat model rests while it works" : ""}</span>
      </div>

      {picking && <PickPicture onClose={() => setPicking(false)} onPick={(g) => { setPic(g); setUpload(""); setPicking(false); }} />}
      {findLoras && engine && <FindLoras engine={engine} onClose={() => { setFindLoras(false); onLorasChanged(); }} go={go} />}
    </div>
  );
}

function PickPicture({ onPick, onClose }: { onPick: (g: GalleryImage) => void; onClose: () => void }) {
  const [g, setG] = useState<GalleryImage[] | null>(null);
  const [fav, setFav] = useState(false);
  useEffect(() => { api.gallery(fav).then(setG).catch(() => setG([])); }, [fav]);
  return (
    <Modal title="Pick a picture to animate" onClose={onClose} wide>
      <div className="row" style={{ gap: 6, marginBottom: 10 }}>
        <button className={"btn small" + (!fav ? " primary" : "")} onClick={() => setFav(false)}>Newest</button>
        <button className={"btn small" + (fav ? " primary" : "")} onClick={() => setFav(true)}><IconStar /> Favorites</button>
      </div>
      {!g ? <span className="spinner" />
        : g.length === 0 ? <div className="hint">No pictures yet. Make one on the Images page or in a chat first.</div>
        : <div className="clip-pick">{g.map((x) => (
            <button key={x.id} className="pic-pick" onClick={() => onPick(x)} title={x.prompt}>
              <img src={thumbUrl(x.id)} alt={x.prompt} loading="lazy" /></button>))}</div>}
    </Modal>
  );
}

function FindLoras({ engine, onClose, go }: { engine: VideoEngine; onClose: () => void; go: (page: string, id?: string) => void }) {
  const [q, setQ] = useState("");
  const [items, setItems] = useState<CivitaiModel[] | null>(null);
  const [err, setErr] = useState("");
  const [started, setStarted] = useState<Record<number, boolean>>({});
  const search = useCallback(async (text: string) => {
    setErr(""); setItems(null);
    try { setItems((await api.searchVideoLoras(text, engine.key)).items); } catch (e: any) { setErr(e.message); setItems([]); }
  }, [engine.key]);
  useEffect(() => { search(""); }, [search]);
  return (
    <Modal title={`Video LoRAs for ${engine.label}`} onClose={onClose} wide>
      <div className="hint" style={{ marginBottom: 8 }}>From Civitai. A video LoRA teaches the model a move, an effect or a style.
        Most come as a pair (a "high" and a "low" file): Burrow downloads both and puts each on the right half.
        Your characters' picture LoRAs don't work in video, and don't need to: the clip starts from their picture.</div>
      <form className="row" style={{ gap: 6, marginBottom: 10 }} onSubmit={(e) => { e.preventDefault(); search(q); }}>
        <input type="text" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search, e.g. dance, hair, camera orbit" style={{ flex: 1 }} />
        <button className="btn small primary">Search</button>
      </form>
      {err && <ErrorNote>{err}</ErrorNote>}
      {!items ? <span className="spinner" /> : items.length === 0 ? <div className="hint">Nothing found.</div> : (
        <div className="stack" style={{ gap: 8 }}>
          {items.map((m) => {
            const v = m.versions[0];
            const have = (v as any).installed || started[v.id];
            return (
              <div key={m.id} className="row card" style={{ padding: 8, gap: 10, alignItems: "center" }}>
                <div className="grow">
                  <strong>{m.name}</strong>
                  <div className="hint">{v.base_model} · {m.downloads.toLocaleString()} downloads{v.trained_words.length ? ` · words: ${v.trained_words.slice(0, 3).join(", ")}` : ""}</div>
                </div>
                <button className="btn small" disabled={!!have} onClick={async () => {
                  try { await api.downloadVideoLora(m.id, v.id); setStarted((s) => ({ ...s, [v.id]: true })); } catch (e: any) { setErr(e.message); }
                }}>{have ? (started[v.id] ? "Downloading…" : "Installed") : <><IconDownload /> Get</>}</button>
              </div>);
          })}
        </div>)}
      <div className="row" style={{ marginTop: 10 }}>
        <span className="grow" />
        <button className="btn small ghost" onClick={() => go("models")}>See downloads</button>
        <button className="btn small primary" onClick={onClose}>Done</button>
      </div>
    </Modal>
  );
}

function JobCard({ j, onClear }: { j: VideoJob; onClear: () => void }) {
  const liveNow = LIVE.includes(j.state);
  const pct = j.total_steps ? Math.round(100 * j.step / j.total_steps) : 0;
  return (
    <div className="card row" style={{ padding: 12, gap: 12, alignItems: "center", marginBottom: 10 }}>
      {j.has_preview
        ? <img className="clip-start" src={`/api/video/jobs/${j.id}/preview?n=${j.preview_n ?? 0}`} alt="" />
        : j.image_id ? <img className="clip-start" src={thumbUrl(j.image_id)} alt="" /> : null}
      <div className="grow stack" style={{ gap: 4 }}>
        <div>{liveNow && <span className="spinner" />} {j.state === "error" ? "Didn't work" : j.state === "cancelled" ? "Cancelled" : j.status}
          <span className="hint">{liveNow ? eta(j.eta_s) : ""} · {j.params.quality === "hd" ? "HD" : "Fast"} · {j.params.seconds} s</span></div>
        {j.state === "running" && j.total_steps > 0 && <div className="progress"><div style={{ width: `${pct}%` }} /></div>}
        {j.error && <ErrorNote>{j.error}</ErrorNote>}
      </div>
      {liveNow
        ? <button className="btn small" onClick={() => api.cancelVideo(j.id)}>Cancel</button>
        : <button className="icon-btn" title="Hide" onClick={onClear}><IconX /></button>}
    </div>
  );
}

function ClipCard({ c, onChange, onStarted, go }: { c: Clip; onChange: () => void; onStarted: (j: VideoJob) => void;
  go: (page: string, id?: string) => void }) {
  const [sure, setSure] = useState(false);
  const [err, setErr] = useState("");
  const [more, setMore] = useState<string | null>(null);
  const hd = c.params.quality === "hd";
  const keepGoing = () => api.startVideo({ engine: c.params.engine, quality: hd ? "hd" : "fast", prompt: more || "", seconds: 5,
    extend_of: c.id, loras: c.params.loras || [], anime: c.params.anime ?? null })
    .then((j) => { setMore(null); onStarted(j); }).catch((e) => setErr(e.message));
  const poster = useMemo(() => (c.image_id ? imageUrl(c.image_id) : undefined), [c.image_id]);
  return (
    <div className="clip-card">
      <video src={clipUrl(c.id)} poster={poster} controls loop muted playsInline preload="metadata"
        style={{ aspectRatio: `${c.width} / ${c.height}` }} />
      <div className="row wrap" style={{ gap: 4, marginTop: 6 }}>
        <span className="hint">{hd ? "HD" : "Fast"} · {c.seconds} s · {c.width}×{c.height}
          {c.params.took_s ? ` · took ${minutes(c.params.took_s)}` : ""}</span>
        <span className="grow" />
        <button className="icon-btn" title={c.favorite ? "Favorite" : "Add to favorites"}
          onClick={() => api.favoriteClip(c.id, !c.favorite).then(onChange)}><IconStar className={"ico" + (c.favorite ? " filled" : "")} /></button>
        <a className="icon-btn" title="Save to PC" href={`${clipUrl(c.id)}?download=true`}><IconDownload /></a>
        {sure
          ? <button className="btn small danger" onClick={() => api.deleteClip(c.id).then(onChange)}>Really delete</button>
          : <button className="icon-btn" title="Delete" onClick={() => setSure(true)}><IconTrash /></button>}
      </div>
      <div className="row wrap" style={{ gap: 4, marginTop: 4 }}>
        {!hd && <button className="btn small primary" title="The same clip again at 720p with more steps (same picture, words and seed)"
          onClick={() => api.clipHd(c.id).then(onStarted).catch((e) => setErr(e.message))}>Make HD</button>}
        {c.image_id && <button className="btn small" title="Animate the same picture again with other words"
          onClick={() => go("video", c.image_id)}>Again</button>}
        {c.seconds < 60 && <button className="btn small" title="Add 5 more seconds, starting from this clip's last frame"
          onClick={() => setMore(more === null ? "" : null)}>Keep going</button>}
      </div>
      {more !== null && <div className="row" style={{ gap: 4, marginTop: 4 }}>
        <input className="grow" autoFocus value={more} maxLength={4000} onChange={(e) => setMore(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && keepGoing()} placeholder="What happens next? (optional)" />
        <button className="btn small primary" onClick={keepGoing}>Go</button>
      </div>}
      {c.params.user_prompt && <div className="hint" style={{ marginTop: 4 }}>{c.params.user_prompt}</div>}
      {c.params.check && <div className="hint" style={{ marginTop: 4 }}>
        {c.params.check.ok ? "✓ Checked: moves, and has what you asked for" : `Check: ${(c.params.check.notes || []).join(" ")}`}
        {(c.params.check.faces || []).map((f: { name: string; score: number }) => ` · ${f.name} ${f.score}% match`).join("")}
        {c.params.check.redone ? " · made twice, the better one kept" : ""}</div>}
      {err && <ErrorNote>{err}</ErrorNote>}
    </div>
  );
}


/** v0.99.0: one long clip (5 to 20 s) from one picture with FastPAN2. A 2-second test clip comes first, once. */
function LongClip({ onDone }: { onDone: () => void }) {
  const [st, setSt] = useState<LongClipStatus | null>(null);
  const [open, setOpen] = useState(false);
  const [pic, setPic] = useState<GalleryImage | null>(null);
  const [picking, setPicking] = useState(false);
  const [text, setText] = useState("");
  const [secs, setSecs] = useState(10);
  const [job, setJob] = useState<KitJob | null>(null);
  const [err, setErr] = useState("");
  const load = () => api.longClip().then(setSt).catch((e) => setErr((e as Error).message));
  useEffect(() => { if (open && !st) load(); }, [open]);
  useEffect(() => {
    if (!st?.downloading) return;
    const t = window.setTimeout(load, 4000);
    return () => window.clearTimeout(t);
  }, [st]);
  const live = !!job && ["queued", "preparing", "running"].includes(job.state);
  useEffect(() => {
    if (!live) return;
    const t = window.setInterval(async () => {
      const js = await api.longClipJobs().catch(() => [] as KitJob[]);
      const j = js.find((x) => x.id === job!.id);
      if (!j) return;
      setJob(j);
      if (j.state === "done") { onDone(); load(); }
      if (j.state === "error") { setErr(j.error); load(); }
    }, 1500);
    return () => window.clearInterval(t);
  }, [live]);
  const max = st?.safety?.max_seconds || 20;
  const gb = (mb: number) => `${(mb / 1024).toFixed(mb >= 10240 ? 0 : 1)} GB`;
  if (!open) return <button className="btn ghost" style={{ marginTop: 14 }} onClick={() => setOpen(true)}>Long clip from one picture (up to 20 seconds)…</button>;
  return (
    <div className="card" style={{ marginTop: 14 }}>
      <div className="row"><h2 style={{ margin: 0 }}>Long clip from one picture</h2><span className="grow" />
        <button className="btn ghost small" onClick={() => setOpen(false)}><IconX /></button></div>
      <p className="hint">FastPAN2 plays a scene forward from your picture for up to 20 seconds in one go, instead of
        joining 5-second clips. Burrow writes the full scene description with your chat model.</p>
      {!st ? <span className="spinner" /> : !st.ready ? <>
        <p>It's a one-time download of about <b>{gb(st.missing_mb)}</b>. {st.licence}</p>
        <p className="hint">Its makers haven't said how much graphics memory it needs, so the first time Burrow makes a
          2-second test clip and watches your PC's memory. If it gets too tight, Burrow stops and keeps your 5-second clips.</p>
        {st.downloading ? <div className="row muted"><span className="spinner" /> Downloading… You can leave this page; it keeps going.</div>
          : <button className="btn primary" onClick={() => api.installLongClip().then(setSt).catch((e) => setErr((e as Error).message))}>Get it ({gb(st.missing_mb)})</button>}
      </> : st.safety?.ok === false ? <p className="hint">The test clip showed long clips aren't safe on this PC (only
        {" "}{gb(st.safety.ram_low_mb || 0)} of RAM was left free). Burrow keeps using the 5-second clips.</p> : <>
        <div className="row" style={{ gap: 10 }}>
          {pic ? <img src={thumbUrl(pic.id)} alt="" style={{ width: 96, borderRadius: 8 }} /> : null}
          <button className="btn" onClick={() => setPicking(true)} disabled={live}>{pic ? "Another picture" : "Pick a picture"}</button>
        </div>
        <label className="field"><span>What happens?</span>
          <textarea rows={2} value={text} onChange={(e) => setText(e.target.value)} disabled={live} maxLength={2000}
            placeholder="e.g. she walks to the window, then turns and smiles" /></label>
        <label className="field"><span>Length: {Math.min(secs, max)} seconds</span>
          <input type="range" min={3} max={max} value={Math.min(secs, max)} onChange={(e) => setSecs(Number(e.target.value))} disabled={live} /></label>
        {!st.safety?.ok && <p className="hint">The first time, a 2-second test clip runs first to check your PC's memory.</p>}
        {live ? <div><div className="hint">{job!.status}</div>
          <div className="progress" style={{ marginTop: 6 }}><div style={{ width: `${job!.steps ? (job!.step / job!.steps) * 100 : 3}%` }} /></div>
          <button className="btn small" style={{ marginTop: 6 }} onClick={() => api.cancelLongClip(job!.id)}>Stop</button></div>
          : <button className="btn primary" disabled={!pic || !text.trim()} onClick={() => { setErr("");
            api.startLongClip({ image_id: pic!.id, prompt: text.trim(), seconds: Math.min(secs, max) }).then(setJob).catch((e) => setErr((e as Error).message)); }}>Make it</button>}
      </>}
      {err && <ErrorNote>{err}</ErrorNote>}
      {picking && <PickPicture onPick={(g) => { setPic(g); setPicking(false); }} onClose={() => setPicking(false)} />}
    </div>
  );
}

/** v1.2.1 (batch 27, 7) clips with sound and connected shots (LTX-2.5). */
function SoundClip({ onDone }: { onDone: () => void }) {
  const [st, setSt] = useState<LongClipStatus | null>(null);
  const [open, setOpen] = useState(false);
  const [pic, setPic] = useState<GalleryImage | null>(null);
  const [picking, setPicking] = useState(false);
  const [text, setText] = useState("");
  const [shots, setShots] = useState("");
  const [job, setJob] = useState<KitJob | null>(null);
  const [err, setErr] = useState("");
  const load = () => api.soundClip().then(setSt).catch((e) => setErr((e as Error).message));
  useEffect(() => { if (open && !st) load(); }, [open]);
  useEffect(() => {
    if (!st?.downloading) return;
    const t = window.setTimeout(load, 4000);
    return () => window.clearTimeout(t);
  }, [st]);
  const live = !!job && ["queued", "preparing", "running"].includes(job.state);
  useEffect(() => {
    if (!live) return;
    const t = window.setInterval(async () => {
      const js = await api.soundClipJobs().catch(() => [] as KitJob[]);
      const j = js.find((x) => x.id === job!.id);
      if (!j) return;
      setJob(j);
      if (j.state === "done") { onDone(); load(); }
      if (j.state === "error") { setErr(j.error); load(); }
    }, 1500);
    return () => window.clearInterval(t);
  }, [live]);
  const gb = (mb: number) => `${(mb / 1024).toFixed(mb >= 10240 ? 0 : 1)} GB`;
  if (!open) return <button className="btn ghost" style={{ marginTop: 14 }} onClick={() => setOpen(true)}>Clip with sound and connected shots…</button>;
  const shotList = shots.split("\n").map((x) => x.trim()).filter(Boolean).slice(0, 4);
  return (
    <div className="card" style={{ marginTop: 14 }}>
      <div className="row"><h2 style={{ margin: 0 }}>Clip with sound</h2><span className="grow" />
        <button className="btn ghost small" onClick={() => setOpen(false)}><IconX /></button></div>
      <p className="hint">LTX-2.5 makes your picture move with matching sound (voices, footsteps, rain), and can join up to
        four shots into one scene. Wan stays your usual clip maker.</p>
      {!st ? <span className="spinner" /> : !st.ready ? <>
        <p>It's a one-time download of about <b>{gb(st.missing_mb)}</b>. {st.licence}</p>
        <p className="hint">The model is bigger than most graphics cards, so part of it waits in RAM. The first time, Burrow
          makes a short test clip and watches your PC's memory. If it gets too tight, Burrow stops and keeps using Wan.</p>
        {st.downloading ? <div className="row muted"><span className="spinner" /> Downloading… You can leave this page; it keeps going.</div>
          : <button className="btn primary" onClick={() => api.installSoundClip().then(setSt).catch((e) => setErr((e as Error).message))}>Get it ({gb(st.missing_mb)})</button>}
      </> : st.safety?.ok === false ? <p className="hint">The test clip showed LTX-2.5 isn't safe on this PC (only
        {" "}{gb(st.safety.ram_low_mb || 0)} of RAM was left free). Burrow keeps using Wan clips.</p> : <>
        <div className="row" style={{ gap: 10 }}>
          {pic ? <img src={thumbUrl(pic.id)} alt="" style={{ width: 96, borderRadius: 8 }} /> : null}
          <button className="btn" onClick={() => setPicking(true)} disabled={live}>{pic ? "Another picture" : "Pick a picture"}</button>
        </div>
        <label className="field"><span>What happens, and what can be heard?</span>
          <textarea rows={2} value={text} onChange={(e) => setText(e.target.value)} disabled={live} maxLength={2000}
            placeholder="e.g. she laughs and says &quot;Told you so!&quot;, rain on the window" /></label>
        <label className="field"><span>Shots (optional, one per line, up to 4)</span>
          <textarea rows={3} value={shots} onChange={(e) => setShots(e.target.value)} disabled={live}
            placeholder={"close-up of her face\nwide shot of the street"} /></label>
        {!st.safety?.ok && <p className="hint">The first time, a short test clip runs first to check your PC's memory.</p>}
        {live ? <div><div className="hint">{job!.status}</div>
          <div className="progress" style={{ marginTop: 6 }}><div style={{ width: `${job!.steps ? (job!.step / job!.steps) * 100 : 3}%` }} /></div>
          <button className="btn small" style={{ marginTop: 6 }} onClick={() => api.cancelSoundClip(job!.id)}>Stop</button></div>
          : <button className="btn primary" disabled={!pic || !text.trim()} onClick={() => { setErr("");
            api.startSoundClip({ image_id: pic!.id, prompt: text.trim(), shots: shotList }).then(setJob).catch((e) => setErr((e as Error).message)); }}>Make it</button>}
      </>}
      {err && <ErrorNote>{err}</ErrorNote>}
      {picking && <PickPicture onPick={(g) => { setPic(g); setPicking(false); }} onClose={() => setPicking(false)} />}
    </div>
  );
}
