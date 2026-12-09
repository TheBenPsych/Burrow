import { CSSProperties, ReactNode, useEffect, useState } from "react";
import { FixHint, auto } from "../auto";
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

const hints = new Map<string, FixHint>();

/** v0.43.0: errors Burrow recognises get one plain sentence and a button that fixes them. */
function FixIt({ text }: { text: string }) {
  const [hint, setHint] = useState<FixHint | null>(hints.get(text) ?? null);
  const [state, setState] = useState<"" | "busy" | "done">("");
  const [msg, setMsg] = useState("");
  useEffect(() => {
    if (!text || hints.has(text)) { setHint(hints.get(text) ?? null); return; }
    let live = true;
    auto.suggest(text).then((h) => { hints.set(text, h); if (live) setHint(h); }).catch(() => {});
    return () => { live = false; };
  }, [text]);
  if (!hint?.plain) return null;
  const go = async () => {
    if (!hint.action) return;
    if (hint.action.startsWith("go:")) { window.location.hash = hint.action.slice(3); return; }
    setState("busy"); setMsg("");
    try { setMsg((await auto.fix(hint.action)).message); setState("done"); }
    catch (e) { setMsg((e as Error).message); setState(""); }
  };
  return (
    <div className="fixit">
      <p className="plain">{hint.plain}</p>
      {hint.action && state !== "done" && <button className="btn small" onClick={go} disabled={state === "busy"}>
        {state === "busy" ? "Fixing…" : hint.label}</button>}
      {msg && <p className="hint" style={{ margin: "6px 0 0" }}>{msg}</p>}
    </div>
  );
}

/** A red error box with a "Copy for Claude" button (and a Fix it button when Burrow knows the fix). */
/** A problem in one plain sentence; `details` (the raw words from the engine or website) stays folded away. */
export function ErrorNote({ children, style, details }: { children: ReactNode; style?: CSSProperties; details?: string }) {
  const text = typeof children === "string" ? children : Array.isArray(children) ? children.filter((c) => typeof c === "string").join(" ") : "";
  return (
    <div className="notice bad error-note" style={style}>
      <div>{children}</div>
      {details && (
        <details className="error-details" style={{ marginTop: 6 }}>
          <summary className="small">Details</summary>
          <pre className="small" style={{ whiteSpace: "pre-wrap", wordBreak: "break-word", maxHeight: 180, overflow: "auto", margin: "6px 0 0" }}>{details}</pre>
        </details>
      )}
      <FixIt text={text} />
      <div className="row" style={{ marginTop: 8 }}><CopyForClaude error={details ? `${text}\n${details}` : text} /></div>
    </div>
  );
}
