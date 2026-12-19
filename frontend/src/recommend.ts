// Recommended setups: types and calls (kept apart from api.ts so other work there doesn't clash).
import { ApiError } from "./api";

export type RecFit = "fits" | "tight" | "too_big" | "unknown" | "soon";
export type RecPick = {
  key: string; slot: "chat" | "image" | "lora" | "video_fast" | "video_quality"; name: string;
  role: "chat" | "image" | "lora" | "video"; source: string; repo: string; civitai_model: number | null;
  quant: string; size_gb: number; family: string; uncensored: boolean; why: string; link: string; soon: boolean;
  installed: boolean; installed_id: string | null; fit: RecFit; strength: number | null; note: string;
  tree?: string; trained_fit?: number; card_gb?: number;
};
export type RecSetup = {
  id: string; project: string; tier: string; variant: "uncensored" | "standard";
  mode: "swap" | "together" | "chat_only" | "image_only" | "video_only"; summary: string; tips: string[];
  chat: { ctx?: number; temperature?: number; top_p?: number; min_p?: number };
  image: { style?: string; tamer?: boolean }; picks: RecPick[]; alternatives?: RecPick[]; download_gb: number; ready: boolean; applied: boolean; own_card?: boolean;
  needs_civitai_key?: boolean;  // v1.2.3
  instant?: RecSetup | null;  // v1.2.1 optional: writer and pictures share the card (no swap)
};
export type RecProject = { id: string; label: string; icon: string; about: string; default?: boolean; soon?: boolean;
  setup: RecSetup | null };
export type RecTier = { id: string; label: string; min_gb: number; examples: string };
export type RecOverview = {
  revision: number; updated: string; source: string; error: string; uncensored: boolean; tiers: RecTier[];
  detected_tier: string | null; tier: string; gpu_name: string; budget_mb: number; projects: RecProject[];
  newer: { project: string; label: string; id: string }[];
  ram_picks?: RamPick[];  // v0.83.5: bigger models that keep part of themselves in normal RAM
  picks_collapsed?: boolean;  // "Recommended for your PC" folded in Chat models; saved in Burrow's settings
};
export type RamPick = RecPick & { ram_gb: number; ram_ok: boolean; ram_total_gb: number; speed: string };
export type RecInstallResult = { id: string; ok: boolean;
  results: { slot: string; name: string; state: "started" | "installed" | "error" | "soon"; error?: string; model?: string }[] };

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  let r: Response;
  try {
    r = await fetch(path, { method, headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
      body: body !== undefined ? JSON.stringify(body) : undefined });
  } catch {
    throw new ApiError("Can't reach Burrow. Is it still running?");
  }
  if (!r.ok) {
    let d: any = {};
    try { d = await r.json(); } catch { /* not json */ }
    throw new ApiError(typeof d.detail === "string" ? d.detail : `Error ${r.status}`);
  }
  return r.json();
}

export const recApi = {
  overview: (o: { uncensored?: boolean; tier?: string; refresh?: boolean } = {}) => {
    const q = new URLSearchParams();
    if (o.uncensored !== undefined) q.set("uncensored", String(o.uncensored));
    if (o.tier) q.set("tier", o.tier);
    if (o.refresh) q.set("refresh", "true");
    return call<RecOverview>("GET", `/api/recommendations?${q}`);
  },
  setUncensored: (uncensored: boolean) => call("PUT", "/api/recommendations/prefs", { uncensored }),
  setPicksCollapsed: (picks_collapsed: boolean) => call("PUT", "/api/recommendations/prefs", { picks_collapsed }),
  install: (id: string, apply_settings = true) =>
    call<RecInstallResult>("POST", `/api/recommendations/${encodeURIComponent(id)}/install`, { apply_settings }),
  // v1.2.3: save the Civitai key and retry refused Civitai downloads
  saveCivitaiKey: (key: string) => call<{ ok: boolean; retried: number }>("POST", "/api/civitai/key", { key }),
  // v0.55.0: download one model from "Other strong picks"
  getModel: (key: string) =>
    call<{ state: string; name: string; model: string }>("POST", `/api/recommendations/models/${encodeURIComponent(key)}/get`),
};

export const SLOT_LABEL: Record<RecPick["slot"], string> = {
  chat: "Chat model", image: "Picture model", lora: "LoRA", video_fast: "Video (fast)", video_quality: "Video (best quality)",
};

export const MODE_TEXT: Record<RecSetup["mode"], string> = {
  swap: "Takes turns on your graphics card: Burrow swaps between chat and pictures automatically, so each one gets the whole card.",
  together: "Both fit on your graphics card at the same time, so there's no waiting for swaps.",
  chat_only: "Just a chat model.",
  image_only: "Just a picture model.",
  video_only: "Video models. Burrow puts the chat model away while a clip renders.",
};

// v1.1.0: every other kind of model Burrow uses (video, voices, music, picture tools, 3D, helpers), for Models → Tools.
export type ExtraItem = {
  id: string; group: string; label: string; about: string; size_mb: number; missing_mb: number; ready: boolean;
  downloading: boolean; need_mb: number; fit: "fits" | "tight" | "too_big" | "unknown" | "cpu"; progress: number | null;
  error: string; licence: string; page: string; page_section?: string; page_label: string; recommended?: boolean;
  auto?: boolean; gated?: boolean; needs?: string; status?: string;
};
export type ExtraGroup = { id: string; label: string; about: string };
export type Extras = { groups: ExtraGroup[]; items: ExtraItem[]; budget_mb: number; installed: number; total: number };

export const extrasApi = {
  list: () => call<Extras>("GET", "/api/models/extras"),
  install: (id: string) => call<{ ok: boolean; items: ExtraItem[] }>("POST", `/api/models/extras/${encodeURIComponent(id)}/install`),
};
