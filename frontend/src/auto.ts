import { req } from "./api";

// v0.42.0: Burrow fixes itself. The timeline of what it did by itself, the health check, the settings doctor,
// plain-words errors with a Fix it button and safe updates. Later releases add to the same timeline.
export type AutoAction = { id: string; at: number; kind: string; label: string; text: string; can_undo: boolean; undone: boolean };
export type HealthProblem = { key: string; level: "warn" | "bad"; title: string; detail: string;
  fix: { action: string; label: string } | null };
export type Checkup = { checked_at: number; problems: HealthProblem[]; fixed: string[] };
export type DoctorTip = { key: string; title: string; why: string };
export type FixHint = { key?: string; plain?: string; action?: string; label?: string };
export type Safety = { copies: { name: string; bytes: number; at: number }[]; skip_version: string;
  selftest: { from: string; to: string; ok: boolean; problems: string[]; at: number; rolled_back?: string } | null };

export const auto = {
  log: (kind = "", limit = 100) => req<{ items: AutoAction[] }>("GET", `/api/auto/log?limit=${limit}${kind ? `&kind=${encodeURIComponent(kind)}` : ""}`),
  undo: (id: string) => req<{ ok: boolean }>("POST", `/api/auto/log/${encodeURIComponent(id)}/undo`),
  checkup: () => req<Checkup>("GET", "/api/checkup"),
  runCheckup: () => req<Checkup>("POST", "/api/checkup/run"),
  fixProblem: (key: string) => req<Checkup & { message: string }>("POST", `/api/checkup/fix/${key}`),
  doctor: () => req<{ findings: DoctorTip[] }>("GET", "/api/doctor"),
  doctorFix: (key: string) => req<{ findings: DoctorTip[] }>("POST", `/api/doctor/${encodeURIComponent(key)}`),
  suggest: (text: string) => req<FixHint>("POST", "/api/fixit/suggest", { text }),
  fix: (action: string) => req<{ message: string }>("POST", "/api/fixit/run", { action }),
  safety: () => req<Safety>("GET", "/api/update/safety"),
  setting: (patch: Record<string, unknown>) => req<Record<string, unknown>>("PUT", "/api/settings", patch),
};

export function ago(at: number): string {
  const s = Math.max(0, Date.now() / 1000 - at);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return new Date(at * 1000).toLocaleDateString();
}

// v0.43.0 Models on autopilot
export type TasteItem = { prompt: string; a: string; b: string; pick: "" | "a" | "b" | "tie"; a_is_new?: boolean };
export type TasteTest = { new: string; old: string; new_name: string; old_name: string; state: "running" | "ready" | "done" | "error";
  items: TasteItem[]; error?: string; verdict?: "new" | "old" | "tie"; new_wins?: number; old_wins?: number };
export type ModelOffer = { id: string; project: string; label: string; state: "downloading" | "testing" | "ready" | "switched" | "error";
  names: string[]; new?: string; old?: string; error?: string; at: number };
export type Tuned = { id: string; name: string; ctx: number; ctx_with_pictures: number; tok_s?: number | null };
export type Unused = { id: string; name: string; kind: string; bytes: number; last_used: number | null };
export type Autopilot = { on: boolean; downloads: boolean; offers: ModelOffer[]; tests: TasteTest[]; tuning: Tuned[]; unused: Unused[] };

export const pilot = {
  get: () => req<Autopilot>("GET", "/api/autopilot"),
  set: (b: { on?: boolean; downloads?: boolean }) => req<Autopilot>("PUT", "/api/autopilot", b),
  taste: (newId: string, oldId = "") => req<TasteTest>("POST", `/api/autopilot/taste/${encodeURIComponent(newId)}`, { old_id: oldId }),
  vote: (newId: string, index: number, pick: "a" | "b" | "tie") =>
    req<TasteTest>("POST", `/api/autopilot/taste/${encodeURIComponent(newId)}/vote`, { index, pick }),
  dropTest: (newId: string) => req<{ ok: boolean }>("DELETE", `/api/autopilot/taste/${encodeURIComponent(newId)}`),
  switchTo: (newId: string) => req<{ ok: boolean; name: string }>("POST", `/api/autopilot/switch/${encodeURIComponent(newId)}`),
  dismiss: (sid: string) => req<{ ok: boolean }>("POST", `/api/autopilot/offers/${encodeURIComponent(sid)}/dismiss`),
  remove: (id: string) => req<{ removed: string; unused: Unused[] }>("POST", `/api/autopilot/remove/${encodeURIComponent(id)}`),
};
