import { work } from "./work";

// v0.49.0 Any language: the app's own words are translated by the helper model, once, and kept. Chat messages,
// stories and anything you type are never touched.

const SKIP = "textarea, input, pre, code, .bubble, .msgs, .markdown, .reply, [contenteditable], [data-no-translate], .artifact-panel, script, style";
const original = new WeakMap<Node, string>();
const lastSet = new WeakMap<Node, string>();
const originalAttr = new WeakMap<Element, Record<string, string>>();
const ATTRS = ["placeholder", "title", "aria-label"];
let dict: Record<string, string> = {};
let lang = "";
let observer: MutationObserver | null = null;
let queued = new Set<string>();
let timer = 0;

function wanted(s: string): boolean {
  const t = s.trim();
  return t.length > 1 && t.length <= 500 && /[A-Za-z]{2}/.test(t);
}

function skip(el: Element | null): boolean {
  return !el || !!el.closest(SKIP);
}

function apply(root: Node) {
  const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
  let n: Node | null = walk.currentNode;
  while (n) {
    if (n.nodeType === Node.TEXT_NODE) {
      const el = n.parentElement;
      if (!skip(el)) {
        const src = original.get(n) ?? n.nodeValue ?? "";
        if (wanted(src)) {
          const key = src.trim();
          if (dict[key]) {
            if (!original.has(n)) original.set(n, src);
            const out = src.replace(key, dict[key]);
            if (n.nodeValue !== out) { lastSet.set(n, out); n.nodeValue = out; }
          } else queued.add(key);
        }
      }
    } else if (n instanceof Element && !skip(n)) {
      for (const a of ATTRS) {
        const saved = originalAttr.get(n) || {};
        const src = saved[a] ?? n.getAttribute(a);
        if (!src || !wanted(src)) continue;
        if (dict[src.trim()]) {
          if (!(a in saved)) { saved[a] = src; originalAttr.set(n, saved); }
          if (n.getAttribute(a) !== dict[src.trim()]) n.setAttribute(a, dict[src.trim()]);
        } else queued.add(src.trim());
      }
    }
    n = walk.nextNode();
  }
  schedule();
}

function schedule() {
  if (!queued.size || timer) return;
  timer = window.setTimeout(async () => {
    timer = 0;
    const texts = [...queued].slice(0, 300);
    texts.forEach((t) => queued.delete(t));
    try {
      const r = await work.translate(texts);
      if (!r.lang) return;
      Object.assign(dict, r.done);
      if (Object.keys(r.done).length) apply(document.body);
      if (r.waiting) window.setTimeout(() => { texts.filter((t) => !dict[t]).forEach((t) => queued.add(t)); schedule(); }, 8000);
    } catch { /* offline or busy: try later */ }
  }, 700);
}

/** Turn translation on (lang set) or off (empty: the page is put back as it was). */
export function startTranslating(newLang: string) {
  if (newLang === lang) return;
  lang = newLang;
  dict = {};
  queued = new Set();
  observer?.disconnect();
  observer = null;
  if (!lang || lang.toLowerCase() === "english") { window.location.reload(); return; }
  observer = new MutationObserver((muts) => {
    for (const m of muts) {
      if (m.type === "characterData") {
        if (lastSet.get(m.target) !== m.target.nodeValue) { original.delete(m.target); apply(m.target); }
      }
      else m.addedNodes.forEach((x) => apply(x));
    }
  });
  observer.observe(document.body, { childList: true, subtree: true, characterData: true });
  apply(document.body);
}

export async function initLanguage() {
  try {
    const f = await work.feel();
    if (f.language && f.language.toLowerCase() !== "english") startTranslating(f.language);
  } catch { /* not ready yet */ }
}
