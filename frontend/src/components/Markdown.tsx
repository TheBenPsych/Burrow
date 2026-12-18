import DOMPurify from "dompurify";
import hljs from "highlight.js/lib/common";
import { marked } from "marked";
import { MouseEvent, useMemo } from "react";
import { chartCsv, chartSvg, parseChart } from "../chart";
import katex from "katex";
import "katex/dist/katex.min.css";

// v0.19.0: Claude-style reply text. Code blocks get a header with the language and a Copy button, plus colors;
// tables scroll on their own; web citations like [3] become small numbered chips that open the source.

const esc = (s: string) => s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]!));
const LANG_NAMES: Record<string, string> = { js: "JavaScript", javascript: "JavaScript", ts: "TypeScript", typescript: "TypeScript",
  py: "Python", python: "Python", sh: "Shell", bash: "Bash", shell: "Shell", json: "JSON", html: "HTML", xml: "XML", css: "CSS",
  java: "Java", kotlin: "Kotlin", cpp: "C++", c: "C", csharp: "C#", cs: "C#", rust: "Rust", go: "Go", sql: "SQL", yaml: "YAML",
  yml: "YAML", md: "Markdown", markdown: "Markdown", powershell: "PowerShell", ps1: "PowerShell", bat: "Batch", toml: "TOML", ini: "INI" };

// v0.75.0 file names for "Download" on a code box
const EXT: Record<string, string> = { javascript: "js", js: "js", typescript: "ts", ts: "ts", python: "py", py: "py", sh: "sh", bash: "sh",
  shell: "sh", json: "json", html: "html", xml: "xml", css: "css", java: "java", kotlin: "kt", cpp: "cpp", c: "c", csharp: "cs", cs: "cs",
  rust: "rs", go: "go", sql: "sql", yaml: "yaml", yml: "yaml", md: "md", markdown: "md", powershell: "ps1", ps1: "ps1", bat: "bat",
  toml: "toml", ini: "ini", lua: "lua", php: "php", ruby: "rb", rb: "rb", swift: "swift", jsx: "jsx", tsx: "tsx", svg: "svg", csv: "csv" };

// v0.75.0 pretty maths: $$...$$ or \[...\] on their own lines, and $...$ or \(...\) inside a sentence.
function tex(src: string, display: boolean): string {
  try { return katex.renderToString(src, { displayMode: display, throwOnError: false, output: "html", strict: "ignore" }); }
  catch { return esc(src); }
}
marked.use({
  extensions: [
    { name: "mathBlock", level: "block",
      start: (src: string) => src.match(/\$\$|\\\[/)?.index,
      tokenizer(src: string) {
        const m = /^\$\$([\s\S]+?)\$\$[^\S\n]*(?:\n|$)/.exec(src) || /^\\\[([\s\S]+?)\\\][^\S\n]*(?:\n|$)/.exec(src);
        if (m) return { type: "mathBlock", raw: m[0], text: m[1].trim() };
      },
      renderer: (t) => `<div class="math-block">${tex(String(t.text || ""), true)}</div>` },
    { name: "mathInline", level: "inline",
      start: (src: string) => src.match(/\$|\\\(/)?.index,
      tokenizer(src: string) {
        const m = /^\$(?!\s)([^$\n]{1,300}?)(?<!\s)\$(?![0-9])/.exec(src) || /^\\\(([\s\S]{1,300}?)\\\)/.exec(src);
        if (m && /[\\^_={}]|^[a-zA-Z]$/.test(m[1])) return { type: "mathInline", raw: m[0], text: m[1] };
      },
      renderer: (t) => tex(String(t.text || ""), false) },
  ],
});

marked.use({
  gfm: true, breaks: true,
  renderer: {
    code({ text, lang }: { text: string; lang?: string }) {
      const l = (lang || "").trim().split(/\s/)[0].toLowerCase();
      if (l === "chart") {  // v0.42.0: charts in chat
        const spec = parseChart(text);
        const svg = spec ? chartSvg(spec) : "";
        if (spec && svg) {
          return `<div class="code-block chart-block"><div class="cb-head"><span>Chart</span><span>`
            + `<button type="button" class="cb-copy cb-data" data-csv="${esc(chartCsv(spec))}">Copy data</button>`
            + `<button type="button" class="cb-copy cb-png">Save picture</button></span></div>${svg}</div>`;
        }
      }
      let body = esc(text);
      try {
        if (l && hljs.getLanguage(l)) body = hljs.highlight(text, { language: l, ignoreIllegals: true }).value;
        else if (!l && text.length < 4000) body = hljs.highlightAuto(text).value;
      } catch { /* plain text is fine */ }
      const label = LANG_NAMES[l] || (l ? l : "Code");
      const file = `code.${EXT[l] || "txt"}`;
      return `<div class="code-block"><div class="cb-head"><span>${esc(label)}</span><span class="cb-btns">`
        + `<button type="button" class="cb-wrap" title="Wrap long lines">Wrap</button>`
        + `<button type="button" class="cb-dl" data-file="${esc(file)}" title="Save as ${esc(file)}">Download</button>`
        + `<button type="button" class="cb-open" data-lang="${esc(label)}" title="Open in a side panel">Open</button>`
        + `<button type="button" class="cb-copy">Copy</button></span></div>`
        + `<pre><code class="hljs">${body}</code></pre></div>`;
    },
  },
});

type Source = { title: string; url: string };
const SOURCE_LINE = /^\s*(?:[-*]\s*)?\[(\d{1,2})\]\s*(.+?)\s*(?:[-–—:]\s*)?<?(https?:\/\/[^\s>)\]]+)>?\)?\s*$/gm;

function sourcesIn(text: string): Map<string, Source> {
  const out = new Map<string, Source>();
  for (const m of text.matchAll(SOURCE_LINE)) {
    const title = m[2].replace(/[[\]()]/g, "").replace(/\s*[-–—:]\s*$/, "").trim();
    if (!out.has(m[1])) out.set(m[1], { title, url: m[3] });
  }
  return out;
}

/** Turn [3] in the text into a chip linking to source 3 (not inside code or links). */
function addCitations(html: string, sources: Map<string, Source>): string {
  if (!sources.size || typeof DOMParser === "undefined") return html;
  const doc = new DOMParser().parseFromString(`<div>${html}</div>`, "text/html");
  const root = doc.body.firstElementChild!;
  const walker = doc.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const nodes: Text[] = [];
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    if (/\[\d{1,2}\]/.test(n.nodeValue || "") && !(n.parentElement?.closest("code, pre, a"))) nodes.push(n as Text);
  }
  for (const n of nodes) {
    const frag = doc.createDocumentFragment();
    let last = 0;
    const v = n.nodeValue || "";
    for (const m of v.matchAll(/\[(\d{1,2})\]/g)) {
      const s = sources.get(m[1]);
      if (!s) continue;
      frag.append(v.slice(last, m.index));
      const a = doc.createElement("a");
      a.className = "cite"; a.href = s.url; a.target = "_blank"; a.rel = "noreferrer noopener";
      let host = s.url;
      try { host = new URL(s.url).hostname.replace(/^www\./, ""); } catch { /* keep the url */ }
      a.title = `${s.title}\n${host}`; a.textContent = m[1];
      frag.append(a);
      last = (m.index || 0) + m[0].length;
    }
    if (last === 0) continue;
    frag.append(v.slice(last));
    n.replaceWith(frag);
  }
  return root.innerHTML;
}

const safeDecode = (x: string) => { try { return decodeURI(x); } catch { return x; } };
/** v0.75.0 link previews: a link on its own line becomes a small card with the site's name and address. */
function linkCards(html: string): string {
  if (!html.includes("<a") || typeof DOMParser === "undefined") return html;
  const doc = new DOMParser().parseFromString(`<div>${html}</div>`, "text/html");
  const root = doc.body.firstElementChild!;
  let changed = false;
  root.querySelectorAll("p").forEach((p) => {
    const a = p.querySelector("a");
    if (!a || p.children.length !== 1 || (p.textContent || "").trim() !== (a.textContent || "").trim() || a.classList.contains("cite")) return;
    let u: URL;
    try { u = new URL(a.getAttribute("href") || ""); } catch { return; }
    if (!/^https?:$/.test(u.protocol)) return;
    const host = u.hostname.replace(/^www\./, "");
    const label = (a.textContent || "").trim();
    a.className = "link-card"; a.target = "_blank"; a.rel = "noreferrer noopener";
    a.textContent = "";
    const ini = doc.createElement("span"); ini.className = "lc-ini"; ini.textContent = host.slice(0, 1).toUpperCase();
    const box = doc.createElement("span"); box.className = "lc-txt";
    const t = doc.createElement("span"); t.className = "lc-title"; t.textContent = label === u.href || label === a.getAttribute("href") ? host : label;
    const h = doc.createElement("span"); h.className = "lc-url"; h.textContent = host + (u.pathname.length > 1 ? safeDecode(u.pathname).slice(0, 60) : "");
    box.append(t, h); a.append(ini, box);
    p.className = "link-card-p";
    changed = true;
  });
  return changed ? root.innerHTML : html;
}

function savePng(block: HTMLElement) {
  const svg = block.querySelector("svg");
  if (!svg) return;
  const clone = svg.cloneNode(true) as SVGSVGElement;
  const css = getComputedStyle(block);
  // Inline the theme colors so the saved picture looks like it does in the chat.
  svg.querySelectorAll("*").forEach((el, i) => {
    const st = getComputedStyle(el as Element);
    const c = clone.querySelectorAll("*")[i] as SVGElement;
    c.setAttribute("style", `fill:${st.fill};stroke:${st.stroke};stroke-width:${st.strokeWidth};font:${st.font};opacity:${st.opacity}`);
  });
  clone.setAttribute("width", "1280"); clone.setAttribute("height", "680");
  const img = new Image();
  img.onload = () => {
    const cv = document.createElement("canvas");
    cv.width = 1280; cv.height = 680;
    const ctx = cv.getContext("2d")!;
    ctx.fillStyle = css.backgroundColor || "#fff"; ctx.fillRect(0, 0, cv.width, cv.height);
    ctx.drawImage(img, 0, 0, cv.width, cv.height);
    const a = document.createElement("a");
    a.href = cv.toDataURL("image/png"); a.download = "chart.png"; a.click();
  };
  img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(new XMLSerializer().serializeToString(clone));
}

function download(name: string, text: string, type = "text/plain") {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], { type: type + ";charset=utf-8" })); a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
}
function tableRows(t: HTMLTableElement): string[][] {
  return [...t.rows].map((r) => [...r.cells].map((c) => (c.textContent || "").trim()));
}
const csvCell = (v: string) => (/[",\n]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v);
function flash(b: HTMLElement, text: string) {
  const was = b.textContent; b.textContent = text; b.classList.add("done");
  setTimeout(() => { b.textContent = was; b.classList.remove("done"); }, 1600);
}

function copyClick(e: MouseEvent<HTMLDivElement>) {
  const el = e.target as HTMLElement;
  const tl = el.closest<HTMLButtonElement>(".time-link");
  if (tl) { window.dispatchEvent(new CustomEvent("burrow-seek", { detail: Number(tl.dataset.t || 0) })); return; }
  const wrap = el.closest<HTMLButtonElement>(".cb-wrap");
  if (wrap) { const on = wrap.closest(".code-block")!.classList.toggle("wrapped"); wrap.classList.toggle("on", on); return; }
  const op = el.closest<HTMLButtonElement>(".cb-open");
  if (op) {
    window.dispatchEvent(new CustomEvent("burrow-open-code", { detail: {
      lang: op.dataset.lang || "Code", code: op.closest(".code-block")?.querySelector("pre")?.textContent ?? "",
      html: op.closest(".code-block")?.querySelector("pre")?.innerHTML ?? "", file: op.parentElement?.querySelector<HTMLElement>(".cb-dl")?.dataset.file || "code.txt" } }));
    return;
  }
  const dl = el.closest<HTMLButtonElement>(".cb-dl");
  if (dl) { download(dl.dataset.file || "code.txt", dl.closest(".code-block")?.querySelector("pre")?.textContent ?? ""); return; }
  const tb = el.closest<HTMLButtonElement>(".tb-copy, .tb-csv");
  if (tb) {
    const t = tb.closest(".table-wrap")?.querySelector("table");
    if (!t) return;
    const rows = tableRows(t);
    if (tb.classList.contains("tb-csv")) download("table.csv", "\ufeff" + rows.map((r) => r.map(csvCell).join(",")).join("\r\n"), "text/csv");
    else navigator.clipboard?.writeText(rows.map((r) => r.join("\t")).join("\n")).then(() => flash(tb, "Copied")).catch(() => {});
    return;
  }
  const png = (e.target as HTMLElement).closest<HTMLButtonElement>(".cb-png");
  if (png) { savePng(png.closest(".chart-block") as HTMLElement); return; }
  const data = (e.target as HTMLElement).closest<HTMLButtonElement>(".cb-data");
  if (data) {
    navigator.clipboard?.writeText(data.dataset.csv || "").then(() => {
      data.textContent = "Copied"; setTimeout(() => { data.textContent = "Copy data"; }, 1600);
    }).catch(() => {});
    return;
  }
  const b = (e.target as HTMLElement).closest<HTMLButtonElement>(".cb-copy");
  if (!b) return;
  const code = b.closest(".code-block")?.querySelector("pre")?.textContent ?? "";
  navigator.clipboard?.writeText(code).then(() => {
    b.textContent = "Copied"; b.classList.add("done");
    setTimeout(() => { b.textContent = "Copy"; b.classList.remove("done"); }, 1600);
  }).catch(() => {});
}

/** v0.97.0 [1:23] in a reply about a video: a button that jumps the player to that moment. */
function timeLinks(html: string): string {
  if (!/\[\d{1,2}:\d{2}/.test(html)) return html;
  return html.split(/(<[^>]+>)/).map((part) => part.startsWith("<") ? part : part.replace(/\[((?:\d{1,2}:)?\d{1,2}:\d{2})\]/g, (_m, t: string) => {
    const secs = t.split(":").reduce((n, x) => n * 60 + Number(x), 0);
    return `<button type="button" class="time-link" data-t="${secs}" title="Jump the video to ${t}">▶ ${t}</button>`;
  })).join("");
}

export function Markdown({ text, streaming }: { text: string; streaming?: boolean }) {
  const html = useMemo(() => {
    const clean = DOMPurify.sanitize(marked.parse(text, { async: false }) as string, { ADD_ATTR: ["target", "data-csv"] })
      .replace(/<table>/g, '<div class="table-wrap"><div class="tb-head"><button type="button" class="tb-copy" title="Copy the table (pastes into Excel or Sheets)">Copy</button>'
        + '<button type="button" class="tb-csv" title="Save as a spreadsheet file (opens in Excel)">Save as spreadsheet</button></div><table>').replace(/<\/table>/g, "</table></div>");
    return timeLinks(linkCards(addCitations(clean, sourcesIn(text))));
  }, [text]);
  return <div className={"md" + (streaming ? " cursor" : "")} onClick={copyClick} dangerouslySetInnerHTML={{ __html: html }} />;
}
