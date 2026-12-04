import { ApiError, noteError } from "./api";

export type Voice = { id: string; name: string; accent: string; gender: string };
export type VoicePart = { state: "idle" | "downloading" | "done" | "error"; done: number; total: number; error: string;
  installed: boolean; loaded: boolean };
export type VoiceStatus = { tts: VoicePart; stt: VoicePart; voices: Voice[]; default: { id: string; speed: number };
  auto_read: boolean };
export type Feeling = { speaker?: string; style?: string; sample?: string; sample_text?: string };
export type CharVoice = { id?: string; speed?: number; feeling?: Feeling };
export type FeelingStatus = { installed: boolean; running: boolean; size_mb: number; need_mb: number; picture_engine: boolean;
  install: { state: string; step: string; done: number; total: number; error: string };
  speakers: { id: string; about: string }[]; narrator: { id?: string; speaker?: string; style?: string }; on: boolean };
export type Book = { id: string; state: "working" | "done" | "error" | "cancelled"; status: string; done: number; total: number;
  error: string; minutes?: number; file: string; title?: string; chapters?: { title: string; at: number }[]; position?: number;
  voices?: Record<string, string> };

async function json<T>(method: string, path: string, body?: unknown): Promise<T> {
  const r = await fetch(path, { method, headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) { const d = typeof data.detail === "string" ? data.detail : `Error ${r.status}`; noteError(d, path); throw new ApiError(d); }
  return data;
}

export const voiceApi = {
  status: () => json<VoiceStatus>("GET", "/api/voice"),
  install: (part: "tts" | "stt") => json<VoiceStatus>("POST", "/api/voice/install", { part }),
  save: (s: { default?: { id: string; speed: number }; auto_read?: boolean }) => json<VoiceStatus>("PUT", "/api/voice/settings", s),
  feeling: () => json<FeelingStatus>("GET", "/api/voice/feeling"),
  installFeeling: () => json<FeelingStatus>("POST", "/api/voice/feeling/install"),
  saveFeeling: (s: { on?: boolean; narrator?: FeelingStatus["narrator"] }) => json<FeelingStatus>("PUT", "/api/voice/feeling", s),
  sample: async (file: Blob): Promise<{ sample: string; sample_text: string }> => {
    const r = await fetch("/api/voice/feeling/sample", { method: "POST", body: file, headers: { "Content-Type": "application/octet-stream" } });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) { const m = typeof d.detail === "string" ? d.detail : `Error ${r.status}`; noteError(m, "voice clip"); throw new ApiError(m); }
    return d;
  },
  startBook: (kind: "conversations" | "projects", id: string, feeling: boolean, voices = false) =>
    json<Book>("POST", "/api/audiobooks", { kind, id, feeling, voices }),
  book: (id: string) => json<Book>("GET", `/api/audiobooks/${id}`),
  cancelBook: (id: string) => json<{ ok: boolean }>("POST", `/api/audiobooks/${id}/cancel`),
};
export const bookUrl = (id: string) => `/api/audiobooks/${id}/file`;

let cached: VoiceStatus | null = null;
export async function voiceStatus(fresh = false): Promise<VoiceStatus | null> {
  if (!cached || fresh) { try { cached = await voiceApi.status(); } catch { return cached; } }
  return cached;
}

/** Split a reply into pieces of a few sentences, so the first one starts playing quickly. */
export function chunks(text: string, max = 400): string[] {
  const clean = text.replace(/```[\s\S]*?```/g, " ").replace(/<artifact\b[\s\S]*?(<\/artifact\s*>|$)/gi, " ")
    .replace(/<picture\b[\s\S]*?(<\/picture\s*>|$)/gi, " ")
    .replace(/<sound\b[\s\S]*?(<\/sound\s*>|$)/gi, " ")
    .replace(/<file\b[\s\S]*?(<\/file\s*>|$)/gi, " ");
  const out: string[] = [];
  for (const para of clean.split(/\n\s*\n/)) {
    const sentences = para.replace(/\s+/g, " ").trim().match(/[^.!?…]+[.!?…]+["'”’)]*\s*|[^.!?…]+$/g) || [];
    let cur = "";
    for (const s of sentences) {
      if (cur && (cur + s).length > max) { out.push(cur.trim()); cur = ""; }
      cur += s;
    }
    if (cur.trim()) out.push(cur.trim());
  }
  return out.filter((c) => /[\p{L}\p{N}]/u.test(c));
}

type Listener = (playingId: string | null, error?: string) => void;
const listeners = new Set<Listener>();
let playing: { id: string; stop: () => void } | null = null;
export function onSpeech(l: Listener) { listeners.add(l); return () => { listeners.delete(l); }; }
const tell = (id: string | null, err?: string) => listeners.forEach((l) => l(id, err));
export const playingId = () => playing?.id ?? null;

async function fetchAudio(text: string, characterId: string, voice?: CharVoice, signal?: AbortSignal): Promise<string> {
  const r = await fetch("/api/voice/speak", {
    method: "POST", headers: { "Content-Type": "application/json" }, signal,
    body: JSON.stringify({ text, character_id: characterId, voice: voice?.feeling ? "" : voice?.id || "", speed: voice?.speed || 0,
      feeling: voice?.feeling && (voice.feeling.speaker || voice.feeling.sample) ? voice.feeling : null }),
  });
  if (!r.ok) {
    const d = await r.json().catch(() => ({}));
    throw new ApiError(typeof d.detail === "string" ? d.detail : `Error ${r.status}`);
  }
  return URL.createObjectURL(await r.blob());
}

/** Read text out loud, piece by piece (the next piece is made while the current one plays). Stops anything playing. */
export function speak(id: string, text: string, characterId = "", voice?: CharVoice) {
  stopSpeaking();
  const parts = chunks(text);
  if (!parts.length) return;
  const ctrl = new AbortController();
  const audio = new Audio();
  let stopped = false;
  const urls: string[] = [];
  const stop = () => {
    stopped = true; ctrl.abort(); audio.pause();
    urls.forEach((u) => URL.revokeObjectURL(u));
    if (playing?.id === id) { playing = null; tell(null); }
  };
  playing = { id, stop };
  tell(id);
  (async () => {
    let next: Promise<string> | null = fetchAudio(parts[0], characterId, voice, ctrl.signal);
    for (let i = 0; i < parts.length && !stopped; i++) {
      let url: string;
      try { url = await next!; } catch (e) {
        if (!stopped) { const m = (e as Error).message; noteError(m, "read aloud"); playing = null; tell(null, m); }
        return;
      }
      urls.push(url);
      next = i + 1 < parts.length ? fetchAudio(parts[i + 1], characterId, voice, ctrl.signal) : null;
      next?.catch(() => {});
      audio.src = url;
      try {
        await audio.play();
        await new Promise<void>((res) => { audio.onended = () => res(); audio.onpause = () => res(); });
      } catch (e) {
        if (!stopped) { playing = null; tell(null, "Your browser blocked the sound. Click the speaker button again."); }
        return;
      }
    }
    if (!stopped && playing?.id === id) { playing = null; tell(null); }
    urls.forEach((u) => URL.revokeObjectURL(u));
  })();
}

export function stopSpeaking() { playing?.stop(); }

/** Record from the microphone until stop() is called; resolves with the recording. */
export async function record(): Promise<{ stop: () => Promise<Blob>; cancel: () => void }> {
  if (!navigator.mediaDevices?.getUserMedia) {
    throw new ApiError(window.isSecureContext ? "This browser can't use a microphone."
      : "Phones only allow the microphone on secure (https) pages, so talk to type works on the PC itself. Your phone keyboard's own microphone button still works.");
  }
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  const rec = new MediaRecorder(stream);
  const bits: Blob[] = [];
  rec.ondataavailable = (e) => { if (e.data.size) bits.push(e.data); };
  rec.start();
  const end = () => stream.getTracks().forEach((t) => t.stop());
  return {
    stop: () => new Promise<Blob>((res) => { rec.onstop = () => { end(); res(new Blob(bits, { type: rec.mimeType || "audio/webm" })); }; rec.stop(); }),
    cancel: () => { rec.onstop = end; rec.stop(); },
  };
}

export async function transcribe(audio: Blob): Promise<string> {
  const r = await fetch("/api/voice/transcribe", { method: "POST", body: audio, headers: { "Content-Type": audio.type || "application/octet-stream" } });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) { const m = typeof d.detail === "string" ? d.detail : `Error ${r.status}`; noteError(m, "talk to type"); throw new ApiError(m); }
  return d.text || "";
}
