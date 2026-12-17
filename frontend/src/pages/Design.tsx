import { useEffect, useRef, useState } from "react";

import { api, Character, ImageJob, thumbUrl } from "../api";
import { readFileAs } from "../bridges";
import { ErrorNote } from "../components/CopyForClaude";
import { DesignFont, designApi, saveBlob } from "../design";
import { waitJob } from "../studio";
import { Picker } from "./Studio";

type Go = (page: string, id?: string) => void;
type Tab = "logo" | "font" | "intro" | "stream" | "stickers";
const TABS: [Tab, string][] = [["logo", "Logo and vector"], ["font", "Font maker"], ["intro", "Animated intro"],
  ["stream", "Stream kit"], ["stickers", "Stickers and emotes"]];
const err = (e: unknown) => (e as Error).message || "Something went wrong.";

/** v0.69.0 Design kit page. */
export function DesignPage({ id, go }: { id: string | null; go: Go }) {
  const [tab, setTab] = useState<Tab>(() => (TABS.some(([k]) => k === id) ? id as Tab : "logo"));
  return <div className="page calm-page"><div className="calm-inner wide">
    <div className="calm-head"><h1>Design</h1></div>
    <p className="calm-lead">Logos that scale to any size, your own handwriting as a font, video intros, a full stream kit, and
      sticker and emote packs. Only drawing new pictures uses the graphics card; the rest runs on the processor.</p>
    <div className="tabs" style={{ flexWrap: "wrap" }}>
      {TABS.map(([k, l]) => <button key={k} className={tab === k ? "on" : ""} onClick={() => { setTab(k); window.location.hash = `#/design/${k}`; }}>{l}</button>)}
    </div>
    {tab === "logo" && <LogoTab />}
    {tab === "font" && <FontTab />}
    {tab === "intro" && <IntroTab go={go} />}
    {tab === "stream" && <StreamTab />}
    {tab === "stickers" && <StickerTab />}
  </div></div>;
}

/** Start picture jobs and show them as they finish. */
function useDraw() {
  const [status, setStatus] = useState("");
  const [made, setMade] = useState<string[]>([]);
  const follow = async (ids: string[]) => {
    for (const id of ids) {
      const end = await waitJob(id, (j: ImageJob) => setStatus(j.status));
      if (end?.state === "done") setMade((m) => [...end.images.map((i) => i.id), ...m]);
      if (end?.state === "error") setStatus(end.error);
    }
    setStatus("");
  };
  return { status, made, follow };
}

function LogoTab() {
  const [opts, setOpts] = useState<{ logo_styles: string[] } | null>(null);
  const [idea, setIdea] = useState("");
  const [style, setStyle] = useState("flat");
  const [colors, setColors] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [vec, setVec] = useState({ colors: 6, detail: 0.6, drop_white: true });
  const [svg, setSvg] = useState("");
  const [error, setError] = useState("");
  const draw = useDraw();
  useEffect(() => { designApi.options().then(setOpts).catch(() => {}); }, []);
  useEffect(() => { if (draw.made.length) setPicked([draw.made[0]]); }, [draw.made]);
  const trace = async () => {
    setError("");
    try { setSvg(await designApi.vector(picked[0], vec)); } catch (e) { setError(err(e)); }
  };
  return <div className="stack">
    <div className="card stack" style={{ gap: 8 }}>
      <strong>1. Draw logo ideas (optional)</strong>
      <label className="small">What it's for <input value={idea} placeholder="e.g. a fox for a coffee shop called Ember" onChange={(e) => setIdea(e.target.value)} /></label>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <label className="small">Style <select value={style} onChange={(e) => setStyle(e.target.value)}>
          {(opts?.logo_styles || ["flat"]).map((s) => <option key={s}>{s}</option>)}</select></label>
        <label className="small">Colours (optional) <input value={colors} placeholder="orange and navy" onChange={(e) => setColors(e.target.value)} /></label>
        <button className="btn primary" disabled={idea.trim().length < 2 || !!draw.status} onClick={async () => {
          setError("");
          try { const j = await designApi.logo({ idea, style, colors, count: 4 }); draw.follow([j.id]); } catch (e) { setError(err(e)); }
        }}>Draw 4 ideas</button>
      </div>
      {draw.status && <p className="muted small">{draw.status}</p>}
    </div>
    <strong>2. Pick the logo (one you drew, or any picture)</strong>
    <Picker picked={picked} onPick={setPicked} />
    <div className="card stack" style={{ gap: 8 }}>
      <label className="slider-row small"><span>Colours ({vec.colors})</span><input type="range" min={2} max={16} value={vec.colors} onChange={(e) => setVec({ ...vec, colors: Number(e.target.value) })} /></label>
      <label className="slider-row small"><span>Detail</span><input type="range" min={0} max={1} step={0.05} value={vec.detail} onChange={(e) => setVec({ ...vec, detail: Number(e.target.value) })} /></label>
      <label className="row small" style={{ gap: 6 }}><input type="checkbox" checked={vec.drop_white} onChange={(e) => setVec({ ...vec, drop_white: e.target.checked })} />See-through background</label>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <button className="btn primary" disabled={!picked.length} onClick={trace}>Make it a vector (SVG)</button>
        {svg && <button className="btn" onClick={() => saveBlob(new Blob([svg], { type: "image/svg+xml" }), "logo.svg")}>Download SVG</button>}
        <button className="btn" disabled={!picked.length} onClick={() => designApi.download(`/api/design/${picked[0]}/logo-pack`, vec, "logo-pack.zip").catch((e) => setError(err(e)))}>Download logo pack</button>
      </div>
    </div>
    {svg && <div className="card design-svg"><img src={`data:image/svg+xml;utf8,${encodeURIComponent(svg)}`} alt="Your logo as a vector" /></div>}
    {error && <ErrorNote>{error}</ErrorNote>}
  </div>;
}

function DrawBox({ ch, value, onDone }: { ch: string; value?: string; onDone: (url: string) => void }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const down = useRef(false);
  useEffect(() => {
    const c = ref.current!;
    const x = c.getContext("2d")!;
    x.clearRect(0, 0, 200, 200);
    if (value) { const im = new Image(); im.onload = () => x.drawImage(im, 0, 0); im.src = value; }
  }, [ch]); // eslint-disable-line react-hooks/exhaustive-deps
  const at = (e: React.PointerEvent) => { const r = ref.current!.getBoundingClientRect(); return [(e.clientX - r.left) * 200 / r.width, (e.clientY - r.top) * 200 / r.height]; };
  return <div className="stack" style={{ gap: 6, alignItems: "center" }}>
    <canvas ref={ref} width={200} height={200} className="glyph-pad"
      onPointerDown={(e) => { down.current = true; (e.target as HTMLElement).setPointerCapture(e.pointerId); const x = ref.current!.getContext("2d")!; const [a, b] = at(e); x.beginPath(); x.moveTo(a, b); }}
      onPointerMove={(e) => { if (!down.current) return; const x = ref.current!.getContext("2d")!; x.lineWidth = 12; x.lineCap = "round"; x.lineJoin = "round"; x.strokeStyle = "#000"; const [a, b] = at(e); x.lineTo(a, b); x.stroke(); }}
      onPointerUp={() => { down.current = false; onDone(ref.current!.toDataURL("image/png")); }} />
    <button className="btn ghost small" onClick={() => { ref.current!.getContext("2d")!.clearRect(0, 0, 200, 200); onDone(""); }}>Clear</button>
  </div>;
}

function FontTab() {
  const [fonts, setFonts] = useState<DesignFont[]>([]);
  const [glyphs, setGlyphs] = useState("");
  const [name, setName] = useState("My handwriting");
  const [drawn, setDrawn] = useState<Record<string, string>>({});
  const [at, setAt] = useState(0);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  const load = () => designApi.fonts().then(setFonts).catch(() => {});
  useEffect(() => { load(); designApi.options().then((o) => setGlyphs(o.glyphs)).catch(() => {}); }, []);
  const ch = glyphs[at] || "A";
  const done = (f: DesignFont & { found?: string }) => { setMsg(`Made "${f.name}" with ${f.glyphs} letters.`); load(); };
  return <div className="stack">
    <div className="card stack" style={{ gap: 8 }}>
      <label className="small">Font name <input value={name} onChange={(e) => setName(e.target.value)} /></label>
      <strong>Way 1: write on paper</strong>
      <p className="small">Print the sheet, write each letter in its box with a black pen, then take a straight photo of the whole page.</p>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <a className="btn" href={`/api/design/font/template.pdf?name=${encodeURIComponent(name)}`}>Download the sheet (PDF)</a>
        <label className="btn primary">{busy ? "Reading…" : "Add the photo"}<input type="file" hidden accept="image/*" onChange={async (e) => {
          const f = e.target.files?.[0]; e.target.value = "";
          if (!f) return;
          setBusy(true); setError(""); setMsg("");
          try { done(await designApi.fontSheet(name, await readFileAs(f, "url"))); } catch (x) { setError(err(x)); }
          setBusy(false);
        }} /></label>
      </div>
    </div>
    <div className="card stack" style={{ gap: 8 }}>
      <strong>Way 2: draw the letters here</strong>
      <p className="small muted">Write on the box with the mouse or a pen tablet; the bottom of a letter sits on the line.</p>
      <div className="glyph-row">{glyphs.split("").map((g, i) => <button key={g} className={"chip small" + (i === at ? " on" : "") + (drawn[g] ? " done" : "")} onClick={() => setAt(i)}>{g}</button>)}</div>
      <div className="row" style={{ gap: 12, alignItems: "flex-start", flexWrap: "wrap" }}>
        <div className="glyph-wrap"><span className="glyph-label">{ch}</span>
          <DrawBox ch={ch} value={drawn[ch]} onDone={(u) => setDrawn((d) => { const n = { ...d }; if (u) n[ch] = u; else delete n[ch]; return n; })} /></div>
        <div className="stack" style={{ gap: 6 }}>
          <button className="btn" onClick={() => setAt((at + 1) % glyphs.length)}>Next letter →</button>
          <button className="btn primary" disabled={!Object.keys(drawn).length || busy} onClick={async () => {
            setBusy(true); setError(""); setMsg("");
            try { done(await designApi.fontDrawn(name, drawn)); } catch (x) { setError(err(x)); }
            setBusy(false);
          }}>Make the font ({Object.keys(drawn).length} letters)</button>
        </div>
      </div>
    </div>
    {msg && <p className="small">{msg}</p>}
    {error && <ErrorNote>{error}</ErrorNote>}
    <h3>Your fonts</h3>
    {!fonts.length && <p className="muted small">None yet.</p>}
    {fonts.map((f) => <div key={f.id} className="card stack" style={{ gap: 6 }}>
      <div className="row" style={{ justifyContent: "space-between", gap: 8 }}><strong>{f.name}</strong>
        <span className="row" style={{ gap: 6 }}><a className="btn small primary" href={`/api/design/fonts/${f.id}.ttf`}>Download .ttf</a>
          <button className="btn ghost small" onClick={() => designApi.deleteFont(f.id).then(load)}>Delete</button></span></div>
      <img className="font-preview" src={`/api/design/fonts/${f.id}/preview`} alt={`${f.name} preview`} />
      <p className="muted small">To install: open the downloaded file and press Install. It then shows up in Word, Photoshop and other apps.</p>
    </div>)}
  </div>;
}

function IntroTab({ go }: { go: Go }) {
  const [b, setB] = useState({ title: "", subtitle: "", style: "zoom", background: "#14121a", color: "#ffffff", accent: "#ff7a3c", seconds: 4, shape: "wide", sound: true });
  const [pic, setPic] = useState<string[]>([]);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  return <div className="stack">
    <div className="card stack" style={{ gap: 8 }}>
      <label className="small">Title <input value={b.title} maxLength={60} onChange={(e) => setB({ ...b, title: e.target.value })} /></label>
      <label className="small">Line under it (optional) <input value={b.subtitle} onChange={(e) => setB({ ...b, subtitle: e.target.value })} /></label>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <label className="small">Animation <select value={b.style} onChange={(e) => setB({ ...b, style: e.target.value })}>
          <option value="zoom">zoom in</option><option value="fade">fade in</option><option value="slide">slide in</option><option value="type">typewriter</option><option value="glitch">glitch</option></select></label>
        <label className="small">Shape <select value={b.shape} onChange={(e) => setB({ ...b, shape: e.target.value })}>
          <option value="wide">wide (YouTube)</option><option value="tall">tall (phones)</option><option value="square">square</option></select></label>
        <label className="small">Seconds <input type="number" min={2} max={10} value={b.seconds} onChange={(e) => setB({ ...b, seconds: Number(e.target.value) })} /></label>
        <label className="small">Background <input type="color" value={b.background} onChange={(e) => setB({ ...b, background: e.target.value })} /></label>
        <label className="small">Text <input type="color" value={b.color} onChange={(e) => setB({ ...b, color: e.target.value })} /></label>
        <label className="small">Accent <input type="color" value={b.accent} onChange={(e) => setB({ ...b, accent: e.target.value })} /></label>
        <label className="row small" style={{ gap: 6 }}><input type="checkbox" checked={b.sound} onChange={(e) => setB({ ...b, sound: e.target.checked })} />Whoosh sound</label>
      </div>
    </div>
    <p className="small">Logo or picture in the middle (optional):</p>
    <Picker picked={pic} onPick={setPic} />
    <div className="row" style={{ gap: 8 }}>
      <button className="btn primary" disabled={!b.title.trim() || !!status} onClick={async () => {
        setError("");
        try {
          const j = await designApi.intro({ ...b, image_id: pic[0] || "" });
          setStatus(j.status);
          const { followJob } = await import("../avstudio");
          const end = await followJob(j.id, (x) => setStatus(x.status));
          setStatus("");
          if (end?.state === "done") go("av"); else if (end) setError(end.error || "Stopped.");
        } catch (e) { setStatus(""); setError(err(e)); }
      }}>Make the intro</button>
      {status && <span className="muted small">{status}</span>}
    </div>
    <p className="muted small">The finished intro appears on the Video & audio page, where you can add it in front of your videos.</p>
    {error && <ErrorNote>{error}</ErrorNote>}
  </div>;
}

function StreamTab() {
  const [b, setB] = useState({ name: "", accent: "", background: "", socials: "", panels: "About me, Schedule, Rules, Support, Socials" });
  const [pic, setPic] = useState<string[]>([]);
  const [preview, setPreview] = useState("");
  const [error, setError] = useState("");
  const body = () => ({ ...b, image_id: pic[0] || "", panels: b.panels.split(",").map((p) => p.trim()).filter(Boolean) });
  return <div className="stack">
    <div className="card stack" style={{ gap: 8 }}>
      <label className="small">Channel name <input value={b.name} onChange={(e) => setB({ ...b, name: e.target.value })} /></label>
      <label className="small">Socials line (optional) <input value={b.socials} placeholder="@you on everything" onChange={(e) => setB({ ...b, socials: e.target.value })} /></label>
      <label className="small">Panels <input value={b.panels} onChange={(e) => setB({ ...b, panels: e.target.value })} /></label>
      <p className="muted small">Colours come from your picture. Set them yourself if you like:</p>
      <div className="row" style={{ gap: 8 }}>
        <label className="small">Accent <input type="color" value={b.accent || "#ff7a3c"} onChange={(e) => setB({ ...b, accent: e.target.value })} /></label>
        <label className="small">Background <input type="color" value={b.background || "#1a1626"} onChange={(e) => setB({ ...b, background: e.target.value })} /></label>
        {(b.accent || b.background) && <button className="btn ghost small" onClick={() => setB({ ...b, accent: "", background: "" })}>Use the picture's colours</button>}
      </div>
    </div>
    <p className="small">Your art or logo (optional):</p>
    <Picker picked={pic} onPick={setPic} />
    <div className="row" style={{ gap: 8 }}>
      <button className="btn" disabled={!b.name.trim()} onClick={async () => {
        setError("");
        try { setPreview(URL.createObjectURL(await designApi.blob("/api/design/stream-kit/preview", body()))); } catch (e) { setError(err(e)); }
      }}>Preview</button>
      <button className="btn primary" disabled={!b.name.trim()} onClick={() => designApi.download("/api/design/stream-kit", body(), "stream-kit.zip").catch((e) => setError(err(e)))}>Download the kit</button>
    </div>
    {preview && <img className="design-preview" src={preview} alt="Starting soon screen" />}
    {error && <ErrorNote>{error}</ErrorNote>}
  </div>;
}

function StickerTab() {
  const [picked, setPicked] = useState<string[]>([]);
  const [kind, setKind] = useState("both");
  const [cut, setCut] = useState(true);
  const [chars, setChars] = useState<Character[]>([]);
  const [opts, setOpts] = useState<Record<string, string>>({});
  const [who, setWho] = useState("");
  const [want, setWant] = useState<string[]>(["happy", "laugh", "love", "sad", "angry", "surprised"]);
  const [error, setError] = useState("");
  const draw = useDraw();
  useEffect(() => { api.characters().then(setChars).catch(() => {}); designApi.options().then((o) => setOpts(o.expressions)).catch(() => {}); }, []);
  useEffect(() => { if (draw.made.length) setPicked((p) => [...new Set([...draw.made, ...p])]); }, [draw.made]);
  return <div className="stack">
    {chars.length > 0 && <div className="card stack" style={{ gap: 8 }}>
      <strong>Draw a character's expressions (optional)</strong>
      <label className="small">Character <select value={who} onChange={(e) => setWho(e.target.value)}><option value="">pick…</option>
        {chars.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
      <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>{Object.keys(opts).map((k) =>
        <button key={k} className={"chip small" + (want.includes(k) ? " on" : "")} onClick={() => setWant(want.includes(k) ? want.filter((x) => x !== k) : [...want, k])}>{k}</button>)}</div>
      <div className="row" style={{ gap: 8 }}>
        <button className="btn primary" disabled={!who || !want.length || !!draw.status} onClick={async () => {
          setError("");
          try { draw.follow((await designApi.expressions(who, want)).jobs); } catch (e) { setError(err(e)); }
        }}>Draw {want.length} expressions</button>
        {draw.status && <span className="muted small">{draw.status}</span>}
      </div>
      {draw.made.length > 0 && <div className="pick-grid">{draw.made.map((id) => <img key={id} src={thumbUrl(id)} alt="" />)}</div>}
    </div>}
    <Picker many picked={picked} onPick={setPicked} />
    <div className="card row" style={{ gap: 8, flexWrap: "wrap" }}>
      <label className="small">Make <select value={kind} onChange={(e) => setKind(e.target.value)}>
        <option value="both">emotes and stickers</option><option value="emote">emotes (Twitch, Discord)</option><option value="sticker">stickers (WhatsApp, Telegram)</option></select></label>
      <label className="row small" style={{ gap: 6 }}><input type="checkbox" checked={cut} onChange={(e) => setCut(e.target.checked)} />Cut out the background</label>
      <button className="btn primary" disabled={!picked.length} onClick={() => designApi.download("/api/design/pack", { image_ids: picked.slice(0, 50), kind, cut, name: "burrow-pack" }, "burrow-pack.zip").catch((e) => setError(err(e)))}>
        Download the pack ({picked.length})</button>
    </div>
    {error && <ErrorNote>{error}</ErrorNote>}
  </div>;
}
