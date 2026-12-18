import DOMPurify from "dompurify";
import { marked } from "marked";
import { useState } from "react";
import { Dropdown } from "./Menu";
import { IconChevronDown } from "./icons";
import { toast } from "./Toast";

// v0.75.0 small Claude-style chat pieces: unsent drafts per chat, copy options, folding long sent messages and
// friendly error cards.

// ------------------------------------------------------------------------------------------------ drafts
/** v1.0.3: put text in the home screen's box and open it (All tools → Ask). The event reaches a home screen that is
 *  already open; the saved draft covers one that opens next. */
export const HOME_DRAFT_EVENT = "burrow-home-draft";
export function startChatWith(say: string, go: (page: string) => void) {
  saveDraft("home", say);
  go("chat");
  setTimeout(() => window.dispatchEvent(new CustomEvent(HOME_DRAFT_EVENT, { detail: say })), 0);
}
export const draftKey = (id: string) => `burrow.draft.${id}`;
export function loadDraft(id: string): string {
  try { return localStorage.getItem(draftKey(id)) || ""; } catch { return ""; }
}
export function saveDraft(id: string, text: string) {
  try {
    if (text.trim()) localStorage.setItem(draftKey(id), text.slice(0, 50000));
    else localStorage.removeItem(draftKey(id));
  } catch { /* private window: not kept */ }
}

// ------------------------------------------------------------------------------------------------ copy options
const clean = (t: string) => t.replace(/<think>[\s\S]*?<\/think>/g, "").trim();
function asHtml(md: string): string {
  return DOMPurify.sanitize(marked.parse(clean(md), { async: false }) as string);
}
function asPlain(md: string): string {
  const d = document.createElement("div");
  d.innerHTML = asHtml(md);
  d.querySelectorAll("li").forEach((li) => li.prepend("• "));
  d.querySelectorAll("p, li, h1, h2, h3, h4, pre, tr, br").forEach((el) => el.append("\n"));
  return (d.textContent || "").replace(/\n{3,}/g, "\n\n").trim();
}
export async function copyAs(kind: "plain" | "formatted" | "markdown", md: string) {
  try {
    if (kind === "formatted" && typeof ClipboardItem !== "undefined") {
      await navigator.clipboard.write([new ClipboardItem({
        "text/html": new Blob([asHtml(md)], { type: "text/html" }),
        "text/plain": new Blob([asPlain(md)], { type: "text/plain" }),
      })]);
    } else await navigator.clipboard.writeText(kind === "markdown" ? clean(md) : asPlain(md));
    toast(kind === "formatted" ? "Copied with formatting" : kind === "markdown" ? "Copied as Markdown" : "Copied as plain text");
  } catch { toast("Couldn't copy. Select the text and press Ctrl+C instead."); }
}

export function CopyMenu({ text, mid }: { text: string; mid: string }) {
  return (
    <Dropdown up align="left" className="copy-dd" title="Copy options" label="Copy options" btnClass="icon-btn copy-more" trigger={<IconChevronDown />}>
      {(close) => <div className="model-menu" data-mid={mid}>
        <div className="plus-head">Copy as…</div>
        <button className="mi" onClick={() => { close(); copyAs("plain", text); }}>
          <span className="mi-txt">Plain text<small>Just the words, for anywhere</small></span></button>
        <button className="mi" onClick={() => { close(); copyAs("formatted", text); }}>
          <span className="mi-txt">With formatting<small>Bold, lists and tables, for Word, Docs or email</small></span></button>
        <button className="mi" onClick={() => { close(); copyAs("markdown", text); }}>
          <span className="mi-txt">Markdown<small>The raw text with * and # marks</small></span></button>
      </div>}
    </Dropdown>
  );
}

// ------------------------------------------------------------------------------------------------ long sent messages fold
export function FoldLong({ text }: { text: string }) {
  const long = text.length > 1200 || text.split("\n").length > 14;
  const [open, setOpen] = useState(false);
  if (!long) return <>{text}</>;
  return (
    <div className={"fold-long" + (open ? " open" : "")}>
      <div className="fold-body">{text}</div>
      <button className="link-btn fold-btn" onClick={() => setOpen(!open)}>{open ? "Show less" : "Show more"}</button>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ friendly error cards
/** v0.83.6: what a problem's details say, split into the plain first line and the engine log under it. */
export function splitDetail(detail: string): { reason: string; log: string } {
  const lines = detail.split("\n");
  const at = lines.findIndex((l, i) => i > 0 && /^\s*(\d+\.\d+\.\d+\.\d+ [IWE] |\$ |[A-Za-z]:\\|llama_|ggml_|srv |main:)/.test(l));
  return at > 0 ? { reason: lines.slice(0, at).join("\n").trim(), log: lines.slice(at).join("\n") } : { reason: detail, log: "" };
}

export function friendly(detail: string, model?: boolean): { title: string; tip: string } {
  const d = detail.toLowerCase();
  if (/can't run in burrow|won't run|for a different program/.test(d))
    return { title: "This model can't run in Burrow", tip: "Pick another download of the same model in Models. Most GGUF repos work." };
  if (/needs a newer chat engine/.test(d))
    return { title: "The chat engine needs an update", tip: "Close Burrow and open it again: it updates by itself." };
  if (model || /out of memory|cuda|vram|failed to load|couldn't load|could not load|didn't start/.test(d))
    return { title: "The chat model couldn't start", tip: "Try a smaller model or a shorter context in Models. Burrow checks what fits first." };
  if (/network|fetch|connect|timed? ?out|econn|502|503|504/.test(d))
    return { title: "Burrow lost the connection for a moment", tip: "This usually fixes itself. Try again." };
  if (/pick a chat model|no model|not loaded/.test(d))
    return { title: "No chat model is ready yet", tip: "Pick one with the button next to Send." };
  // v0.83.6: only the engine's own "doesn't fit" message (it used to match any "context" or "tokens", so a load
  // problem that said "context size" showed as "This chat is too long")
  // v0.90.7: the engine's shared memory was briefly full (a side job's leftovers), not a chat that's too long
  if (/memory was busy|context size has been exceeded/.test(d))
    return { title: "The model was busy for a moment", tip: "Try again: Burrow has cleared its memory." };
  if (/exceeds? the available context|exceed_context_size|memory filled up|too long for the model/.test(d))
    return { title: "This turn didn't fit in the model's memory", tip: "Try again: Burrow now trims it to fit. A bigger memory size in the model menu also helps." };
  return { title: "Something went wrong with that reply", tip: "Try again. If it keeps happening, the details below help." };
}

/** The engine's own words, folded away, in a box that scrolls and can be copied (for pasting to Claude). */
export function ProblemDetails({ text }: { text: string }) {
  if (!text.trim()) return null;
  const copy = async () => {
    try { await navigator.clipboard.writeText(text); toast("Details copied"); }
    catch { toast("Couldn't copy. Select the text and press Ctrl+C instead."); }
  };
  return (
    <details className="ec-more"><summary>Details</summary>
      <div tabIndex={0}>{text}</div>
      <button className="btn small ghost ec-copy" onClick={copy}>Copy details</button>
    </details>
  );
}

export function ErrorCard({ detail, onRetry, onDismiss, model, onOpenModels }: {
  detail: string; onRetry?: () => void; onDismiss?: () => void; model?: boolean; onOpenModels?: () => void;
}) {
  const f = friendly(detail, model);
  const { reason, log } = splitDetail(detail);
  const said = reason && reason !== detail && reason.length < 400 ? reason : "";
  return (
    <div className="error-card" role="alert">
      <div className="ec-top"><b>{f.title}</b><span>{said || f.tip}</span></div>
      <ProblemDetails text={log || detail} />
      <div className="ec-row">
        {onRetry && <button className="btn small primary" onClick={onRetry}>Try again</button>}
        {onOpenModels && <button className="btn small" onClick={onOpenModels}>Open Models</button>}
        {onDismiss && <button className="btn small ghost" onClick={onDismiss}>Dismiss</button>}
      </div>
    </div>
  );
}
