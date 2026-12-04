// v0.39.1: sound effects in replies. The AI writes <sound seconds="4" title="Name">what it sounds like</sound>;
// Burrow makes the real sound after the reply (Music & sounds engine), and the reply shows a player in its place.

export type SoundPart<T> = T | { kind: "sound"; index: number; title: string; prompt: string; complete: boolean };

export function splitSounds<T extends { kind: string }>(parts: T[], textOf: (p: T) => string | null,
  makeText: (text: string) => T): SoundPart<T>[] {
  const out: SoundPart<T>[] = [];
  let index = 0;
  for (const p of parts) {
    let text = textOf(p);
    if (text === null) { out.push(p); continue; }
    const partial = /<\/?([a-z]*)$/i.exec(text);
    if (partial && partial[1] && "sound".startsWith(partial[1].toLowerCase())) text = text.slice(0, partial.index);
    const re = /<sound\b([^>]*)>([\s\S]*?)(<\/sound\s*>|$)/gi;
    let pos = 0;
    for (let m = re.exec(text); m; m = re.exec(text)) {
      if (!m[0].length) break;
      if (m.index > pos) out.push(makeText(text.slice(pos, m.index)));
      const prompt = m[2].replace(/\s+/g, " ").trim();
      const title = (/title\s*=\s*"([^"]*)"/i.exec(m[1]) || [])[1] || prompt;
      if (prompt || !m[3]) out.push({ kind: "sound", index: prompt ? index++ : index, title: title.slice(0, 80), prompt, complete: !!m[3] });
      pos = m.index + m[0].length;
    }
    if (pos < text.length) out.push(makeText(text.slice(pos)));
  }
  return out;
}
