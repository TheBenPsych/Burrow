import { useState } from "react";
import { CodeProject, req } from "../api";
import { ErrorNote } from "../components/CopyForClaude";
import { IconTrash } from "../components/icons";
import { PixelEditor, Preview3D, saveEdit } from "../components/PixelTools";
import { toast } from "../components/Toast";
import { Art, LIVE, fileUrl } from "./GameArt";

// v0.49 Game art: matching texture sets (ore, raw, ingot or gem, block, tools) in one style.

const PART_NAMES: Record<string, string> = {
  ore: "Ore", deepslate_ore: "Deepslate ore", raw: "Raw", ingot: "Ingot", gem: "Gem", nugget: "Nugget", block: "Block",
  sword: "Sword", pickaxe: "Pickaxe", axe: "Axe", shovel: "Shovel", hoe: "Hoe",
  helmet: "Helmet", chestplate: "Chestplate", leggings: "Leggings", boots: "Boots",
};
const BLOCKS = ["ore", "deepslate_ore", "block"];
const GEM = ["ore", "deepslate_ore", "gem", "block", "sword", "pickaxe", "axe", "shovel", "hoe"];
const METAL = ["ore", "deepslate_ore", "raw", "ingot", "nugget", "block", "sword", "pickaxe", "axe", "shovel", "hoe"];
const fileOf = (part: string) => `${part.replace("_", "")}.png`;
const mcName = (part: string, m: string) => {
  const s = m.toLowerCase().replace(/[^a-z0-9_]+/g, "_").replace(/^_|_$/g, "") || "material";
  return ({ ore: `${s}_ore`, deepslate_ore: `deepslate_${s}_ore`, raw: `raw_${s}`, gem: s, block: `${s}_block` } as Record<string, string>)[part] || `${s}_${part}`;
};

export function SetForm({ onStarted }: { onStarted: (a: Art) => void }) {
  const [material, setMaterial] = useState("");
  const [color, setColor] = useState("");
  const [style, setStyle] = useState<"gem" | "metal">("gem");
  const [parts, setParts] = useState<string[]>(GEM);
  const [armor, setArmor] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const all = [...(style === "gem" ? GEM : METAL), ...(armor ? ["helmet", "chestplate", "leggings", "boots"] : [])];
  const chosen = all.filter((p) => parts.includes(p) || ["helmet", "chestplate", "leggings", "boots"].includes(p));
  const make = async () => {
    setBusy(true); setErr("");
    try { onStarted(await req<Art>("POST", "/api/gameart/set", { material, color, style, parts: chosen, size: 16, colors: 16 })); setMaterial(""); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <div className="card" style={{ padding: 14 }}>
      <p className="hint" style={{ marginTop: 0 }}>Name a new material and Burrow draws its whole family in one go, with one shared set of colours, so
        everything looks like it belongs together.</p>
      <div className="row" style={{ gap: 10, flexWrap: "wrap" }}>
        <label className="field" style={{ flex: "1 1 180px" }}><span>Material</span>
          <input type="text" value={material} onChange={(e) => setMaterial(e.target.value)} placeholder="ruby" /></label>
        <label className="field" style={{ flex: "2 1 240px" }}><span>Colours (optional)</span>
          <input type="text" value={color} onChange={(e) => setColor(e.target.value)} placeholder="deep red with pink shine" /></label>
      </div>
      <div className="seg" style={{ maxWidth: 360, margin: "10px 0" }}>
        <button className={style === "gem" ? "on" : ""} onClick={() => { setStyle("gem"); setParts(GEM); }}>A gem (like diamond)</button>
        <button className={style === "metal" ? "on" : ""} onClick={() => { setStyle("metal"); setParts(METAL); }}>A metal (like iron)</button>
      </div>
      <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
        {(style === "gem" ? GEM : METAL).map((p) => (
          <label key={p} className={"chip" + (parts.includes(p) ? " on" : "")}>
            <input type="checkbox" checked={parts.includes(p)} onChange={(e) => setParts((x) => e.target.checked ? [...x, p] : x.filter((y) => y !== p))} /> {PART_NAMES[p]}</label>
        ))}
        <label className={"chip" + (armor ? " on" : "")}><input type="checkbox" checked={armor} onChange={(e) => setArmor(e.target.checked)} /> Armor (4 items)</label>
      </div>
      {err && <ErrorNote>{err}</ErrorNote>}
      <div className="row" style={{ marginTop: 10, gap: 10, alignItems: "center" }}>
        <button className="btn primary" disabled={busy || !material.trim() || !chosen.length} onClick={make}>
          {busy ? <><span className="spinner" /> Starting…</> : `Make the set (${chosen.length})`}</button>
        <span className="hint">One picture per texture, all in one go.</span>
      </div>
    </div>
  );
}

export function SetCard({ a, projects, onChanged }: { a: Art; projects: CodeProject[]; onChanged: () => void }) {
  const parts = (a.params.parts || []).filter((p) => a.files.includes(fileOf(p)));
  const [pick, setPick] = useState(parts[0] || "");
  const [proj, setProj] = useState("");
  const [msg, setMsg] = useState("");
  const [tool, setTool] = useState<"" | "edit" | "3d">("");
  const [ver, setVer] = useState(0);
  const putAll = async () => {
    try {
      const r = await req<{ paths: string[]; count: number }>("POST", `/api/gameart/${a.id}/set-to-project`, { project_id: proj });
      setMsg(`Put ${r.count} textures in: ${r.paths.map((p) => p.split("/").pop()).join(", ")}`);
      toast("The whole set is in the mod");
    } catch (e) { setMsg((e as Error).message); }
  };
  return (
    <div className="card" style={{ padding: 12 }}>
      <div className="row" style={{ gap: 8, alignItems: "center" }}>
        <strong className="grow">{a.title}</strong>
        <span className="hint">{a.params.parts?.length} textures · 16×16</span>
        {LIVE.includes(a.state) && <button className="btn small ghost" onClick={() => req("POST", `/api/gameart/${a.id}/cancel`).then(onChanged)}>Stop</button>}
        <button className="icon-btn" title="Delete" onClick={() => req("DELETE", `/api/gameart/${a.id}`).then(onChanged)}><IconTrash /></button>
      </div>
      {LIVE.includes(a.state) && <div className="row" style={{ gap: 10, marginTop: 8 }}><span className="spinner" />
        <span>{a.state === "finishing" ? "Giving them one shared palette…" : a.status}</span></div>}
      {a.state === "error" && <ErrorNote>{a.error}</ErrorNote>}
      {a.state === "done" && <>
        <div className="set-grid">
          {parts.map((p) => (
            <button key={p} className={"pix-pick" + (pick === p ? " on" : "")} onClick={() => setPick(p)} title={mcName(p, a.params.material || "")}>
              <img src={fileUrl(a, fileOf(p), false, ver)} alt="" className="pix" width={64} height={64} />
              <span className="small">{PART_NAMES[p]}</span>
            </button>
          ))}
        </div>
        <div className="row" style={{ gap: 8, marginTop: 10, flexWrap: "wrap", alignItems: "center" }}>
          {pick && <>
            <button className="btn small" onClick={() => setTool("edit")}>Edit pixels</button>
            <button className="btn small" onClick={() => setTool("3d")}>See it in 3D</button>
            <a className="btn small ghost" href={fileUrl(a, fileOf(pick), true)}>Download {PART_NAMES[pick]}</a>
          </>}
          {projects.length > 0 && <>
            <select value={proj} onChange={(e) => setProj(e.target.value)} style={{ maxWidth: 200 }}>
              <option value="">Put the whole set in…</option>
              {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
            {proj && <button className="btn small primary" onClick={putAll}>Put all {parts.length} in</button>}
          </>}
        </div>
      </>}
      {tool === "edit" && pick && <PixelEditor src={fileUrl(a, fileOf(pick), false, ver || 1)} save={saveEdit(a.id, fileOf(pick))}
        restore={() => req("POST", `/api/gameart/${a.id}/undo-edit/${fileOf(pick)}`).then(() => setVer(Date.now()))}
        onClose={() => { setTool(""); setVer(Date.now()); }} />}
      {tool === "3d" && pick && <Preview3D src={fileUrl(a, fileOf(pick), false, ver || 1)} kind={BLOCKS.includes(pick) ? "block" : "item"} onClose={() => setTool("")} />}
      {msg && <p className="hint" style={{ marginBottom: 0 }}>{msg}</p>}
    </div>
  );
}

/** Where testing in Minecraft lives (the Code page), for people who make textures here. */
export function McTestHelp({ go }: { go: (page: string, id?: string) => void }) {
  return (
    <p className="hint" style={{ marginTop: 18 }}>Put textures in a Code project, then open it in <button className="linkish" onClick={() => go("code")}>Code</button> and
      press <b>Test in Minecraft</b> to see them in the game.</p>
  );
}
