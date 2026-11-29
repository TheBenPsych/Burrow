import { useEffect, useRef, useState } from "react";

/**
 * Paint over part of a picture to have it redrawn. Shows the picture with a see-through brush layer; mask() returns
 * a black-and-white PNG (white = redraw) at the picture's real size, which is what the image engine expects.
 */
export function PaintMask({ src, onMask }: { src: string; onMask: (dataUrl: string | null) => void }) {
  const img = useRef<HTMLImageElement>(null);
  const layer = useRef<HTMLCanvasElement>(null);
  const [brush, setBrush] = useState(48);
  const [painted, setPainted] = useState(false);
  const paintedRef = useRef(false);
  const drawing = useRef(false);
  const last = useRef<{ x: number; y: number } | null>(null);

  const fit = () => {
    const i = img.current, c = layer.current;
    if (!i || !c || !i.naturalWidth) return;
    if (c.width !== i.naturalWidth || c.height !== i.naturalHeight) { c.width = i.naturalWidth; c.height = i.naturalHeight; }
  };
  useEffect(() => { fit(); });

  const pos = (e: React.PointerEvent) => {
    const c = layer.current!;
    const r = c.getBoundingClientRect();
    return { x: ((e.clientX - r.left) / r.width) * c.width, y: ((e.clientY - r.top) / r.height) * c.height, scale: c.width / r.width };
  };
  const stroke = (e: React.PointerEvent) => {
    const c = layer.current;
    if (!c) return;
    const ctx = c.getContext("2d")!;
    const p = pos(e);
    ctx.strokeStyle = "rgba(255, 70, 70, 0.55)";
    ctx.fillStyle = "rgba(255, 70, 70, 0.55)";
    ctx.lineCap = "round"; ctx.lineJoin = "round";
    ctx.lineWidth = brush * p.scale;
    ctx.beginPath();
    if (last.current) { ctx.moveTo(last.current.x, last.current.y); ctx.lineTo(p.x, p.y); ctx.stroke(); }
    else { ctx.arc(p.x, p.y, (brush * p.scale) / 2, 0, Math.PI * 2); ctx.fill(); }
    last.current = { x: p.x, y: p.y };
    if (!paintedRef.current) { paintedRef.current = true; setPainted(true); }
  };
  const end = () => {
    drawing.current = false; last.current = null;
    onMask(paintedRef.current ? toMask() : null);
  };
  const toMask = (): string | null => {
    const c = layer.current;
    if (!c) return null;
    const out = document.createElement("canvas");
    out.width = c.width; out.height = c.height;
    const o = out.getContext("2d")!;
    const src = c.getContext("2d")!.getImageData(0, 0, c.width, c.height);
    const dst = o.createImageData(c.width, c.height);
    for (let i = 0; i < src.data.length; i += 4) {
      const v = src.data[i + 3] > 10 ? 255 : 0;
      dst.data[i] = dst.data[i + 1] = dst.data[i + 2] = v; dst.data[i + 3] = 255;
    }
    o.putImageData(dst, 0, 0);
    return out.toDataURL("image/png");
  };
  const clear = () => {
    const c = layer.current;
    if (c) c.getContext("2d")!.clearRect(0, 0, c.width, c.height);
    paintedRef.current = false; setPainted(false); onMask(null);
  };

  return (
    <div className="paint">
      <div className="paint-stage">
        <img ref={img} src={src} alt="" onLoad={fit} draggable={false} />
        <canvas ref={layer} className="paint-layer"
          onPointerDown={(e) => { (e.target as HTMLElement).setPointerCapture(e.pointerId); drawing.current = true; stroke(e); }}
          onPointerMove={(e) => { if (drawing.current) stroke(e); }}
          onPointerUp={end} onPointerCancel={end} />
      </div>
      <div className="row wrap" style={{ gap: 10 }}>
        <label className="row" style={{ gap: 6 }}><span className="hint">Brush</span>
          <input type="range" min={8} max={160} value={brush} onChange={(e) => setBrush(+e.target.value)} /></label>
        <button className="btn small ghost" onClick={clear} disabled={!painted}>Clear</button>
        <span className="hint">{painted ? "Painted. Only the red part will be redrawn." : "Paint over the part you want redrawn (a face, a hand, an object)."}</span>
      </div>
    </div>
  );
}
