import { useEffect, useRef, useState } from "react";
import { clipUrl, imageUrl, thumbUrl } from "../api";
import { ChatPicture, PENDING } from "../pictures";
import { IconRefresh, IconVideo, IconX } from "./icons";
import { canLetter } from "./Lettering";

const MAX_H = 520;  // tallest a chat picture is shown

export type PicClip = { state: "running" | "done" | "error"; status: string; video_id: string; error: string };

function waitText(s?: number | null) {
  if (s == null) return "";
  return s < 60 ? ` · about ${Math.max(5, Math.round(s / 5) * 5)} s` : ` · about ${Math.round(s / 60)} min`;
}

/** One picture inside a reply: a placeholder while it's drawn (with live preview), then the picture. */
export type RedoOpts = { batch?: number; layout?: string; swap?: boolean };

export function PictureCard({ pic, prompt, writing, onRedo, onCancel, onGoImages, onDrawTag, onChoose, onLetter, onTalk, clip, onAnimate, onStill, story }: {
  story?: boolean; pic?: ChatPicture; prompt: string; writing?: boolean; onDrawTag?: () => void;
  onRedo?: (p: ChatPicture, opts?: RedoOpts) => void; onCancel?: (p: ChatPicture) => void; onGoImages?: () => void;
  onChoose?: (p: ChatPicture, imageId: string) => void; onLetter?: (p: ChatPicture) => void; onTalk?: (p: ChatPicture, imageId: string) => void;
  clip?: PicClip; onAnimate?: (p: ChatPicture) => void; onStill?: (p: ChatPicture) => void;
}) {
  const [still, setStill] = useState(false);
  const [showPrompt, setShowPrompt] = useState(false);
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
  } else if ((PENDING.includes(pic.state) && (pic.batch || 1) > 1) || (pic.state === "done" && pic.image_ids.length > 1)) {
    body = <Chooser pic={pic} text={text} onChoose={onChoose} onCancel={onCancel} before={before} story={!!story} />;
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
        {done && loaded && clip?.state === "done" && !still &&
          <video className="pic-final in" src={clipUrl(clip.video_id)} autoPlay loop muted playsInline />}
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
          <button className="linkish" onClick={() => onRedo(pic)} title="Draw it again with a new seed">
            <IconRefresh className="ico" /> {pic.image_ids.length > 1 ? "Make 4 more" : "Redo"}</button>)}
        {pic && !PENDING.includes(pic.state) && onRedo && pic.image_ids.length <= 1 && (
          <button className="linkish" onClick={() => onRedo(pic, { batch: 4 })}
            title="Draws four, then click the one you like best">Make 4 to choose from</button>)}
        {pic?.state === "done" && pic.image_ids.length > 0 && !onAnimate && (
          <a className="linkish" href={`#/video/${firstId || pic.image_ids[0]}`} title="Turn this picture into a short moving clip">
            <IconVideo className="ico" /> Make it move</a>)}
        {pic?.state === "done" && pic.image_ids.length > 0 && onTalk && (
          <button className="linkish" onClick={() => onTalk(pic, firstId || pic.image_ids[0])}
            title="They say a line from the story in their own voice, lips in time">Talk</button>)}
        {pic?.state === "done" && pic.image_ids.length > 0 && onAnimate && !clip && (
          <button className="linkish" onClick={() => onAnimate(pic)} title="The picture starts moving right here (about 5 seconds, loops). More options on the Video page.">
            <IconVideo className="ico" /> Make it move</button>)}
        {clip?.state === "running" && <span className="linkish"><span className="spinner" /> {clip.status || "Making it move…"}</span>}
        {clip?.state === "error" && <span className="pic-prompt">{clip.error} {onAnimate && pic &&
          <button className="linkish" onClick={() => onAnimate(pic)}>Try again</button>}</span>}
        {clip?.state === "done" && (
          <button className="linkish" onClick={() => setStill(!still)}>{still ? "Show it moving" : "Show the still picture"}</button>)}
        {clip?.state === "done" && pic && onStill && (
          <button className="linkish" onClick={() => onStill(pic)} title="Go back to the still picture for good (the clip stays on the Video page)">Remove movement</button>)}
        {pic?.state === "done" && pic.image_ids.length > 0 && onLetter && canLetter(text) && (
          <button className="linkish" onClick={() => onLetter(pic)} title="Click a speech bubble and type what they say">Add words</button>)}
        {pic?.state === "done" && pic.before_id && (
          <button className="linkish" onClick={() => setBefore(!before)}
            title="Burrow redrew the faces (and each person, in group pictures) in more detail after the picture was made. Click to compare.">
            {before ? "Show the touched-up picture" : "Touched up. See it before"}</button>)}
        {pic?.state === "done" && pic.face_match && !before && (
          <span className={"pic-match" + (pic.face_match.missed ? " miss" : "")}
            title="How closely the face matches their portrait and locked look (checked on the processor)">
            {pic.face_match.missed ? "✗" : "✓"} {pic.face_match.name} · {pic.face_match.score}% match</span>)}
        {pic?.state === "done" && pic.face_match?.missed && !before && <>
          {onRedo && <button className="linkish" onClick={() => onRedo(pic)}>Try again</button>}
          <a className="linkish" href={`#/training/${pic.face_match.character_id}`}
            title="Train their look again so the face holds better">{pic.face_match.trained ? "Retrain the look" : "Train a look"}</a>
        </>}
        {showPrompt && <span className="pic-prompt">{pic?.who ? `${pic.who}: ` : ""}{text}</span>}
      </figcaption>
    </figure>
  );
}

/** Several drawn at once (chats draw 4 of each picture): a row of tiles, 2 by 2 on a narrow screen. While they're
 * drawn, the live preview shows on the tile being worked on. Once all are done, click one to put it in the story. */
function Chooser({ pic, text, onChoose, onCancel, before, story }: {
  pic: ChatPicture; text: string; before: boolean; story: boolean;
  onChoose?: (p: ChatPicture, imageId: string) => void; onCancel?: (p: ChatPicture) => void;
}) {
  const done = pic.state === "done";
  const ids = done ? (pic.order?.length === pic.image_ids.length ? pic.order : pic.image_ids) : [];
  const n = done ? ids.length : Math.min(pic.batch || 4, 4);
  const chosen = pic.image_ids[0];
  const w = pic.width || 832, h = pic.height || 1216;
  const live = !done && pic.has_preview ? `/api/images/jobs/${pic.job_id}/preview?n=${pic.preview_n ?? 0}` : "";
  const on = (pic.working_on ?? -1) < 0 ? 0 : pic.working_on!;
  return (
    <div className="pic-choose">
      <div className={"pic-grid" + (n > 2 ? " four" : "")}>
        {Array.from({ length: n }, (_, i) => {
          const id = ids[i];
          const isChosen = done && id === chosen;
          const src = isChosen && before && pic.before_id ? pic.before_id : id;
          const inside = done
            ? <img src={imageUrl(src)} alt={text} loading="lazy" />
            : i === on && live ? <img src={live} alt="" />
            : <span className={"pic-tile-wait" + (i < on ? " ok" : "")}>{i < on ? "Done ✓" : <span className="spinner" />}</span>;
          return (
            <div key={id || i} className={"pic-cell" + (isChosen ? " chosen" : "")} style={{ aspectRatio: `${w} / ${h}` }}>
              {done && onChoose
                ? <button className="pic-cell-pick" title={story ? (isChosen ? "This one is in the story" : "Put this one in the story") : (isChosen ? "This is the main one" : "Make this the main one")}
                  onClick={() => !isChosen && onChoose(pic, id)}>{inside}</button>
                : inside}
              {isChosen && story && <span className="pic-cell-tag">In the story</span>}
              {done && <a className="pic-cell-open" href={imageUrl(src)} target="_blank" rel="noreferrer" title="Open full size">⤢</a>}
            </div>
          );
        })}
      </div>
      <div className="pic-choose-note">
        {done
          ? <span>{story ? "Click the picture you want in the story." : "Click one to keep it as the main picture."}</span>
          : <><span className="spinner" /><span>{(pic.status || "Waiting for the picture engine…") + (pic.state === "queued" ? waitText(pic.wait_s) : "")}
            {" "}You can pick once all {n} are done.</span>
            {onCancel && <button className="icon-btn" title="Cancel these pictures" onClick={() => onCancel(pic)}><IconX /></button>}</>}
      </div>
    </div>
  );
}
