import { Artifact, TYPE_LABEL, parse } from "../artifacts";
import { Markdown } from "./Markdown";
import { GlyphName, GlyphSvg } from "./glyphs";

const ICON: Record<Artifact["type"], GlyphName> = { html: "globe", svg: "image", mermaid: "diagram", markdown: "page", code: "code" };

/** An AI reply: ordinary text, plus cards for artifacts (they open in the side panel) and pick-list buttons. */
export function ReplyBody({ text, streaming, versionOf, onOpen, onPick, pickable, openId }: {
  text: string; streaming?: boolean;
  versionOf: (a: Artifact, occurrence: number) => { n: number; total: number };
  onOpen: (a: Artifact, occurrence: number) => void;
  onPick?: (option: string) => void; pickable: boolean; openId?: string | null;
}) {
  const p = parse(text);
  const seen = new Map<string, number>();
  const lastText = [...p.segments].reverse().find((s) => s.kind === "text");
  return (
    <>
      {p.segments.map((s, i) => {
        if (s.kind === "text") {
          return s.text.trim() ? <Markdown key={i} text={s.text} streaming={streaming && s === lastText && !p.choices} /> : null;
        }
        const a = p.artifacts[s.index];
        const occ = seen.get(a.id) ?? 0;
        seen.set(a.id, occ + 1);
        const v = versionOf(a, occ);
        const writing = streaming && !a.complete;
        return (
          <button key={i} className={"art-card" + (openId === a.id ? " on" : "")} onClick={() => onOpen(a, occ)}
            title="Open it in the side panel">
            <span className="art-ico">{writing ? <span className="spinner" /> : <GlyphSvg name={ICON[a.type] ?? "page"} />}</span>
            <span className="art-meta">
              <strong>{a.title}</strong>
              <span>{TYPE_LABEL[a.type]}{v.total > 1 ? ` · version ${v.n}` : ""}
                {writing ? ` · writing… ${(a.content.length / 1024).toFixed(1)} KB` : " · click to open"}</span>
            </span>
          </button>
        );
      })}
      {p.choices && (
        <div className={"picks" + (pickable && !streaming ? "" : " old")} role="group" aria-label={p.choices.question || "Pick one"}>
          {p.choices.question && <div className="picks-q">{p.choices.question}</div>}
          {p.choices.options.map((o) => (
            <button key={o} className="pick" disabled={!pickable || streaming || !onPick} onClick={() => onPick?.(o)}>{o}</button>
          ))}
          {pickable && !streaming && (
            <button className="pick other" onClick={() => (document.querySelector(".composer textarea") as HTMLTextAreaElement | null)?.focus()}>
              Something else…</button>
          )}
        </div>
      )}
    </>
  );
}
