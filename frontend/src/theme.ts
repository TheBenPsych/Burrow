// The six Hearth color schemes (plus "Automatic", which follows the computer's light/dark setting), and the
// reading options from Stage 7: book-style reply text, reading text size, chat width and less motion.
// Saved in this browser (localStorage), applied as attributes on <html> so theme.css / styles.css pick them up.

export type SchemeId = "ember" | "paper" | "moss" | "dusk" | "harbor" | "sand";
export type ThemeId = SchemeId | "auto" | "custom";

export const THEMES: { id: SchemeId; name: string; blurb: string; swatch: [string, string, string] }[] = [
  { id: "ember", name: "Ember Night", blurb: "Warm brown-black with amber", swatch: ["#1e1c1a", "#ece6dc", "#e3a66b"] },
  { id: "paper", name: "Paper Day", blurb: "Light: warm paper with brick red", swatch: ["#f8f4ec", "#2b2620", "#a9472a"] },
  { id: "moss", name: "Moss", blurb: "Dark forest green with sage", swatch: ["#171b19", "#e4eae4", "#9ccb9f"] },
  { id: "dusk", name: "Dusk", blurb: "Deep plum with rose", swatch: ["#1c1720", "#ede5ef", "#e89ab1"] },
  { id: "harbor", name: "Harbor", blurb: "Night blue with sky blue", swatch: ["#151920", "#e3e9f0", "#7db8ea"] },
  { id: "sand", name: "Sand Day", blurb: "Light: soft sand with deep teal", swatch: ["#e9e3d6", "#24302e", "#22706b"] },
];

export type TextSize = "small" | "normal" | "large" | "larger";
export const TEXT_SIZES: { id: TextSize; name: string }[] = [
  { id: "small", name: "Smaller" }, { id: "normal", name: "Normal" }, { id: "large", name: "Large" }, { id: "larger", name: "Larger" },
];
export type ChatWidth = "normal" | "wide";

const KEY = "burrow.theme";
const PROSE_KEY = "burrow.bookText";
const SIZE_KEY = "burrow.textSize";
const WIDTH_KEY = "burrow.chatWidth";
const MOTION_KEY = "burrow.lessMotion";

function read(key: string): string | null {
  try { return localStorage.getItem(key); } catch { return null; }
}
function write(key: string, v: string) {
  try { localStorage.setItem(key, v); } catch { /* private mode: just don't remember */ }
}

export function getTheme(): ThemeId {
  const t = read(KEY);
  return t === "auto" || (t === "custom" && getCustom()) || THEMES.some((x) => x.id === t) ? (t as ThemeId) : "ember";
}
function prefersDark(): boolean {
  try { return window.matchMedia("(prefers-color-scheme: dark)").matches; } catch { return true; }
}
/** The scheme actually showing: "Automatic" is Ember Night when the computer is dark, Paper Day when it's light. */
export function shownScheme(): SchemeId | "custom" {
  const t = getTheme();
  return t === "auto" ? (prefersDark() ? "ember" : "paper") : t;
}

// ---------------------------------------------------------------------------------------------- v0.60.0 theme maker
export type Custom = { bg: string; text: string; accent: string };
const CUSTOM_KEY = "burrow.customTheme";
export function getCustom(): Custom | null {
  try { const c = JSON.parse(read(CUSTOM_KEY) || "null"); return c && c.bg && c.text && c.accent ? c : null; } catch { return null; }
}
function rgb(hex: string): [number, number, number] {
  const h = hex.replace("#", "");
  const f = h.length === 3 ? h.split("").map((x) => x + x).join("") : h.padEnd(6, "0");
  return [0, 2, 4].map((i) => parseInt(f.slice(i, i + 2), 16) || 0) as [number, number, number];
}
function hex(c: number[]): string { return "#" + c.map((x) => Math.round(Math.max(0, Math.min(255, x))).toString(16).padStart(2, "0")).join(""); }
/** a mixed toward b by t (0..1). */
export function mix(a: string, b: string, t: number): string { const x = rgb(a), y = rgb(b); return hex(x.map((v, i) => v + (y[i] - v) * t)); }
function lum(c: string): number {
  const [r, g, b] = rgb(c).map((v) => { const s = v / 255; return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4; });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
/** WCAG contrast ratio, 1 to 21. 4.5 or more is easy to read for normal text. */
export function contrast(a: string, b: string): number {
  const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p);
  return Math.round(((x + 0.05) / (y + 0.05)) * 10) / 10;
}
export const isLight = (c: string) => lum(c) > 0.35;
/** Moves a colour away from the background until it reads easily (Fix it). */
export function fixContrast(fg: string, bg: string, need = 4.5): string {
  const toward = isLight(bg) ? "#000000" : "#ffffff";
  for (let t = 0; t <= 1.0001; t += 0.05) { const c = mix(fg, toward, t); if (contrast(c, bg) >= need) return c; }
  return toward;
}
export function customVars(c: Custom): Record<string, string> {
  const light = isLight(c.bg), edge = light ? "#000000" : "#ffffff";
  return {
    "--bg": c.bg, "--panel": mix(c.bg, light ? "#000000" : "#000000", light ? 0.04 : 0.18), "--panel-2": mix(c.bg, edge, 0.07),
    "--surface": mix(c.bg, edge, light ? 0.6 : 0.06), "--bubble": mix(c.bg, edge, 0.1), "--line": mix(c.bg, edge, 0.13),
    "--line-strong": mix(c.bg, edge, 0.27), "--code-bg": mix(c.bg, "#000000", 0.25), "--meter-other": mix(c.bg, c.accent, 0.4),
    "--text": c.text, "--muted": mix(c.text, c.bg, 0.08), "--faint": mix(c.text, c.bg, 0.22),
    "--accent": c.accent, "--accent-ink": contrast("#ffffff", c.accent) >= contrast("#111111", c.accent) ? "#ffffff" : "#111111",
    "--good": light ? "#2f7a3e" : "#8cc79a", "--warn": light ? "#8a6a0c" : "#e6c46a", "--bad": light ? "#b0392a" : "#e7806a",
    "color-scheme": light ? "light" : "dark",
  };
}
const VAR_NAMES = Object.keys(customVars({ bg: "#000000", text: "#ffffff", accent: "#888888" }));
export function setCustom(c: Custom) { write(CUSTOM_KEY, JSON.stringify(c)); write(KEY, "custom"); applyAppearance(); }
// On unless switched off (Ben, v0.19.0): replies use the book-style serif like Claude; buttons and menus stay Lexend.
export function getBookText(): boolean { return read(PROSE_KEY) !== "0"; }
export function getTextSize(): TextSize {
  const v = read(SIZE_KEY);
  return TEXT_SIZES.some((x) => x.id === v) ? (v as TextSize) : "normal";
}
export function getChatWidth(): ChatWidth { return read(WIDTH_KEY) === "wide" ? "wide" : "normal"; }
/** Less motion: on if picked here, or (until picked) if the computer asks for reduced motion. */
export function getLessMotion(): boolean {
  const v = read(MOTION_KEY);
  if (v === "1" || v === "0") return v === "1";
  try { return window.matchMedia("(prefers-reduced-motion: reduce)").matches; } catch { return false; }
}

export function applyAppearance() {
  const el = document.documentElement;
  el.dataset.theme = shownScheme();
  const c = el.dataset.theme === "custom" ? getCustom() : null;
  for (const k of VAR_NAMES) el.style.removeProperty(k);
  if (c) for (const [k, v] of Object.entries(customVars(c))) el.style.setProperty(k, v);
  el.dataset.prose = getBookText() ? "book" : "plain";
  el.dataset.textsize = getTextSize();
  el.dataset.chatwidth = getChatWidth();
  el.dataset.motion = getLessMotion() ? "less" : "full";
}
export function setTheme(t: ThemeId) { write(KEY, t); applyAppearance(); }
export function setBookText(on: boolean) { write(PROSE_KEY, on ? "1" : "0"); applyAppearance(); }
export function setTextSize(s: TextSize) { write(SIZE_KEY, s); applyAppearance(); }
export function setChatWidth(w: ChatWidth) { write(WIDTH_KEY, w); applyAppearance(); }
export function setLessMotion(on: boolean) { write(MOTION_KEY, on ? "1" : "0"); applyAppearance(); }

/** Follow the computer switching between light and dark while Burrow is open (for "Automatic"). */
export function watchSystemTheme() {
  try {
    window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
      if (getTheme() === "auto") applyAppearance();
    });
  } catch { /* very old browser: picks it up on the next reload */ }
}
