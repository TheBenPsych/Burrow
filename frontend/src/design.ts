/** v0.69.0 Design kit. */
import { ImageJob, req } from "./api";

export type DesignFont = { id: string; name: string; glyphs: number; at: number };
export type DesignOptions = { logo_styles: string[]; expressions: Record<string, string>; glyphs: string };

async function post(url: string, body: unknown): Promise<Response> {
  const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!r.ok) { const j = await r.json().catch(() => ({})); throw new Error((j as { detail?: string }).detail || `Failed (${r.status})`); }
  return r;
}

export function saveBlob(blob: Blob, filename: string): void {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob); a.download = filename; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}

export const designApi = {
  options: () => req<DesignOptions>("GET", "/api/design/options"),
  logo: (b: { idea: string; style: string; colors: string; count: number }) => req<ImageJob>("POST", "/api/design/logo", b),
  vector: async (iid: string, b: unknown) => (await post(`/api/design/${iid}/vector`, b)).text(),
  blob: async (url: string, b: unknown) => (await post(url, b)).blob(),
  download: async (url: string, b: unknown, filename: string) => saveBlob(await (await post(url, b)).blob(), filename),
  fonts: () => req<DesignFont[]>("GET", "/api/design/fonts"),
  fontSheet: (name: string, data: string) => req<DesignFont & { found: string }>("POST", "/api/design/font/sheet", { name, data }),
  fontDrawn: (name: string, glyphs: Record<string, string>) => req<DesignFont>("POST", "/api/design/font/drawn", { name, glyphs }),
  deleteFont: (id: string) => req("DELETE", `/api/design/fonts/${id}`),
  intro: (b: unknown) => req<{ id: string; status: string }>("POST", "/api/design/intro", b),
  expressions: (character_id: string, expressions: string[]) => req<{ jobs: string[] }>("POST", "/api/design/expressions", { character_id, expressions, chibi: true }),
};
