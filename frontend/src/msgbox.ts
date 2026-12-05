// v0.60.0 smarter message box: smart paste and the @ mention helper.

/** What a paste looks like, so it can be tidied before it lands in the box. */
export type PasteKind = "code" | "table" | "link" | "plain";

const CODE_HINTS = /^(\s*(import|from|def|class|function|const|let|var|public|private|package|#include|using|fn|func)\b|.*[;{}]\s*$|\s{2,}\S)/;

export function pasteKind(t: string): PasteKind {
  const s = t.trim();
  if (!s) return "plain";
  if (/^https?:\/\/\S+$/.test(s)) return "link";
  if (s.startsWith("```")) return "plain";
  const lines = s.split(/\r?\n/);
  if (lines.length >= 2 && lines.every((l) => l.includes("\t")) && new Set(lines.map((l) => l.split("\t").length)).size === 1) return "table";
  if (lines.length >= 3) {
    const codey = lines.filter((l) => CODE_HINTS.test(l)).length;
    if (codey / lines.length >= 0.5) return "code";
  }
  return "plain";
}

function guessLang(t: string): string {
  if (/^\s*(def|import|from)\s|:\s*$/m.test(t) && !/[{};]\s*$/m.test(t)) return "python";
  if (/\bpublic (class|static)|@Override|package [a-z.]+;/.test(t)) return "java";
  if (/^\s*[{[]/.test(t) && /"\s*:/.test(t)) return "json";
  if (/<\/?[a-z][\s\S]*>/i.test(t)) return "html";
  if (/\b(const|let|function|=>)\b/.test(t)) return "javascript";
  return "";
}

/** Spreadsheet cells (tab-separated) become a table; code gets a code box; anything else is left alone. */
export function tidyPaste(t: string): { text: string; kind: PasteKind } {
  const kind = pasteKind(t);
  if (kind === "code") return { kind, text: "```" + guessLang(t) + "\n" + t.replace(/\s+$/, "") + "\n```\n" };
  if (kind === "table") {
    const rows = t.trim().split(/\r?\n/).map((l) => "| " + l.split("\t").map((c) => c.trim().replace(/\|/g, "\\|")).join(" | ") + " |");
    const n = t.trim().split(/\r?\n/)[0].split("\t").length;
    rows.splice(1, 0, "|" + " --- |".repeat(n));
    return { kind, text: rows.join("\n") + "\n" };
  }
  return { kind, text: t };
}

/** The "@word" being typed right before the cursor, if any. */
export function mentionAt(text: string, caret: number): { start: number; q: string } | null {
  const before = text.slice(0, caret);
  const m = /(^|\s)@([^\s@]{0,30}(?: [^\s@]{1,30})?)$/.exec(before);
  if (!m) return null;
  return { start: caret - m[2].length - 1, q: m[2] };
}
