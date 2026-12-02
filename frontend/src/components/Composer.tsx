import React, { ReactNode, useEffect, useRef, useState } from "react";

const PASTE_AS_FILE = 3000;  // characters
import { IconSend, IconStop } from "./icons";

/** The rounded message box: text on top, a row of small controls and the send button underneath. */
export function Composer({ value, onChange, onSend, onStop, streaming, placeholder, left, right, autoFocus, big, above, onFiles, canSend }: {
  value: string; onChange: (v: string) => void; onSend: () => void; onStop?: () => void; streaming?: boolean;
  placeholder?: string; left?: ReactNode; /** Next to Send (the model button). */ right?: ReactNode; autoFocus?: boolean; big?: boolean;
  /** Shown above the text (attached pictures and files). */ above?: ReactNode;
  /** Pictures or files pasted or dropped onto the box. */ onFiles?: (files: File[]) => void;
  /** Allow Send with no text (e.g. only a picture). */ canSend?: boolean;
}) {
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
  const paste = (e: React.ClipboardEvent<HTMLTextAreaElement>) => {
    if (!onFiles) return;
    const f = [...e.clipboardData.files];
    if (f.length) { e.preventDefault(); onFiles(f); return; }
    // A long paste becomes a "Pasted text" file chip instead of filling the box (the AI still reads all of it).
    const t = e.clipboardData.getData("text/plain");
    if (t.length > PASTE_AS_FILE) {
      e.preventDefault();
      onFiles([new File([t], `Pasted text (${t.split(/\s+/).filter(Boolean).length.toLocaleString()} words).txt`, { type: "text/plain" })]);
    }
  };
  return (
    <div className={"composer-box" + (big ? " big" : "") + (over ? " drop-over" : "")}>
      {over && <div className="drop-all" aria-hidden><div>Drop files to add them to the chat</div></div>}
      {above}
      <textarea ref={ref} rows={big ? 2 : 1} value={value} placeholder={placeholder}
        onPaste={onFiles ? paste : undefined}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); onSend(); } }} />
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
