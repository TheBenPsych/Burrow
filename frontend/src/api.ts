export type Gpu = {
  available: boolean; reason?: string; name?: string;
  total_mb?: number; used_mb?: number; free_mb?: number; util_pct?: number; temp_c?: number;
};
export type LlmStatus = {
  state: "idle" | "loading" | "ready" | "error"; model_id: string | null; model_name: string | null;
  ctx: number; gpu_layers: number; est_mb: number; error: string;
};
export type SystemInfo = { app: string; version: string; gpu: Gpu; llm: LlmStatus; safety_mb: number;
  disk: { free: number; total: number } };
export type Character = { id: string; name: string; avatar: string; description: string;
  system_prompt: string; greeting: string };
export type Message = { id: string; role: "user" | "assistant" | "system"; content: string;
  reasoning: string; model: string; created_at: number; truncated?: number };
export type Conversation = { id: string; title: string; character_id: string | null; system_prompt: string;
  settings: Record<string, unknown>; updated_at: number; messages?: Message[] };
export type FitLevel = "fits" | "tight" | "too_big" | "unknown";
export type InstalledModel = { id: string; repo: string; name: string; files: string[]; size_bytes: number;
  need_mb: number; fit: FitLevel; fit_text: string; loaded: boolean;
  info: { architecture?: string; context_length?: number; layers?: number } };
export type HubResult = { repo: string; author: string; name: string; downloads: number; likes: number;
  updated: string; gated: boolean; tags: string[] };
export type HubFile = { key: string; files: string[]; size_bytes: number; oids: Record<string, string>;
  quant: string; parts: number; need_mb: number; fit: FitLevel; fit_text: string; recommended?: boolean;
  room_for_images?: boolean;
  model_id: string; installed: boolean };
export type HubRepo = { repo: string; gated: boolean; license: string; tags: string[]; budget_mb: number;
  ctx: number; files: HubFile[] };
export type Download = { id: string; model_id: string; repo: string; name: string; total: number;
  downloaded: number; speed: number; state: "queued" | "downloading" | "done" | "error" | "cancelled"; error: string };
export type Settings = { hf_token_set: boolean; hf_token_hint: string; default_ctx: number;
  generation: { temperature: number; top_p: number; min_p: number; max_tokens: number } };
export type LoadPlan = { need_mb: number; budget_mb: number; level: FitLevel; message: string;
  max_context: number; suggested_ctx: number | null; partial_layers: number | null };

export type UpdateInfo = { current: string; latest: string | null; available: boolean; can_update: boolean;
  error: string; notes: { version: string; notes: string }[] };
export type UpdateStatus = { state: "idle" | "running" | "ok" | "failed"; log: string };

export class ApiError extends Error {
  constructor(message: string, public code = "", public details: any = null) { super(message); }
}

async function req<T>(method: string, path: string, body?: unknown): Promise<T> {
  let r: Response;
  try {
    r = await fetch(path, {
      method, headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError("Can't reach Burrow. Is it still running?");
  }
  if (!r.ok) {
    let data: any = {};
    try { data = await r.json(); } catch { /* not json */ }
    const detail = typeof data.detail === "string" ? data.detail
      : Array.isArray(data.detail) ? data.detail.map((d: any) => d.msg).join(", ") : `Error ${r.status}`;
    throw new ApiError(detail, data.code, data.details);
  }
  return r.json();
}

export const api = {
  system: () => req<SystemInfo>("GET", "/api/system"),
  settings: () => req<Settings>("GET", "/api/settings"),
  saveSettings: (s: Partial<{ hf_token: string; default_ctx: number; generation: Settings["generation"] }>) =>
    req<Settings>("PUT", "/api/settings", s),

  checkUpdate: () => req<UpdateInfo>("GET", "/api/update"),
  applyUpdate: () => req<UpdateStatus>("POST", "/api/update"),
  updateStatus: () => req<UpdateStatus>("GET", "/api/update/status"),
  shutdown: () => req<{ ok: boolean }>("POST", "/api/shutdown"),

  characters: () => req<Character[]>("GET", "/api/characters"),
  createCharacter: (c: Omit<Character, "id">) => req<Character>("POST", "/api/characters", c),
  updateCharacter: (id: string, c: Omit<Character, "id">) => req<Character>("PUT", `/api/characters/${id}`, c),
  deleteCharacter: (id: string) => req("DELETE", `/api/characters/${id}`),

  conversations: () => req<Conversation[]>("GET", "/api/conversations"),
  conversation: (id: string) => req<Conversation>("GET", `/api/conversations/${id}`),
  createConversation: (character_id?: string | null) =>
    req<Conversation>("POST", "/api/conversations", { character_id: character_id ?? null }),
  patchConversation: (id: string, p: Partial<Pick<Conversation, "title" | "system_prompt" | "settings">>) =>
    req<Conversation>("PATCH", `/api/conversations/${id}`, p),
  deleteConversation: (id: string) => req("DELETE", `/api/conversations/${id}`),
  deleteFrom: (cid: string, mid: string) => req<{ messages: Message[] }>("DELETE", `/api/conversations/${cid}/messages/${mid}`),
  editMessage: (cid: string, mid: string, content: string) =>
    req<{ messages: Message[] }>("PATCH", `/api/conversations/${cid}/messages/${mid}`, { content }),

  models: () => req<InstalledModel[]>("GET", "/api/models"),
  scanModels: () => req<{ added: number }>("POST", "/api/models/scan"),
  plan: (id: string, ctx: number) => req<LoadPlan>("GET", `/api/models/${id}/plan?ctx=${ctx}`),
  load: (id: string, ctx: number, gpu_layers?: number | null) =>
    req<LlmStatus>("POST", `/api/models/${id}/load`, { ctx, gpu_layers: gpu_layers ?? null }),
  unload: () => req<LlmStatus>("POST", "/api/models/unload"),
  deleteModel: (id: string) => req("DELETE", `/api/models/${id}`),
  updates: () => req<Record<string, { update: boolean; error?: string }>>("GET", "/api/models/updates"),

  hubSearch: (q: string, sort: string) =>
    req<HubResult[]>("GET", `/api/hub/search?q=${encodeURIComponent(q)}&sort=${sort}`),
  hubRepo: (repo: string) => req<HubRepo>("GET", `/api/hub/repo?repo=${encodeURIComponent(repo)}`),

  downloads: () => req<Download[]>("GET", "/api/downloads"),
  download: (repo: string, f: HubFile) => req<Download>("POST", "/api/downloads",
    { repo, key: f.key, files: f.files, size_bytes: f.size_bytes, oids: f.oids, quant: f.quant }),
  cancelDownload: (id: string) => req("POST", `/api/downloads/${id}/cancel`),
  clearDownload: (id: string) => req("DELETE", `/api/downloads/${id}`),
};

export type ChatEvent =
  | { type: "user"; message: Message }
  | { type: "content"; text: string }
  | { type: "reasoning"; text: string }
  | { type: "timings"; timings: Record<string, number> }
  | { type: "done"; message: Message | null; truncated?: boolean }
  | { type: "error"; detail: string };

/** Stream a chat reply. Call the returned abort() to stop early. */
export function streamChat(cid: string, body: { content?: string; regenerate?: boolean; cont?: boolean },
  onEvent: (e: ChatEvent) => void): { done: Promise<void>; abort: () => void } {
  const ctrl = new AbortController();
  const done = (async () => {
    const r = await fetch(`/api/conversations/${cid}/chat`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal: ctrl.signal,
    });
    if (!r.ok || !r.body) {
      let detail = `Error ${r.status}`;
      try { detail = (await r.json()).detail ?? detail; } catch { /* ignore */ }
      onEvent({ type: "error", detail });
      return;
    }
    const reader = r.body.getReader();
    const dec = new TextDecoder();
    let buf = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let i: number;
      while ((i = buf.indexOf("\n\n")) >= 0) {
        const chunk = buf.slice(0, i);
        buf = buf.slice(i + 2);
        for (const line of chunk.split("\n")) {
          if (line.startsWith("data:")) {
            try { onEvent(JSON.parse(line.slice(5))); } catch { /* ignore */ }
          }
        }
      }
    }
  })().catch((e) => {
    if (e?.name !== "AbortError") onEvent({ type: "error", detail: "Lost connection to Burrow." });
  });
  return { done, abort: () => ctrl.abort() };
}

export const fmtBytes = (b: number) => {
  if (b >= 1024 ** 3) return `${(b / 1024 ** 3).toFixed(1)} GB`;
  if (b >= 1024 ** 2) return `${(b / 1024 ** 2).toFixed(0)} MB`;
  return `${Math.max(b / 1024, 0).toFixed(0)} KB`;
};
export const fmtGB = (mb: number) => `${(mb / 1024).toFixed(1)} GB`;
export const fmtNum = (n: number) => n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1e3 ? `${(n / 1e3).toFixed(1)}k` : `${n}`;
