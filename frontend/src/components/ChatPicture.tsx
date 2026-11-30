import { useEffect, useRef, useState } from "react";
import { imageUrl, thumbUrl } from "../api";
import { ChatPicture, PENDING } from "../pictures";
import { IconRefresh, IconX } from "./icons";

const MAX_H = 520;  // tallest a chat picture is shown

function waitText(s?: number | null) {
  if (s == null) return "";
  return s < 60 ? ` · about ${Math.max(5, Math.round(s / 5) * 5)} s` : ` · about ${Math.round(s / 60)} min`;
}

/** One picture inside a reply: a placeholder while it's drawn (with live preview), then the picture. */
export type RedoOpts = { batch?: number; layout?: string; swap?: boolean };

export function PictureCard({ pic, prompt, writing, onRedo, onCancel, onGoImages, onDrawTag, onChoose }: {
  pic?: ChatPicture; prompt: string; writing?: boolean; onDrawTag?: () => void;
  onRedo?: (p: ChatPicture, opts?: RedoOpts) => void; onCancel?: (p: ChatPicture) => void; onGoImages?: () => void;
  onChoose?: (p: ChatPicture, imageId: string) => void;
}) {
  const [showPrompt, setShowPrompt] = useState(false);
  const [more, setMore] = useState(false);
  const names = (pic?.who || "").split(/\s*(?:,|&|\band\b)\s*/i).map((x) => x.trim()).filter(Boolean);
  const [loaded, setLoaded] = useState(false);
  const lastPreview = useRef("");
  const [before, setBefore] = useState(false);  // look at the first drawing, from before the face touch-up
  const firstId = before && pic?.before_id ? pic.before_id : pic?.image_ids[0];
  useEffect(() => { setLoaded(false); }, [firstId]);
  useEffect(() => { setBefore(false); }, [pic?.image_ids[0]]);
  useEffect(() => { lastPreview.current = ""; }, [pic?.job_id]);
  const text = pic?.prompt || prompt;
  let body;
  if (!pic) {
    body = writing
      ? <div className="pic-wait"><span className="spinner" /><span>Picture coming once the reply is written…</span></div>
      : <div className="pic-wait"><span>This picture hasn't been drawn (the reply was stopped, or Pictures was off).</span>
        {onDrawTag && <button className="btn small primary" onClick={onDrawTag}>Draw it</button>}</div>;
  } else if (PENDING.includes(pic.state) || (pic.state === "done" && pic.image_ids.length)) {
    // One frame that already has the finished picture's shape, so nothing jumps: first a spinner, then the live
    // preview stretched to fit, then the picture itself fading in on top once its file has loaded.
    const w = pic.width || 832, h = pic.height || 1216;
    const done = pic.state === "done";
    // keep showing the last preview until the finished file has loaded (same <img>, so it isn't fetched again)
    if (!done && pic.has_preview) lastPreview.current = `/api/images/jobs/${pic.job_id}/preview?n=${pic.preview_n ?? 0}`;
    const preview = loaded ? "" : lastPreview.current;
    const id = firstId || pic.image_ids[0];
    const style = { aspectRatio: `${w} / ${h}`, width: `min(100%, ${Math.round(MAX_H * w / h)}px)` };
    const inside = (
      <>
        {preview && <img className="pic-preview" src={preview} alt="" />}
        {done && <img className={"pic-final" + (loaded ? " in" : "")} src={imageUrl(id)} alt={text} onLoad={() => setLoaded(true)} />}
        {(!done || !loaded) && (
          <div className="pic-status">
            <span className="spinner" />
            <span>{done ? "Showing the picture…" : (pic.status || "Waiting for the picture engine…") + (pic.state === "queued" ? waitText(pic.wait_s) : "")}</span>
            {!done && onCancel && <button className="icon-btn" title="Cancel this picture" onClick={() => onCancel(pic)}><IconX /></button>}
          </div>
        )}
      </>
    );
    body = (
      <div className="pic-imgs">
        {done
          ? <a className="pic-frame" style={style} href={imageUrl(id)} target="_blank" rel="noreferrer" title="Open full size">{inside}</a>
          : <div className="pic-frame" style={style}>{inside}</div>}
        {done && pic.image_ids.slice(1).map((x) => onChoose
          ? <button key={x} className="pic-pick" title="Show this one big instead" onClick={() => onChoose(pic, x)}>
            <img className="pic-extra" src={thumbUrl(x)} alt={text} loading="lazy" /></button>
          : <a key={x} href={imageUrl(x)} target="_blank" rel="noreferrer" title="Open full size">
            <img className="pic-extra" src={thumbUrl(x)} alt={text} loading="lazy" /></a>
        )}
      </div>
    );
  } else {
    body = <div className="pic-wait err"><span>{pic.state === "cancelled" ? "Cancelled." : pic.error || "The picture failed."}</span>
      {pic.error?.includes("image model") && onGoImages && <button className="btn small" onClick={onGoImages}>Get an image model</button>}</div>;
  }
  return (
    <figure className="pic-card">
      {body}
      <figcaption>
        <button className="linkish" onClick={() => setShowPrompt(!showPrompt)}>{showPrompt ? "Hide prompt" : "Prompt"}</button>
        {pic && !PENDING.includes(pic.state) && onRedo && (
          <button className="linkish" onClick={() => onRedo(pic)} title="Draw it again with a new seed"><IconRefresh className="ico" /> Redo</button>)}
        {pic && !PENDING.includes(pic.state) && onRedo && (
          <button className="linkish" onClick={() => setMore(!more)} aria-expanded={more} title="Other ways to draw it again">
            {more ? "Fewer options" : "More options"}</button>)}
        {more && pic && onRedo && (
          <span className="pic-more">
            <button className="linkish" onClick={() => { setMore(false); onRedo(pic, { batch: 4 }); }}
              title="Draws four, then click the one you like best">Make 4 to choose from</button>
            {names.length >= 2 && names.length <= 3 && (
              <button className="linkish" onClick={() => { setMore(false); onRedo(pic, { swap: true }); }}
                title="The people change places">Swap sides</button>)}
            {names.length === 2 && names.map((n, i) => (
              <button key={n} className="linkish" onClick={() => { setMore(false); onRedo(pic, { layout: `front${i}` }); }}
                title={`${n} in front, the other right behind`}>{n} in front</button>))}
            {names.length === 2 && (
              <button className="linkish" onClick={() => { setMore(false); onRedo(pic, { layout: "side" }); }}
                title="Each person on their own side">Side by side</button>)}
          </span>)}
        {pic?.state === "done" && pic.before_id && (
          <button className="linkish" onClick={() => setBefore(!before)}
            title="Burrow redrew the faces (and each person, in group pictures) in more detail after the picture was made. Click to compare.">
            {before ? "Show the touched-up picture" : "Touched up. See it before"}</button>)}
        {showPrompt && <span className="pic-prompt">{pic?.who ? `${pic.who}: ` : ""}{text}</span>}
      </figcaption>
    </figure>
  );
}
