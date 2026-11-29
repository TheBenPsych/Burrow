// The six Hearth color schemes, and the "book-style reply text" option.
// Saved in this browser (localStorage), applied as attributes on <html> so theme.css picks them up.

export type ThemeId = "ember" | "paper" | "moss" | "dusk" | "harbor" | "sand";

export const THEMES: { id: ThemeId; name: string; blurb: string; swatch: [string, string, string] }[] = [
  { id: "ember", name: "Ember Night", blurb: "Warm brown-black with amber", swatch: ["#1e1c1a", "#ece6dc", "#e3a66b"] },
  { id: "paper", name: "Paper Day", blurb: "Light: warm paper with brick red", swatch: ["#f8f4ec", "#2b2620", "#a9472a"] },
  { id: "moss", name: "Moss", blurb: "Dark forest green with sage", swatch: ["#171b19", "#e4eae4", "#9ccb9f"] },
  { id: "dusk", name: "Dusk", blurb: "Deep plum with rose", swatch: ["#1c1720", "#ede5ef", "#e89ab1"] },
  { id: "harbor", name: "Harbor", blurb: "Night blue with sky blue", swatch: ["#151920", "#e3e9f0", "#7db8ea"] },
  { id: "sand", name: "Sand Day", blurb: "Light: soft sand with deep teal", swatch: ["#e9e3d6", "#24302e", "#22706b"] },
];

const KEY = "burrow.theme";
const PROSE_KEY = "burrow.bookText";

function read(key: string): string | null {
  try { return localStorage.getItem(key); } catch { return null; }
}
function write(key: string, v: string) {
  try { localStorage.setItem(key, v); } catch { /* private mode: just don't remember */ }
}

export function getTheme(): ThemeId {
  const t = read(KEY);
  return THEMES.some((x) => x.id === t) ? (t as ThemeId) : "ember";
}
// Off unless picked: since v0.6.6 everything is Lexend by default (easier to read); the serif is opt-in.
export function getBookText(): boolean { return read(PROSE_KEY) === "1"; }

export function applyAppearance() {
  const el = document.documentElement;
  el.dataset.theme = getTheme();
  el.dataset.prose = getBookText() ? "book" : "plain";
}
export function setTheme(t: ThemeId) { write(KEY, t); applyAppearance(); }
export function setBookText(on: boolean) { write(PROSE_KEY, on ? "1" : "0"); applyAppearance(); }
