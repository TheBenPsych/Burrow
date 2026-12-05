/** v0.64.0 Work with other tools: imported ComfyUI workflows, the download safety check, continue in another AI,
 * shared add-ons, GitHub projects, send from your phone, projects from a folder. */
import { CodeProject, Project, req } from "./api";

export type RecipeField = { node: string; input: string; kind: "text" | "seed" | "int" | "float" | "image"; value: any; label: string };
export type Recipe = { id: string; name: string; fields: RecipeField[]; files: { kind: string; file: string; have: boolean }[]; created_at: number };
export type RecipeJob = { id: string; state: string; status: string; error?: string; result?: { images: string[] } | null };
export type ScanResult = { file: string; ok: boolean; kind: string; risks: string[]; why: string };
export type AddonPack = { burrow_addons: number; [k: string]: unknown };
export type GithubInfo = { owner: string; repo: string; about: string; files: string[]; stars?: number; readme_start: string; explained: string };

export const bridgesApi = {
  recipes: () => req<Recipe[]>("GET", "/api/recipes"),
  importRecipe: (name: string, workflow: unknown) => req<Recipe>("POST", "/api/recipes", { name, workflow }),
  deleteRecipe: (id: string) => req<{ ok: boolean }>("DELETE", `/api/recipes/${id}`),
  runRecipe: (id: string, values: Record<string, unknown>) => req<RecipeJob>("POST", `/api/recipes/${id}/run`, { values }),
  recipeJob: (jid: string) => req<RecipeJob>("GET", `/api/recipes/jobs/${jid}`),
  cancelRecipe: (jid: string) => req<{ ok: boolean }>("POST", `/api/recipes/jobs/${jid}/cancel`),
  scanAll: () => req<{ checked: number; bad: ScanResult[]; log: ScanResult[]; on: boolean }>("GET", "/api/safety/scan"),
  setScan: (on: boolean) => req<{ on: boolean }>("PUT", "/api/safety/scan", { on }),
  handoff: (cid: string, size: string) => req<{ text: string; words: number }>("GET", `/api/conversations/${cid}/handoff?size=${size}`),
  exportAddons: () => req<AddonPack>("GET", "/api/addons/export"),
  lookAddons: (pack: unknown) => req<{ inside: Record<string, string[]>; warning: boolean }>("POST", "/api/addons/import", { pack }),
  importAddons: (pack: unknown, pick: Record<string, number[]>) => req<{ added: number; tools_waiting: number }>("POST", "/api/addons/import", { pack, pick }),
  githubLook: (url: string) => req<GithubInfo>("POST", "/api/github/look", { url }),
  githubTry: (url: string) => req<{ project: CodeProject; first_message: string }>("POST", "/api/github/try", { url }),
  phoneSend: (text: string, image: string, name: string) => req<{ ok: boolean }>("POST", "/api/phone/send", { text, image, name }),
  fromFolder: (path: string, name: string) => req<{ project: Project; read: unknown }>("POST", "/api/projects/from-folder", { path, name }),
};

export function readFileAs(file: File, how: "text" | "url"): Promise<string> {
  return new Promise((ok, bad) => {
    const r = new FileReader();
    r.onload = () => ok(String(r.result || ""));
    r.onerror = () => bad(new Error("Couldn't read that file."));
    if (how === "text") r.readAsText(file); else r.readAsDataURL(file);
  });
}

export async function copy(text: string): Promise<boolean> {
  try { await navigator.clipboard.writeText(text); return true; } catch { /* plain http */ }
  const t = document.createElement("textarea");
  t.value = text; document.body.appendChild(t); t.select();
  let ok = false;
  try { ok = document.execCommand("copy"); } catch { ok = false; }
  t.remove();
  return ok;
}
