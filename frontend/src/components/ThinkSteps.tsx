// v0.89.0 (batch 16, 4) thinking you can read: the model's thinking is split into short steps with headings (each
// folds open on tap), and the closed line says what it settled on. No extra model: Burrow reads the thinking itself.
// The thinking guide (smarts.THINK_GUIDE) asks the model for a bold title line per stage; older or smaller models that
// don't write them get titles from each paragraph's first words.
import { IconBulb, IconCheck } from "./icons";

export type ThinkStep = { title: string; body: string };

const BOLD_LINE = /^\s*(?:#{1,4}\s*)?\*\*([^*\n]{2,80}?)\*\*\s*:?\s*(.*)$/;
const FILLER = /^(okay|ok|alright|all right|so|hmm+|um+|well|wait|now|first(ly)?|next|then|also|actually|right|good|great|let me see|let's see|let me|let's|i need to|i should|i'll|i will|i think|i must|i want to|we need to|now i)\b[\s,.:;!-]*/i;
const ASKING = /^(the user|they|user)('s| is| are)?\s+(wants?|is asking|asks?|asked|would like|needs?|question)/i;
const MAX_STEPS = 6;

function cap(s: string): string {
  return s ? s[0].toUpperCase() + s.slice(1) : s;
}

// v1.3.1 (Ben's test: the closed line read "```html <!DOCTYPE html> <html lang=…"): code in the thinking gets a plain
// heading, and the summary never shows it
const CODE = /^\s*(```|<\/?[a-z!][^>]*>|[{}[\]();]|(function|const|let|var|import|export|def|class|return|if|for)\b[^.?!]*[({=:])/i;
export const CODE_TITLE = "Drafting the code";

/** A short heading from a paragraph's first words ("Okay so the user wants a sword" -> "What you're asking"). */
export function titleOf(text: string): string {
  if (CODE.test(text)) return CODE_TITLE;
  let t = text.trim().replace(/^[-*>#\d.)\s]+/, "").replace(/\*\*/g, "");
  for (let i = 0; i < 4; i++) {
    const next = t.replace(FILLER, "");
    if (next === t) break;
    t = next;
  }
  if (ASKING.test(t)) return "What you're asking";
  const clause = t.split(/(?<=[.?!:;])\s|,\s|\s[-–—]\s/)[0].replace(/[.?!:;,]+$/, "");
  const words = clause.split(/\s+/).filter(Boolean);
  let out = words.slice(0, 7).join(" ");
  if (words.length > 7) out += "…";
  if (out.length > 52) out = out.slice(0, 51).trimEnd() + "…";
  return cap(out) || "Thinking";
}

/** Split thinking into at most six titled steps. */
export function splitThinking(text: string): ThinkStep[] {
  const src = (text || "").trim();
  if (!src) return [];
  const lines = src.split("\n");
  // 1. The model wrote its own bold step titles (the thinking guide asks for them).
  const titled: ThinkStep[] = [];
  let cur: ThinkStep | null = null;
  for (const line of lines) {
    const m = BOLD_LINE.exec(line);
    if (m && m[1].trim().split(/\s+/).length <= 9) {
      if (cur) titled.push(cur);
      cur = { title: cap(m[1].trim().replace(/[:.]$/, "")), body: m[2] || "" };
    } else if (cur) {
      cur.body += (cur.body ? "\n" : "") + line;
    } else {
      cur = { title: "", body: line };
    }
  }
  if (cur) titled.push(cur);
  if (titled.filter((s) => s.title).length >= 2) {
    return merge(titled.map((s) => ({ title: s.title || titleOf(s.body), body: s.body.trim() })));
  }
  // 2. No titles: one step per paragraph (or per line when there are no blank lines), titled from its first words.
  let parts = src.split(/\n\s*\n/).map((p) => p.trim()).filter(Boolean);
  if (parts.length < 2) parts = lines.map((l) => l.trim()).filter(Boolean);
  if (parts.length < 2) return [{ title: titleOf(src), body: src }];
  return merge(parts.map((p) => ({ title: titleOf(p), body: p })));
}

/** Keep at most six steps: neighbours are joined, keeping the first one's title. */
function merge(all: ThinkStep[]): ThinkStep[] {
  const steps: ThinkStep[] = [];
  for (const st of all) {  // v1.3.1 code split over several paragraphs is one step
    const prev = steps[steps.length - 1];
    if (prev && st.title === CODE_TITLE && prev.title === CODE_TITLE) prev.body += "\n\n" + st.body;
    else steps.push({ ...st });
  }
  if (steps.length <= MAX_STEPS) return steps;
  const per = Math.ceil(steps.length / MAX_STEPS);
  const out: ThinkStep[] = [];
  for (let i = 0; i < steps.length; i += per) {
    const group = steps.slice(i, i + per);
    out.push({ title: group[0].title, body: group.map((g) => g.body).join("\n\n") });
  }
  return out;
}

// v0.89.1 Ben's test: the summary said "Keep formatting light" / "Keep it under maybe 300 words": steps about how
// to write the reply (length, format, tone) aren't what it decided, so the summary skips them.
const META = /\b(format(ting)?|words?|length|long|short|concise|brief|tone|style of (the )?(reply|answer)|reply|answer|response|draft(ing)?|write|writing|markdown|bullets?|headings?|sources|cite|citations?)\b/i;

/** What it settled on: the last step's heading that isn't about how to write the reply (more than one step only). */
export function decided(steps: ThinkStep[]): string {
  if (steps.length < 2) return "";
  for (let i = steps.length - 1; i >= 1; i--) {
    if (!META.test(steps[i].title) && steps[i].title !== CODE_TITLE && !CODE.test(steps[i].title)) return steps[i].title;
  }
  return "";
}

export function ThinkBox({ text, head, live, now }: { text: string; head: string; live?: boolean; now?: string }) {
  const steps = splitThinking(text);
  const last = decided(steps);
  return (
    <details className={"think" + (live ? " thinking" : "")}>
      <summary><IconBulb className="ico" />{head}
        {live ? (now ? <span className="think-now">{now}</span> : null) : last ? <span className="think-sum"> · {last}</span> : null}
      </summary>
      {steps.length > 1 ? (
        <div className="think-steps">{steps.map((s, i) => {
          const active = live && i === steps.length - 1;
          return <details key={i} className={"think-step" + (active ? " active" : "")}>
            <summary>{active ? <span className="think-dot" aria-hidden="true" /> : <IconCheck className="ico" />}{s.title}</summary>
            <div>{s.body}</div>
          </details>;
        })}</div>
      ) : <div>{text}</div>}
    </details>
  );
}
