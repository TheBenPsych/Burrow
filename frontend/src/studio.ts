/** v0.67.0 Picture and photo studio. */
import { api, GalleryImage, ImageJob, req } from "./api";

export type Ops = { auto?: boolean; restore?: boolean; bright?: number; contrast?: number; warmth?: number; color?: number;
  sharpen?: number; denoise?: number; bw?: boolean; vignette?: number; turn?: number; flip?: boolean; crop?: string;
  background?: string; max_side?: number };
export type Library = { albums: { name: string; count: number }[]; months: { month: string; count: number }[];
  people: { id: string; name: string; count: number }[]; photos: number; total: number; unsorted: number;
  on_this_day?: { id: string; years: number }[] };
export type Found = { id: string; width: number; height: number; created_at: number };
export type PrintCheck = { id: string; label: string; dpi: number; sharp: boolean };
export type MixState = { state: string; status?: string; progress?: number; name?: string };

export const studioApi = {
  importPhoto: (data: string, name: string) => req<GalleryImage>("POST", "/api/studio/import", { data, name }),
  fix: (id: string, ops: Ops) => req<GalleryImage>("POST", `/api/studio/${id}/fix`, ops),
  redraw: (id: string, strength: number, bigger: boolean, model_id = "") => req<ImageJob>("POST", `/api/studio/${id}/redraw`, { strength, bigger, model_id }),
  layersToGallery: (id: string) => req<{ made: string[] }>("POST", `/api/studio/${id}/layers?fmt=gallery`),
  batchToGallery: (ids: string[], ops: Ops, label: string) => req<{ made: string[] }>("POST", "/api/studio/batch", { ids, ops, label, to: "gallery" }),
  library: () => req<Library>("GET", "/api/studio/library"),
  sort: () => req<Library & { sorted: number }>("POST", "/api/studio/library/sort"),
  find: (q: { album?: string; month?: string; photos?: boolean; words?: string }) =>
    req<Found[]>("GET", `/api/studio/library/find?album=${encodeURIComponent(q.album || "")}&month=${q.month || ""}&photos=${!!q.photos}&words=${encodeURIComponent(q.words || "")}`),
  collage: (ids: string[], title: string, shape: string) => req<GalleryImage>("POST", "/api/studio/collage", { ids, title, shape }),
  sketch: (sketch: string, prompt: string, follow: number, live: boolean, model_id = "") =>
    req<ImageJob & { busy?: boolean }>("POST", "/api/studio/sketch", { sketch, prompt, follow, live, model_id }),
  mix: (a: string, b: string, ratio: number, name: string) => req<MixState>("POST", "/api/studio/mix", { a, b, ratio, name }),
  mixState: () => req<MixState>("GET", "/api/studio/mix"),
  printCheck: (id: string) => req<PrintCheck[]>("GET", `/api/studio/${id}/print-check`),
};

/** Download a file the backend makes from a POST (batch ZIP, layers). */
export async function postDownload(url: string, body: unknown, filename: string): Promise<void> {
  const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) });
  if (!r.ok) { const j = await r.json().catch(() => ({})); throw new Error((j as { detail?: string }).detail || `Failed (${r.status})`); }
  const blob = await r.blob();
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob); a.download = filename; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}

/** Wait for a picture job to finish, telling the caller its status as it goes. */
export async function waitJob(id: string, onStatus: (j: ImageJob) => void): Promise<ImageJob | null> {
  for (let i = 0; i < 900; i++) {
    await new Promise((ok) => setTimeout(ok, 1500));
    const j = (await api.imageJobs().catch(() => [] as ImageJob[])).find((x) => x.id === id);
    if (!j) return null;
    onStatus(j);
    if (!["queued", "preparing", "running"].includes(j.state)) return j;
  }
  return null;
}
