import type { SystemInfo } from "../api";

/** v0.31.0: while the chat model loads (it loads by itself when Burrow starts), say so, and that typing is fine. */
export function ReadyNote({ sys, center }: { sys: SystemInfo | null | undefined; center?: boolean }) {
  if (sys?.llm.state !== "loading") return null;
  return (
    <div className={"ready-note" + (center ? " center" : "")} role="status">
      <span className="spinner" />
      <span>Getting {sys.llm.model_name || "your chat model"} ready. You can type now: your message goes as soon as it's loaded.</span>
    </div>
  );
}
