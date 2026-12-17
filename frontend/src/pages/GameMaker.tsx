import { useEffect, useState } from "react";

import { req, thumbUrl } from "../api";
import { ErrorNote } from "../components/CopyForClaude";
import { designApi } from "../design";
import { voiceApi, Voice } from "../voice";
import { Picker } from "./Studio";

type Go = (page: string, id?: string) => void;
type Tab = "make" | "mods" | "level" | "cards" | "ui" | "effects" | "roblox" | "music" | "voices" | "tiles" | "icons" | "sounds";
const TABS: [Tab, string, string][] = [
  ["make", "Make a game", "Describe a game. Burrow plans it, draws the sprites, makes the sounds, and the coding helper builds it for the browser or Godot and plays it to check."],
  ["mods", "Mods for other games", "New items for Stardew Valley and Terraria, and texture swaps for Skyrim, from your pictures."],
  ["level", "Level designer", "Paint a level on a grid, or describe it. Export it for Tiled, Godot, your own code, a browser preview, or Minecraft."],
  ["cards", "Card and board games", "Describe the game: the chat model writes the cards and rules, Burrow draws the art, and you get printable sheets."],
  ["ui", "Game UI kit", "Buttons, panels, bars, slots, checkboxes and a cursor in one style, ready to stretch (9-slice)."],
  ["effects", "Effects", "Fire, smoke, sparkles, explosions, magic, lightning, rain and more as sprite sheets. Made on the processor, instantly."],
  ["roblox", "Roblox", "A Roblox place file (an obby or your own idea) with scripts, to open in Roblox Studio. Burrow never publishes anything."],
  ["music", "Music that loops", "Background music that repeats without a gap. With layers, a calm and an intense version line up so the music can change with the action."],
  ["voices", "Voice lines", "Lines for your characters, spoken by the read-aloud voices, as WAV and OGG files with a script."],
  ["tiles", "Tilesets", "Ground tiles in one style, plus the in-between tiles where two kinds of ground meet."],
  ["icons", "Icon pack", "A whole set of game icons in one style, in four sizes and a sheet."],
  ["sounds", "Sound pack", "Describe the game and Burrow plans and makes all its sound effects, trimmed and evened out."],
];
const err = (e: unknown) => (e as Error).message || "Something went wrong.";

function useRun() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true); setError("");
    try { await fn(); } catch (e) { setError(err(e)); }
    setBusy(false);
  };
  return { busy, error, run };
}

type Part = { name: string; type: string; state?: string; result?: string };
type Batch = { id: string; kind: string; title: string; parts: Part[]; done: number; failed: number; finished: boolean; project?: string; error?: string };

/** Follows a set of drawings and sounds as they're made, one at a time, and offers the download. */
function BatchView({ batch, go, note }: { batch: Batch; go?: Go; note?: string }) {
  const [b, setB] = useState(batch);
  useEffect(() => setB(batch), [batch]);
  useEffect(() => {
    if (b.finished && (b.kind !== "game" || b.project)) return;
    const t = setTimeout(() => req<Batch>("GET", `/api/games/batches/${b.id}`).then(setB).catch(() => {}), 3000);
    return () => clearTimeout(t);
  }, [b]);
  return <div className="card" style={{ marginTop: 10 }}>
    <b>{b.title}</b> <span className="muted">{b.done} of {b.parts.length} made{b.failed ? `, ${b.failed} failed` : ""}{b.finished ? "" : " (one at a time)…"}</span>
    <div className="row" style={{ gap: 6, flexWrap: "wrap", marginTop: 6 }}>{b.parts.filter((p) => p.name !== "__board__" || p.result).map((p, i) =>
      <div key={i} className="gm-tile">{p.type === "image" && p.result ? <img src={thumbUrl(p.result)} alt="" /> : <span className="muted small">{p.type === "image" ? "…" : p.result ? "♪" : "…"}</span>}
        <span className="small">{p.name === "__board__" ? "board" : p.name}</span></div>)}</div>
    {b.kind !== "game" && <a className="btn" style={{ marginTop: 8 }} href={`/api/games/batches/${b.id}/zip`}>Download{b.finished ? "" : " what's done so far"}</a>}
    {b.kind === "game" && (b.project
      ? <p>The coding helper is building it. <button className="btn small" onClick={() => go?.("code", b.project)}>Open in Code</button></p>
      : <p className="muted small">When everything is made, the coding helper starts building the game by itself.</p>)}
    {b.error && <ErrorNote>{b.error}</ErrorNote>}
    {note && <p className="muted small">{note}</p>}
  </div>;
}

function Recent({ kind, go }: { kind: string; go?: Go }) {
  const [list, setList] = useState<Batch[]>([]);
  useEffect(() => { req<Batch[]>("GET", `/api/games/batches?kind=${kind}`).then(setList).catch(() => {}); }, [kind]);
  if (!list.length) return null;
  return <details style={{ marginTop: 10 }}><summary>Made before ({list.length})</summary>{list.slice(0, 8).map((b) => <BatchView key={b.id} batch={b} go={go} />)}</details>;
}

/** v0.72.0 Game maker page. */
export function GameMakerPage({ id, go }: { id: string | null; go: Go }) {
  const [tab, setTab] = useState<Tab>(() => (TABS.some(([k]) => k === id) ? id as Tab : "make"));
  const info = TABS.find(([k]) => k === tab)!;
  return <div className="page calm-page"><div className="calm-inner wide">
    <div className="calm-head"><h1>Game maker</h1></div>
    <p className="calm-lead">Games, levels, cards, art, effects, music, voices and sounds. Drawing and sound making use the graphics card one
      job at a time with the usual fit checks; everything else runs on the processor.</p>
    <div className="tabs" style={{ flexWrap: "wrap" }}>
      {TABS.map(([k, l]) => <button key={k} className={tab === k ? "on" : ""} onClick={() => { setTab(k); window.location.hash = `#/games/${k}`; }}>{l}</button>)}
    </div>
    <p className="muted small">{info[2]}</p>
    {tab === "make" && <MakeGame go={go} />}
    {tab === "mods" && <OtherMods />}
    {tab === "level" && <Level />}
    {tab === "cards" && <Cards />}
    {tab === "ui" && <UiKit />}
    {tab === "effects" && <Effects />}
    {tab === "roblox" && <Roblox />}
    {tab === "music" && <LoopMusic />}
    {tab === "voices" && <Voices />}
    {tab === "tiles" && <Tiles />}
    {tab === "icons" && <Icons />}
    {tab === "sounds" && <Sounds />}
  </div></div>;
}

function MakeGame({ go }: { go: Go }) {
  const [idea, setIdea] = useState("");
  const [target, setTarget] = useState("browser");
  const [pixel, setPixel] = useState(true);
  const [sounds, setSounds] = useState(true);
  const [batch, setBatch] = useState<Batch | null>(null);
  const { busy, error, run } = useRun();
  return <div className="card">
    <textarea className="tool-box" rows={5} value={idea} onChange={(e) => setIdea(e.target.value)} placeholder="A cat that jumps between rooftops collecting fish, avoiding seagulls. Gets faster over time." />
    <div className="row" style={{ gap: 12, flexWrap: "wrap", marginTop: 6 }}>
      <label>For <select value={target} onChange={(e) => setTarget(e.target.value)}><option value="browser">Browser (plays anywhere)</option><option value="godot">Godot 4</option></select></label>
      <label><input type="checkbox" checked={pixel} onChange={(e) => setPixel(e.target.checked)} /> Pixel art</label>
      <label><input type="checkbox" checked={sounds} onChange={(e) => setSounds(e.target.checked)} /> Sound effects</label>
      <button className="btn primary" disabled={busy || idea.trim().length < 5} onClick={() => run(async () => setBatch(await req<Batch>("POST", "/api/games/make", { idea, target, pixel, sounds })))}>Make the game</button>
    </div>
    {error && <ErrorNote>{error}</ErrorNote>}
    {batch && <BatchView batch={batch} go={go} />}
    <Recent kind="game" go={go} />
  </div>;
}

type Item = { name: string; description: string; image_id: string; price: number; kind: string; power: number };

function OtherMods() {
  const [game, setGame] = useState("stardew");
  const [name, setName] = useState("My mod");
  const [items, setItems] = useState<Item[]>([]);
  const [picked, setPicked] = useState<string[]>([]);
  const [label, setLabel] = useState("");
  const [kind, setKind] = useState("item");
  const [path, setPath] = useState("textures/");
  const [swaps, setSwaps] = useState<{ path: string; image_id: string }[]>([]);
  const { busy, error, run } = useRun();
  return <div className="card">
    <div className="tabs">{[["stardew", "Stardew Valley"], ["terraria", "Terraria"], ["skyrim", "Skyrim"]].map(([k, l]) =>
      <button key={k} className={game === k ? "on" : ""} onClick={() => setGame(k)}>{l}</button>)}</div>
    <label>Mod name <input value={name} onChange={(e) => setName(e.target.value)} /></label>
    <Picker picked={picked} onPick={setPicked} />
    {game !== "skyrim" ? <>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <input value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Item name" />
        <select value={kind} onChange={(e) => setKind(e.target.value)}><option value="item">Item</option><option value="food">Food</option>{game === "terraria" && <option value="weapon">Weapon</option>}</select>
        <button className="btn" disabled={!label.trim() || !picked.length} onClick={() => { setItems([...items, { name: label, description: "", image_id: picked[0], price: 100, kind, power: 20 }]); setLabel(""); }}>Add item</button>
      </div>
      {items.map((it, i) => <div key={i} className="row" style={{ gap: 8, marginTop: 6, flexWrap: "wrap" }}>
        <img src={thumbUrl(it.image_id)} alt="" width={32} height={32} /><b>{it.name}</b><span className="muted">{it.kind}</span>
        <input value={it.description} placeholder="Description" onChange={(e) => setItems(items.map((x, k) => k === i ? { ...x, description: e.target.value } : x))} />
        <label>Price <input type="number" min={0} value={it.price} onChange={(e) => setItems(items.map((x, k) => k === i ? { ...x, price: +e.target.value } : x))} /></label>
        {it.kind !== "item" && <label>{it.kind === "food" ? "Energy" : "Damage"} <input type="number" min={0} value={it.power} onChange={(e) => setItems(items.map((x, k) => k === i ? { ...x, power: +e.target.value } : x))} /></label>}
        <button className="btn small" onClick={() => setItems(items.filter((_, k) => k !== i))}>Remove</button></div>)}
      <button className="btn primary" style={{ marginTop: 8 }} disabled={busy || !items.length} onClick={() => run(() => designApi.download("/api/games/othermod", { game, name, items }, `${name} ${game}.zip`))}>Make the mod</button>
      <p className="muted small">{game === "stardew" ? "Needs SMAPI and Content Patcher (free). The ZIP has a README with the steps." : "tModLoader builds the mod from this source (Workshop → Develop Mods → Build). The ZIP has the steps."}</p>
    </> : <>
      <div className="row" style={{ gap: 8 }}><input style={{ flex: 1 }} value={path} onChange={(e) => setPath(e.target.value)} placeholder="textures/armor/iron/cuirass.dds" />
        <button className="btn" disabled={!picked.length || !/^textures\/.+\.dds$/i.test(path)} onClick={() => { setSwaps([...swaps, { path, image_id: picked[0] }]); setPath("textures/"); }}>Add swap</button></div>
      {swaps.map((s, i) => <div key={i} className="row" style={{ gap: 8, marginTop: 4 }}><img src={thumbUrl(s.image_id)} alt="" width={28} height={28} /><code>{s.path}</code>
        <button className="btn small" onClick={() => setSwaps(swaps.filter((_, k) => k !== i))}>Remove</button></div>)}
      <button className="btn primary" style={{ marginTop: 8 }} disabled={busy || !swaps.length} onClick={() => run(() => designApi.download("/api/games/skyrim", { name, swaps, size: 1024 }, `${name}.zip`))}>Make the retexture</button>
      <p className="muted small">The texture path is where the game keeps the picture you want to change (mod pages and the Creation Kit show them). Install the ZIP with Vortex or Mod Organizer 2.</p>
    </>}
    {error && <ErrorNote>{error}</ErrorNote>}
  </div>;
}

type LTile = { name: string; color: string; solid: boolean };
const DEFAULT_TILES: LTile[] = [{ name: "floor", color: "#c9b48a", solid: false }, { name: "wall", color: "#4a4038", solid: true },
  { name: "water", color: "#3f76e4", solid: true }, { name: "grass", color: "#5aa640", solid: false }, { name: "coin", color: "#ffd700", solid: false },
  { name: "start", color: "#ffffff", solid: false }, { name: "goal", color: "#ff4060", solid: false }];

function Level() {
  const [tiles, setTiles] = useState<LTile[]>(DEFAULT_TILES);
  const [w, setW] = useState(32);
  const [h, setH] = useState(18);
  const [grid, setGrid] = useState<number[][]>(() => Array.from({ length: 18 }, (_, y) => Array.from({ length: 32 }, (_, x) => (x === 0 || y === 0 || x === 31 || y === 17 ? 1 : 0))));
  const [brush, setBrush] = useState(1);
  const [down, setDown] = useState(false);
  const [view, setView] = useState("top");
  const [name, setName] = useState("Level 1");
  const [idea, setIdea] = useState("");
  const { busy, error, run } = useRun();
  const paint = (x: number, y: number) => setGrid((g) => g.map((r, yy) => (yy === y ? r.map((c, xx) => (xx === x ? brush : c)) : r)));
  const resize = (nw: number, nh: number) => { setW(nw); setH(nh); setGrid((g) => Array.from({ length: nh }, (_, y) => Array.from({ length: nw }, (_, x) => g[y]?.[x] ?? 0))); };
  const cell = Math.max(8, Math.min(22, Math.floor(880 / w)));
  return <div className="card">
    <div className="row" style={{ gap: 8 }}><input style={{ flex: 1 }} value={idea} onChange={(e) => setIdea(e.target.value)} placeholder="Describe it: a cave with a lake in the middle and coins on ledges..." />
      <button className="btn" disabled={busy || idea.trim().length < 3} onClick={() => run(async () => setGrid((await req<{ grid: number[][] }>("POST", "/api/games/level/describe", { text: idea, tiles, width: w, height: h, view })).grid))}>Draw it for me</button></div>
    <div className="row" style={{ gap: 10, flexWrap: "wrap", margin: "8px 0" }}>
      <label>Name <input value={name} onChange={(e) => setName(e.target.value)} /></label>
      <label>Width <input type="number" min={8} max={120} value={w} onChange={(e) => resize(+e.target.value, h)} /></label>
      <label>Height <input type="number" min={8} max={80} value={h} onChange={(e) => resize(w, +e.target.value)} /></label>
      <label>View <select value={view} onChange={(e) => setView(e.target.value)}><option value="top">Top-down</option><option value="side">Side-on (platformer)</option></select></label>
    </div>
    <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>{tiles.map((t, i) => <span key={i} className={"chip small" + (brush === i ? " on" : "")} onClick={() => setBrush(i)}>
      <input type="color" value={t.color} onChange={(e) => setTiles(tiles.map((x, k) => k === i ? { ...x, color: e.target.value } : x))} style={{ width: 18, height: 18, padding: 0, border: 0 }} />
      {" "}<input value={t.name} onChange={(e) => setTiles(tiles.map((x, k) => k === i ? { ...x, name: e.target.value } : x))} style={{ width: 70 }} />
      <label title="Players can't walk through it"><input type="checkbox" checked={t.solid} onChange={(e) => setTiles(tiles.map((x, k) => k === i ? { ...x, solid: e.target.checked } : x))} /> solid</label></span>)}
      {tiles.length < 32 && <button className="btn small" onClick={() => setTiles([...tiles, { name: "new", color: "#888888", solid: false }])}>Add a tile</button>}</div>
    <div className="gm-grid" onMouseLeave={() => setDown(false)} onMouseUp={() => setDown(false)}
      style={{ gridTemplateColumns: `repeat(${w}, ${cell}px)` }}>
      {grid.flatMap((r, y) => r.map((c, x) => <div key={`${x},${y}`} style={{ width: cell, height: cell, background: tiles[c]?.color || "#000" }}
        onMouseDown={() => { setDown(true); paint(x, y); }} onMouseEnter={() => down && paint(x, y)} />))}
    </div>
    <button className="btn primary" style={{ marginTop: 8 }} disabled={busy} onClick={() => run(() => designApi.download("/api/games/level", { name, tiles, grid, tile_size: 32, view }, `${name} level.zip`))}>Export the level</button>
    {error && <ErrorNote>{error}</ErrorNote>}
    <p className="muted small">Click and drag to paint. The ZIP has a Tiled map (opens in Godot with a Tiled importer), JSON and CSV, a page that lets you walk the level, and a Minecraft data pack that builds it.</p>
  </div>;
}

type CCard = { name: string; cost: string; type: string; text: string; art: string; copies: number; power: string };

function Cards() {
  const [idea, setIdea] = useState("");
  const [game, setGame] = useState<{ name: string; rules: string; board: string; cards: CCard[] } | null>(null);
  const [style, setStyle] = useState("painted fantasy card art");
  const [frame, setFrame] = useState("#3a2a1a");
  const [batch, setBatch] = useState<Batch | null>(null);
  const { busy, error, run } = useRun();
  const up = (i: number, p: Partial<CCard>) => game && setGame({ ...game, cards: game.cards.map((c, k) => (k === i ? { ...c, ...p } : c)) });
  return <div className="card">
    <div className="row" style={{ gap: 8 }}><input style={{ flex: 1 }} value={idea} onChange={(e) => setIdea(e.target.value)} placeholder="A quick two-player card duel with dragons and knights, or a board game about trading spices..." />
      <button className="btn" disabled={busy || idea.trim().length < 3} onClick={() => run(async () => setGame(await req("POST", "/api/games/cards/write", { text: idea })))}>Write the game</button></div>
    {game && <>
      <label>Name <input value={game.name} onChange={(e) => setGame({ ...game, name: e.target.value })} /></label>
      <label>Rules <textarea rows={6} value={game.rules} onChange={(e) => setGame({ ...game, rules: e.target.value })} /></label>
      <label>Board picture (empty for card-only) <input value={game.board} onChange={(e) => setGame({ ...game, board: e.target.value })} /></label>
      <table className="mc-table"><thead><tr><th>Card</th><th>Cost</th><th>Type</th><th>Power</th><th>Text</th><th>Picture shows</th><th>×</th><th /></tr></thead><tbody>
        {game.cards.map((c, i) => <tr key={i}>
          <td><input value={c.name} onChange={(e) => up(i, { name: e.target.value })} /></td>
          <td><input value={c.cost} onChange={(e) => up(i, { cost: e.target.value })} /></td>
          <td><input value={c.type} onChange={(e) => up(i, { type: e.target.value })} /></td>
          <td><input value={c.power} onChange={(e) => up(i, { power: e.target.value })} /></td>
          <td><input value={c.text} onChange={(e) => up(i, { text: e.target.value })} /></td>
          <td><input value={c.art} onChange={(e) => up(i, { art: e.target.value })} /></td>
          <td><input type="number" min={1} max={20} value={c.copies} onChange={(e) => up(i, { copies: +e.target.value })} /></td>
          <td><button className="btn small" onClick={() => setGame({ ...game, cards: game.cards.filter((_, k) => k !== i) })}>✕</button></td></tr>)}
      </tbody></table>
      <div className="row" style={{ gap: 10, flexWrap: "wrap" }}>
        <label>Art style <input value={style} onChange={(e) => setStyle(e.target.value)} /></label>
        <label>Frame colour <input type="color" value={frame} onChange={(e) => setFrame(e.target.value)} /></label>
        <button className="btn primary" disabled={busy || !game.cards.length} onClick={() => run(async () => setBatch(await req<Batch>("POST", "/api/games/cards", { ...game, style, frame })))}>Draw the cards</button>
      </div>
    </>}
    {error && <ErrorNote>{error}</ErrorNote>}
    {batch && <BatchView batch={batch} note="The download has every card, A4 print sheets (PDF), card backs, the rules and a spreadsheet of the cards." />}
    <Recent kind="cards" />
  </div>;
}

function UiKit() {
  const [u, setU] = useState({ name: "My UI", style: "fantasy", main: "#8b5a2b", accent: "#e8c170", text: "#fff6e0", scale: 2 });
  const [preview, setPreview] = useState("");
  const [idea, setIdea] = useState("");
  const { busy, error, run } = useRun();
  useEffect(() => {
    const t = setTimeout(() => designApi.blob("/api/games/ui/preview", u).then((b) => setPreview((old) => { if (old) URL.revokeObjectURL(old); return URL.createObjectURL(b); })).catch(() => {}), 250);
    return () => clearTimeout(t);
  }, [u]);
  return <div className="card">
    <div className="row" style={{ gap: 8 }}><input style={{ flex: 1 }} value={idea} onChange={(e) => setIdea(e.target.value)} placeholder="Describe the look: icy elven kingdom, neon space station..." />
      <button className="btn" disabled={busy || idea.trim().length < 3} onClick={() => run(async () => setU(await req("POST", "/api/games/ui/describe", { text: idea })))}>Pick colours for me</button></div>
    <div className="row" style={{ gap: 10, flexWrap: "wrap", marginTop: 8 }}>
      <label>Name <input value={u.name} onChange={(e) => setU({ ...u, name: e.target.value })} /></label>
      <label>Style <select value={u.style} onChange={(e) => setU({ ...u, style: e.target.value })}>{["flat", "pixel", "fantasy", "scifi", "cute"].map((s) => <option key={s}>{s}</option>)}</select></label>
      {(["main", "accent", "text"] as const).map((k) => <label key={k}>{k} <input type="color" value={u[k]} onChange={(e) => setU({ ...u, [k]: e.target.value })} /></label>)}
      <label>Size <select value={u.scale} onChange={(e) => setU({ ...u, scale: +e.target.value })}>{[1, 2, 3, 4].map((s) => <option key={s} value={s}>{s}×</option>)}</select></label>
    </div>
    {preview && <img src={preview} alt="UI preview" style={{ maxWidth: "100%", marginTop: 8, imageRendering: u.style === "pixel" ? "pixelated" : "auto" }} />}
    <button className="btn primary" disabled={busy} onClick={() => run(() => designApi.download("/api/games/ui", u, `${u.name} UI kit.zip`))}>Download the kit</button>
    {error && <ErrorNote>{error}</ErrorNote>}
  </div>;
}

function Effects() {
  const [opts, setOpts] = useState<{ effects: string[]; effect_colors: Record<string, [string, string]> } | null>(null);
  const [e, setE] = useState({ kind: "fire", color: "", color2: "", frames: 16, size: 128, pixel: false, seed: 7 });
  const [preview, setPreview] = useState("");
  const { busy, error, run } = useRun();
  useEffect(() => { req<typeof opts>("GET", "/api/games/options").then(setOpts).catch(() => {}); }, []);
  useEffect(() => {
    const t = setTimeout(() => designApi.blob("/api/games/effect/preview", e).then((b) => setPreview((old) => { if (old) URL.revokeObjectURL(old); return URL.createObjectURL(b); })).catch(() => {}), 300);
    return () => clearTimeout(t);
  }, [e]);
  const base = opts?.effect_colors[e.kind] || ["#ffffff", "#888888"];
  return <div className="card">
    <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>{(opts?.effects || []).map((k) =>
      <button key={k} className={"chip small" + (e.kind === k ? " on" : "")} onClick={() => setE({ ...e, kind: k, color: "", color2: "" })}>{k}</button>)}</div>
    <div className="row" style={{ gap: 10, flexWrap: "wrap", marginTop: 8 }}>
      <label>Colour <input type="color" value={e.color || base[0]} onChange={(x) => setE({ ...e, color: x.target.value })} /></label>
      <label>Fades to <input type="color" value={e.color2 || base[1]} onChange={(x) => setE({ ...e, color2: x.target.value })} /></label>
      <label>Frames <input type="number" min={4} max={48} value={e.frames} onChange={(x) => setE({ ...e, frames: +x.target.value })} /></label>
      <label>Size <select value={e.size} onChange={(x) => setE({ ...e, size: +x.target.value })}>{[64, 128, 256, 512].map((s) => <option key={s} value={s}>{s}px</option>)}</select></label>
      <label><input type="checkbox" checked={e.pixel} onChange={(x) => setE({ ...e, pixel: x.target.checked })} /> Pixel art</label>
      <button className="btn small" onClick={() => setE({ ...e, seed: Math.floor(Math.random() * 99999) })}>Shuffle</button>
    </div>
    {preview && <div className="gm-effect"><img src={preview} alt="effect" style={{ imageRendering: e.pixel ? "pixelated" : "auto" }} /></div>}
    <button className="btn primary" disabled={busy} onClick={() => run(() => designApi.download("/api/games/effect", e, `${e.kind} effect.zip`))}>Download sprite sheet</button>
    {error && <ErrorNote>{error}</ErrorNote>}
  </div>;
}

function Roblox() {
  const [idea, setIdea] = useState("");
  const [kind, setKind] = useState("obby");
  const [stages, setStages] = useState(12);
  const { busy, error, run } = useRun();
  return <div className="card">
    <textarea className="tool-box" rows={4} value={idea} onChange={(e) => setIdea(e.target.value)} placeholder="A lava obby with coins and a timer, or a sword fighting arena with power-ups..." />
    <div className="row" style={{ gap: 10, flexWrap: "wrap", marginTop: 6 }}>
      <label>Start from <select value={kind} onChange={(e) => setKind(e.target.value)}><option value="obby">An obby course</option><option value="arena">An empty arena</option><option value="custom">Only my idea</option></select></label>
      {kind === "obby" && <label>Stages <input type="number" min={3} max={60} value={stages} onChange={(e) => setStages(+e.target.value)} /></label>}
      <button className="btn primary" disabled={busy || idea.trim().length < 3} onClick={() => run(() => designApi.download("/api/games/roblox", { idea, kind, stages, seed: Math.floor(Math.random() * 9999) }, "roblox game.zip"))}>{busy ? "Writing the scripts…" : "Make the place file"}</button>
    </div>
    {error && <ErrorNote>{error}</ErrorNote>}
    <ol className="muted small"><li>Open Roblox Studio → File → Open from File → game.rbxlx.</li><li>Press Play to test it.</li><li>Publishing is up to you. Burrow never publishes anything.</li></ol>
  </div>;
}

function LoopMusic() {
  const [idea, setIdea] = useState("");
  const [seconds, setSeconds] = useState(60);
  const [layers, setLayers] = useState(true);
  const [batch, setBatch] = useState<Batch | null>(null);
  const { busy, error, run } = useRun();
  return <div className="card">
    <input style={{ width: "100%" }} value={idea} onChange={(e) => setIdea(e.target.value)} placeholder="Spooky forest exploration, 8-bit chiptune..." />
    <div className="row" style={{ gap: 10, flexWrap: "wrap", marginTop: 6 }}>
      <label>Length <select value={seconds} onChange={(e) => setSeconds(+e.target.value)}>{[30, 60, 90, 120].map((s) => <option key={s} value={s}>{s} s</option>)}</select></label>
      <label><input type="checkbox" checked={layers} onChange={(e) => setLayers(e.target.checked)} /> Calm and intense layers</label>
      <button className="btn primary" disabled={busy || idea.trim().length < 3} onClick={() => run(async () => setBatch(await req<Batch>("POST", "/api/games/music", { idea, seconds, layers })))}>Make the music</button>
    </div>
    {error && <ErrorNote>{error}</ErrorNote>}
    {batch && <BatchView batch={batch} note="The download has seamless OGG and WAV loops, and with layers a small script for browser games and for Godot that fades between them." />}
    <Recent kind="music" />
  </div>;
}

type VLine = { character: string; voice: string; text: string; speed: number };

function Voices() {
  const [voices, setVoices] = useState<Voice[]>([]);
  const [installed, setInstalled] = useState(true);
  const [about, setAbout] = useState("");
  const [lines, setLines] = useState<VLine[]>([{ character: "Hero", voice: "am_adam", text: "Let's go!", speed: 1 }]);
  const { busy, error, run } = useRun();
  useEffect(() => { voiceApi.status().then((s) => { setVoices(s.voices); setInstalled(s.tts.installed); }).catch(() => {}); }, []);
  const up = (i: number, p: Partial<VLine>) => setLines(lines.map((l, k) => (k === i ? { ...l, ...p } : l)));
  return <div className="card">
    {!installed && <p className="muted">The read-aloud voices aren't installed yet: Settings → Voice → Install (small, runs on the processor).</p>}
    <div className="row" style={{ gap: 8 }}><input style={{ flex: 1 }} value={about} onChange={(e) => setAbout(e.target.value)} placeholder="The game and its characters: a grumpy blacksmith, a cheerful fairy guide..." />
      <button className="btn" disabled={busy || about.trim().length < 3} onClick={() => run(async () => setLines((await req<{ lines: VLine[] }>("POST", "/api/games/voices/write", { about, count: 20 })).lines))}>Write lines</button></div>
    <table className="mc-table"><thead><tr><th>Character</th><th>Voice</th><th>Line</th><th>Speed</th><th /></tr></thead><tbody>
      {lines.map((l, i) => <tr key={i}>
        <td><input value={l.character} onChange={(e) => up(i, { character: e.target.value })} /></td>
        <td><select value={l.voice} onChange={(e) => up(i, { voice: e.target.value })}>{voices.map((v) => <option key={v.id} value={v.id}>{v.name} ({v.accent}, {v.gender})</option>)}</select></td>
        <td><input value={l.text} onChange={(e) => up(i, { text: e.target.value })} /></td>
        <td><input type="number" min={0.6} max={1.5} step={0.1} value={l.speed} onChange={(e) => up(i, { speed: +e.target.value })} /></td>
        <td><button className="btn small" onClick={() => setLines(lines.filter((_, k) => k !== i))}>✕</button></td></tr>)}
    </tbody></table>
    <button className="btn small" onClick={() => setLines([...lines, { ...(lines[lines.length - 1] || { character: "Hero", voice: "am_adam", speed: 1 }), text: "" }])}>Add a line</button>
    <button className="btn primary" style={{ marginLeft: 8 }} disabled={busy || !installed || !lines.some((l) => l.text.trim())} onClick={() => run(() =>
      designApi.download("/api/games/voices", { lines: lines.filter((l) => l.text.trim()) }, "voice lines.zip"))}>{busy ? "Speaking…" : "Make the voice files"}</button>
    {error && <ErrorNote>{error}</ErrorNote>}
  </div>;
}

function Tiles() {
  const [theme, setTheme] = useState("grassy meadow");
  const [terrains, setTerrains] = useState("grass, dirt path, water, stone");
  const [size, setSize] = useState(32);
  const [pixel, setPixel] = useState(true);
  const [batch, setBatch] = useState<Batch | null>(null);
  const { busy, error, run } = useRun();
  return <div className="card">
    <label>Style <input value={theme} onChange={(e) => setTheme(e.target.value)} /></label>
    <label>Kinds of ground, in order (each one gets edges onto the one before) <input value={terrains} onChange={(e) => setTerrains(e.target.value)} /></label>
    <div className="row" style={{ gap: 10, marginTop: 6 }}>
      <label>Tile size <select value={size} onChange={(e) => setSize(+e.target.value)}>{[16, 32, 48, 64].map((s) => <option key={s} value={s}>{s}px</option>)}</select></label>
      <label><input type="checkbox" checked={pixel} onChange={(e) => setPixel(e.target.checked)} /> Pixel art</label>
      <button className="btn primary" disabled={busy} onClick={() => run(async () => setBatch(await req<Batch>("POST", "/api/games/tileset", { theme, terrains: terrains.split(",").map((t) => t.trim()).filter(Boolean).slice(0, 8), size, pixel })))}>Draw the tiles</button>
    </div>
    {error && <ErrorNote>{error}</ErrorNote>}
    {batch && <BatchView batch={batch} note="The download has each tile, 16 in-between tiles for every pair, the whole tileset, and a Tiled .tsx file." />}
    <Recent kind="tileset" />
  </div>;
}

function Icons() {
  const [theme, setTheme] = useState("");
  const [names, setNames] = useState("");
  const [count, setCount] = useState(16);
  const [style, setStyle] = useState("painted");
  const [batch, setBatch] = useState<Batch | null>(null);
  const { busy, error, run } = useRun();
  return <div className="card">
    <label>Theme <input value={theme} onChange={(e) => setTheme(e.target.value)} placeholder="fantasy RPG potions and weapons" /></label>
    <label>Icons (optional, with commas; empty: the chat model picks) <input value={names} onChange={(e) => setNames(e.target.value)} /></label>
    <div className="row" style={{ gap: 10, marginTop: 6 }}>
      <label>How many <input type="number" min={1} max={48} value={count} onChange={(e) => setCount(+e.target.value)} /></label>
      <label>Style <select value={style} onChange={(e) => setStyle(e.target.value)}>{["painted", "pixel", "flat"].map((s) => <option key={s}>{s}</option>)}</select></label>
      <button className="btn primary" disabled={busy || theme.trim().length < 2} onClick={() => run(async () => setBatch(await req<Batch>("POST", "/api/games/icons", { theme, count, style, names: names.split(",").map((n) => n.trim()).filter(Boolean) })))}>Draw the icons</button>
    </div>
    {error && <ErrorNote>{error}</ErrorNote>}
    {batch && <BatchView batch={batch} />}
    <Recent kind="icons" />
  </div>;
}

function Sounds() {
  const [theme, setTheme] = useState("");
  const [names, setNames] = useState("");
  const [count, setCount] = useState(10);
  const [batch, setBatch] = useState<Batch | null>(null);
  const { busy, error, run } = useRun();
  return <div className="card">
    <label>The game <input value={theme} onChange={(e) => setTheme(e.target.value)} placeholder="a cartoon platformer with a bouncy frog" /></label>
    <label>Sounds (optional, with commas) <input value={names} onChange={(e) => setNames(e.target.value)} placeholder="jump, coin, hurt, win" /></label>
    <div className="row" style={{ gap: 10, marginTop: 6 }}>
      <label>How many <input type="number" min={1} max={30} value={count} onChange={(e) => setCount(+e.target.value)} /></label>
      <button className="btn primary" disabled={busy || theme.trim().length < 2} onClick={() => run(async () => setBatch(await req<Batch>("POST", "/api/games/sounds", { theme, count, names: names.split(",").map((n) => n.trim()).filter(Boolean) })))}>Make the sounds</button>
    </div>
    {error && <ErrorNote>{error}</ErrorNote>}
    {batch && <BatchView batch={batch} note="Sounds need the Sound effects engine (Music & sounds page). The download has OGG and WAV files, trimmed and evened out." />}
    <Recent kind="sounds" />
  </div>;
}
