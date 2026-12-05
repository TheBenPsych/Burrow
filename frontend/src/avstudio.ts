/** v0.68.0 Video and audio studio. */
import { req } from "./api";

export type AvFile = { id: string; name: string; seconds: number; video: boolean; audio: boolean; width?: number; height?: number; fps?: number };
export type AvItem = { id: string; kind: string; label: string; at: number; files: string[]; preview?: string; lines?: number;
  notes?: number; bpm?: number; see_through?: boolean };
export type AvJob = { id: string; label: string; state: "running" | "done" | "error" | "cancelled"; status: string; progress: number;
  result: (AvItem & { video_job?: string }) | null; error: string };
export type AvSettings = { clip_sound: boolean; voices: Record<string, string>; dub_languages: string[] };
export type EditClip = { src: string; start: number; end: number; speed: number; mute: boolean; name?: string };

export const avApi = {
  items: () => req<AvItem[]>("GET", "/api/av/items"),
  remove: (id: string) => req("DELETE", `/api/av/items/${id}`),
  job: (id: string) => req<AvJob>("GET", `/api/av/jobs/${id}`),
  cancel: (id: string) => req("POST", `/api/av/jobs/${id}/cancel`),
  settings: () => req<AvSettings>("GET", "/api/av/settings"),
  setSettings: (s: Partial<AvSettings>) => req<AvSettings>("PUT", "/api/av/settings", s),
  start: (what: string, body: unknown) => req<AvJob>("POST", `/api/av/${what}`, body),
  meme: (image_id: string, top: string, bottom: string) => req<{ id: string }>("POST", "/api/av/meme", { image_id, top, bottom }),
  clipSound: (vid: string) => req<{ state: string }>("POST", `/api/av/clip-sound/${vid}`),
};

export const fileUrl = (name: string, download = false) => `/api/av/files/${encodeURIComponent(name)}${download ? "?download=true" : ""}`;

/** Send a video or sound file to the studio (streamed, up to 4 GB). */
export async function uploadAv(file: File): Promise<AvFile> {
  const r = await fetch(`/api/av/upload?name=${encodeURIComponent(file.name)}`, { method: "POST", body: file });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error((j as { detail?: string }).detail || `Failed (${r.status})`);
  return { ...(j as AvFile), name: file.name };
}

/** Follow a studio job until it ends. */
export async function followJob(id: string, onUpdate: (j: AvJob) => void): Promise<AvJob | null> {
  for (let i = 0; i < 20000; i++) {
    await new Promise((ok) => setTimeout(ok, 1000));
    const j = await avApi.job(id).catch(() => null);
    if (!j) return null;
    onUpdate(j);
    if (j.state !== "running") return j;
  }
  return null;
}
