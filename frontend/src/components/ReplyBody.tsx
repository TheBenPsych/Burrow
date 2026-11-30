import { ReactNode } from "react";
import { Artifact, TYPE_LABEL, parse } from "../artifacts";
import { ChatPicture, splitPictures } from "../pictures";
import { PictureCard, RedoOpts } from "./ChatPicture";
import { Markdown } from "./Markdown";
import { GlyphName, GlyphSvg } from "./glyphs";

const ICON: Record<Artifact["type"], GlyphName> = { html: "globe", svg: "image", mermaid: "diagram", markdown: "page", code: "code" };

export type PictureHandlers = {
  onRedo?: (p: ChatPicture, opts?: RedoOpts) => void; onCancel?: (p: ChatPicture) => void; onGoImages?: () => void;
  onDrawTag?: (index: number) => void; onChoose?: (p: ChatPicture, imageId: string) => void;
  onLetter?: (p: ChatPicture) => void;
};

/** An AI reply: ordinary text, plus cards for artifacts (they open in the side panel), pictures the model asked for
 * (drawn where the <picture> tag was) and pick-list buttons. */
export function ReplyBody({ text, streaming, versionOf, onOpen, onPick, pickable, openId, pictures, picHandlers }: {
  text: string; streaming?: boolean;
  versionOf: (a: Artifact, occurrence: number) => { n: number; total: number };
  onOpen: (a: Artifact, occurrence: number) => void;
  onPick?: (option: string) => void; pickable: boolean; openId?: string | null;
  pictures?: ChatPicture[]; picHandlers?: PictureHandlers;
}) {
  const parts = splitPictures(text);
  const seen = new Map<string, number>();
  const lastTextPart = [...parts].reverse().find((x) => x.kind === "text");
  const out: ReactNode[] = [];
  let choicesNode: ReactNode = null;

  parts.forEach((part, pi) => {
    if (part.kind === "pic") {
      out.push(<PictureCard key={`pic${pi}`} pic={pictures?.find((x) => x.idx === part.index)} prompt={part.prompt}
        writing={streaming} onRedo={picHandlers?.onRedo} onCancel={picHandlers?.onCancel}
        onGoImages={picHandlers?.onGoImages} onChoose={picHandlers?.onChoose} onLetter={picHandlers?.onLetter}
        onDrawTag={picHandlers?.onDrawTag && part.complete ? () => picHandlers.onDrawTag?.(part.index) : undefined} />);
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
      onCancel={picHandlers?.onCancel} onGoImages={picHandlers?.onGoImages} onChoose={picHandlers?.onChoose} onLetter={picHandlers?.onLetter} />);
  }
  return <>{out}{choicesNode}</>;
}
