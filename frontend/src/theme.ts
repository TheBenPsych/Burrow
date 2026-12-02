// The six Hearth color schemes (plus "Automatic", which follows the computer's light/dark setting), and the
// reading options from Stage 7: book-style reply text, reading text size, chat width and less motion.
// Saved in this browser (localStorage), applied as attributes on <html> so theme.css / styles.css pick them up.

export type SchemeId = "ember" | "paper" | "moss" | "dusk" | "harbor" | "sand";
export type ThemeId = SchemeId | "auto";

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
  return t === "auto" || THEMES.some((x) => x.id === t) ? (t as ThemeId) : "ember";
}
function prefersDark(): boolean {
  try { return window.matchMedia("(prefers-color-scheme: dark)").matches; } catch { return true; }
}
/** The scheme actually showing: "Automatic" is Ember Night when the computer is dark, Paper Day when it's light. */
export function shownScheme(): SchemeId {
  const t = getTheme();
  return t === "auto" ? (prefersDark() ? "ember" : "paper") : t;
}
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
