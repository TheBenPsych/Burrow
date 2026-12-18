/** Pictures in chat (Stage 4). The chat model writes <picture who="Name">tags</picture>; Burrow draws them.
 * The tag parser mirrors backend/burrow/pictures.py parse(). */

export type ChatPicture = {
  id: string; message_id: string; idx: number; prompt: string; who: string; job_id: string; image_ids: string[];
  state: "queued" | "preparing" | "running" | "done" | "error" | "cancelled"; error: string;
  status?: string; step?: number; steps?: number; has_preview?: boolean; preview_n?: number; wait_s?: number | null;
  model_name?: string; width?: number; height?: number; before_id?: string;
  face_match?: { character_id: string; name: string; score: number; missed: boolean; trained: boolean } | null;
  batch?: number; order?: string[]; working_on?: number;
};
export type ChatPictures = {
  on: boolean; model: { id: string; name: string } | null; models: { id: string; name: string }[]; chosen: string; own: boolean; looks: Record<string, string>; forgotten: Record<string, string>;
  items: ChatPicture[];
};

export const PENDING = ["queued", "preparing", "running"];

export type PicPart = { kind: "text"; text: string } | { kind: "pic"; index: number; prompt: string; complete: boolean };

/** Split a reply into text and picture-tag parts (hides a half-typed "<pict" while it streams). */
export function splitPictures(input: string): PicPart[] {
  let text = input;
  const partial = /<\/?([a-z]*)$/i.exec(text);
  if (partial && "picture".startsWith(partial[1].toLowerCase())) text = text.slice(0, partial.index);
  // <picture> inside an artifact is HTML, not a request to draw
  const skip: [number, number][] = [];
  for (const m of text.matchAll(/<artifact\b[\s\S]*?(?:<\/artifact\s*>|$)/gi)) skip.push([m.index ?? 0, (m.index ?? 0) + m[0].length]);
  const out: PicPart[] = [];
  const re = /<picture\b[^>]*>([\s\S]*?)(<\/picture\s*>|$)/gi;
  let pos = 0;
  let n = 0;
  for (let m = re.exec(text); m; m = re.exec(text)) {
    const at = m.index;
    const inside = skip.find(([a, b]) => at >= a && at < b);
    if (inside) { re.lastIndex = Math.max(inside[1], at + 1); continue; }
    if (m.index > pos) out.push({ kind: "text", text: text.slice(pos, m.index) });
    out.push({ kind: "pic", index: n++, prompt: m[1].replace(/\s+/g, " ").trim(), complete: !!m[2] });
    pos = m.index + m[0].length;
    if (!m[0].length) break;
  }
  if (pos < text.length) out.push({ kind: "text", text: text.slice(pos) });
  return out;
}
