import { useEffect, useRef, useState } from "react";
import { askYes } from "../components/Ask";

import { req, thumbUrl } from "../api";
import { ErrorNote } from "../components/CopyForClaude";
import { designApi, saveBlob } from "../design";
import { Picker } from "./Studio";

type Go = (page: string, id?: string) => void;
type Tab = "pack" | "build" | "mob" | "world" | "quests" | "bedrock" | "server" | "modpack" | "page" | "translate";
const TABS: [Tab, string, string][] = [
  ["pack", "Resource pack", "Pick a theme and the blocks and items to redraw. Each one is drawn in the same style and the pack downloads ready to use."],
  ["build", "Build it in Minecraft", "A picture as pixel art, or a 3D model as a statue, made of real blocks. One command builds it where you stand."],
  ["mob", "Mob maker", "Java: a stronger, named version of an existing mob. Bedrock: a brand new mob is on the Bedrock add-ons tab."],
  ["world", "Biomes and dimensions", "Your own biomes (sky, water and grass colours, trees, ores, mobs) and a dimension to visit with one command."],
  ["quests", "Quest book", "Quests as advancements with rewards, plus a book that lists them. Describe a quest line and the chat model writes it."],
  ["bedrock", "Bedrock add-ons", "Items, food, blocks and new mobs for Bedrock (Windows, phones, consoles) as one .mcaddon: double-click to install."],
  ["server", "Server", "A Minecraft server on this PC in one click, for you and friends. It only runs while you keep it on."],
  ["modpack", "Modpack maker", "Pick mods from Modrinth. Burrow adds the mods they need and makes a .mrpack for Prism Launcher or the Modrinth App."],
  ["page", "Mod page", "Description, summary, tags, icon and pictures for Modrinth or CurseForge in one folder. Burrow never uploads anything."],
  ["translate", "Translate your mod", "Your mod's language file in up to 20 languages. Codes like %s are checked and kept."],
];
type Opts = { versions: string[]; newest: string; rp_blocks: string[]; rp_items: string[]; mobs: string[]; languages: Record<string, string>; features: string[] };
const err = (e: unknown) => (e as Error).message || "Something went wrong.";
const nice = (s: string) => s.replace(/_/g, " ");

function useOpts() {
  const [o, setO] = useState<Opts | null>(null);
  useEffect(() => { req<Opts>("GET", "/api/mc/options").then(setO).catch(() => {}); }, []);
  return o;
}

function Version({ value, onChange, opts, max }: { value: string; onChange: (v: string) => void; opts: Opts | null; max?: string }) {
  // Before the options arrive (or if they fail) opts is null: never read from it here, or the whole app goes blank.
  const all = opts?.versions?.length ? opts.versions : ["1.21.1"];
  const cap = max ? all.indexOf(max) : -1;
  const list = all.filter((v) => cap < 0 || all.indexOf(v) <= cap);
  return <label className="row" style={{ gap: 6 }}>Minecraft <select value={value} onChange={(e) => onChange(e.target.value)}>
    {list.map((v) => <option key={v}>{v}</option>)}</select></label>;
}

function Chips({ all, on, set }: { all: string[]; on: string[]; set: (x: string[]) => void }) {
  return <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>{all.map((x) =>
    <button key={x} className={"chip small" + (on.includes(x) ? " on" : "")}
      onClick={() => set(on.includes(x) ? on.filter((y) => y !== x) : [...on, x])}>{nice(x)}</button>)}</div>;
}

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

/** v0.71.0 Minecraft page. */
export function MinecraftPage({ id }: { id: string | null; go: Go }) {
  const [tab, setTab] = useState<Tab>(() => (TABS.some(([k]) => k === id) ? id as Tab : "pack"));
  const opts = useOpts();
  const info = TABS.find(([k]) => k === tab)!;
  return <div className="page calm-page"><div className="calm-inner wide">
    <div className="calm-head"><h1>Minecraft</h1></div>
    <p className="calm-lead">Packs, builds, mobs, worlds, quests, add-ons, servers and modpacks. Mods themselves are made on the Code page.</p>
    <div className="tabs" style={{ flexWrap: "wrap" }}>
      {TABS.map(([k, l]) => <button key={k} className={tab === k ? "on" : ""} onClick={() => { setTab(k); window.location.hash = `#/minecraft/${k}`; }}>{l}</button>)}
    </div>
    <p className="muted small">{info[2]}</p>
    {tab === "pack" && <Pack opts={opts} />}
    {tab === "build" && <Build opts={opts} />}
    {tab === "mob" && <JavaMob opts={opts} />}
    {tab === "world" && <World opts={opts} />}
    {tab === "quests" && <Quests opts={opts} />}
    {tab === "bedrock" && <Bedrock />}
    {tab === "server" && <Server />}
    {tab === "modpack" && <Modpack />}
    {tab === "page" && <ModPage />}
    {tab === "translate" && <Translate opts={opts} />}
  </div></div>;
}

type RPack = { id: string; theme: string; done: number; parts: { name: string; kind: string; state?: string; image?: string }[] };

function Pack({ opts }: { opts: Opts | null }) {
  const [theme, setTheme] = useState("cozy autumn");
  const [blocks, setBlocks] = useState<string[]>(["stone", "oak_planks", "grass_block_top", "cobblestone"]);
  const [items, setItems] = useState<string[]>(["apple", "diamond", "diamond_sword"]);
  const [version, setVersion] = useState("1.21.1");
  const [size, setSize] = useState(16);
  const [pack, setPack] = useState<RPack | null>(null);
  const { busy, error, run } = useRun();
  useEffect(() => {
    if (!pack || pack.done >= pack.parts.length) return;
    const t = setTimeout(() => req<RPack>("GET", `/api/mc/resourcepack/${pack.id}`).then(setPack).catch(() => {}), 3000);
    return () => clearTimeout(t);
  }, [pack]);
  return <div className="card">
    <label>Theme <input value={theme} onChange={(e) => setTheme(e.target.value)} placeholder="cozy autumn, neon cyberpunk, candy..." /></label>
    <h4>Blocks</h4><Chips all={opts?.rp_blocks || []} on={blocks} set={setBlocks} />
    <h4>Items</h4><Chips all={opts?.rp_items || []} on={items} set={setItems} />
    <div className="row" style={{ gap: 12, marginTop: 8 }}>
      <Version value={version} onChange={setVersion} opts={opts} />
      <label className="row" style={{ gap: 6 }}>Size <select value={size} onChange={(e) => setSize(+e.target.value)}>
        {[16, 32, 64].map((s) => <option key={s} value={s}>{s}×{s}</option>)}</select></label>
      <button className="btn primary" disabled={busy || !theme.trim()} onClick={() => run(async () =>
        setPack(await req<RPack>("POST", "/api/mc/resourcepack", { theme, blocks, items, version, size })))}>Draw the pack</button>
    </div>
    {error && <ErrorNote>{error}</ErrorNote>}
    {pack && <div style={{ marginTop: 10 }}>
      <p>{pack.done} of {pack.parts.length} drawn{pack.done < pack.parts.length ? " (one at a time)…" : "."}</p>
      <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>{pack.parts.map((p) => <div key={p.kind + p.name} className="mc-tile">
        {p.image ? <img src={thumbUrl(p.image)} alt="" /> : <span className="muted small">…</span>}<span className="small">{nice(p.name)}</span></div>)}</div>
      <a className="btn" href={`/api/mc/resourcepack/${pack.id}/zip`} style={{ marginTop: 8 }}>Download pack{pack.done < pack.parts.length ? " (what's done so far)" : ""}</a>
      <p className="muted small">In Minecraft: Options → Resource Packs → Open Pack Folder, drop the ZIP in, then move it to the right-hand list.</p>
    </div>}
  </div>;
}

type Fig = { id: string; kind: string; title: string };

function Build({ opts }: { opts: Opts | null }) {
  const [mode, setMode] = useState<"pixel" | "statue">("pixel");
  const [picked, setPicked] = useState<string[]>([]);
  const [figs, setFigs] = useState<Fig[]>([]);
  const [fig, setFig] = useState("");
  const [width, setWidth] = useState(64);
  const [height, setHeight] = useState(32);
  const [upright, setUpright] = useState(true);
  const [palette, setPalette] = useState("all");
  const [version, setVersion] = useState("1.21.1");
  const { busy, error, run } = useRun();
  useEffect(() => { req<Fig[]>("GET", "/api/figures").then(setFigs).catch(() => {}); }, []);
  return <div className="card">
    <div className="tabs"><button className={mode === "pixel" ? "on" : ""} onClick={() => setMode("pixel")}>Picture → pixel art</button>
      <button className={mode === "statue" ? "on" : ""} onClick={() => setMode("statue")}>3D model → statue</button></div>
    {mode === "pixel" ? <>
      <Picker picked={picked} onPick={setPicked} />
      <div className="row" style={{ gap: 12, flexWrap: "wrap" }}>
        <label>Width in blocks <input type="number" min={8} max={256} value={width} onChange={(e) => setWidth(+e.target.value)} /></label>
        <label><input type="checkbox" checked={upright} onChange={(e) => setUpright(e.target.checked)} /> Standing wall (off: flat on the ground)</label>
        <label>Blocks <select value={palette} onChange={(e) => setPalette(e.target.value)}>
          {["all", "wool", "concrete", "terracotta"].map((p) => <option key={p}>{p}</option>)}</select></label>
      </div>
    </> : <>
      {figs.length ? <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>{figs.slice(0, 60).map((f) =>
        <button key={f.id} className={"chip small" + (fig === f.id ? " on" : "")} onClick={() => setFig(f.id)}>{f.title || f.kind}</button>)}</div>
        : <p className="muted small">No 3D models yet. Make one on the 3D page.</p>}
      <label>Height in blocks <input type="number" min={8} max={160} value={height} onChange={(e) => setHeight(+e.target.value)} /></label>
    </>}
    <div className="row" style={{ gap: 12, marginTop: 8 }}>
      <Version value={version} onChange={setVersion} opts={opts} />
      <button className="btn primary" disabled={busy || (mode === "pixel" ? !picked.length : !fig)} onClick={() => run(() => mode === "pixel"
        ? designApi.download("/api/mc/build/pixel", { image_id: picked[0], width, upright, palette, version }, "pixel art build.zip")
        : designApi.download("/api/mc/build/statue", { figure_id: fig, height, version }, "statue build.zip"))}>Make the data pack</button>
    </div>
    {error && <ErrorNote>{error}</ErrorNote>}
    <ol className="muted small"><li>Singleplayer → your world → Edit → Open World Folder → datapacks, and drop the ZIP in.</li>
      <li>In the game type <code>/reload</code>, stand where it should start, and type the command from the README (cheats on).</li>
      <li>The ZIP also lists how many of each block it uses, for survival builds.</li></ol>
  </div>;
}

function JavaMob({ opts }: { opts: Opts | null }) {
  const [b, setB] = useState({ name: "Big Bob", base: "zombie", health: 60, speed: 1.2, damage: 6, size: 1.5, holding: "iron_axe", glowing: false });
  const [version, setVersion] = useState("1.21.1");
  const { busy, error, run } = useRun();
  const num = (k: keyof typeof b, label: string, min: number, max: number, step = 1) => <label>{label}
    <input type="number" min={min} max={max} step={step} value={b[k] as number} onChange={(e) => setB({ ...b, [k]: +e.target.value })} /></label>;
  return <div className="card">
    <div className="row" style={{ gap: 12, flexWrap: "wrap" }}>
      <label>Name <input value={b.name} onChange={(e) => setB({ ...b, name: e.target.value })} /></label>
      <label>Based on <select value={b.base} onChange={(e) => setB({ ...b, base: e.target.value })}>{(opts?.mobs || []).map((m) => <option key={m} value={m}>{nice(m)}</option>)}</select></label>
      {num("health", "Health", 1, 1024)}{num("speed", "Speed ×", 0.2, 4, 0.1)}{num("damage", "Damage", 0, 100)}{num("size", "Size ×", 0.25, 4, 0.25)}
      <label>Holding <input value={b.holding} onChange={(e) => setB({ ...b, holding: e.target.value })} placeholder="iron_sword" /></label>
      <label><input type="checkbox" checked={b.glowing} onChange={(e) => setB({ ...b, glowing: e.target.checked })} /> Glowing outline</label>
    </div>
    <div className="row" style={{ gap: 12, marginTop: 8 }}><Version value={version} onChange={setVersion} opts={opts} />
      <button className="btn primary" disabled={busy || !b.name.trim()} onClick={() => run(() => designApi.download("/api/mc/mob/java", { ...b, version }, `${b.name} mob.zip`))}>Make the data pack</button></div>
    {error && <ErrorNote>{error}</ErrorNote>}
    <p className="muted small">Size works on 1.20.5 and newer. For a mob with its own shape and texture, use Bedrock add-ons.</p>
  </div>;
}

type Biome = { name: string; sky: string; fog: string; water: string; grass: string; foliage: string; temperature: number; rain: boolean; features: string[]; mobs: string[] };
const newBiome = (): Biome => ({ name: "New biome", sky: "#78a7ff", fog: "#c0d8ff", water: "#3f76e4", grass: "#79c05a", foliage: "#59ae30", temperature: 0.8, rain: true, features: ["ores", "oak trees", "flowers", "grass"], mobs: ["cow", "sheep", "zombie", "skeleton"] });
const MOBS = ["cow", "sheep", "pig", "chicken", "rabbit", "fox", "wolf", "horse", "zombie", "skeleton", "spider", "creeper", "enderman", "slime", "witch", "bat", "cod", "squid"];

function World({ opts }: { opts: Opts | null }) {
  const [name, setName] = useState("My world");
  const [biomes, setBiomes] = useState<Biome[]>([newBiome()]);
  const [dimension, setDimension] = useState(true);
  const [version, setVersion] = useState("1.21.1");
  const [idea, setIdea] = useState("");
  const { busy, error, run } = useRun();
  const set = (i: number, p: Partial<Biome>) => setBiomes(biomes.map((b, k) => (k === i ? { ...b, ...p } : b)));
  return <div className="card">
    <div className="row" style={{ gap: 8 }}><input style={{ flex: 1 }} value={idea} onChange={(e) => setIdea(e.target.value)} placeholder="Describe it: glowing mushroom swamps and a frozen pink forest..." />
      <button className="btn" disabled={busy || idea.trim().length < 3} onClick={() => run(async () => {
        const r = await req<{ name: string; biomes: Biome[] }>("POST", "/api/mc/world/describe", { text: idea });
        setName(r.name); setBiomes(r.biomes.map((b) => ({ ...newBiome(), ...b })));
      })}>Fill in from description</button></div>
    <label>Name <input value={name} onChange={(e) => setName(e.target.value)} /></label>
    {biomes.map((b, i) => <div key={i} className="card" style={{ marginTop: 8 }}>
      <div className="row" style={{ gap: 10, flexWrap: "wrap" }}>
        <input value={b.name} onChange={(e) => set(i, { name: e.target.value })} />
        {(["sky", "fog", "water", "grass", "foliage"] as const).map((k) => <label key={k} className="row" style={{ gap: 4 }}>{k}
          <input type="color" value={b[k] || "#79c05a"} onChange={(e) => set(i, { [k]: e.target.value })} /></label>)}
        <label>Warmth <input type="range" min={-1} max={2} step={0.1} value={b.temperature} onChange={(e) => set(i, { temperature: +e.target.value })} /></label>
        <label><input type="checkbox" checked={b.rain} onChange={(e) => set(i, { rain: e.target.checked })} /> Rain/snow</label>
        {biomes.length > 1 && <button className="btn small" onClick={() => setBiomes(biomes.filter((_, k) => k !== i))}>Remove</button>}
      </div>
      <h4>Has</h4><Chips all={opts?.features || []} on={b.features} set={(f) => set(i, { features: f })} />
      <h4>Mobs</h4><Chips all={MOBS} on={b.mobs} set={(m) => set(i, { mobs: m })} />
    </div>)}
    {biomes.length < 8 && <button className="btn small" onClick={() => setBiomes([...biomes, newBiome()])}>Add a biome</button>}
    <div className="row" style={{ gap: 12, marginTop: 8 }}>
      <label><input type="checkbox" checked={dimension} onChange={(e) => setDimension(e.target.checked)} /> Put them in a new dimension</label>
      <Version value={version} onChange={setVersion} opts={opts} max="1.21.10" />
      <button className="btn primary" disabled={busy} onClick={() => run(() => designApi.download("/api/mc/world", { name, biomes, dimension, version }, `${name} worldgen.zip`))}>Make the data pack</button>
    </div>
    {error && <ErrorNote>{error}</ErrorNote>}
    <p className="muted small">Add it while making a NEW world: Create New World → More → Data Packs. Then <code>/function &lt;name&gt;:go</code> takes you there.</p>
  </div>;
}

type Quest = { title: string; task: string; target: string; count: number; reward_item: string; reward_count: number; xp: number };
const newQuest = (): Quest => ({ title: "", task: "get", target: "", count: 1, reward_item: "", reward_count: 1, xp: 0 });

function Quests({ opts }: { opts: Opts | null }) {
  const [name, setName] = useState("Quests");
  const [quests, setQuests] = useState<Quest[]>([newQuest()]);
  const [inOrder, setInOrder] = useState(true);
  const [version, setVersion] = useState("1.21.1");
  const [idea, setIdea] = useState("");
  const { busy, error, run } = useRun();
  const set = (i: number, p: Partial<Quest>) => setQuests(quests.map((q, k) => (k === i ? { ...q, ...p } : q)));
  return <div className="card">
    <div className="row" style={{ gap: 8 }}><input style={{ flex: 1 }} value={idea} onChange={(e) => setIdea(e.target.value)} placeholder="Describe a quest line: from first tools to beating the Ender Dragon..." />
      <button className="btn" disabled={busy || idea.trim().length < 3} onClick={() => run(async () => {
        const r = await req<{ name: string; quests: Quest[] }>("POST", "/api/mc/quests/describe", { text: idea });
        setName(r.name); setQuests(r.quests);
      })}>Write the quests</button></div>
    <label>Book name <input value={name} onChange={(e) => setName(e.target.value)} /></label>
    <table className="mc-table"><thead><tr><th>Quest</th><th>Task</th><th>What (id)</th><th>How many</th><th>Reward</th><th>×</th><th>XP</th><th /></tr></thead>
      <tbody>{quests.map((q, i) => <tr key={i}>
        <td><input value={q.title} onChange={(e) => set(i, { title: e.target.value })} /></td>
        <td><select value={q.task} onChange={(e) => set(i, { task: e.target.value })}><option value="get">Get</option><option value="kill">Defeat</option><option value="visit">Find biome</option></select></td>
        <td><input value={q.target} onChange={(e) => set(i, { target: e.target.value })} placeholder="diamond, zombie, desert" /></td>
        <td><input type="number" min={1} value={q.count} onChange={(e) => set(i, { count: +e.target.value })} /></td>
        <td><input value={q.reward_item} onChange={(e) => set(i, { reward_item: e.target.value })} /></td>
        <td><input type="number" min={1} max={64} value={q.reward_count} onChange={(e) => set(i, { reward_count: +e.target.value })} /></td>
        <td><input type="number" min={0} value={q.xp} onChange={(e) => set(i, { xp: +e.target.value })} /></td>
        <td><button className="btn small" onClick={() => setQuests(quests.filter((_, k) => k !== i))}>✕</button></td></tr>)}</tbody></table>
    <button className="btn small" onClick={() => setQuests([...quests, newQuest()])}>Add a quest</button>
    <div className="row" style={{ gap: 12, marginTop: 8 }}>
      <label><input type="checkbox" checked={inOrder} onChange={(e) => setInOrder(e.target.checked)} /> One after another</label>
      <Version value={version} onChange={setVersion} opts={opts} />
      <button className="btn primary" disabled={busy || !quests.some((q) => q.title && q.target)} onClick={() => run(() => designApi.download("/api/mc/quests",
        { name, quests: quests.filter((q) => q.title && q.target), in_order: inOrder, version }, `${name} quests.zip`))}>Make the data pack</button>
    </div>
    {error && <ErrorNote>{error}</ErrorNote>}
  </div>;
}

type Thing = { name: string; kind: string; image_id: string; light: number; food: number };
type BMob = { name: string; image_id: string; shape: string; health: number; speed: number; hostile: boolean; damage: number; size: number };

function Bedrock() {
  const [name, setName] = useState("My add-on");
  const [things, setThings] = useState<Thing[]>([]);
  const [mobs, setMobs] = useState<BMob[]>([]);
  const [picked, setPicked] = useState<string[]>([]);
  const [kind, setKind] = useState("item");
  const [label, setLabel] = useState("");
  const { busy, error, run } = useRun();
  return <div className="card">
    <label>Add-on name <input value={name} onChange={(e) => setName(e.target.value)} /></label>
    <p className="muted small">Pick a picture, give it a name, and add it as an item, food, block or mob. Pictures are turned into Minecraft-style textures.</p>
    <Picker picked={picked} onPick={setPicked} />
    <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
      <input value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Name (Ruby, Glow Lamp, Moss Bear...)" />
      <select value={kind} onChange={(e) => setKind(e.target.value)}><option value="item">Item</option><option value="food">Food</option>
        <option value="block">Block</option><option value="mob">Mob</option></select>
      <button className="btn" disabled={!label.trim() || (!picked.length && kind !== "mob")} onClick={() => {
        if (kind === "mob") setMobs([...mobs, { name: label, image_id: picked[0] || "", shape: "four_legs", health: 20, speed: 0.25, hostile: false, damage: 3, size: 1 }]);
        else setThings([...things, { name: label, kind, image_id: picked[0], light: 0, food: 4 }]);
        setLabel("");
      }}>Add</button></div>
    {things.map((t, i) => <div key={"t" + i} className="row" style={{ gap: 8, marginTop: 6 }}>
      <b>{t.name}</b><span className="muted">{t.kind}</span>
      {t.kind === "block" && <label>Light <input type="number" min={0} max={15} value={t.light} onChange={(e) => setThings(things.map((x, k) => k === i ? { ...x, light: +e.target.value } : x))} /></label>}
      {t.kind === "food" && <label>Hunger filled <input type="number" min={1} max={20} value={t.food} onChange={(e) => setThings(things.map((x, k) => k === i ? { ...x, food: +e.target.value } : x))} /></label>}
      <button className="btn small" onClick={() => setThings(things.filter((_, k) => k !== i))}>Remove</button></div>)}
    {mobs.map((m, i) => { const up = (p: Partial<BMob>) => setMobs(mobs.map((x, k) => k === i ? { ...x, ...p } : x));
      return <div key={"m" + i} className="row" style={{ gap: 8, marginTop: 6, flexWrap: "wrap" }}>
        <b>{m.name}</b><span className="muted">mob</span>
        <select value={m.shape} onChange={(e) => up({ shape: e.target.value })}><option value="four_legs">Four legs</option><option value="two_legs">Two legs</option><option value="blob">Blob</option></select>
        <label>Health <input type="number" min={1} max={1000} value={m.health} onChange={(e) => up({ health: +e.target.value })} /></label>
        <label>Size <input type="number" min={0.3} max={4} step={0.1} value={m.size} onChange={(e) => up({ size: +e.target.value })} /></label>
        <label><input type="checkbox" checked={m.hostile} onChange={(e) => up({ hostile: e.target.checked })} /> Attacks players</label>
        <button className="btn small" onClick={() => setMobs(mobs.filter((_, k) => k !== i))}>Remove</button></div>; })}
    <button className="btn primary" style={{ marginTop: 10 }} disabled={busy || (!things.length && !mobs.length)}
      onClick={() => run(() => designApi.download("/api/mc/bedrock", { name, things, mobs }, `${name}.mcaddon`))}>Make the .mcaddon</button>
    {error && <ErrorNote>{error}</ErrorNote>}
    <p className="muted small">Double-click the .mcaddon to install it, then turn on both packs in your world's settings. New mobs have spawn eggs.</p>
  </div>;
}

type Srv = { id: string; name: string; version: string; kind: string; ram_mb: number; state: string; error?: string; live: string; status?: string; players?: string[]; note?: string };

function Server() {
  const [list, setList] = useState<Srv[]>([]);
  const [versions, setVersions] = useState<string[]>([]);
  const [b, setB] = useState({ name: "My server", version: "", kind: "fabric", ram_mb: 4096, eula: false, gamemode: "survival", difficulty: "normal", max_players: 8, whitelist: "" });
  const [open, setOpen] = useState("");
  const { busy, error, run } = useRun();
  const load = () => req<Srv[]>("GET", "/api/mc/servers").then(setList).catch(() => {});
  useEffect(() => { load(); req<{ latest: string; versions: string[] }>("GET", "/api/mc/server/versions").then((r) => { setVersions(r.versions); setB((x) => ({ ...x, version: r.latest })); }).catch(() => {}); }, []);
  useEffect(() => { const t = setInterval(load, 4000); return () => clearInterval(t); }, []);
  return <div>
    {list.map((s) => <div key={s.id} className="card">
      <div className="row" style={{ gap: 10, alignItems: "center", flexWrap: "wrap" }}>
        <b>{s.name}</b><span className="muted">{s.kind} {s.version}</span>
        <span className={"pill" + (s.live === "running" ? " on" : "")}>{s.state === "error" ? "Failed" : s.live === "getting" ? s.status : s.live}</span>
        {s.players?.length ? <span className="small">Playing: {s.players.join(", ")}</span> : null}
        {s.state === "ready" && s.live === "stopped" && <button className="btn primary small" disabled={busy} onClick={() => run(async () => { await req("POST", `/api/mc/server/${s.id}/start`); setOpen(s.id); load(); })}>Start</button>}
        {(s.live === "running" || s.live === "starting") && <button className="btn small" disabled={busy} onClick={() => run(async () => { await req("POST", `/api/mc/server/${s.id}/stop`); load(); })}>Stop (saves first)</button>}
        <button className="btn small" onClick={() => setOpen(open === s.id ? "" : s.id)}>{open === s.id ? "Hide" : "Console and settings"}</button>
      </div>
      {s.error && <ErrorNote>{s.error}</ErrorNote>}
      {s.note && <p className="muted small">{s.note}</p>}
      {open === s.id && <Console sid={s.id} onDeleted={() => { setOpen(""); load(); }} />}
    </div>)}
    <div className="card">
      <h3>New server</h3>
      <div className="row" style={{ gap: 12, flexWrap: "wrap" }}>
        <label>Name <input value={b.name} onChange={(e) => setB({ ...b, name: e.target.value })} /></label>
        <label>Minecraft <select value={b.version} onChange={(e) => setB({ ...b, version: e.target.value })}>{versions.map((v) => <option key={v}>{v}</option>)}</select></label>
        <label>Type <select value={b.kind} onChange={(e) => setB({ ...b, kind: e.target.value })}><option value="fabric">Fabric (mods work)</option><option value="vanilla">Plain Minecraft</option></select></label>
        <label>Memory <select value={b.ram_mb} onChange={(e) => setB({ ...b, ram_mb: +e.target.value })}>{[2048, 3072, 4096, 6144, 8192].map((m) => <option key={m} value={m}>{m / 1024} GB</option>)}</select></label>
        <label>Mode <select value={b.gamemode} onChange={(e) => setB({ ...b, gamemode: e.target.value })}>{["survival", "creative", "adventure"].map((m) => <option key={m}>{m}</option>)}</select></label>
        <label>Difficulty <select value={b.difficulty} onChange={(e) => setB({ ...b, difficulty: e.target.value })}>{["peaceful", "easy", "normal", "hard"].map((m) => <option key={m}>{m}</option>)}</select></label>
        <label>Only these players (optional) <input value={b.whitelist} onChange={(e) => setB({ ...b, whitelist: e.target.value })} placeholder="names, with spaces between" /></label>
      </div>
      <label style={{ marginTop: 8 }}><input type="checkbox" checked={b.eula} onChange={(e) => setB({ ...b, eula: e.target.checked })} /> I accept the <a href="https://aka.ms/MinecraftEULA" target="_blank" rel="noreferrer">Minecraft EULA</a></label>
      <button className="btn primary" disabled={busy || !b.eula || !b.version} onClick={() => run(async () => {
        await req("POST", "/api/mc/server", { ...b, whitelist: b.whitelist.split(/[\s,]+/).filter(Boolean) }); load();
      })}>Make the server</button>
      {error && <ErrorNote>{error}</ErrorNote>}
      <p className="muted small">Burrow downloads the official server and the right Java once. At first only this PC can join; open it to friends on your
        Wi-Fi under Console and settings, and Burrow asks you first. To play from outside your home, your router needs port 25565 forwarded to this PC. The server never starts with Windows, only when you press Start.</p>
    </div>
  </div>;
}

function Console({ sid, onDeleted }: { sid: string; onDeleted: () => void }) {
  const [lines, setLines] = useState<string[]>([]);
  const [cmd, setCmd] = useState("");
  const [info, setInfo] = useState<{ address: string; open: boolean; mods: string[]; datapacks: string[]; properties: Record<string, string> } | null>(null);
  const next = useRef(0);
  const fileRef = useRef<HTMLInputElement>(null);
  const { busy, error, run } = useRun();
  const loadInfo = () => req<typeof info>("GET", `/api/mc/server/${sid}/settings`).then(setInfo).catch(() => {});
  useEffect(() => {
    loadInfo();
    const tick = () => req<{ lines: string[]; next: number }>("GET", `/api/mc/server/${sid}/log?since=${next.current}`).then((r) => {
      setLines((l) => (next.current && r.next ? [...l, ...r.lines] : r.lines).slice(-400)); next.current = r.next;
    }).catch(() => {});
    tick(); const t = setInterval(tick, 2000); return () => clearInterval(t);
  }, [sid]); // eslint-disable-line react-hooks/exhaustive-deps
  const add = (f: File | undefined) => f && run(async () => {
    const r = await fetch(`/api/mc/server/${sid}/add?name=${encodeURIComponent(f.name)}`, { method: "POST", body: f });
    if (!r.ok) throw new Error(((await r.json().catch(() => ({}))) as { detail?: string }).detail || "Couldn't add it.");
    loadInfo();
  });
  return <div style={{ marginTop: 8 }}>
    {info && <p className="small">{info.open ? <>Friends on your network join with <b>{info.address}</b>.</> : <>Only this PC can join (address <b>localhost</b>).</>}{" "}
      <button className="btn small" onClick={async () => {
        if (!info.open && !(await askYes("Let friends join?", "Let other devices on your home network join this server? Restart the server after.", { yes: "Let them join" }))) return;
        run(async () => { await req("POST", `/api/mc/server/${sid}/network`, { open: !info.open, confirmed: true }); loadInfo(); });
      }}>{info.open ? "Only this PC" : "Let friends on my network join"}</button>
      {" "}Mods: {info.mods.length || "none"} · Data packs: {info.datapacks.length || "none"}</p>}
    <pre className="mc-console">{lines.join("\n")}</pre>
    <div className="row" style={{ gap: 8 }}>
      <input style={{ flex: 1 }} value={cmd} onChange={(e) => setCmd(e.target.value)} placeholder="Command, e.g. op YourName, time set day, weather clear"
        onKeyDown={(e) => { if (e.key === "Enter" && cmd.trim()) run(async () => { await req("POST", `/api/mc/server/${sid}/command`, { command: cmd }); setCmd(""); }); }} />
    </div>
    <div className="row" style={{ gap: 8, marginTop: 6, flexWrap: "wrap" }}>
      <button className="btn small" onClick={() => fileRef.current?.click()}>Add a mod, data pack or .mrpack</button>
      <input ref={fileRef} type="file" accept=".jar,.zip,.mrpack" hidden onChange={(e) => add(e.target.files?.[0])} />
      <a className="btn small" href={`/api/mc/server/${sid}/backup`}>Download the world</a>
      <button className="btn small danger" onClick={async () => { if (await askYes("Delete this server?", "Delete this server and its world? This can't be undone.", { yes: "Delete", danger: true })) run(async () => { await req("DELETE", `/api/mc/server/${sid}`); onDeleted(); }); }}>Delete</button>
    </div>
    {error && <ErrorNote>{error}</ErrorNote>}
  </div>;
}

type Hit = { id: string; slug: string; title: string; about: string; icon: string; downloads: number };

function Modpack() {
  const [q, setQ] = useState("");
  const [loader, setLoader] = useState("fabric");
  const [version, setVersion] = useState("1.21.1");
  const [hits, setHits] = useState<Hit[]>([]);
  const [chosen, setChosen] = useState<Hit[]>([]);
  const [name, setName] = useState("My modpack");
  const [notes, setNotes] = useState<string[]>([]);
  const { busy, error, run } = useRun();
  const search = () => run(async () => setHits(await req<Hit[]>("GET", `/api/mc/modrinth/search?q=${encodeURIComponent(q)}&loader=${loader}&version=${version}`)));
  return <div className="card">
    <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
      <select value={loader} onChange={(e) => setLoader(e.target.value)}><option value="fabric">Fabric</option><option value="neoforge">NeoForge</option><option value="quilt">Quilt</option></select>
      <input value={version} onChange={(e) => setVersion(e.target.value)} style={{ width: 90 }} />
      <input style={{ flex: 1 }} value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && search()} placeholder="Search Modrinth (empty: most popular)" />
      <button className="btn" disabled={busy} onClick={search}>Search</button>
    </div>
    <div className="mc-hits">{hits.map((h) => <div key={h.id} className="row" style={{ gap: 8, alignItems: "center" }}>
      {h.icon && <img src={h.icon} alt="" width={32} height={32} />}
      <div style={{ flex: 1 }}><b>{h.title}</b><div className="muted small">{h.about}</div></div>
      <button className="btn small" disabled={chosen.some((c) => c.id === h.id)} onClick={() => setChosen([...chosen, h])}>Add</button></div>)}</div>
    {chosen.length > 0 && <>
      <h4>In the pack ({chosen.length})</h4>
      <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>{chosen.map((c) => <button key={c.id} className="chip small on" onClick={() => setChosen(chosen.filter((x) => x.id !== c.id))}>{c.title} ✕</button>)}</div>
      <div className="row" style={{ gap: 8, marginTop: 8 }}><input value={name} onChange={(e) => setName(e.target.value)} />
        <button className="btn primary" disabled={busy} onClick={() => run(async () => {
          const r = await fetch("/api/mc/modpack", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name, loader, version, mods: chosen.map((c) => c.id) }) });
          if (!r.ok) throw new Error(((await r.json().catch(() => ({}))) as { detail?: string }).detail || "Couldn't make the pack.");
          setNotes(JSON.parse(r.headers.get("X-Notes") || "[]"));
          saveBlob(await r.blob(), `${name}.mrpack`);
        })}>Make the .mrpack</button></div>
    </>}
    {notes.length > 0 && <ul className="small">{notes.map((n, i) => <li key={i}>{n}</li>)}</ul>}
    {error && <ErrorNote>{error}</ErrorNote>}
    <p className="muted small">Open the .mrpack in Prism Launcher (Add Instance → Import) or the Modrinth App. You can also add it to a server on the Server tab.</p>
  </div>;
}

function ModPage() {
  const [b, setB] = useState({ name: "", about: "", loader: "Fabric", version: "1.21.1" });
  const [icon, setIcon] = useState<string[]>([]);
  const [pics, setPics] = useState<string[]>([]);
  const { busy, error, run } = useRun();
  return <div className="card">
    <div className="row" style={{ gap: 12, flexWrap: "wrap" }}>
      <label>Mod name <input value={b.name} onChange={(e) => setB({ ...b, name: e.target.value })} /></label>
      <label>Loader <select value={b.loader} onChange={(e) => setB({ ...b, loader: e.target.value })}>{["Fabric", "NeoForge", "Forge", "Quilt"].map((l) => <option key={l}>{l}</option>)}</select></label>
      <label>Minecraft <input value={b.version} onChange={(e) => setB({ ...b, version: e.target.value })} style={{ width: 90 }} /></label>
    </div>
    <label>What it does, in your words <textarea rows={5} value={b.about} onChange={(e) => setB({ ...b, about: e.target.value })} /></label>
    <h4>Icon</h4><Picker picked={icon} onPick={setIcon} />
    <h4>Gallery pictures</h4><Picker many picked={pics} onPick={setPics} />
    <button className="btn primary" disabled={busy || !b.name.trim() || b.about.trim().length < 10} onClick={() => run(() =>
      designApi.download("/api/mc/modpage", { ...b, icon_id: icon[0] || "", image_ids: pics }, `${b.name} mod page.zip`))}>Write the mod page</button>
    {error && <ErrorNote>{error}</ErrorNote>}
    <p className="muted small">You get a folder with everything to paste into Modrinth or CurseForge, and how to do it. Burrow never uploads it for you.</p>
  </div>;
}

function Translate({ opts }: { opts: Opts | null }) {
  const [text, setText] = useState("");
  const [langs, setLangs] = useState<string[]>(["de_de", "es_es", "fr_fr", "pt_br", "zh_cn", "ja_jp"]);
  const [bedrock, setBedrock] = useState(false);
  const { busy, error, run } = useRun();
  const all = opts?.languages || {};
  return <div className="card">
    <label>Your en_us.json <textarea rows={8} value={text} onChange={(e) => setText(e.target.value)} placeholder='{"item.mymod.ruby": "Ruby"}' /></label>
    <input type="file" accept=".json" onChange={async (e) => { const f = e.target.files?.[0]; if (f) setText(await f.text()); }} />
    <h4>Languages</h4>
    <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>{Object.entries(all).map(([k, v]) =>
      <button key={k} className={"chip small" + (langs.includes(k) ? " on" : "")} onClick={() => setLangs(langs.includes(k) ? langs.filter((x) => x !== k) : [...langs, k])}>{v}</button>)}</div>
    <label><input type="checkbox" checked={bedrock} onChange={(e) => setBedrock(e.target.checked)} /> Also Bedrock .lang files</label>
    <button className="btn primary" disabled={busy || !text.trim() || !langs.length} onClick={() => run(() =>
      designApi.download("/api/mc/translate", { lang_json: text, languages: langs, bedrock }, "translations.zip"))}>{busy ? "Translating… (a while for many languages)" : "Translate"}</button>
    {error && <ErrorNote>{error}</ErrorNote>}
  </div>;
}
