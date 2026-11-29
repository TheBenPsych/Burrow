import { CSSProperties, ReactNode, useState } from "react";
import { api } from "../api";
import { IconCheck } from "./icons";

function where(): string {
  const h = window.location.hash.replace(/^#\/?/, "").split("/")[0];
  return h || "chat";
}

async function copyText(text: string): Promise<boolean> {
  try { await navigator.clipboard.writeText(text); return true; } catch { /* not allowed (http on a phone) */ }
  try {
    const ta = document.createElement("textarea");
    ta.value = text; ta.style.position = "fixed"; ta.style.opacity = "0";
    document.body.appendChild(ta); ta.select();
    const ok = document.execCommand("copy");
    ta.remove();
    return ok;
  } catch { return false; }
}

/** Copies a problem report (version, GPU, what's loaded, recent errors and logs; no chats or tokens) to paste to Claude. */
export function CopyForClaude({ error = "", label = "Copy for Claude", className = "btn small ghost" }: {
  error?: string; label?: string; className?: string;
}) {
  const [state, setState] = useState<"" | "busy" | "done" | "fail">("");
  const [fallback, setFallback] = useState("");
  const go = async () => {
    setState("busy");
    let text: string;
    try { text = (await api.diagnostics(error, where())).text; }
    catch (e) { text = "```\nBurrow problem report (Burrow itself couldn't be reached)\n" + `What I saw: ${error}\n${(e as Error).message}\n` + "```"; }
    if (await copyText(text)) { setState("done"); setTimeout(() => setState(""), 2500); }
    else { setState("fail"); setFallback(text); }
  };
  return <>
    <button className={className + " copy-claude"} onClick={go} disabled={state === "busy"}
      title="Copies a short report about this problem (no chats, no passwords). Paste it into your chat with Claude.">
      {state === "busy" ? "Copying…" : state === "done" ? <><IconCheck className="ico" /> Copied. Paste it to Claude</> : label}</button>
    {state === "fail" && <textarea className="copy-fallback" readOnly value={fallback} rows={6}
      onFocus={(e) => e.target.select()} aria-label="Problem report: select it all and copy" />}
  </>;
}

/** A red error box with a "Copy for Claude" button. */
export function ErrorNote({ children, style }: { children: ReactNode; style?: CSSProperties }) {
  const text = typeof children === "string" ? children : Array.isArray(children) ? children.filter((c) => typeof c === "string").join(" ") : "";
  return (
    <div className="notice bad error-note" style={style}>
      <div>{children}</div>
      <div className="row" style={{ marginTop: 8 }}><CopyForClaude error={text} /></div>
    </div>
  );
}
