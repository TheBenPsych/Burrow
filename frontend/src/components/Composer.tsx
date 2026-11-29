import { ReactNode, useEffect, useRef } from "react";
import { IconSend, IconStop } from "./icons";

/** The rounded message box: text on top, a row of small controls and the send button underneath. */
export function Composer({ value, onChange, onSend, onStop, streaming, placeholder, left, autoFocus, big }: {
  value: string; onChange: (v: string) => void; onSend: () => void; onStop?: () => void; streaming?: boolean;
  placeholder?: string; left?: ReactNode; autoFocus?: boolean; big?: boolean;
}) {
  const ref = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = Math.min(el.scrollHeight, 320) + "px";
  }, [value]);
  useEffect(() => { if (autoFocus) ref.current?.focus(); }, [autoFocus]);
  return (
    <div className={"composer-box" + (big ? " big" : "")}>
      <textarea ref={ref} rows={big ? 2 : 1} value={value} placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); onSend(); } }} />
      <div className="composer-row">
        <div className="composer-tools">{left}</div>
        {streaming
          ? <button className="send-btn stop" onClick={onStop} title="Stop" aria-label="Stop"><IconStop /></button>
          : <button className="send-btn" onClick={onSend} disabled={!value.trim()} title="Send (Enter)" aria-label="Send"><IconSend /></button>}
      </div>
    </div>
  );
}
