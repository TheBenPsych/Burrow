import { KeyboardEvent, useEffect, useRef, useState } from "react";
import { api, KnownHow, TagHit } from "../api";

/** How well an anime image model probably knows a character, from how many Danbooru pictures they have. */
export const HOW_TEXT: Record<KnownHow, string> = {
  well: "Anime models know them well",
  probably: "Anime models probably know them",
  maybe: "Anime models might know them. A LoRA from Civitai helps if pictures miss",
  unlikely: "Anime models probably don't know them. Get a LoRA from Civitai for this one",
};

const short = (n: number) => n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1000 ? `${(n / 1000).toFixed(n >= 10000 ? 0 : 1)}k` : String(n);

/** The tag being typed: the text between the last comma (or start) and the cursor. */
function currentToken(text: string, at: number): { start: number; word: string } {
  const before = text.slice(0, at);
  const start = Math.max(before.lastIndexOf(","), before.lastIndexOf("\n")) + 1;
  return { start, word: before.slice(start).replace(/^\s+/, "").replace(/^\(+/, "") };
}

/** A textarea that suggests real Danbooru tags (characters, series, everyday tags) while you type, for anime models.
 *  Up/Down to choose, Enter or Tab to take one, Escape to close. */
export function TagBox({ value, onChange, rows = 4, placeholder, on = true }: {
  value: string; onChange: (v: string) => void; rows?: number; placeholder?: string; on?: boolean;
}) {
  const ref = useRef<HTMLTextAreaElement>(null);
  const [hits, setHits] = useState<TagHit[]>([]);
  const [sel, setSel] = useState(0);
  const [token, setToken] = useState({ start: 0, word: "" });
  const asked = useRef("");

  useEffect(() => {
    if (!on || token.word.trim().length < 2) { setHits([]); return; }
    const q = token.word.trim();
    asked.current = q;
    const t = setTimeout(() => {
      api.searchTags(q).then((r) => { if (asked.current === q) { setHits(r); setSel(0); } }).catch(() => setHits([]));
    }, 180);
    return () => clearTimeout(t);
  }, [token.word, on]);

  const look = () => {
    const el = ref.current;
    if (el) setToken(currentToken(el.value, el.selectionStart ?? el.value.length));
  };
  const take = (h: TagHit) => {
    const el = ref.current;
    const at = el?.selectionStart ?? value.length;
    const lead = value.slice(token.start, at).match(/^\s*\(*/)?.[0] ?? "";
    const pre = value.slice(0, token.start) + (token.start > 0 && !lead.startsWith(" ") ? " " : "") + lead;
    const after = value.slice(at).replace(/^[^,\n]*/, "");
    const next = pre + h.tag + (after.startsWith(",") ? "" : ", ") + after;
    onChange(next);
    setHits([]);
    const pos = (pre + h.tag).length + (after.startsWith(",") ? 1 : 2);
    requestAnimationFrame(() => { el?.focus(); el?.setSelectionRange(pos, pos); });
  };
  const keys = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (!hits.length) return;
    if (e.key === "ArrowDown") { e.preventDefault(); setSel((sel + 1) % hits.length); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setSel((sel - 1 + hits.length) % hits.length); }
    else if (e.key === "Enter" || e.key === "Tab") { e.preventDefault(); take(hits[sel]); }
    else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); setHits([]); }
  };

  return (
    <div className="tagbox">
      <textarea ref={ref} rows={rows} value={value} placeholder={placeholder} onKeyDown={keys} spellCheck={!on}
        onChange={(e) => { onChange(e.target.value); setToken(currentToken(e.target.value, e.target.selectionStart ?? e.target.value.length)); }}
        onClick={look} onBlur={() => setTimeout(() => setHits([]), 150)} />
      {hits.length > 0 && (
        <div className="tagbox-list" role="listbox">
          {hits.map((h, i) => (
            <button key={h.tag} type="button" role="option" aria-selected={i === sel} className={"tagbox-item" + (i === sel ? " on" : "")}
              onMouseDown={(e) => { e.preventDefault(); take(h); }} onMouseEnter={() => setSel(i)}
              title={h.how ? HOW_TEXT[h.how] : undefined}>
              <span className="grow">{h.tag}{h.alias && <span className="hint"> ({h.alias})</span>}</span>
              <span className={"tagbox-kind k-" + h.kind}>{h.kind === "character" ? "character" : h.kind === "series" ? "series" : ""}</span>
              <span className="hint">{short(h.count)}</span>
            </button>
          ))}
          <div className="tagbox-foot hint">Tags from Danbooru, the site anime models learned from. The number is how many pictures use the tag.</div>
        </div>
      )}
    </div>
  );
}

/** Find a character from an anime, manga or game and use their exact tag. */
export function KnownCharacterFinder({ onPick }: { onPick: (h: TagHit) => void }) {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<TagHit[]>([]);
  useEffect(() => {
    if (q.trim().length < 2) { setHits([]); return; }
    const t = setTimeout(() => { api.searchTags(q.trim(), "character").then(setHits).catch(() => setHits([])); }, 200);
    return () => clearTimeout(t);
  }, [q]);
  return (
    <div className="known-finder">
      <label className="field" style={{ marginBottom: 6 }}><span>From an anime, manga or game? Find them (optional)</span>
        <input type="text" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Type their name, e.g. albedo, makima, frieren" /></label>
      {hits.length > 0 && (
        <div className="known-hits">
          {hits.slice(0, 8).map((h) => (
            <button key={h.tag} type="button" className="known-hit" onClick={() => { onPick(h); setQ(""); setHits([]); }}
              title={h.how ? HOW_TEXT[h.how] : undefined}>
              <strong>{h.tag}</strong>
              <span className={"known-dot how-" + h.how} />
              <span className="hint">{short(h.count)} pictures</span>
            </button>
          ))}
        </div>
      )}
      <span className="hint">Anime models know thousands of characters by their exact tag. Picking one puts that tag at the
        start of their appearance, so pictures show the real character. The dot shows how well models know them.</span>
    </div>
  );
}

/** Under an appearance line: which known characters it uses, and how well anime models know them. */
export function KnownNote({ text }: { text: string }) {
  const [found, setFound] = useState<{ tag: string; how: KnownHow; count: number }[]>([]);
  useEffect(() => {
    if (!text.includes("(") && text.trim().length < 3) { setFound([]); return; }
    const t = setTimeout(() => { api.checkTags(text).then((r) => setFound(r.tags)).catch(() => setFound([])); }, 400);
    return () => clearTimeout(t);
  }, [text]);
  if (!found.length) return null;
  return (
    <div className="known-note">
      {found.map((f) => (
        <div key={f.tag} title={`${f.count.toLocaleString()} pictures on Danbooru`}><span className={"known-dot how-" + f.how} /> <strong>{f.tag}</strong>: {HOW_TEXT[f.how]}</div>
      ))}
    </div>
  );
}
