import DOMPurify from "dompurify";
import hljs from "highlight.js/lib/common";
import { marked } from "marked";
import { MouseEvent, useMemo } from "react";
import { chartCsv, chartSvg, parseChart } from "../chart";

// v0.19.0: Claude-style reply text. Code blocks get a header with the language and a Copy button, plus colors;
// tables scroll on their own; web citations like [3] become small numbered chips that open the source.

const esc = (s: string) => s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]!));
const LANG_NAMES: Record<string, string> = { js: "JavaScript", javascript: "JavaScript", ts: "TypeScript", typescript: "TypeScript",
  py: "Python", python: "Python", sh: "Shell", bash: "Bash", shell: "Shell", json: "JSON", html: "HTML", xml: "XML", css: "CSS",
  java: "Java", kotlin: "Kotlin", cpp: "C++", c: "C", csharp: "C#", cs: "C#", rust: "Rust", go: "Go", sql: "SQL", yaml: "YAML",
  yml: "YAML", md: "Markdown", markdown: "Markdown", powershell: "PowerShell", ps1: "PowerShell", bat: "Batch", toml: "TOML", ini: "INI" };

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
      return `<div class="code-block"><div class="cb-head"><span>${esc(label)}</span><button type="button" class="cb-copy">Copy</button></div>`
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

function copyClick(e: MouseEvent<HTMLDivElement>) {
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

export function Markdown({ text, streaming }: { text: string; streaming?: boolean }) {
  const html = useMemo(() => {
    const clean = DOMPurify.sanitize(marked.parse(text, { async: false }) as string, { ADD_ATTR: ["target", "data-csv"] })
      .replace(/<table>/g, '<div class="table-wrap"><table>').replace(/<\/table>/g, "</table></div>");
    return addCitations(clean, sourcesIn(text));
  }, [text]);
  return <div className={"md" + (streaming ? " cursor" : "")} onClick={copyClick} dangerouslySetInnerHTML={{ __html: html }} />;
}
