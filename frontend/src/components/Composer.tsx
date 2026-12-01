import { ReactNode, useEffect, useRef, useState } from "react";
import { IconSend, IconStop } from "./icons";

/** The rounded message box: text on top, a row of small controls and the send button underneath. */
export function Composer({ value, onChange, onSend, onStop, streaming, placeholder, left, autoFocus, big, above, onFiles, canSend }: {
  value: string; onChange: (v: string) => void; onSend: () => void; onStop?: () => void; streaming?: boolean;
  placeholder?: string; left?: ReactNode; autoFocus?: boolean; big?: boolean;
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
  return (
    <div className={"composer-box" + (big ? " big" : "") + (over ? " drop-over" : "")}
      onDragOver={onFiles ? (e) => { if (e.dataTransfer.types.includes("Files")) { e.preventDefault(); setOver(true); } } : undefined}
      onDragLeave={onFiles ? () => setOver(false) : undefined}
      onDrop={onFiles ? (e) => { const f = [...e.dataTransfer.files]; if (f.length) { e.preventDefault(); onFiles(f); } setOver(false); } : undefined}>
      {above}
      <textarea ref={ref} rows={big ? 2 : 1} value={value} placeholder={placeholder}
        onPaste={onFiles ? (e) => { const f = [...e.clipboardData.files]; if (f.length) { e.preventDefault(); onFiles(f); } } : undefined}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); onSend(); } }} />
      <div className="composer-row">
        <div className="composer-tools">{left}</div>
        {streaming
          ? <button className="send-btn stop" onClick={onStop} title="Stop" aria-label="Stop"><IconStop /></button>
          : <button className="send-btn" onClick={onSend} disabled={!value.trim() && !canSend} title="Send (Enter)" aria-label="Send"><IconSend /></button>}
      </div>
    </div>
  );
}
