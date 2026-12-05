import DOMPurify from "dompurify";
import { marked } from "marked";
import { useState } from "react";
import { Dropdown } from "./Menu";
import { IconChevronDown } from "./icons";
import { toast } from "./Toast";

// v0.75.0 small Claude-style chat pieces: unsent drafts per chat, copy options, folding long sent messages and
// friendly error cards.

// ------------------------------------------------------------------------------------------------ drafts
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
function friendly(detail: string, model?: boolean): { title: string; tip: string } {
  const d = detail.toLowerCase();
  if (model || /out of memory|cuda|vram|failed to load|couldn't load|could not load/.test(d))
    return { title: "The chat model couldn't start", tip: "Try a smaller model or a shorter context in Models. Burrow checks what fits first." };
  if (/network|fetch|connect|timed? ?out|econn|502|503|504/.test(d))
    return { title: "Burrow lost the connection for a moment", tip: "This usually fixes itself. Try again." };
  if (/pick a chat model|no model|not loaded/.test(d))
    return { title: "No chat model is ready yet", tip: "Pick one with the button next to Send." };
  if (/too long|context|length limit|tokens/.test(d))
    return { title: "This chat is too long for the model", tip: "Continue in a new chat, or pick a bigger context in Models." };
  return { title: "Something went wrong with that reply", tip: "Try again. If it keeps happening, the details below help." };
}

export function ErrorCard({ detail, onRetry, onDismiss, model, onOpenModels }: {
  detail: string; onRetry?: () => void; onDismiss?: () => void; model?: boolean; onOpenModels?: () => void;
}) {
  const f = friendly(detail, model);
  return (
    <div className="error-card" role="alert">
      <div className="ec-top"><b>{f.title}</b><span>{f.tip}</span></div>
      <details className="ec-more"><summary>Details</summary><div>{detail}</div></details>
      <div className="ec-row">
        {onRetry && <button className="btn small primary" onClick={onRetry}>Try again</button>}
        {onOpenModels && <button className="btn small" onClick={onOpenModels}>Open Models</button>}
        {onDismiss && <button className="btn small ghost" onClick={onDismiss}>Dismiss</button>}
      </div>
    </div>
  );
}
