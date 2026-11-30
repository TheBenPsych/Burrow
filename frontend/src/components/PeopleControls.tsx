import { useEffect, useRef, useState } from "react";
import { Character, ImageParams, PosePoint, PosePreset, api } from "../api";
import { ErrorNote } from "./CopyForClaude";
import { IconRefresh, IconX } from "./icons";

// OpenPose limb pairs and colours (the same ones Burrow draws for the pose guide)
const LIMBS = [[1, 2], [1, 5], [2, 3], [3, 4], [5, 6], [6, 7], [1, 8], [8, 9], [9, 10], [1, 11], [11, 12], [12, 13],
  [1, 0], [0, 14], [14, 16], [0, 15], [15, 17]];
const COLORS = ["#f00", "#f50", "#fa0", "#ff0", "#af0", "#5f0", "#0f0", "#0f5", "#0fa", "#0ff", "#0af", "#05f", "#00f",
  "#50f", "#a0f", "#f0f", "#f0a"];

/** A small stick-figure drawing of a pose (points are shares of the picture). */
export function PoseFigure({ people, w, h, size = 96 }: { people: PosePoint[][]; w: number; h: number; size?: number }) {
  const vw = 100, vh = (100 * h) / w;
  return (
    <svg className="pose-fig" viewBox={`0 0 ${vw} ${vh}`} width={size} height={(size * h) / w} aria-hidden="true">
      <rect width={vw} height={vh} fill="#000" rx={3} />
      {people.map((p, pi) => LIMBS.map(([a, b], i) => {
        const pa = p[a], pb = p[b];
        if (!pa || !pb) return null;
        return <line key={`${pi}-${i}`} x1={pa[0] * vw} y1={pa[1] * vh} x2={pb[0] * vw} y2={pb[1] * vh}
          stroke={COLORS[i]} strokeOpacity={0.85} strokeWidth={1.6} strokeLinecap="round" />;
      }))}
    </svg>
  );
}

/** Two or three people: where they stand (side by side, or one in front), swap sides, and "fix each person". */
export function PeopleControls({ p, setP, picked }: {
  p: ImageParams; setP: (p: ImageParams) => void; picked: Character[];
}) {
  if (picked.length < 2) return null;
  const [a, b] = picked;
  const layout = p.layout || "side";
  return (
    <>
      <div className="panel-sec">Two or more people</div>
      {picked.length === 2 && (
        <div className="field"><span className="lbl">Where they stand</span>
          <div className="row wrap" style={{ gap: 6 }}>
            <button className={"btn small" + (layout === "side" ? " primary" : "")} onClick={() => setP({ ...p, layout: "side" })}
              title="Each person gets their own side of the picture">Side by side</button>
            <button className={"btn small" + (layout === "front0" ? " primary" : "")} onClick={() => setP({ ...p, layout: "front0" })}
              title={`${a.name} in front, ${b.name} right behind (a hug from behind, for example)`}>{a.name} in front</button>
            <button className={"btn small" + (layout === "front1" ? " primary" : "")} onClick={() => setP({ ...p, layout: "front1" })}
              title={`${b.name} in front, ${a.name} right behind`}>{b.name} in front</button>
          </div>
        </div>
      )}
      <div className="field row wrap" style={{ gap: 8, alignItems: "center" }}>
        <span className="hint grow">Left to right: {picked.map((c) => c.name).join(", ")}</span>
        <button className="btn small" onClick={() => setP({ ...p, character_ids: [...(p.character_ids || [])].reverse() })}
          title="The people change places"><IconRefresh /> Swap sides</button>
      </div>
      <label className="toggle" style={{ marginBottom: 6 }}>
        <input type="checkbox" checked={p.fix_people ?? true} onChange={(e) => setP({ ...p, fix_people: e.target.checked })} />
        Fix each person after drawing</label>
      <div className="hint" style={{ marginBottom: 12 }}>Once the picture is drawn, Burrow repaints each person on their own with only
        their look and trained look, so features can't leak from one to the other. Adds about a third more time.</div>
    </>
  );
}

/** The optional pose guide: a ready-made pose, or the pose of the people in a picture you add. SDXL models only. */
export function PoseGuide({ p, setP, count }: { p: ImageParams; setP: (p: ImageParams) => void; count: number }) {
  const [presets, setPresets] = useState<PosePreset[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const file = useRef<HTMLInputElement>(null);
  const w = p.width, h = p.height;
  useEffect(() => { api.poses(w, h).then((r) => setPresets(r.presets)).catch(() => {}); }, [w, h]);
  const pick = p.pose || null;
  const shown = presets.filter((x) => count < 2 || x.people_count === count);
  const choose = (x: PosePreset | null) => {
    if (!x) { setP({ ...p, pose: null }); return; }
    // "one behind the other" needs someone in front: the first person, unless you chose otherwise
    const layout = x.layout === "front_back" ? (p.layout === "front1" ? "front1" : "front0")
      : (p.layout === "front0" || p.layout === "front1" ? "side" : p.layout);
    setP({ ...p, pose: { preset: x.key }, layout });
  };
  const fromPicture = (f?: File) => {
    if (!f) return;
    setErr(""); setBusy(true);
    const r = new FileReader();
    r.onload = async () => {
      try {
        const up = await api.uploadStart(String(r.result));
        const got = await api.readPose(up.name);
        setP({ ...p, pose: { people: got.people, aspect: got.aspect } });
      } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
    };
    r.readAsDataURL(f);
  };
  const preset = presets.find((x) => x.key === pick?.preset);
  return (
    <div className="field"><span className="lbl" title="Puts each body where its stick figure is, so two people can't melt into one">
      Pose guide (optional)</span>
      <div className="pose-row">
        <button className={"pose-chip" + (!pick ? " on" : "")} onClick={() => choose(null)}><span className="pose-off">Off</span>Off</button>
        {shown.map((x) => (
          <button key={x.key} className={"pose-chip" + (pick?.preset === x.key ? " on" : "")} onClick={() => choose(x)} title={x.label}>
            <PoseFigure people={x.people} w={w} h={h} size={72} />{x.label}</button>
        ))}
        <button className={"pose-chip" + (pick?.people ? " on" : "")} onClick={() => file.current?.click()} disabled={busy}
          title="Copy the pose of the people in a picture you have">
          {pick?.people
            ? <PoseFigure people={pick.people} w={Math.round((pick.aspect || 1) * 100)} h={100} size={72} />
            : <span className="pose-off">{busy ? <span className="spinner" /> : "+"}</span>}
          {busy ? "Reading…" : "From a picture"}</button>
        <input ref={file} type="file" accept="image/png,image/jpeg,image/webp" hidden onChange={(e) => { fromPicture(e.target.files?.[0]); e.target.value = ""; }} />
      </div>
      {pick && (
        <>
          <div className="hint" style={{ marginTop: 6 }}>
            {preset ? preset.label : `${pick.people?.length || 0} ${pick.people?.length === 1 ? "person" : "people"} from your picture`}
            {" · "}how firmly it holds the pose: {Math.round((p.pose_strength ?? 0.8) * 100)}%</div>
          <input type="range" min={0.4} max={1.2} step={0.05} value={p.pose_strength ?? 0.8}
            onChange={(e) => setP({ ...p, pose_strength: +e.target.value })} style={{ width: "100%" }} />
          <div className="hint">The first time, Burrow asks to download the pose guide (about 2.4 GB).
            {count >= 2 && pick.people && pick.people.length !== count ? ` Your picture has ${pick.people.length}, not ${count} people: the pose still guides the drawing, but each person's part stays a plain side.` : ""}</div>
          <button className="btn small ghost" style={{ marginTop: 4 }} onClick={() => choose(null)}><IconX /> Turn off</button>
        </>
      )}
      {!pick && count >= 2 && <div className="hint" style={{ marginTop: 6 }}>Tip: with two or more people, a pose is what keeps
        everyone in the picture. For a pose that isn't listed, press <strong>From a picture</strong> and add any picture
        with that pose: only the pose is copied, not the people.</div>}
      {err && <ErrorNote style={{ marginTop: 6 }}>{err}</ErrorNote>}
    </div>
  );
}
