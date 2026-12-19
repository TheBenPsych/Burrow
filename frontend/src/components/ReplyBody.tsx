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

/** Make the real file (Word, PDF, Excel...) from the text the AI wrote, and download it. */
export async function downloadMade(name: string, content: string) {
  try {
    const r = await fetch("/api/files/make", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, content }) });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || "Couldn't make the file");
    const url = URL.createObjectURL(await r.blob());
    const a = document.createElement("a");
    a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 4000);
    toast(`Downloaded ${name}`);
  } catch (e) { toast((e as Error).message); }
}

/** A file the AI made (v0.28.0): Download makes the real file from the text, Preview shows the text. */
function FileCard({ name, content, writing }: { name: string; content: string; writing: boolean }) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const ext = extOf(name);
  const download = async () => { setBusy(true); try { await downloadMade(name, content); } finally { setBusy(false); } };
  return (
    // v1.3.1 "made-file" (not "file-card": the attachment card's class made it 230 px wide, so its text overlapped)
    <div className="made-file">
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
  // v1.3.1 (Ben: "a better way to display everything generated … so it's easier to see it all"): every page,
  // document, picture and sound this reply made, listed together at the end
  const made: { key: string; icon: GlyphName; title: string; sub: string; go: () => void }[] = [];
  const jump = (sel: string) => () => document.querySelector(`[data-made="${messageId}-${sel}"]`)?.scrollIntoView({ behavior: "smooth", block: "center" });

  parts.forEach((part, pi) => {
    if (part.kind === "pic") {
      if (!made.some((m) => m.key === "pics")) {
        made.push({ key: "pics", icon: "image", title: "Pictures", sub: "", go: jump("pics") });
        out.push(<span key={`picmark${pi}`} className="made-mark" data-made={`${messageId}-pics`} />);
      }
      out.push(<PictureCard key={`pic${pi}`} pic={pictures?.find((x) => x.idx === part.index)} prompt={part.prompt}
        writing={streaming} onRedo={picHandlers?.onRedo} onCancel={picHandlers?.onCancel}
        onGoImages={picHandlers?.onGoImages} onChoose={picHandlers?.onChoose} onLetter={picHandlers?.onLetter} onTalk={picHandlers?.onTalk} story={picHandlers?.story}
        {...clipProps(picHandlers, pictures?.find((x) => x.idx === part.index))}
        onDrawTag={picHandlers?.onDrawTag && part.complete ? () => picHandlers.onDrawTag?.(part.index) : undefined} />);
      return;
    }
    if (part.kind === "sound") {
      made.push({ key: `snd${pi}`, icon: "music", title: part.title || "A sound", sub: "Sound", go: jump(`snd${pi}`) });
      out.push(<span key={`sndmark${pi}`} className="made-mark" data-made={`${messageId}-snd${pi}`} />);
      out.push(<SoundCard key={`snd${pi}`} convId={convId} messageId={messageId} index={part.index} title={part.title}
        prompt={part.prompt} writing={!!streaming} />);
      return;
    }
    if (part.kind === "file") {
      if (part.complete) made.push({ key: `file${pi}`, icon: FILE_ICON[extOf(part.name)] ?? "page", title: part.name,
        sub: `${FILE_LABEL[extOf(part.name)] ?? "File"} · download`, go: () => { void downloadMade(part.name, part.content); } });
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
      if (a.complete && !made.some((m) => m.key === `art${a.id}`))
        made.push({ key: `art${a.id}`, icon: ICON[a.type] ?? "page", title: a.title, sub: `${TYPE_LABEL[a.type]} · open`, go: () => onOpen(a, occ) });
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
  let marked = made.some((m) => m.key === "pics");
  for (const pic of pictures ?? []) {
    if (pic.idx >= tagCount && !marked) { out.push(<span key="picmark" className="made-mark" data-made={`${messageId}-pics`} />); marked = true; }
    if (pic.idx >= tagCount) out.push(<PictureCard key={pic.id} pic={pic} prompt={pic.prompt} onRedo={picHandlers?.onRedo}
      onCancel={picHandlers?.onCancel} onGoImages={picHandlers?.onGoImages} onChoose={picHandlers?.onChoose} onLetter={picHandlers?.onLetter} onTalk={picHandlers?.onTalk} story={picHandlers?.story}
      {...clipProps(picHandlers, pic)} />);
  }
  if ((pictures ?? []).some((pic) => pic.idx >= tagCount) && !made.some((m) => m.key === "pics"))
    made.push({ key: "pics", icon: "image", title: "Pictures", sub: "", go: jump("pics") });
  const nPics = (pictures ?? []).length;
  for (const m of made) if (m.key === "pics") m.sub = nPics > 1 ? `${nPics} pictures · show` : "show";
  const strip = !streaming && made.length >= 2 && (
    <div className="made-strip" role="list" aria-label="Made in this reply">
      <div className="made-head">Made in this reply</div>
      {made.map((m) => <button key={m.key} role="listitem" className="made-chip" onClick={m.go} title={m.title}>
        <GlyphSvg name={m.icon} /><span className="made-t">{m.title}</span>{m.sub && <span className="made-s">{m.sub}</span>}</button>)}
    </div>);
  return <>{out}{choicesNode}{strip}</>;
}
