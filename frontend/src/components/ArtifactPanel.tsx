import { Message, req } from "../api";

import { toast } from "./Toast";
import { useEffect, useMemo, useRef, useState } from "react";
import { TYPE_LABEL, Version, fileName } from "../artifacts";
import { IconCheck, IconChevronLeft, IconChevronRight, IconCopy, IconDownload, IconExpand, IconHelp, IconShrink, IconX } from "./icons";
import { GlyphSvg } from "./glyphs";
import { Markdown } from "./Markdown";
import { ready, withLibraries } from "../libraries";

/**
 * Artifacts run in a sandboxed frame: no same-origin (so no access to Burrow's pages, storage or API), and a
 * Content-Security-Policy with no network at all (no fetch, no CDNs, no online images, no form posts).
 * The only way out is window.burrow.send("text"), which posts a message to this page; the chat decides what to do.
 */
// v0.45.1: data: scripts too, for the Three.js copy Burrow puts inline (libraries.ts); still no network at all
const CSP = "default-src 'none'; script-src 'unsafe-inline' 'unsafe-eval' data:; style-src 'unsafe-inline'; " +
  "img-src data: blob:; font-src data:; media-src data: blob:; form-action 'none'; base-uri 'none'";
const SANDBOX = "allow-scripts allow-modals allow-forms";
// v0.29.0: burrow.ask and burrow.store (smart apps) go through the chat page too, which answers by message id.
const BRIDGE = "<script>(function(){var last=0,n=0,wait={};" +
  "window.addEventListener('message',function(e){var d=e.data;if(e.source!==parent||!d||d.burrow!=='reply')return;" +
  "var w=wait[d.id];if(!w)return;delete wait[d.id];if(d.error)w[1](new Error(d.error));else w[0](d.value);});" +
  "function call(k,a){return new Promise(function(ok,bad){var id=++n;wait[id]=[ok,bad];parent.postMessage({burrow:k,id:id,args:a},'*');" +
  "setTimeout(function(){if(wait[id]){delete wait[id];bad(new Error('Burrow did not answer in time'));}},180000);});}" +
  "window.burrow={send:function(t){var now=Date.now();if(now-last<800)return;last=now;" +
  "var ua=navigator.userActivation;parent.postMessage({burrow:'send',text:String(t).slice(0,4000)," +
  "active:ua?ua.isActive:true},'*');}," +
  "ask:function(p,o){return call('ask',{prompt:String(p).slice(0,8000),system:o&&o.system?String(o.system).slice(0,2000):''});}," +
  "store:{get:function(k){return call('get',{key:String(k)});},set:function(k,v){return call('set',{key:String(k),value:v===undefined?null:v});}," +
  "remove:function(k){return call('set',{key:String(k),value:null});},all:function(){return call('all',{});}}};" +
  // v0.45.1: tell the chat about errors, so a black page says why and offers "Fix it"
  "var errs=0;function err(t){if(errs++<3)parent.postMessage({burrow:'error',text:String(t).slice(0,500)},'*');}" +
  "window.addEventListener('error',function(e){if(e.message)err(e.message+(e.lineno?' (line '+e.lineno+')':''));" +
  "else if(e.target&&e.target.src)err('Could not load '+e.target.src);},true);" +
  "window.addEventListener('unhandledrejection',function(e){var r=e.reason;err(r&&r.message?r.message:String(r));});" +
  "document.addEventListener('securitypolicyviolation',function(e){err('Blocked '+(e.blockedURI||'a resource')+" +
  "': previews have no internet, so the page must not load files from the web');});" +
  "})();</script>";

export function frameDoc(content: string, kind: "html" | "svg"): string {
  const head = `<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${CSP}">` +
    `<meta name="viewport" content="width=device-width, initial-scale=1">${BRIDGE}`;
  if (kind === "svg") {
    return head + "<style>html,body{margin:0;height:100%;display:grid;place-items:center;background:#fff}" +
      "body>svg{width:min(92vw,960px)!important;max-width:none!important;height:auto!important;max-height:92vh}</style>" + content;
  }
  // put our <meta> before the page's own markup: the parser moves it into <head>, so the page can't loosen it
  return head + content.replace(/^\s*<!doctype[^>]*>/i, "");
}

function escapeAttr(s: string): string {
  return s.replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;");
}

/** A tab of its own: a plain wrapper page (no scripts) holding the same sandboxed frame. */
export function openInTab(doc: string, title: string) {
  doc = ready(doc);
  const html = `<!doctype html><meta charset="utf-8"><title>${escapeAttr(title)}</title>` +
    `<style>html,body,iframe{margin:0;border:0;width:100%;height:100%;display:block}</style>` +
    `<iframe sandbox="${SANDBOX}" srcdoc="${escapeAttr(doc)}"></iframe>`;
  const url = URL.createObjectURL(new Blob([html], { type: "text/html" }));
  window.open(url, "_blank", "noopener");
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

export function download(name: string, text: string, type = "text/plain") {
  const url = URL.createObjectURL(new Blob([text], { type: type + ";charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

let mermaidReady: Promise<typeof import("mermaid").default> | null = null;
let mermaidN = 0;
async function renderMermaid(code: string): Promise<string> {
  if (!mermaidReady) {
    mermaidReady = import("mermaid").then((m) => {
      m.default.initialize({ startOnLoad: false, securityLevel: "strict", theme: "neutral" });
      return m.default;
    });
  }
  const mermaid = await mermaidReady;
  const { svg } = await mermaid.render(`burrow-mmd-${++mermaidN}`, code);
  return svg;
}

type AppStore = Record<string, unknown>;
const stores = new Map<string, Promise<AppStore>>();
const storeOf = (app: string) => {
  if (!stores.has(app)) stores.set(app, req<AppStore>("GET", `/api/miniapp/store/${encodeURIComponent(app)}`).catch(() => ({})));
  return stores.get(app)!;
};

/** What a smart app asked for (v0.29.0). `app` names its memory; without one (previews elsewhere) it can't ask. */
async function answer(app: string | undefined, kind: string, args: Record<string, unknown>): Promise<unknown> {
  if (!app) throw new Error("This only works when the app is open next to its chat.");
  if (kind === "ask") {
    const r = await req<{ text: string }>("POST", "/api/miniapp/ask", { app, prompt: String(args.prompt || ""), system: String(args.system || "") });
    return r.text;
  }
  const s = await storeOf(app);
  if (kind === "get") return s[String(args.key)] ?? null;
  if (kind === "all") return { ...s };
  if (kind === "set") {
    const key = String(args.key);
    await req("PUT", `/api/miniapp/store/${encodeURIComponent(app)}`, { key, value: args.value ?? null });
    if (args.value === null || args.value === undefined) delete s[key]; else s[key] = args.value;
    return true;
  }
  throw new Error("Unknown request");
}

/** v0.52.0: syntax errors in the page's plain scripts, found by reading them (nothing is run). The page's own error
 * report can miss one, so this makes sure a blank page always says why. */
function scriptErrors(doc: string): string[] {
  const out: string[] = [];
  for (const m of doc.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script\s*>/gi)) {
    if (/\bsrc\s*=|type\s*=\s*["']?(module|importmap|application\/json|text\/template|x-shader)/i.test(m[1]) || !m[2].trim()) continue;
    try { new Function(m[2]); }  // compiles only: the function is never called
    catch (e) {
      if (e instanceof SyntaxError) {
        const line = doc.slice(0, (m.index ?? 0) + m[0].indexOf(">") + 1).split("\n").length;
        out.push(`${e.message} (in the script that starts on line ${line})`);
      }
    }
  }
  return out;
}

export function SandboxFrame({ doc, title, onSend, app, onFix }: { doc: string; title: string; onSend?: (t: string) => void; app?: string;
  onFix?: (error: string) => void }) {
  const ref = useRef<HTMLIFrameElement>(null);
  const [page, setPage] = useState<string | null>(() => (/three/i.test(doc) ? null : doc));
  const [errors, setErrors] = useState<string[]>([]);
  const [hide, setHide] = useState(false);
  useEffect(() => {
    let live = true;
    setErrors(scriptErrors(doc).slice(0, 3));
    setHide(false);
    withLibraries(doc).then((d) => { if (live) setPage(d); }).catch(() => { if (live) setPage(doc); });
    return () => { live = false; };
  }, [doc]);
  useEffect(() => {
    const on = (e: MessageEvent) => {
      if (!ref.current || e.source !== ref.current.contentWindow) return;
      const d = e.data as { burrow?: string; text?: string; active?: boolean; id?: number; args?: Record<string, unknown> };
      if (d?.burrow === "error" && typeof d.text === "string") setErrors((x) => (x.includes(d.text!) || x.length >= 3 ? x : [...x, d.text!]));
      else if (d?.burrow === "send" && typeof d.text === "string" && d.text.trim() && d.active !== false) onSend?.(d.text.trim());
      else if (d && typeof d.id === "number" && (d.burrow === "ask" || d.burrow === "get" || d.burrow === "set" || d.burrow === "all")) {
        const win = ref.current.contentWindow;
        answer(app, d.burrow, d.args || {})
          .then((value) => win?.postMessage({ burrow: "reply", id: d.id, value }, "*"))
          .catch((err) => win?.postMessage({ burrow: "reply", id: d.id, error: String((err as Error).message || err) }, "*"));
      }
    };
    window.addEventListener("message", on);
    return () => window.removeEventListener("message", on);
  }, [onSend, app]);
  return (
    <>
      {page !== null && <iframe ref={ref} className="art-frame" title={title} sandbox={SANDBOX} srcDoc={page} />}
      {errors.length > 0 && !hide && (
        <div className="art-error" role="alert">
          <div className="art-error-text"><b>This page has an error</b>, so parts of it may not show: {errors[0]}</div>
          {onFix && <button className="btn small primary" onClick={() => { onFix(errors.join("\n")); setHide(true); }}>Fix it</button>}
          <button className="btn small" onClick={() => setHide(true)}>Hide</button>
        </div>
      )}
    </>
  );
}

export function ArtifactPanel({ versions, index, onIndex, onClose, onSend, onHelp, streaming, appId, onRestored }: {
  versions: Version[]; index: number; onIndex: (i: number) => void; onClose: () => void; appId?: string;
  onSend?: (t: string) => void; onHelp: () => void; streaming: boolean;
  /** v0.76.0 an older version was made the newest again (the chat's messages after it). */ onRestored?: (messages: Message[]) => void;
}) {
  const [part, setPart] = useState<{ which: string; what: string } | null>(null);
  const [restoring, setRestoring] = useState(false);
  const v = versions[Math.min(index, versions.length - 1)];
  const writing = !v.complete && streaming;
  const [tab, setTab] = useState<"preview" | "code">("preview");
  const [copied, setCopied] = useState(false);
  const [full, setFull] = useState(false);
  useEffect(() => {
    if (!full) return;
    const k = (e: KeyboardEvent) => { if (e.key === "Escape") setFull(false); };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [full]);
  const [svg, setSvg] = useState<{ src: string; out: string; err: string } | null>(null);
  const viewable = v.type !== "code";
  const show = !viewable ? "code" : tab;  // v0.33.7: a picture or page shows a calm "making it" card while written,
  const building = writing && show === "preview" && v.type !== "markdown";  // not its code (Code tab still shows it)
  const codeRef = useRef<HTMLPreElement>(null);

  useEffect(() => {
    if (v.type !== "mermaid" || writing) return;
    let gone = false;
    renderMermaid(v.content).then((out) => { if (!gone) setSvg({ src: v.content, out, err: "" }); })
      .catch((e) => { if (!gone) setSvg({ src: v.content, out: "", err: String(e?.message ?? e) }); });
    return () => { gone = true; };
  }, [v.type, v.content, writing]);
  useEffect(() => { // follow the code while it's being written
    if (writing && codeRef.current) codeRef.current.scrollTop = codeRef.current.scrollHeight;
  }, [v.content, writing]);

  const doc = useMemo(() => {
    if (v.type === "html") return frameDoc(v.content, "html");
    if (v.type === "svg") return frameDoc(v.content, "svg");
    if (v.type === "mermaid" && svg?.src === v.content && svg.out) return frameDoc(svg.out, "svg");
    return "";
  }, [v.type, v.content, svg]);

  const older = index < versions.length - 1;
  const restore = async () => {
    if (!appId || restoring) return;
    setRestoring(true);
    try {
      const r = await req<{ messages: Message[] }>("POST", `/api/conversations/${appId}/artifact-restore`,
        { id: v.id, type: v.type, title: v.title, language: v.language || "", content: v.content, n: v.n });
      onRestored?.(r.messages); toast(`Version ${v.n} is the newest again`);
    } catch (e) { toast((e as Error).message); } finally { setRestoring(false); }
  };
  const askPart = () => {
    if (!part || !part.what.trim() || !onSend) return;
    onSend(`In “${v.title}”, change only this part${part.which.trim() ? `: ${part.which.trim()}` : ""}.\n${part.what.trim()}\n\n`
      + "Keep everything else exactly the same, then write the whole thing again with the same id.");
    setPart(null);
  };
  const copy = () => { navigator.clipboard?.writeText(v.content); setCopied(true); toast("Copied"); setTimeout(() => setCopied(false), 1200); };
  const mime = v.type === "html" ? "text/html" : v.type === "svg" ? "image/svg+xml" : v.type === "markdown" ? "text/markdown" : "text/plain";

  return (
    <aside className={"art-panel" + (full ? " full" : "")} aria-label="Artifact">
      <div className="art-head">
        <div className="art-title">
          <strong title={v.title}>{v.title}</strong>
          <span className="faint small">{TYPE_LABEL[v.type]}{v.type === "code" && v.language ? ` · ${v.language}` : ""}
            {writing ? " · writing…" : ""}</span>
        </div>
        {viewable && (
          <div className="seg art-seg">
            <button className={show === "preview" ? "on" : ""} onClick={() => setTab("preview")}>Preview</button>
            <button className={show === "code" ? "on" : ""} onClick={() => setTab("code")}>Code</button>
          </div>
        )}
        {versions.length > 1 && (
          <span className="ver-nav" title="Each time the AI changes this, it's saved as a new version">
            <button className="icon-btn" disabled={index <= 0} onClick={() => onIndex(index - 1)} aria-label="Older version"><IconChevronLeft /></button>
            <span>v{v.n} of {versions.length}</span>
            <button className="icon-btn" disabled={index >= versions.length - 1} onClick={() => onIndex(index + 1)} aria-label="Newer version"><IconChevronRight /></button>
          </span>
        )}
        <span className="art-tools">
          {older && appId && onRestored && !streaming && <button className="btn small" disabled={restoring} onClick={restore}
            title="Make this version the newest one again (the newer ones stay in the list)">{restoring ? "Restoring…" : "Restore"}</button>}
          {!older && onSend && !streaming && v.type !== "code" && <button className="btn small" onClick={() => {
            const sel = window.getSelection()?.toString().trim().slice(0, 300) || "";
            setPart(part ? null : { which: sel, what: "" });
          }} title="Say which part should change; the rest stays the same">Change a part</button>}
          <button className={"icon-btn" + (copied ? " done" : "")} onClick={copy} title={copied ? "Copied" : "Copy"} aria-label="Copy">{copied ? <IconCheck /> : <IconCopy />}</button>
          <button className="icon-btn" disabled={writing} onClick={() => download(fileName(v), v.content, mime)} title={`Download ${fileName(v)}`} aria-label="Download"><IconDownload /></button>
          {(v.type === "html" || v.type === "svg" || v.type === "mermaid") && (
            <button className="icon-btn" disabled={writing || !doc} onClick={() => openInTab(doc, v.title)} title="Open in a new browser tab" aria-label="Open in a new tab">
              <GlyphSvg name="external" /></button>)}
          <button className="icon-btn" onClick={() => setFull(!full)} title={full ? "Exit full screen (Esc)" : "Full screen"} aria-label="Full screen">
            {full ? <IconShrink /> : <IconExpand />}</button>
          <button className="icon-btn" onClick={onHelp} title="How artifacts work" aria-label="How artifacts work"><IconHelp /></button>
          <button className="icon-btn" onClick={onClose} title="Close panel" aria-label="Close panel"><IconX /></button>
        </span>
      </div>
      {part && <div className="art-part">
        <input value={part.which} onChange={(e) => setPart({ ...part, which: e.target.value })}
          placeholder="Which part? (e.g. the header, the second table, the blue button)" />
        <textarea rows={2} autoFocus value={part.what} onChange={(e) => setPart({ ...part, what: e.target.value })}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); askPart(); } if (e.key === "Escape") setPart(null); }}
          placeholder="What should change? (e.g. make it green and add a Save button)" />
        <div className="row"><button className="btn small primary" disabled={!part.what.trim()} onClick={askPart}>Change it</button>
          <button className="btn small ghost" onClick={() => setPart(null)}>Cancel</button>
          <span className="hint">Tip: select words in the Code tab first to point at the part.</span></div>
      </div>}
      <div className="art-body">
        {building ? (
          <div className="empty art-building"><span className="spinner" />
            <div>{v.type === "svg" ? "Drawing it" : v.type === "mermaid" ? "Making the diagram" : "Building it"}… {(v.content.length / 1024).toFixed(1)} KB so far</div>
            <div className="faint small">It appears here when it's done. Click Code to watch it being written.</div>
          </div>
        ) : show === "code" ? (
          <pre className="art-code" ref={codeRef}><code>{v.content}</code></pre>
        ) : v.type === "markdown" ? (
          <div className="art-doc"><Markdown text={v.content} /></div>
        ) : v.type === "mermaid" && svg?.err && svg.src === v.content ? (
          <div className="art-doc"><div className="notice warn">This diagram has a mistake, so it can't be drawn. Ask the AI to fix
            it, or look at the Code tab.<br /><span className="faint small">{svg.err}</span></div></div>
        ) : doc ? (
          <SandboxFrame key={v.msgId + v.n} doc={doc} title={v.title} onSend={streaming ? undefined : onSend} app={appId ? `${appId}:${v.id}`.slice(0, 140) : undefined}
            onFix={streaming || !onSend ? undefined : (e) => onSend(`The page “${v.title}” shows this error in the preview:\n${e}\n\nPlease fix it and write the whole corrected page again with the same id.`)} />
        ) : (
          <div className="empty"><span className="spinner" /></div>
        )}
      </div>
    </aside>
  );
}
