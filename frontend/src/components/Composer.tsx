import React, { ReactNode, useEffect, useRef, useState } from "react";

import { api, Mention } from "../api";
import { mentionAt, tidyPaste } from "../msgbox";
import { IconSend, IconStop } from "./icons";

const PASTE_AS_FILE = 3000;  // characters
const KIND_ICON: Record<Mention["kind"], string> = { character: "🙂", project: "📁", chat: "💬" };

/** The rounded message box: text on top, a row of small controls and the send button underneath. */
export function Composer({ value, onChange, onSend, onStop, streaming, placeholder, left, right, autoFocus, big, above, onFiles, canSend, ...rest }: {
  value: string; onChange: (v: string) => void; onSend: () => void; onStop?: () => void; streaming?: boolean;
  placeholder?: string; left?: ReactNode; /** Next to Send (the model button). */ right?: ReactNode; autoFocus?: boolean; big?: boolean;
  /** Shown above the text (attached pictures and files). */ above?: ReactNode;
  /** Pictures or files pasted or dropped onto the box. */ onFiles?: (files: File[]) => void;
  /** Allow Send with no text (e.g. only a picture). */ canSend?: boolean;
  /** v0.60.0: typing @ offers characters, projects and chats to mention. */ mentions?: boolean;
}) {
  const mentions = rest.mentions !== false;
  const [over, setOver] = useState(false);
  const ref = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = Math.min(el.scrollHeight, 320) + "px";
  }, [value]);
  useEffect(() => { if (autoFocus) ref.current?.focus(); }, [autoFocus]);
  // Drop files anywhere on the page (not only on the box), like Claude.
  useEffect(() => {
    if (!onFiles) return;
    let depth = 0;
    const has = (e: DragEvent) => !!e.dataTransfer?.types.includes("Files");
    const enter = (e: DragEvent) => { if (has(e)) { depth++; setOver(true); } };
    const leave = (e: DragEvent) => { if (has(e)) { depth = Math.max(0, depth - 1); if (!depth) setOver(false); } };
    const overF = (e: DragEvent) => { if (has(e)) e.preventDefault(); };
    const drop = (e: DragEvent) => {
      if (!has(e)) return;
      e.preventDefault(); depth = 0; setOver(false);
      const f = [...(e.dataTransfer?.files || [])];
      if (f.length) onFiles(f);
    };
    window.addEventListener("dragenter", enter); window.addEventListener("dragleave", leave);
    window.addEventListener("dragover", overF); window.addEventListener("drop", drop);
    return () => {
      window.removeEventListener("dragenter", enter); window.removeEventListener("dragleave", leave);
      window.removeEventListener("dragover", overF); window.removeEventListener("drop", drop);
    };
  }, [onFiles]);
  // v0.60.0 @ mentions
  const [found, setFound] = useState<Mention[]>([]);
  const [hi, setHi] = useState(0);
  const at = useRef<{ start: number; q: string } | null>(null);
  const look = (text: string, caret: number) => {
    if (!mentions) return;
    const m = mentionAt(text, caret);
    at.current = m;
    if (!m) { setFound([]); return; }
    api.mentions(m.q).then((r) => { if (at.current === m) { setFound(r.slice(0, 8)); setHi(0); } }).catch(() => setFound([]));
  };
  const pick = (t: Mention) => {
    const m = at.current, el = ref.current;
    if (!m || !el) return;
    const caret = el.selectionStart ?? value.length;
    const next = value.slice(0, m.start) + "@" + t.name + " " + value.slice(caret);
    onChange(next);
    setFound([]); at.current = null;
    const pos = m.start + t.name.length + 2;
    setTimeout(() => { el.focus(); el.setSelectionRange(pos, pos); }, 0);
  };
  // v0.60.0 smart paste: code gets a code box, spreadsheet cells become a table (Undo puts back what you pasted)
  const [pasted, setPasted] = useState<{ note: string; before: string } | null>(null);
  useEffect(() => { if (!pasted) return; const t = setTimeout(() => setPasted(null), 8000); return () => clearTimeout(t); }, [pasted]);
  const paste = (e: React.ClipboardEvent<HTMLTextAreaElement>) => {
    const f = [...e.clipboardData.files];
    if (f.length && onFiles) { e.preventDefault(); onFiles(f); return; }
    // A long paste becomes a "Pasted text" file chip instead of filling the box (the AI still reads all of it).
    const t = e.clipboardData.getData("text/plain");
    if (t.length > PASTE_AS_FILE && onFiles) {
      e.preventDefault();
      onFiles([new File([t], `Pasted text (${t.split(/\s+/).filter(Boolean).length.toLocaleString()} words).txt`, { type: "text/plain" })]);
      return;
    }
    const tidy = tidyPaste(t);
    if (tidy.kind !== "code" && tidy.kind !== "table") return;
    e.preventDefault();
    const el = e.currentTarget;
    const a = el.selectionStart ?? value.length, b = el.selectionEnd ?? value.length;
    const lead = a > 0 && !value.slice(0, a).endsWith("\n") ? "\n" : "";
    const next = value.slice(0, a) + lead + tidy.text + value.slice(b);
    setPasted({ note: tidy.kind === "code" ? "Pasted as a code box" : "Pasted as a table", before: value.slice(0, a) + t + value.slice(b) });
    onChange(next);
  };
  return (
    <div className={"composer-box" + (big ? " big" : "") + (over ? " drop-over" : "")}>
      {over && <div className="drop-all" aria-hidden><div>Drop files to add them to the chat</div></div>}
      {above}
      {found.length > 0 && (
        <div className="mention-pop" role="listbox" aria-label="Mention">
          {found.map((t, i) => (
            <button key={t.kind + t.id} role="option" aria-selected={i === hi} className={"mention-opt" + (i === hi ? " on" : "")}
              onMouseDown={(e) => e.preventDefault()} onClick={() => pick(t)}>
              <span className="mk">{KIND_ICON[t.kind]}</span><span className="mn">{t.name}</span><span className="mh">{t.hint}</span>
            </button>
          ))}
          <div className="hint mention-tip">↑ ↓ to choose, Enter to add. The AI reads what you name.</div>
        </div>
      )}
      {pasted && <div className="paste-note">{pasted.note}
        <button className="link-btn" onClick={() => { onChange(pasted.before); setPasted(null); }}>Undo</button></div>}
      <textarea ref={ref} rows={big ? 2 : 1} value={value} placeholder={placeholder}
        onPaste={paste}
        onChange={(e) => { onChange(e.target.value); look(e.target.value, e.target.selectionStart ?? e.target.value.length); }}
        onBlur={() => setTimeout(() => setFound([]), 150)}
        onKeyDown={(e) => {
          if (found.length) {
            if (e.key === "ArrowDown") { e.preventDefault(); setHi((h) => (h + 1) % found.length); return; }
            if (e.key === "ArrowUp") { e.preventDefault(); setHi((h) => (h - 1 + found.length) % found.length); return; }
            if (e.key === "Enter" || e.key === "Tab") { e.preventDefault(); pick(found[hi]); return; }
            if (e.key === "Escape") { e.preventDefault(); setFound([]); return; }
          }
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); onSend(); }
        }} />
      <div className="composer-row">
        <div className="composer-tools">{left}</div>
        {right}
        {streaming
          ? <button className="send-btn stop" onClick={onStop} title="Stop" aria-label="Stop"><IconStop /></button>
          : <button className="send-btn" onClick={onSend} disabled={!value.trim() && !canSend} title="Send (Enter)" aria-label="Send"><IconSend /></button>}
      </div>
    </div>
  );
}
