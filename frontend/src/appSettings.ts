// v0.81.0 settings by asking: the app-window settings the chat can change ("make the text bigger").
// Each one reads and writes the same place as its row in Settings, as a plain word the chat can say.
import { getChatWidth, getBookText, getLessMotion, getTextSize, getTheme, getUiMode, getZoom, getLook, setLook, type Look, setBookText, setChatWidth,
  setLessMotion, setTextSize, setTheme, setUiMode, setZoom, type ChatWidth, type TextSize, type ThemeId, type UiMode } from "./theme";
import { getDoneSound, setDoneSound } from "./components/Done";

const onOff = (b: boolean) => (b ? "on" : "off");
const pct = (z: number) => `${Math.round(z * 100)}%`;

const SETTINGS: Record<string, { get: () => string; set: (v: string) => void }> = {
  text_size: { get: getTextSize, set: (v) => setTextSize(v as TextSize) },
  light_dark: { get: getUiMode, set: (v) => setUiMode(v as UiMode) },
  colors: { get: () => String(getTheme()), set: (v) => setTheme(v as ThemeId) },
  look: { get: getLook, set: (v) => setLook(v as Look) },
  chat_width: { get: getChatWidth, set: (v) => setChatWidth(v as ChatWidth) },
  less_motion: { get: () => onOff(getLessMotion()), set: (v) => setLessMotion(v === "on") },
  zoom: { get: () => pct(getZoom()), set: (v) => setZoom(parseInt(v, 10) / 100 || 1) },
  book_font: { get: () => onOff(getBookText()), set: (v) => setBookText(v === "on") },
  done_sound: { get: () => onOff(getDoneSound()), set: (v) => setDoneSound(v === "on") },
};

/** Change one; returns what it was before (for Undo), or null when it isn't an app setting. */
export function changeAppSetting(key: string, value: string): string | null {
  const s = SETTINGS[key];
  if (!s) return null;
  const old = s.get();
  try { s.set(value); } catch { return null; }
  return old;
}
