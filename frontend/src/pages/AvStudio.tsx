import { ReactNode, useEffect, useState } from "react";

import { api, Clip, thumbUrl } from "../api";
import { AvFile, AvItem, AvJob, AvSettings, avApi, EditClip, fileUrl, followJob, uploadAv } from "../avstudio";
import { ErrorNote } from "../components/CopyForClaude";
import { Picker } from "./Studio";

type Go = (page: string, id?: string) => void;
type Tab = "edit" | "background" | "subtitles" | "dub" | "clean" | "voice" | "split" | "sheet" | "smooth" | "motion" | "gif";
const TABS: [Tab, string, string][] = [
  ["edit", "Video studio", "Put clips together, trim, speed, shape for phones, a title and music."],
  ["background", "Remove background", "The person on their own: see-through, green screen, blurred, a colour or a picture behind."],
  ["subtitles", "Subtitles", "The speech written out with times (.srt and .vtt), translated if you like, or burned into the video."],
  ["dub", "Dub", "The speech translated by your chat model and read aloud in the new language over the video."],
  ["clean", "Clean audio", "Less hiss and hum, and an even volume."],
  ["voice", "Voice changer", "Deeper, higher, robot, radio, echo, cave and more."],
  ["split", "Split a song", "Vocals, drums, bass and the rest as separate files, plus a karaoke version."],
  ["sheet", "Song to sheet music", "The notes as MusicXML (opens in MuseScore, free) and MIDI."],
  ["smooth", "Smoother and sharper", "Twice the frames for smoother motion, and twice the size."],
  ["motion", "Motion from a video", "Your character copies the movement in a phone video (uses the graphics card, with the usual fit checks)."],
  ["gif", "GIFs and memes", "A GIF from any clip, or a meme from any picture."],
];
const err = (e: unknown) => (e as Error).message || "Something went wrong.";
const KIND: Record<string, string> = { video: "Video", subtitles: "Subtitles", dub: "Dub", audio: "Sound", stems: "Song parts", sheet: "Sheet music", gif: "GIF" };

/** v0.68.0 Video & audio page. Everything but "Motion from a video" runs on the processor. */
export function AvPage({ id, go }: { id: string | null; go: Go }) {
  const [tab, setTab] = useState<Tab>(() => (TABS.some(([k]) => k === id) ? id as Tab : "edit"));
  const [items, setItems] = useState<AvItem[]>([]);
  const [job, setJob] = useState<AvJob | null>(null);
  const [error, setError] = useState("");
  const [settings, setSettings] = useState<AvSettings | null>(null);
  const load = () => avApi.items().then(setItems).catch(() => {});
  useEffect(() => { load(); avApi.settings().then(setSettings).catch(() => {}); }, []);

  const run = async (what: string, body: unknown) => {
    setError("");
    try {
      const j = await avApi.start(what, body);
      setJob(j);
      const end = await followJob(j.id, setJob);
      if (end?.state === "error") setError(end.error);
      if (end?.state === "done" && end.result?.video_job) go("video");
      load();
    } catch (e) { setError(err(e)); }
  };
  const busy = job?.state === "running";
  const info = TABS.find(([k]) => k === tab)!;
  return <div className="page calm-page"><div className="calm-inner wide">
    <div className="calm-head"><h1>Video & audio</h1></div>
    <p className="calm-lead">Edit videos and sound on your own PC. Most tools run on the processor, so the graphics card stays free
      for pictures and chat. Your files are never changed: every result is a new file below.</p>
    <div className="tabs" style={{ flexWrap: "wrap" }}>
      {TABS.map(([k, l]) => <button key={k} className={tab === k ? "on" : ""} onClick={() => { setTab(k); window.location.hash = `#/av/${k}`; }}>{l}</button>)}
    </div>
    <p className="muted small">{info[2]}</p>
    {tab === "edit" && <EditTab run={run} busy={busy} />}
    {tab === "background" && <OneFile run={run} busy={busy} what="background" video extra={(b, set) => <label className="small">Behind the person{" "}
      <select value={String(b.background || "transparent")} onChange={(e) => set({ ...b, background: e.target.value })}>
        <option value="transparent">see-through (WebM)</option><option value="green">green screen</option><option value="blur">blurred</option>
        <option value="#ffffff">white</option><option value="#000000">black</option></select></label>} />}
    {tab === "subtitles" && <OneFile run={run} busy={busy} what="subtitles" extra={(b, set) => <>
      <label className="small">Translate to (optional) <input value={String(b.translate_to || "")} placeholder="e.g. Spanish" onChange={(e) => set({ ...b, translate_to: e.target.value })} /></label>
      <label className="row small" style={{ gap: 6 }}><input type="checkbox" checked={!!b.burn} onChange={(e) => set({ ...b, burn: e.target.checked })} />Write them onto the video too</label></>} />}
    {tab === "dub" && <OneFile run={run} busy={busy} what="dub" init={{ language: "Spanish" }} extra={(b, set) => <>
      <label className="small">New language <select value={String(b.language)} onChange={(e) => set({ ...b, language: e.target.value })}>
        {(settings?.dub_languages || ["Spanish"]).map((l) => <option key={l}>{l}</option>)}</select></label>
      <label className="slider-row small"><span>Original sound underneath</span><input type="range" min={0} max={0.6} step={0.05}
        value={Number(b.keep_original ?? 0.15)} onChange={(e) => set({ ...b, keep_original: Number(e.target.value) })} /></label></>} />}
    {tab === "clean" && <OneFile run={run} busy={busy} what="clean" init={{ hiss: 0.7, hum: "", even: true }} extra={(b, set) => <>
      <label className="slider-row small"><span>Hiss removal</span><input type="range" min={0} max={1} step={0.05} value={Number(b.hiss)} onChange={(e) => set({ ...b, hiss: Number(e.target.value) })} /></label>
      <label className="small">Mains hum <select value={String(b.hum)} onChange={(e) => set({ ...b, hum: e.target.value })}>
        <option value="">leave</option><option value="50">remove (Europe, 50 Hz)</option><option value="60">remove (US, 60 Hz)</option></select></label>
      <label className="row small" style={{ gap: 6 }}><input type="checkbox" checked={!!b.even} onChange={(e) => set({ ...b, even: e.target.checked })} />Even out the volume</label></>} />}
    {tab === "voice" && <OneFile run={run} busy={busy} what="voice" init={{ effect: "deeper", amount: 1 }} extra={(b, set) => <>
      <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>{Object.entries(settings?.voices || {}).map(([k, l]) =>
        <button key={k} className={"btn small" + (b.effect === k ? " primary" : "")} onClick={() => set({ ...b, effect: k })}>{l}</button>)}</div>
      <label className="slider-row small"><span>How strong</span><input type="range" min={0.2} max={2} step={0.1} value={Number(b.amount)} onChange={(e) => set({ ...b, amount: Number(e.target.value) })} /></label></>} />}
    {tab === "split" && <OneFile run={run} busy={busy} what="split" note="Takes a few minutes for a song (on the processor). The first time downloads the splitter (about 330 MB)." />}
    {tab === "sheet" && <OneFile run={run} busy={busy} what="sheet" init={{ title: "My tune" }} note="Works best on one instrument or one voice. For a full song, split it first and use the vocals or the other part."
      extra={(b, set) => <label className="small">Title <input value={String(b.title)} onChange={(e) => set({ ...b, title: e.target.value })} /></label>} />}
    {tab === "smooth" && <OneFile run={run} busy={busy} what="smooth" video init={{ smoother: true, sharper: true }} extra={(b, set) => <>
      <label className="row small" style={{ gap: 6 }}><input type="checkbox" checked={!!b.smoother} onChange={(e) => set({ ...b, smoother: e.target.checked })} />Smoother (twice the frames)</label>
      <label className="row small" style={{ gap: 6 }}><input type="checkbox" checked={!!b.sharper} onChange={(e) => set({ ...b, sharper: e.target.checked })} />Sharper (twice the size, for clips up to 1280 wide)</label></>} />}
    {tab === "motion" && <MotionTab run={run} busy={busy} />}
    {tab === "gif" && <GifTab run={run} busy={busy} />}

    {job && <div className="card av-job">
      <div className="row" style={{ justifyContent: "space-between", gap: 8 }}>
        <strong>{job.label}</strong>
        {busy && <button className="btn small ghost" onClick={() => avApi.cancel(job.id)}>Stop</button>}
      </div>
      <div className="muted small">{job.state === "done" ? (job.result?.video_job ? "Movement ready: the clip is being made on the Video page." : "Done. It's at the top of the list below.") : job.status}</div>
      {busy && <div className="bar"><div style={{ width: `${Math.round(job.progress * 100)}%` }} /></div>}
    </div>}
    {error && <ErrorNote>{error}</ErrorNote>}

    {settings && <label className="row small card" style={{ gap: 8 }}>
      <input type="checkbox" checked={settings.clip_sound} onChange={(e) => avApi.setSettings({ clip_sound: e.target.checked }).then(setSettings)} />
      <span><strong>Clips with sound.</strong> After each new clip on the Video page, Burrow makes a matching sound (needs the sound effects
        model from Music & sounds; it loads after the video model, one at a time). Turn off to keep clips silent.</span></label>}

    <h2>Your results</h2>
    {!items.length && <p className="muted">Nothing yet.</p>}
    <div className="av-results">{items.map((it) => <Result key={it.id} it={it} onDelete={() => avApi.remove(it.id).then(load)} />)}</div>
  </div></div>;
}

function Result({ it, onDelete }: { it: AvItem; onDelete: () => void }) {
  const main = it.files[0];
  const ext = main.split(".").pop() || "";
  return <div className="card av-result">
    <div className="row" style={{ justifyContent: "space-between", gap: 8 }}>
      <span><span className="chip small">{KIND[it.kind] || it.kind}</span> <strong>{it.label}</strong></span>
      <button className="btn ghost small" onClick={onDelete}>Delete</button>
    </div>
    {["mp4", "webm"].includes(ext) && <video src={fileUrl(main)} controls preload="metadata" />}
    {ext === "gif" && <img src={fileUrl(main)} alt="" />}
    {it.kind !== "stems" && ext === "wav" && <audio src={fileUrl(main)} controls preload="none" />}
    {it.kind === "stems" && it.files.map((f) => <div key={f} className="row small" style={{ gap: 8 }}>
      <span style={{ minWidth: 70 }}>{f.split("-").pop()?.replace(".wav", "")}</span><audio src={fileUrl(f)} controls preload="none" /></div>)}
    {it.preview && <pre className="av-preview">{it.preview}</pre>}
    {it.kind === "sheet" && <p className="muted small">{it.notes} notes at about {it.bpm} beats a minute. Open the .musicxml file in MuseScore (free) to see and print the sheet.</p>}
    <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
      {it.files.filter((f) => !f.endsWith(".json")).map((f) => <a key={f} className="btn small" href={fileUrl(f, true)}>Download .{f.split(".").pop()}</a>)}
    </div>
  </div>;
}

/** Pick a file: one from the PC, or a clip from the Video page. */
function Source({ value, onPick, video }: { value: AvFile | null; onPick: (f: AvFile) => void; video?: boolean }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [clips, setClips] = useState<Clip[] | null>(null);
  return <div className="card">
    <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
      <label className="btn small primary">{busy ? "Adding…" : value ? "Use another file" : video ? "Add a video" : "Add a video or sound file"}
        <input type="file" hidden accept={video ? "video/*" : "video/*,audio/*"} onChange={async (e) => {
          const f = e.target.files?.[0]; e.target.value = "";
          if (!f) return;
          setBusy(true); setError("");
          try { onPick(await uploadAv(f)); } catch (x) { setError(err(x)); }
          setBusy(false);
        }} /></label>
      <button className="btn small" onClick={() => api.clips().then(setClips).catch(() => setClips([]))}>Pick a clip I made</button>
      {value && <span className="muted small">{value.name} · {Math.round(value.seconds)} s{value.video ? ` · ${value.width}×${value.height}` : " · sound only"}</span>}
    </div>
    {clips && <div className="pick-grid">{clips.slice(0, 60).map((c) => <button key={c.id} className="pick" title={c.prompt} onClick={() => {
      onPick({ id: `clip:${c.id}`, name: c.prompt.slice(0, 40) || "Clip", seconds: c.frames / (c.fps || 16), video: true, audio: false, width: c.width, height: c.height });
      setClips(null);
    }}>{c.image_id ? <img src={thumbUrl(c.image_id)} alt="" /> : <span className="small">{c.prompt.slice(0, 30)}</span>}</button>)}
      {!clips.length && <p className="muted small">No clips yet.</p>}</div>}
    {error && <ErrorNote>{error}</ErrorNote>}
  </div>;
}

type Body = Record<string, unknown>;

function OneFile({ run, busy, what, extra, init, note, video }: { run: (w: string, b: unknown) => void; busy: boolean; what: string;
  extra?: (b: Body, set: (b: Body) => void) => ReactNode; init?: Body; note?: string; video?: boolean }) {
  const [src, setSrc] = useState<AvFile | null>(null);
  const [body, setBody] = useState<Body>(init || {});
  return <div className="stack">
    <Source value={src} onPick={setSrc} video={video} />
    {extra && <div className="card stack" style={{ gap: 8 }}>{extra(body, setBody)}</div>}
    {note && <p className="muted small">{note}</p>}
    <div><button className="btn primary" disabled={!src || busy} onClick={() => src && run(what, { ...body, src: src.id })}>Start</button></div>
  </div>;
}

function EditTab({ run, busy }: { run: (w: string, b: unknown) => void; busy: boolean }) {
  const [clips, setClips] = useState<(EditClip & { seconds: number })[]>([]);
  const [shape, setShape] = useState("");
  const [title, setTitle] = useState("");
  const [music, setMusic] = useState<AvFile | null>(null);
  const [volume, setVolume] = useState(0.35);
  const [name, setName] = useState("My video");
  const upd = (i: number, c: Partial<EditClip>) => setClips(clips.map((x, k) => (k === i ? { ...x, ...c } : x)));
  const move = (i: number, d: number) => {
    const j = i + d;
    if (j < 0 || j >= clips.length) return;
    const n = [...clips]; [n[i], n[j]] = [n[j], n[i]]; setClips(n);
  };
  return <div className="stack">
    <Source value={null} video onPick={(f) => setClips([...clips, { src: f.id, name: f.name, start: 0, end: 0, speed: 1, mute: false, seconds: f.seconds }])} />
    {clips.map((c, i) => <div key={i} className="card row av-clip" style={{ gap: 8, flexWrap: "wrap" }}>
      <strong>{i + 1}. {c.name}</strong>
      <label className="small">From <input type="number" min={0} step={0.5} value={c.start} onChange={(e) => upd(i, { start: Number(e.target.value) })} /> s</label>
      <label className="small">to <input type="number" min={0} step={0.5} value={c.end || ""} placeholder={String(Math.round(c.seconds))} onChange={(e) => upd(i, { end: Number(e.target.value) })} /> s</label>
      <label className="small">Speed <select value={c.speed} onChange={(e) => upd(i, { speed: Number(e.target.value) })}>
        {[0.25, 0.5, 0.75, 1, 1.5, 2, 4].map((s) => <option key={s} value={s}>{s}×</option>)}</select></label>
      <label className="row small" style={{ gap: 4 }}><input type="checkbox" checked={c.mute} onChange={(e) => upd(i, { mute: e.target.checked })} />Mute</label>
      <button className="btn ghost small" onClick={() => move(i, -1)} aria-label="Move up">↑</button>
      <button className="btn ghost small" onClick={() => move(i, 1)} aria-label="Move down">↓</button>
      <button className="btn ghost small" onClick={() => setClips(clips.filter((_, k) => k !== i))}>Remove</button>
    </div>)}
    <div className="card stack" style={{ gap: 8 }}>
      <label className="small">Shape <select value={shape} onChange={(e) => setShape(e.target.value)}>
        <option value="">as the first clip</option><option value="9:16">tall for phones (9:16)</option><option value="1:1">square</option>
        <option value="4:5">portrait (4:5)</option><option value="16:9">wide (16:9)</option></select></label>
      <label className="small">Title at the start (optional) <input value={title} onChange={(e) => setTitle(e.target.value)} /></label>
      <div className="row small" style={{ gap: 8, flexWrap: "wrap" }}>
        <label className="btn small">{music ? `Music: ${music.name}` : "Add music (optional)"}
          <input type="file" hidden accept="audio/*,video/*" onChange={async (e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) setMusic(await uploadAv(f).catch(() => null)); }} /></label>
        {music && <label className="slider-row small"><span>Music volume</span><input type="range" min={0} max={1} step={0.05} value={volume} onChange={(e) => setVolume(Number(e.target.value))} /></label>}
        {music && <button className="btn ghost small" onClick={() => setMusic(null)}>No music</button>}
      </div>
      <label className="small">Name <input value={name} onChange={(e) => setName(e.target.value)} /></label>
    </div>
    <div><button className="btn primary" disabled={!clips.length || busy} onClick={() => run("edit", {
      clips: clips.map(({ src, start, end, speed, mute }) => ({ src, start, end, speed, mute })), shape, title, name,
      music: music?.id || "", music_volume: volume })}>Make the video</button></div>
  </div>;
}

function MotionTab({ run, busy }: { run: (w: string, b: unknown) => void; busy: boolean }) {
  const [src, setSrc] = useState<AvFile | null>(null);
  const [pic, setPic] = useState<string[]>([]);
  const [start, setStart] = useState(0);
  const [prompt, setPrompt] = useState("");
  const [quality, setQuality] = useState("fast");
  return <div className="stack">
    <p className="small"><strong>1.</strong> A video of the movement (you dancing, waving, walking: one person, whole body in view works best).</p>
    <Source value={src} onPick={setSrc} video />
    <p className="small"><strong>2.</strong> The picture of your character who should move.</p>
    <Picker picked={pic} onPick={setPic} />
    <div className="card stack" style={{ gap: 8 }}>
      <label className="small">Start the movement at <input type="number" min={0} step={0.5} value={start} onChange={(e) => setStart(Number(e.target.value))} /> s (uses 5 seconds)</label>
      <label className="small">What it looks like (optional) <input value={prompt} placeholder="e.g. dancing in a park, anime style" onChange={(e) => setPrompt(e.target.value)} /></label>
      <label className="small">Quality <select value={quality} onChange={(e) => setQuality(e.target.value)}><option value="fast">Fast</option><option value="hd">HD</option></select></label>
      <p className="muted small">The first time, press Get it on the Video page for "Copy motion" (about 36 GB). Burrow finds the movement on the
        processor, then makes the clip on the graphics card with the usual fit checks.</p>
    </div>
    <div><button className="btn primary" disabled={!src || !pic.length || busy} onClick={() => src && run("motion", { src: src.id, image_id: pic[0], start, prompt, quality })}>Copy the motion</button></div>
  </div>;
}

function GifTab({ run, busy }: { run: (w: string, b: unknown) => void; busy: boolean }) {
  const [src, setSrc] = useState<AvFile | null>(null);
  const [g, setG] = useState({ start: 0, end: 4, fps: 12, width: 480, text: "" });
  const [pic, setPic] = useState<string[]>([]);
  const [top, setTop] = useState("");
  const [bottom, setBottom] = useState("");
  const [made, setMade] = useState("");
  const [error, setError] = useState("");
  return <div className="stack">
    <h3>GIF from a clip</h3>
    <Source value={src} onPick={setSrc} video />
    <div className="card row" style={{ gap: 8, flexWrap: "wrap" }}>
      <label className="small">From <input type="number" min={0} step={0.5} value={g.start} onChange={(e) => setG({ ...g, start: Number(e.target.value) })} /> s</label>
      <label className="small">to <input type="number" min={0} step={0.5} value={g.end} onChange={(e) => setG({ ...g, end: Number(e.target.value) })} /> s</label>
      <label className="small">Size <select value={g.width} onChange={(e) => setG({ ...g, width: Number(e.target.value) })}>{[320, 480, 640].map((w) => <option key={w} value={w}>{w} wide</option>)}</select></label>
      <label className="small">Words (optional) <input value={g.text} onChange={(e) => setG({ ...g, text: e.target.value })} /></label>
    </div>
    <div><button className="btn primary" disabled={!src || busy} onClick={() => src && run("gif", { ...g, src: src.id })}>Make the GIF</button></div>
    <h3>Meme from a picture</h3>
    <Picker picked={pic} onPick={setPic} />
    <div className="card row" style={{ gap: 8, flexWrap: "wrap" }}>
      <label className="small">Top words <input value={top} onChange={(e) => setTop(e.target.value)} /></label>
      <label className="small">Bottom words <input value={bottom} onChange={(e) => setBottom(e.target.value)} /></label>
      <button className="btn primary" disabled={!pic.length} onClick={async () => {
        setError("");
        try { setMade((await avApi.meme(pic[0], top, bottom)).id); } catch (e) { setError(err(e)); }
      }}>Make the meme</button>
    </div>
    {made && <div className="card"><img className="av-meme" src={thumbUrl(made)} alt="Your meme" /><p className="muted small">Saved in the gallery.</p></div>}
    {error && <ErrorNote>{error}</ErrorNote>}
  </div>;
}
