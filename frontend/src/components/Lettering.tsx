import { useEffect, useRef, useState } from "react";
import { api, BubbleInfo, GalleryImage, imageUrl, Letter } from "../api";
import { ErrorNote } from "./CopyForClaude";
import { Modal } from "./Modal";

/** Words that make a picture a comic page (mirrors lettering.BUBBLE_RE in the backend). */
export const BUBBLE_RE = /\b(speech[ _]bubbles?|word[ _]balloons?|thought[ _]bubbles?|manga|comics?|4koma|panels?|doujin\w*|webtoon)\b/i;

/** Show "Add words" only for comic pages, speech-bubble pictures, and pictures that already have words. */
export function canLetter(prompt: string, params?: Record<string, any>): boolean {
  const q = params || {};
  return !!(q.bubbles || q.lettered_from || BUBBLE_RE.test(prompt || "") || BUBBLE_RE.test(q.user_prompt || ""));
}

function inside(pts: number[][], x: number, y: number): boolean {
  let hit = false;
  for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) {
    const [xi, yi] = pts[i], [xj, yj] = pts[j];
    if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) hit = !hit;
  }
  return hit;
}

/**
 * Click a speech bubble, type a line, and Burrow writes it in a clean comic font (fitted and wrapped to the bubble).
 * The original picture stays as it is: saving makes a new picture (or redoes a picture that already has words).
 */
export function Lettering({ imageId, chatPicture, onClose, onSaved }: {
  imageId: string; chatPicture?: string; onClose: () => void; onSaved: (g: GalleryImage) => void;
}) {
  const [info, setInfo] = useState<BubbleInfo | null>(null);
  const [letters, setLetters] = useState<Letter[]>([]);
  const [sel, setSel] = useState(-1);
  const [preview, setPreview] = useState("");
  const [drawing, setDrawing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const img = useRef<HTMLImageElement>(null);
  const boxes = useRef<(HTMLTextAreaElement | null)[]>([]);
  const focusNext = useRef(-1);

  useEffect(() => {
    api.bubbles(imageId).then((r) => { setInfo(r); setLetters(r.letters || []); })
      .catch((e) => setErr((e as Error).message));
  }, [imageId]);

  // the picture with the words in it, redrawn by Burrow a moment after you stop typing
  const wanted = JSON.stringify(letters.filter((l) => l.text.trim()));
  useEffect(() => {
    if (!info) return;
    let url = "";
    let gone = false;
    const t = setTimeout(async () => {
      setDrawing(true);
      try {
        const blob = await api.letterPreview(imageId, JSON.parse(wanted));
        if (gone) return;
        url = URL.createObjectURL(blob);
        setPreview(url);
      } catch (e) { if (!gone) setErr((e as Error).message); }
      finally { if (!gone) setDrawing(false); }
    }, wanted === "[]" ? 0 : 450);
    return () => { gone = true; clearTimeout(t); };
  }, [wanted, info, imageId]);
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview); }, [preview]);
  useEffect(() => {
    if (focusNext.current >= 0) { boxes.current[focusNext.current]?.focus(); focusNext.current = -1; }
  });

  const set = (i: number, patch: Partial<Letter>) => setLetters((ls) => ls.map((l, k) => (k === i ? { ...l, ...patch } : l)));
  const remove = (i: number) => { setLetters((ls) => ls.filter((_, k) => k !== i)); setSel(-1); };

  const click = (e: React.MouseEvent) => {
    const el = img.current;
    if (!el || !info) return;
    const r = el.getBoundingClientRect();
    let x = Math.round(((e.clientX - r.left) / r.width) * info.width);
    let y = Math.round(((e.clientY - r.top) / r.height) * info.height);
    const b = info.bubbles.find((bb) => inside(bb.points, x, y));
    if (b) { x = b.cx; y = b.cy; }  // a found bubble: its middle, so the words are centred in it
    // a bubble that already has words: pick those words instead of adding more
    const have = letters.findIndex((l) => (b ? inside(b.points, l.x, l.y) : Math.hypot(l.x - x, l.y - y) < info.width * 0.06));
    if (have >= 0) { setSel(have); focusNext.current = have; return; }
    setLetters((ls) => [...ls, { x, y, text: "", font: "comic", caps: false, scale: 1 }]);
    setSel(letters.length); focusNext.current = letters.length;
  };

  const save = async () => {
    setBusy(true); setErr("");
    try { onSaved(await api.letterSave(imageId, letters.filter((l) => l.text.trim()), chatPicture)); }
    catch (e) { setErr((e as Error).message); setBusy(false); }
  };

  const ready = letters.some((l) => l.text.trim());
  return (
    <Modal title="Add words to speech bubbles" onClose={onClose} wide>
      <div className="stack">
        <p className="hint" style={{ margin: 0 }}>Click a speech bubble, then type what they say. Burrow writes it in a
          clean comic font and makes it fit. Click somewhere with no bubble and Burrow draws one there.</p>
        {!info ? (err ? null : <div className="empty"><span className="spinner" /></div>) : (
          <div className="letter-stage">
            <div className="letter-frame" onClick={click} style={{ aspectRatio: `${info.width} / ${info.height}`, width: `min(100%, calc(70vh * ${info.width} / ${info.height}))` }}>
              <img ref={img} src={preview || imageUrl(info.base_id)} alt="Picture to add words to" draggable={false} />
              <svg viewBox={`0 0 ${info.width} ${info.height}`} preserveAspectRatio="none">
                {info.bubbles.map((b, i) => (
                  <polygon key={i} points={b.points.map((p) => p.join(",")).join(" ")}
                    className={letters.some((l) => inside(b.points, l.x, l.y)) ? "used" : ""} />
                ))}
                {letters.map((l, i) => {
                  // the number sits on the bubble's edge, so it doesn't cover the words
                  const r = info.width * 0.02;
                  const b = info.bubbles.find((bb) => inside(bb.points, l.x, l.y));
                  const px = b ? b.x + b.w * 0.12 : l.x, py = b ? b.y + b.h * 0.12 : l.y - info.height * 0.06;
                  return (
                    <g key={i} className={"letter-pin" + (i === sel ? " on" : "")}>
                      <circle cx={px} cy={py} r={r} />
                      <text x={px} y={py} fontSize={r * 1.2} textAnchor="middle" dominantBaseline="central">{i + 1}</text>
                    </g>
                  );
                })}
              </svg>
              {drawing && <span className="letter-busy spinner" />}
            </div>
            <div className="letter-list">
              {letters.length === 0 && <p className="hint">{info.bubbles.length
                ? `Burrow found ${info.bubbles.length} bubble${info.bubbles.length === 1 ? "" : "s"} (dotted lines). Click one to start.`
                : "Burrow didn't spot any bubbles. Click where you want one and it will draw it."}</p>}
              {letters.map((l, i) => (
                <div key={i} className={"letter-item" + (i === sel ? " on" : "")} onClick={() => setSel(i)}>
                  <div className="row" style={{ gap: 6 }}>
                    <strong>Bubble {i + 1}</strong>
                    <span className="grow" />
                    <button className="linkish" onClick={(e) => { e.stopPropagation(); remove(i); }}>Remove</button>
                  </div>
                  <textarea ref={(el) => { boxes.current[i] = el; }} rows={2} value={l.text} maxLength={300}
                    placeholder="What do they say?" onChange={(e) => set(i, { text: e.target.value })} />
                  <div className="row wrap" style={{ gap: 6 }}>
                    <button className={"chip" + (l.font === "comic" ? " on" : "")} onClick={() => set(i, { font: "comic" })}>Talking</button>
                    <button className={"chip" + (l.font === "shout" ? " on" : "")} onClick={() => set(i, { font: "shout" })}>Shouting</button>
                    <button className={"chip" + (l.caps ? " on" : "")} onClick={() => set(i, { caps: !l.caps })}>ALL CAPS</button>
                    <span className="grow" />
                    <button className="chip" title="Smaller words" disabled={l.scale <= 0.4}
                      onClick={() => set(i, { scale: Math.max(0.4, Math.round((l.scale - 0.15) * 100) / 100) })}>A−</button>
                    <button className="chip" title="Bigger words (they still have to fit)" disabled={l.scale >= 1.6}
                      onClick={() => set(i, { scale: Math.min(1.6, Math.round((l.scale + 0.15) * 100) / 100) })}>A+</button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
        {err && <ErrorNote>{err}</ErrorNote>}
        <div className="row">
          <span className="hint">{info?.lettered ? "Changes this picture's words. The picture without words is kept." : "Your picture without words stays as it is."}</span>
          <span className="grow" />
          <button className="btn ghost" onClick={onClose}>Cancel</button>
          <button className="btn primary" disabled={!ready || busy} onClick={save}>
            {busy ? <><span className="spinner" /> Saving…</> : info?.lettered ? "Save changes" : "Save as a new picture"}</button>
        </div>
      </div>
    </Modal>
  );
}
