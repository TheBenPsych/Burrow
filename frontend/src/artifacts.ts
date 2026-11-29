/**
 * Artifacts and pick lists: finds the special blocks in a reply (also while it's still streaming).
 * Mirror of backend/burrow/artifacts.py `parse` (the format the model is taught lives there, in PROMPT).
 */
import type { Message } from "./api";

export type ArtifactType = "html" | "svg" | "mermaid" | "markdown" | "code";
export type Artifact = { id: string; type: ArtifactType; title: string; language: string; content: string; complete: boolean };
export type Segment = { kind: "text"; text: string } | { kind: "artifact"; index: number };
export type Choices = { question: string; options: string[] };
export type Parsed = { segments: Segment[]; artifacts: Artifact[]; choices: Choices | null };

const TYPES = new Set(["html", "svg", "mermaid", "markdown", "code"]);
const ALIASES: Record<string, ArtifactType> = {
  "text/html": "html", htm: "html", web: "html", "application/vnd.ant.html": "html",
  "image/svg+xml": "svg", "image/svg": "svg", "application/vnd.ant.mermaid": "mermaid", diagram: "mermaid",
  "text/markdown": "markdown", md: "markdown", document: "markdown", doc: "markdown", text: "markdown",
  "application/vnd.ant.code": "code",
};

function attrs(raw: string): Record<string, string> {
  const out: Record<string, string> = {};
  for (const m of raw.matchAll(/([a-zA-Z_-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))/g)) {
    out[m[1].toLowerCase()] = m[2] ?? m[3] ?? m[4] ?? "";
  }
  return out;
}

function normType(t: string, content: string): ArtifactType {
  let x = (t || "").trim().toLowerCase();
  x = ALIASES[x] ?? x;
  if (TYPES.has(x)) return x as ArtifactType;
  const head = content.trimStart().slice(0, 200).toLowerCase();
  if (head.startsWith("<svg")) return "svg";
  if (/^(<!doctype|<html|<head|<body|<div|<style)/.test(head)) return "html";
  if (/^(graph|flowchart|sequencediagram|classdiagram|statediagram|erdiagram|gantt|pie|mindmap|timeline)\b/.test(head)) return "mermaid";
  return x ? "code" : "markdown";
}

export function slug(text: string): string {
  return (text || "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 48) || "artifact";
}

function unfence(content: string): [string, string] {
  const s = content.replace(/^\n+|\n+$/g, "");
  const m = /^\s*```([\w+-]*)[^\n]*\n([\s\S]*?)\n?```\s*$/.exec(s);
  if (m) return [m[2], m[1].toLowerCase()];
  // still streaming: an opening fence with no closing one yet
  const open = /^\s*```([\w+-]*)[^\n]*\n([\s\S]*)$/.exec(s);
  return open ? [open[2], open[1].toLowerCase()] : [s, ""];
}

function titleOf(content: string, kind: ArtifactType): string {
  const t = /<title>([\s\S]*?)<\/title>/i.exec(content);
  if (t && t[1].trim()) return t[1].trim().slice(0, 80);
  const h = /^#\s+(.+)$/m.exec(content);
  if (kind === "markdown" && h) return h[1].trim().slice(0, 80);
  return { html: "Web page", svg: "Picture", mermaid: "Diagram", markdown: "Document", code: "Code" }[kind];
}

function wholePage(code: string): boolean {
  const low = code.toLowerCase();
  return low.includes("<html") || low.includes("<!doctype") || (low.includes("<body") && low.includes("</body>")) ||
    ((low.includes("<style") || low.includes("<script")) && code.split("\n").length > 15);
}

export function parseOptions(block: string): string[] {
  const out: string[] = [];
  for (const raw of block.split("\n")) {
    const m = /^(?:[-*•]|\d+[.)]|\[\s?\])\s+(.*)$/.exec(raw.trim());
    if (!m) continue;
    const opt = m[1].replace(/\*\*(.*?)\*\*/g, "$1").trim();
    if (opt && !out.includes(opt)) out.push(opt.slice(0, 200));
  }
  return out.slice(0, 6);
}

/** Hide a half-typed "<artif" / "<choi" at the very end while the reply streams. */
function trimPartialTag(text: string): string {
  const m = /<\/?([a-z]*)$/i.exec(text);
  if (!m) return text;
  const w = m[1].toLowerCase();
  return ["artifact", "choices", "options"].some((t) => t.startsWith(w)) ? text.slice(0, m.index) : text;
}

const cache = new Map<string, Parsed>();

export function parse(input: string): Parsed {
  const hit = cache.get(input);
  if (hit) return hit;
  let text = trimPartialTag(input);
  const segments: Segment[] = [];
  const artifacts: Artifact[] = [];
  let choices: Choices | null = null;

  const found = [...text.matchAll(/<(choices|options)\b([^>]*)>([\s\S]*?)(?:<\/\1\s*>|$)/gi)];
  if (found.length) {
    const m = found[found.length - 1];
    const opts = parseOptions(m[3]);
    if (opts.length) choices = { question: attrs(m[2]).question ?? "", options: opts };
    text = text.slice(0, m.index) + text.slice((m.index ?? 0) + m[0].length);
  }

  const open = /<artifact\b([^>]*)>/gi;
  let pos = 0;
  for (;;) {
    open.lastIndex = pos;
    const m = open.exec(text);
    if (!m) break;
    if (m.index > pos) segments.push({ kind: "text", text: text.slice(pos, m.index) });
    const closeRe = /<\/artifact\s*>/gi;
    closeRe.lastIndex = m.index + m[0].length;
    const close = closeRe.exec(text);
    const body = text.slice(m.index + m[0].length, close ? close.index : text.length);
    const [content, fenceLang] = unfence(close ? body : trimPartialClose(body));
    const a = attrs(m[1]);
    const kind = normType(a.type || fenceLang, content);
    const title = a.title || titleOf(content, kind);
    artifacts.push({ id: slug(a.id || a.identifier || title), type: kind, title,
      language: a.language || (kind === "code" ? fenceLang : ""), content, complete: !!close });
    segments.push({ kind: "artifact", index: artifacts.length - 1 });
    pos = close ? close.index + close[0].length : text.length;
  }
  let rest = text.slice(pos);
  if (!artifacts.length) {
    let outPos = 0;
    for (const f of rest.matchAll(/```([\w+-]*)[^\n]*\n([\s\S]*?)(?:\n```|$)/g)) {
      const lang = f[1].toLowerCase();
      const code = f[2];
      let kind: ArtifactType | "" = "";
      if ((lang === "html" || lang === "htm") && wholePage(code)) kind = "html";
      else if (lang === "svg" || (["xml", "html", ""].includes(lang) && code.trimStart().toLowerCase().startsWith("<svg"))) kind = "svg";
      else if (lang === "mermaid") kind = "mermaid";
      if (!kind) continue;
      if ((f.index ?? 0) > outPos) segments.push({ kind: "text", text: rest.slice(outPos, f.index) });
      const title = titleOf(code, kind);
      artifacts.push({ id: slug(title), type: kind, title, language: "", content: code, complete: f[0].trimEnd().endsWith("```") });
      segments.push({ kind: "artifact", index: artifacts.length - 1 });
      outPos = (f.index ?? 0) + f[0].length;
    }
    rest = rest.slice(outPos);
  }
  if (rest) segments.push({ kind: "text", text: rest });
  const out = { segments, artifacts, choices };
  if (cache.size > 300) cache.clear();
  cache.set(input, out);
  return out;
}

function trimPartialClose(body: string): string {
  const m = /<\/?[a-z]*$/i.exec(body);
  return m && "</artifact".startsWith(m[0].toLowerCase()) ? body.slice(0, m.index) : body;
}

export type Version = Artifact & { msgId: string; n: number };

/** Every artifact in the chat, grouped by id: each later copy with the same id is a new version. */
export function collectVersions(messages: Message[], live?: { id: string; content: string } | null): Map<string, Version[]> {
  const out = new Map<string, Version[]>();
  const add = (a: Artifact, msgId: string) => {
    const list = out.get(a.id) ?? [];
    list.push({ ...a, msgId, n: list.length + 1 });
    out.set(a.id, list);
  };
  for (const m of messages) {
    if (m.role !== "assistant") continue;
    for (const a of parse(m.content).artifacts) add(a, m.id);
  }
  if (live) for (const a of parse(live.content).artifacts) add(a, live.id);
  return out;
}

export const EXT: Record<ArtifactType, string> = { html: "html", svg: "svg", mermaid: "mmd", markdown: "md", code: "txt" };
const LANG_EXT: Record<string, string> = {
  python: "py", py: "py", javascript: "js", js: "js", typescript: "ts", ts: "ts", tsx: "tsx", jsx: "jsx", css: "css",
  json: "json", bash: "sh", sh: "sh", shell: "sh", powershell: "ps1", sql: "sql", c: "c", cpp: "cpp", "c++": "cpp",
  csharp: "cs", "c#": "cs", java: "java", rust: "rs", go: "go", lua: "lua", yaml: "yml", batch: "bat", bat: "bat",
};

export function fileName(a: Artifact): string {
  const ext = a.type === "code" ? (LANG_EXT[a.language.toLowerCase()] ?? "txt") : EXT[a.type];
  return `${slug(a.title)}.${ext}`;
}

export const TYPE_LABEL: Record<ArtifactType, string> = {
  html: "Web page", svg: "Picture", mermaid: "Diagram", markdown: "Document", code: "Code",
};
