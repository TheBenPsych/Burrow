import { useEffect, useRef, useState } from "react";
import { req } from "../api";
import { ErrorNote } from "./CopyForClaude";
import { toast } from "./Toast";

// v0.50 Game art tools: a tiny pixel editor, a spinning 3D preview, and a player for animated textures.

function loadImage(src: string): Promise<HTMLImageElement> {
  return new Promise((ok, bad) => { const i = new Image(); i.onload = () => ok(i); i.onerror = bad; i.src = src; });
}
const hex = (r: number, g: number, b: number) => "#" + [r, g, b].map((x) => x.toString(16).padStart(2, "0")).join("");

type Tool = "pen" | "erase" | "fill" | "pick";

/** Edit a texture pixel by pixel. Saves over the texture (the original stays and can be brought back). */
export function PixelEditor({ src, save, restore, onClose }: { src: string; save: (png: string) => Promise<void>; restore?: () => Promise<void>; onClose: () => void }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [data, setData] = useState<ImageData | null>(null);
  const [color, setColor] = useState("#ffffff");
  const [tool, setTool] = useState<Tool>("pen");
  const [palette, setPalette] = useState<string[]>([]);
  const undo = useRef<ImageData[]>([]);
  const down = useRef(false);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    loadImage(src).then((img) => {
      const c = document.createElement("canvas");
      c.width = img.naturalWidth; c.height = img.naturalHeight;
      const x = c.getContext("2d")!;
      x.drawImage(img, 0, 0);
      const d = x.getImageData(0, 0, c.width, c.height);
      setData(d);
      const seen = new Map<string, number>();
      for (let i = 0; i < d.data.length; i += 4) if (d.data[i + 3] > 127) {
        const h = hex(d.data[i], d.data[i + 1], d.data[i + 2]);
        seen.set(h, (seen.get(h) || 0) + 1);
      }
      const pal = [...seen.entries()].sort((a, b) => b[1] - a[1]).map(([h]) => h).slice(0, 32);
      setPalette(pal);
      if (pal[0]) setColor(pal[0]);
    }).catch(() => setErr("Couldn't open the texture."));
  }, [src]);
  const w = data?.width || 16, h = data?.height || 16;
  const zoom = Math.max(4, Math.floor(Math.min(480 / w, 480 / h)));
  useEffect(() => {
    const c = canvas.current;
    if (!c || !data) return;
    const x = c.getContext("2d")!;
    x.imageSmoothingEnabled = false;
    x.clearRect(0, 0, c.width, c.height);
    for (let yy = 0; yy < h; yy++) for (let xx = 0; xx < w; xx++) { // checker for see-through pixels
      x.fillStyle = (xx + yy) % 2 ? "#2a2a2a" : "#3a3a3a"; x.fillRect(xx * zoom, yy * zoom, zoom, zoom);
    }
    const tmp = document.createElement("canvas"); tmp.width = w; tmp.height = h;
    tmp.getContext("2d")!.putImageData(data, 0, 0);
    x.drawImage(tmp, 0, 0, w * zoom, h * zoom);
    x.strokeStyle = "rgba(255,255,255,.07)";
    for (let i = 0; i <= w; i++) { x.beginPath(); x.moveTo(i * zoom + .5, 0); x.lineTo(i * zoom + .5, h * zoom); x.stroke(); }
    for (let i = 0; i <= h; i++) { x.beginPath(); x.moveTo(0, i * zoom + .5); x.lineTo(w * zoom, i * zoom + .5); x.stroke(); }
  }, [data, w, h, zoom]);
  const rgb = () => [parseInt(color.slice(1, 3), 16), parseInt(color.slice(3, 5), 16), parseInt(color.slice(5, 7), 16)];
  const at = (e: React.PointerEvent) => {
    const r = canvas.current!.getBoundingClientRect();
    return [Math.floor((e.clientX - r.left) / (r.width / w)), Math.floor((e.clientY - r.top) / (r.height / h))];
  };
  const apply = (px: number, py: number, first: boolean) => {
    if (!data || px < 0 || py < 0 || px >= w || py >= h) return;
    const d = new ImageData(new Uint8ClampedArray(data.data), w, h);
    if (first) { undo.current.push(data); if (undo.current.length > 50) undo.current.shift(); }
    const i = (py * w + px) * 4;
    if (tool === "pick") { if (d.data[i + 3] > 0) setColor(hex(d.data[i], d.data[i + 1], d.data[i + 2])); setTool("pen"); return; }
    if (tool === "fill") {
      const start = [d.data[i], d.data[i + 1], d.data[i + 2], d.data[i + 3]].join();
      const [r, g, b] = rgb();
      if (start === [r, g, b, 255].join()) return;
      const stack = [[px, py]];
      while (stack.length) {
        const [x, y] = stack.pop()!;
        if (x < 0 || y < 0 || x >= w || y >= h) continue;
        const j = (y * w + x) * 4;
        if ([d.data[j], d.data[j + 1], d.data[j + 2], d.data[j + 3]].join() !== start) continue;
        d.data.set([r, g, b, 255], j);
        stack.push([x + 1, y], [x - 1, y], [x, y + 1], [x, y - 1]);
      }
    } else if (tool === "erase") d.data.set([0, 0, 0, 0], i);
    else d.data.set([...rgb(), 255], i);
    setData(d);
  };
  const doSave = async () => {
    if (!data) return;
    const c = document.createElement("canvas"); c.width = w; c.height = h;
    c.getContext("2d")!.putImageData(data, 0, 0);
    setBusy(true); setErr("");
    try { await save(c.toDataURL("image/png")); toast("Saved"); onClose(); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <div className="overlay" onClick={onClose}>
      <div className="modal pixel-editor" onClick={(e) => e.stopPropagation()} role="dialog" aria-label="Pixel editor">
        <h2 style={{ marginTop: 0 }}>Edit pixels</h2>
        <div className="row" style={{ gap: 6, flexWrap: "wrap", marginBottom: 8 }}>
          {(["pen", "erase", "fill", "pick"] as Tool[]).map((t) => (
            <button key={t} className={"btn small" + (tool === t ? " primary" : "")} onClick={() => setTool(t)}>
              {t === "pen" ? "Pencil" : t === "erase" ? "Eraser" : t === "fill" ? "Fill" : "Pick a colour"}</button>))}
          <button className="btn small ghost" disabled={!undo.current.length} onClick={() => { const u = undo.current.pop(); if (u) setData(u); }}>Undo</button>
          <input type="color" value={color} onChange={(e) => setColor(e.target.value)} title="Colour" />
        </div>
        <div className="pixel-pal">{palette.map((p) => <button key={p} style={{ background: p }} className={p === color ? "on" : ""} title={p}
          onClick={() => { setColor(p); if (tool === "erase" || tool === "pick") setTool("pen"); }} />)}</div>
        <canvas ref={canvas} width={w * zoom} height={h * zoom} className="pixel-canvas" style={{ touchAction: "none" }}
          onPointerDown={(e) => { down.current = true; (e.target as HTMLElement).setPointerCapture(e.pointerId); const [x, y] = at(e); apply(x, y, true); }}
          onPointerMove={(e) => { if (down.current && (tool === "pen" || tool === "erase")) { const [x, y] = at(e); apply(x, y, false); } }}
          onPointerUp={() => { down.current = false; }} />
        {err && <ErrorNote>{err}</ErrorNote>}
        <div className="row" style={{ gap: 8, marginTop: 10, flexWrap: "wrap" }}>
          <button className="btn primary" disabled={busy || !data} onClick={doSave}>{busy ? "Saving…" : "Save"}</button>
          <button className="btn" onClick={onClose}>Cancel</button>
          {restore && <button className="btn ghost" onClick={() => restore().then(onClose).catch((e) => setErr((e as Error).message))}>Back to the original</button>}
        </div>
      </div>
    </div>
  );
}

/** A spinning block (the texture on every side) or a spinning item, like in the game. */
export function Preview3D({ src, kind, onClose }: { src: string; kind: "block" | "item"; onClose: () => void }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [spin, setSpin] = useState(true);
  useEffect(() => {
    let img: HTMLImageElement | null = null;
    let raf = 0; let angle = 0.6; let last = performance.now();
    loadImage(src).then((i) => { img = i; });
    const draw = (now: number) => {
      raf = requestAnimationFrame(draw);
      if (spin) angle += (now - last) / 1600;
      last = now;
      const c = canvas.current;
      if (!c || !img) return;
      const x = c.getContext("2d")!;
      x.setTransform(1, 0, 0, 1, 0, 0);
      x.clearRect(0, 0, c.width, c.height);
      x.imageSmoothingEnabled = false;
      const tw = img.naturalWidth, th = Math.min(img.naturalHeight, img.naturalWidth); // first frame of an animation
      const cx = c.width / 2, cy = c.height / 2;
      if (kind === "item") {
        const s = 160 / tw, cos = Math.cos(angle), sin = Math.sin(angle);
        for (let l = 0; l < 6; l++) {
          x.setTransform(cos * s, 0, 0, s, cx - cos * tw * s / 2 + sin * (l - 3) * 1.6, cy - th * s / 2);
          x.globalAlpha = l === 5 ? 1 : 0.9;
          x.drawImage(img, 0, 0, tw, th, 0, 0, tw, th);
          if (l < 5) { x.fillStyle = "rgba(0,0,0,.35)"; x.globalCompositeOperation = "source-atop"; x.fillRect(0, 0, tw, th); x.globalCompositeOperation = "source-over"; }
        }
        x.globalAlpha = 1;
        return;
      }
      const tilt = -0.55, S = 120;
      const rot = (p: number[]) => {
        const [px, py, pz] = p;
        const x1 = px * Math.cos(angle) - pz * Math.sin(angle), z1 = px * Math.sin(angle) + pz * Math.cos(angle);
        const y2 = py * Math.cos(tilt) - z1 * Math.sin(tilt), z2 = py * Math.sin(tilt) + z1 * Math.cos(tilt);
        return [x1, y2, z2];
      };
      const faces: { c: number[][]; shade: number }[] = [
        { c: [[-.5, .5, -.5], [.5, .5, -.5], [-.5, .5, .5]], shade: 0 },       // top
        { c: [[-.5, .5, .5], [.5, .5, .5], [-.5, -.5, .5]], shade: .25 },     // front
        { c: [[.5, .5, -.5], [-.5, .5, -.5], [.5, -.5, -.5]], shade: .25 },   // back
        { c: [[.5, .5, .5], [.5, .5, -.5], [.5, -.5, .5]], shade: .4 },      // right
        { c: [[-.5, .5, -.5], [-.5, .5, .5], [-.5, -.5, -.5]], shade: .4 },  // left
      ];
      const drawn = faces.map((f) => {
        const [p0, p1, p3] = f.c.map(rot);
        const ux = [p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]], vx = [p3[0] - p0[0], p3[1] - p0[1], p3[2] - p0[2]];
        const nz = ux[0] * vx[1] - ux[1] * vx[0];
        return { p0, p1, p3, nz, z: (p1[2] + p3[2]) / 2, shade: f.shade };
      }).filter((f) => f.nz < 0).sort((a, b) => a.z - b.z);
      for (const f of drawn) {
        const P = (p: number[]) => [cx + p[0] * S, cy - p[1] * S];
        const [a0, a1, a3] = [P(f.p0), P(f.p1), P(f.p3)];
        x.setTransform((a1[0] - a0[0]) / tw, (a1[1] - a0[1]) / tw, (a3[0] - a0[0]) / th, (a3[1] - a0[1]) / th, a0[0], a0[1]);
        x.drawImage(img, 0, 0, tw, th, 0, 0, tw, th);
        if (f.shade) { x.fillStyle = `rgba(0,0,0,${f.shade})`; x.fillRect(0, 0, tw, th); }
      }
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [src, kind, spin]);
  return (
    <div className="overlay" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()} role="dialog" aria-label="3D preview" style={{ textAlign: "center" }}>
        <h2 style={{ marginTop: 0 }}>{kind === "block" ? "As a block" : "As an item"}</h2>
        <canvas ref={canvas} width={320} height={320} className="preview3d" />
        <div className="row" style={{ gap: 8, justifyContent: "center", marginTop: 8 }}>
          <button className="btn small" onClick={() => setSpin(!spin)}>{spin ? "Pause" : "Spin"}</button>
          <button className="btn small" onClick={onClose}>Close</button>
        </div>
      </div>
    </div>
  );
}

/** Plays an animated texture (a tall strip of square frames) at Minecraft's speed. */
export function AnimPlayer({ src, frametime = 2, size = 96 }: { src: string; frametime?: number; size?: number }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    let img: HTMLImageElement | null = null; let i = 0;
    loadImage(src).then((x) => { img = x; });
    const t = setInterval(() => {
      const c = canvas.current;
      if (!c || !img) return;
      const w = img.naturalWidth, n = Math.max(1, Math.floor(img.naturalHeight / w));
      const x = c.getContext("2d")!;
      x.imageSmoothingEnabled = false;
      x.clearRect(0, 0, c.width, c.height);
      x.drawImage(img, 0, (i % n) * w, w, w, 0, 0, c.width, c.height);
      i++;
    }, 50 * Math.max(1, frametime));
    return () => clearInterval(t);
  }, [src, frametime]);
  return <canvas ref={canvas} width={size} height={size} className="checker" />;
}

/** Save the editor's picture over a texture. */
export function saveEdit(aid: string, name: string) {
  return (png: string) => req<unknown>("POST", `/api/gameart/${aid}/edit/${name}`, { png }).then(() => undefined);
}
