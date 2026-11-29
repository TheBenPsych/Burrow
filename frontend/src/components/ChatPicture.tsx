import { useState } from "react";
import { imageUrl } from "../api";
import { ChatPicture, PENDING } from "../pictures";
import { IconRefresh, IconX } from "./icons";

function waitText(s?: number | null) {
  if (s == null) return "";
  return s < 60 ? ` · about ${Math.max(5, Math.round(s / 5) * 5)} s` : ` · about ${Math.round(s / 60)} min`;
}

/** One picture inside a reply: a placeholder while it's drawn (with live preview), then the picture. */
export function PictureCard({ pic, prompt, writing, onRedo, onCancel, onGoImages, onDrawTag }: {
  pic?: ChatPicture; prompt: string; writing?: boolean; onDrawTag?: () => void;
  onRedo?: (p: ChatPicture) => void; onCancel?: (p: ChatPicture) => void; onGoImages?: () => void;
}) {
  const [showPrompt, setShowPrompt] = useState(false);
  const text = pic?.prompt || prompt;
  let body;
  if (!pic) {
    body = writing
      ? <div className="pic-wait"><span className="spinner" /><span>Picture coming once the reply is written…</span></div>
      : <div className="pic-wait"><span>This picture hasn't been drawn (the reply was stopped, or Pictures was off).</span>
        {onDrawTag && <button className="btn small primary" onClick={onDrawTag}>Draw it</button>}</div>;
  } else if (PENDING.includes(pic.state)) {
    const preview = pic.has_preview ? `/api/images/jobs/${pic.job_id}/preview?n=${pic.preview_n ?? 0}` : "";
    body = (
      <div className="pic-wait">
        {preview ? <img className="pic-preview" src={preview} alt="" /> : <span className="spinner" />}
        <span>{pic.status || "Waiting for the picture engine…"}{pic.state === "queued" ? waitText(pic.wait_s) : ""}</span>
        {onCancel && <button className="icon-btn" title="Cancel this picture" onClick={() => onCancel(pic)}><IconX /></button>}
      </div>
    );
  } else if (pic.state === "done" && pic.image_ids.length) {
    body = (
      <div className="pic-imgs">
        {pic.image_ids.map((id) => (
          <a key={id} href={imageUrl(id)} target="_blank" rel="noreferrer" title="Open full size">
            <img src={imageUrl(id)} alt={text} loading="lazy" /></a>
        ))}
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
        {showPrompt && <span className="pic-prompt">{pic?.who ? `${pic.who}: ` : ""}{text}</span>}
      </figcaption>
    </figure>
  );
}
