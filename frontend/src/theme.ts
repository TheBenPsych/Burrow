import { useEffect, useState } from "react";
// The six Hearth color schemes (plus "Automatic", which follows the computer's light/dark setting), and the
// reading options from Stage 7: book-style reply text, reading text size, chat width and less motion.
// Saved in this browser (localStorage), applied as attributes on <html> so theme.css / styles.css pick them up.

// v1.0 (the version 1 makeover): one look, neutral charcoal with one accent colour. Six accent colours, solid or quiet
// glass, dark, light or matching the computer. The old Hearth schemes (Ember Night etc.) are gone; anyone on one moves to Teal.
export type AccentId = "teal" | "violet" | "ocean" | "rose" | "moss" | "silver";
export type ThemeId = AccentId | "custom";
export const ACCENTS: { id: AccentId; name: string; dark: string; light: string }[] = [
  { id: "teal", name: "Teal lagoon", dark: "#3ec7b5", light: "#0b7a70" },
  { id: "violet", name: "Violet dusk", dark: "#a594ff", light: "#5b45d6" },
  { id: "ocean", name: "Ocean blue", dark: "#58a8ff", light: "#1f62c4" },
  { id: "rose", name: "Rose quartz", dark: "#ff7a9c", light: "#b8325a" },
  { id: "moss", name: "Moss and fern", dark: "#7fd18b", light: "#2c7a3c" },
  { id: "silver", name: "Silver", dark: "#d4dbe6", light: "#3d4652" },
];
export type Look = "solid" | "glass";
const LOOK_KEY = "burrow.look";
export function getLook(): Look { return read(LOOK_KEY) === "solid" ? "solid" : "glass"; }  // Ben (2026-12-18): Glass is the default
export function setLook(v: Look) { write(LOOK_KEY, v); applyAppearance(); }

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
  if (t === "custom" && getCustom()) return "custom";
  return ACCENTS.some((x) => x.id === t) ? (t as AccentId) : "teal";
}
function prefersDark(): boolean {
  try { return window.matchMedia("(prefers-color-scheme: dark)").matches; } catch { return true; }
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

// ---------------------------------------------------------------------------------------------- v0.74.0 UI styles
// "hearth" is today's look. "claude" is the calm Claude-like look (frontend/src/ui/claude.css). "den" is reserved for
// the unique style. Each style's rules live only in ui/<style>.css under :root[data-ui="..."], so they never clash.
export type UiStyle = "hearth" | "claude" | "den";
export type UiMode = "dark" | "light" | "auto";
export type UiFont = "inter" | "lexend";
const UI_KEY = "burrow.uiStyle", MODE_KEY = "burrow.claudeMode", FONT_KEY = "burrow.claudeFont", ZOOM_KEY = "burrow.zoom";
// v1.0: one look for everyone, built on the calm layout (data-ui="claude"); the style switch is gone.
export function getUiStyle(): UiStyle { void UI_KEY; return "claude"; }
export function setUiStyle(v: UiStyle) { write(UI_KEY, v); applyAppearance(); }
export function getUiMode(): UiMode { const v = read(MODE_KEY); return v === "light" || v === "auto" ? v : "dark"; }
export function setUiMode(v: UiMode) { write(MODE_KEY, v); applyAppearance(); }
// v1.0: Lexend, the easy-reading font, unless Inter was picked.
export function getUiFont(): UiFont { return read(FONT_KEY) === "inter" ? "inter" : "lexend"; }
export function setUiFont(v: UiFont) { write(FONT_KEY, v); applyAppearance(); }
/** Page zoom (Ctrl + / Ctrl - / Ctrl 0), remembered. 0.7 to 1.6. */
export function getZoom(): number { const z = parseFloat(read(ZOOM_KEY) || "1"); return z >= 0.7 && z <= 1.6 ? z : 1; }
export function setZoom(z: number) {
  const v = Math.round(Math.max(0.7, Math.min(1.6, z)) * 10) / 10;
  write(ZOOM_KEY, String(v)); applyAppearance(); return v;
}

export function applyAppearance() {
  const el = document.documentElement;
  const t = getTheme();
  el.dataset.theme = t === "custom" ? "custom" : "v1";
  el.dataset.accent = t === "custom" ? "teal" : t;
  el.dataset.look = getLook();
  el.dataset.ui = "claude";
  const m = getUiMode();
  el.dataset.mode = m === "auto" ? (prefersDark() ? "dark" : "light") : m;
  el.dataset.uifont = getUiFont();
  const z = getZoom();
  (el.style as CSSStyleDeclaration & { zoom: string }).zoom = z === 1 ? "" : String(z);
  const c = t === "custom" ? getCustom() : null;
  for (const k of VAR_NAMES) el.style.removeProperty(k);
  if (c) for (const [k, v] of Object.entries(customVars(c))) el.style.setProperty(k, v);
  el.dataset.prose = getBookText() ? "book" : "plain";
  el.dataset.textsize = getTextSize();
  el.dataset.chatwidth = getChatWidth();
  el.dataset.motion = getLessMotion() ? "less" : "full";
  try { window.dispatchEvent(new Event("burrow-appearance")); } catch { /* ignore */ }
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
      if (getUiMode() === "auto") applyAppearance();
    });
  } catch { /* very old browser: picks it up on the next reload */ }
}

/** Re-renders when the look changes (UI style, light/dark). */
export function useUiStyle(): UiStyle {
  const [v, setV] = useState(getUiStyle);
  useEffect(() => {
    const f = () => setV(getUiStyle());
    window.addEventListener("burrow-appearance", f);
    return () => window.removeEventListener("burrow-appearance", f);
  }, []);
  return v;
}

/** "Today", "Yesterday", "Previous 7 days", "Previous 30 days", then month names (Claude-style date groups). */
export function dayGroup(sec: number, now = new Date()): string {
  const d = new Date(sec * 1000), start = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const days = Math.floor((start - new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()) / 86400000);
  if (days <= 0) return "Today";
  if (days === 1) return "Yesterday";
  if (days < 7) return "Previous 7 days";
  if (days < 30) return "Previous 30 days";
  return d.toLocaleDateString(undefined, d.getFullYear() === now.getFullYear() ? { month: "long" } : { month: "long", year: "numeric" });
}
