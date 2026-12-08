import { ReactNode, useState } from "react";
import { FILE_LABEL, FilePart, extOf, splitFiles } from "../files";
import { toast } from "./Toast";
import { Artifact, TYPE_LABEL, parse } from "../artifacts";
import { ChatPicture, PicPart, splitPictures } from "../pictures";
import { PicClip, PictureCard, RedoOpts } from "./ChatPicture";
import { SoundCard } from "./SoundCard";
import { splitSounds } from "../sounds";
import { Markdown } from "./Markdown";
import { GlyphName, GlyphSvg } from "./glyphs";

const ICON: Record<Artifact["type"], GlyphName> = { html: "globe", svg: "image", mermaid: "diagram", markdown: "page", code: "code" };

export type PictureHandlers = {
  story?: boolean;  // v0.83.0 story wording ("In the story") only in story chats
  onRedo?: (p: ChatPicture, opts?: RedoOpts) => void; onCancel?: (p: ChatPicture) => void; onGoImages?: () => void;
  onDrawTag?: (index: number) => void; onChoose?: (p: ChatPicture, imageId: string) => void;
  onLetter?: (p: ChatPicture) => void;
  onTalk?: (p: ChatPicture, imageId: string) => void;
  clips?: Record<string, PicClip>; onAnimate?: (p: ChatPicture) => void; onStill?: (p: ChatPicture) => void;
};

const clipProps = (h: PictureHandlers | undefined, pic: ChatPicture | undefined) =>
  ({ clip: pic ? h?.clips?.[pic.id] : undefined, onAnimate: h?.onAnimate, onStill: h?.onStill });

const FILE_ICON: Record<string, GlyphName> = { docx: "page", pdf: "page", xlsx: "chart", csv: "chart", pptx: "image", md: "note", txt: "note" };

/** A file the AI made (v0.28.0): Download makes the real file from the text, Preview shows the text. */
function FileCard({ name, content, writing }: { name: string; content: string; writing: boolean }) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const ext = extOf(name);
  const download = async () => {
    setBusy(true);
    try {
      const r = await fetch("/api/files/make", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, content }) });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || "Couldn't make the file");
      const url = URL.createObjectURL(await r.blob());
      const a = document.createElement("a");
      a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 4000);
      toast(`Downloaded ${name}`);
    } catch (e) { toast((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <div className="file-card">
      <div className="file-row">
        <span className="art-ico">{writing ? <span className="spinner" /> : <GlyphSvg name={FILE_ICON[ext] ?? "page"} />}</span>
        <span className="art-meta">
          <strong>{name}</strong>
          <span>{FILE_LABEL[ext] ?? "File"}{writing ? ` · writing… ${(content.length / 1024).toFixed(1)} KB` : ""}</span>
        </span>
        {!writing && <>
          <button className="btn small ghost" onClick={() => setOpen(!open)}>{open ? "Hide" : "Preview"}</button>
          <button className="btn small" disabled={busy} onClick={download}>{busy ? <span className="spinner" /> : <GlyphSvg name="download" />} Download</button>
        </>}
      </div>
      {open && <div className="file-preview">{ext === "csv" || ext === "txt" || ext === "json" ? <pre>{content}</pre> : <Markdown text={content} />}</div>}
    </div>
  );
}

/** An AI reply: ordinary text, plus cards for artifacts (they open in the side panel), pictures the model asked for
 * (drawn where the <picture> tag was) and pick-list buttons. */
export function ReplyBody({ text, streaming, versionOf, onOpen, onPick, pickable, openId, pictures, picHandlers, convId, messageId }: {
  text: string; streaming?: boolean;
  versionOf: (a: Artifact, occurrence: number) => { n: number; total: number };
  onOpen: (a: Artifact, occurrence: number) => void;
  onPick?: (option: string) => void; pickable: boolean; openId?: string | null;
  pictures?: ChatPicture[]; picHandlers?: PictureHandlers; convId?: string; messageId?: string;
}) {
  const parts = splitSounds<PicPart | FilePart>(
    splitPictures(text).flatMap((p): (PicPart | FilePart)[] => p.kind === "text" ? splitFiles(p.text) : [p]),
    (p) => (p.kind === "text" ? p.text : null), (t) => ({ kind: "text", text: t }));
  const seen = new Map<string, number>();
  const lastTextPart = [...parts].reverse().find((x) => x.kind === "text");
  const out: ReactNode[] = [];
  let choicesNode: ReactNode = null;

  parts.forEach((part, pi) => {
    if (part.kind === "pic") {
      out.push(<PictureCard key={`pic${pi}`} pic={pictures?.find((x) => x.idx === part.index)} prompt={part.prompt}
        writing={streaming} onRedo={picHandlers?.onRedo} onCancel={picHandlers?.onCancel}
        onGoImages={picHandlers?.onGoImages} onChoose={picHandlers?.onChoose} onLetter={picHandlers?.onLetter} onTalk={picHandlers?.onTalk} story={picHandlers?.story}
        {...clipProps(picHandlers, pictures?.find((x) => x.idx === part.index))}
        onDrawTag={picHandlers?.onDrawTag && part.complete ? () => picHandlers.onDrawTag?.(part.index) : undefined} />);
      return;
    }
    if (part.kind === "sound") {
      out.push(<SoundCard key={`snd${pi}`} convId={convId} messageId={messageId} index={part.index} title={part.title}
        prompt={part.prompt} writing={!!streaming} />);
      return;
    }
    if (part.kind === "file") {
      out.push(<FileCard key={`file${pi}`} name={part.name} content={part.content} writing={!!streaming && !part.complete} />);
      return;
    }
    const isLast = part === lastTextPart;
    const p = parse(part.text);
    const lastText = [...p.segments].reverse().find((s) => s.kind === "text");
    p.segments.forEach((s, i) => {
      const key = `${pi}-${i}`;
      if (s.kind === "text") {
        if (s.text.trim()) out.push(<Markdown key={key} text={s.text} streaming={streaming && isLast && s === lastText && !p.choices} />);
        return;
      }
      const a = p.artifacts[s.index];
      const occ = seen.get(a.id) ?? 0;
      seen.set(a.id, occ + 1);
      const v = versionOf(a, occ);
      const writing = streaming && !a.complete;
      out.push(
        <button key={key} className={"art-card" + (openId === a.id ? " on" : "")} onClick={() => onOpen(a, occ)}
          title="Open it in the side panel">
          <span className="art-ico">{writing ? <span className="spinner" /> : <GlyphSvg name={ICON[a.type] ?? "page"} />}</span>
          <span className="art-meta">
            <strong>{a.title}</strong>
            <span>{TYPE_LABEL[a.type]}{v.total > 1 ? ` · version ${v.n}` : ""}
              {writing ? ` · writing… ${(a.content.length / 1024).toFixed(1)} KB` : " · click to open"}</span>
          </span>
        </button>,
      );
    });
    if (p.choices && isLast) {
      const c = p.choices;
      choicesNode = (
        <div className={"picks" + (pickable && !streaming ? "" : " old")} role="group" aria-label={c.question || "Pick one"}>
          {c.question && <div className="picks-q">{c.question}</div>}
          {c.options.map((o) => (
            <button key={o} className="pick" disabled={!pickable || streaming || !onPick} onClick={() => onPick?.(o)}>{o}</button>
          ))}
          {pickable && !streaming && (
            <button className="pick other" onClick={() => (document.querySelector(".composer textarea") as HTMLTextAreaElement | null)?.focus()}>
              Something else…</button>
          )}
        </div>
      );
    }
  });

  // "Draw this" pictures (and any extra the tags didn't place) go under the reply
  const tagCount = parts.filter((x) => x.kind === "pic").length;
  for (const pic of pictures ?? []) {
    if (pic.idx >= tagCount) out.push(<PictureCard key={pic.id} pic={pic} prompt={pic.prompt} onRedo={picHandlers?.onRedo}
      onCancel={picHandlers?.onCancel} onGoImages={picHandlers?.onGoImages} onChoose={picHandlers?.onChoose} onLetter={picHandlers?.onLetter} onTalk={picHandlers?.onTalk} story={picHandlers?.story}
      {...clipProps(picHandlers, pic)} />);
  }
  return <>{out}{choicesNode}</>;
}
