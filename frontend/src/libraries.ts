/**
 * v0.45.1: libraries for pages the AI makes. Previews have no internet, so a page that loads Three.js from a CDN
 * (unpkg, jsDelivr, cdnjs…) would stay black. Burrow ships its own Three.js under /vendor/three/ (see vite.config.ts):
 * this swaps the page's links for that copy, put inline as data: URLs through an import map, so the preview still
 * has no network at all.
 */

const cache = new Map<string, Promise<string | null>>();
const done = new Map<string, string>(); // page -> page with libraries, for "open in a new tab" (must stay a click)

function get(path: string): Promise<string | null> {
  if (!cache.has(path)) {
    cache.set(path, fetch(`/vendor/three/${path}`).then(async (r) => {
      const t = r.ok ? await r.text() : "";
      return t && !/^\s*<!doctype/i.test(t) ? t : null; // a missing file comes back as the app page
    }).catch(() => null));
  }
  return cache.get(path)!;
}

function dataUrl(js: string): string {
  const bytes = new TextEncoder().encode(js);
  let bin = "";
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return "data:text/javascript;base64," + btoa(bin);
}

const CDN_THREE = /https?:\/\/(?:unpkg\.com|cdn\.jsdelivr\.net\/npm|cdn\.skypack\.dev|esm\.sh|ga\.jspm\.io\/npm:)\/?three(?:@[\w.^~-]+)?/gi;

/** Point every Three.js link in the page at the names the import map below answers ("three", "three/addons/…"). */
export function normalizeThree(html: string): string {
  return html
    .replace(new RegExp(CDN_THREE.source + String.raw`\/build\/three\.module(?:\.min)?\.js`, "gi"), "three")
    .replace(new RegExp(CDN_THREE.source + String.raw`\/examples\/jsm\/`, "gi"), "three/addons/")
    .replace(new RegExp(CDN_THREE.source + String.raw`\/addons\/`, "gi"), "three/addons/")
    .replace(/https?:\/\/cdnjs\.cloudflare\.com\/ajax\/libs\/three\.js\/[\w.]+\/three(?:\.module)?(?:\.min)?\.js/gi, "three")
    .replace(new RegExp(CDN_THREE.source + String.raw`(?=['"])`, "gi"), "three")
    .replace(/(['"])three\/examples\/jsm\//g, "$1three/addons/");
}

export function usesThree(html: string): boolean {
  return /\bfrom\s*['"]three(?:\/addons\/[^'"]*)?['"]|import\s*\(\s*['"]three|['"]three\/addons\/|<script[^>]+src=["'][^"']*three(?:\.min)?\.js/i.test(html);
}

/** The add-on and every add-on it imports, with their relative imports turned into "three/addons/…" names. */
async function addon(rel: string, out: Map<string, string>): Promise<void> {
  if (out.has(rel)) return;
  out.set(rel, "");
  const src = await get(`addons/${rel}`);
  if (src == null) { out.delete(rel); return; }
  const dir = rel.split("/").slice(0, -1);
  const deps: string[] = [];
  const fixed = src.replace(/((?:from|import)\s*['"])(\.{1,2}\/[^'"]+)(['"])/g, (_m, a: string, spec: string, b: string) => {
    const parts = [...dir];
    for (const p of spec.split("/")) {
      if (p === "..") parts.pop(); else if (p !== ".") parts.push(p);
    }
    const name = parts.join("/");
    deps.push(name);
    return `${a}three/addons/${name}${b}`;
  });
  out.set(rel, fixed);
  for (const d of deps) await addon(d, out);
}

/** The page with Three.js built in, or the page as it was when it doesn't use Three.js. */
export async function withLibraries(doc: string): Promise<string> {
  if (!/three/i.test(doc)) return doc;
  let html = normalizeThree(doc);
  if (!usesThree(html)) return doc;
  // a plain <script src=".../three.min.js"> (the old global THREE)
  html = await replaceAsync(html, /<script([^>]*?)\ssrc=["'][^"']*three(?:\.min)?\.js["']([^>]*)>\s*<\/script>/gi, async (m, a: string, b: string) => {
    if (/type=["']?module/i.test(a + b)) return m;
    const js = await get("three.min.js");
    return js ? `<script${a}${b}>${js.replace(/<\/script/gi, "<\\/script")}</script>` : m;
  });
  const wants = new Set<string>();
  for (const m of html.matchAll(/['"]three\/addons\/([\w./-]+\.js)['"]/g)) wants.add(m[1]);
  const needsModule = /['"]three['"]/.test(html) || wants.size > 0;
  if (!needsModule) return html;
  const core = await get("three.module.js");
  if (!core) return html;
  const addons = new Map<string, string>();
  for (const w of wants) await addon(w, addons);
  const imports: Record<string, string> = { three: dataUrl(core) };
  for (const [rel, src] of addons) if (src) imports[`three/addons/${rel}`] = dataUrl(src);
  // the page's own import map (pointing at the internet) goes; ours goes in front of the first module script
  html = html.replace(/<script\s+type=["']?importmap["']?[^>]*>[\s\S]*?<\/script>/gi, "");
  const map = `<script type="importmap">${JSON.stringify({ imports })}</script>`;
  const at = html.search(/<script\b[^>]*type=["']?module/i);
  html = at >= 0 ? html.slice(0, at) + map + html.slice(at) : html + map;
  done.set(doc, html);
  return html;
}

/** The finished page if the preview already made it (sync, so "open in a new tab" stays a click). */
export function ready(doc: string): string {
  return done.get(doc) ?? doc;
}

async function replaceAsync(s: string, re: RegExp, fn: (...m: string[]) => Promise<string>): Promise<string> {
  const parts: Promise<string>[] = [];
  let last = 0;
  const out: (string | Promise<string>)[] = [];
  for (const m of s.matchAll(re)) {
    out.push(s.slice(last, m.index));
    const p = fn(...(m as unknown as string[]));
    parts.push(p);
    out.push(p);
    last = (m.index ?? 0) + m[0].length;
  }
  out.push(s.slice(last));
  const vals = await Promise.all(out.map((x) => Promise.resolve(x)));
  return vals.join("");
}
