import { useEffect, useState } from "react";
import { GalleryImage, attachmentUrl } from "../api";
import { EditWithWords } from "./EditWithWords";
import { IconChevronLeft, IconChevronRight, IconCopy, IconDownload, IconFile, IconVideo, IconX } from "./icons";
import { Markdown } from "./Markdown";
import { toast } from "./Toast";

// v0.76.0 Claude-style viewers: a picture viewer (arrows, Download, Redo, Change with words, Animate), a side panel
// for files and documents, and file cards that show the start of the file.

// ------------------------------------------------------------------------------------------------ picture viewer
const PIC = /\/api\/images\/([A-Za-z0-9_-]+)\/file$/;
type View = { ids: string[]; i: number; redo?: () => void };

function picId(a: HTMLAnchorElement): string | null {
  const m = PIC.exec(new URL(a.href, location.href).pathname);
  return m ? m[1] : null;
}

/** v0.81.2 Copy a picture so it pastes anywhere (Ctrl+V). The clipboard only takes PNG, so others are redrawn. */
export async function copyPicture(id: string) {
  try {
    let blob = await (await fetch(`/api/images/${id}/file`)).blob();
    if (blob.type !== "image/png") {
      const bmp = await createImageBitmap(blob);
      const c = document.createElement("canvas");
      c.width = bmp.width; c.height = bmp.height;
      c.getContext("2d")!.drawImage(bmp, 0, 0);
      blob = await new Promise<Blob>((ok, bad) => c.toBlob((b) => (b ? ok(b) : bad(new Error("no picture"))), "image/png"));
    }
    await navigator.clipboard.write([new ClipboardItem({ "image/png": blob })]);
    toast("Picture copied. Paste it anywhere with Ctrl+V.");
  } catch {
    toast("Couldn't copy this picture. Use Download instead.");
  }
}

const imageIdOf = (src: string) => /\/api\/images\/([A-Za-z0-9_-]+)\/(file|thumb)/.exec(src)?.[1] || "";

export function PictureViewerHost() {
  const [v, setV] = useState<View | null>(null);
  const [editing, setEditing] = useState(false);
  useEffect(() => {
    // Clicking a picture in a chat opens it here instead of a new tab (Ctrl/middle click still opens a tab).
    const click = (e: MouseEvent) => {
      if (e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey) return;
      const a = (e.target as Element | null)?.closest?.("a") as HTMLAnchorElement | null;
      if (!a || !a.closest(".msg, .pic-card") || !picId(a)) return;
      e.preventDefault();
      const scope = a.closest(".chat-scroll, .main") || document;
      const all = [...scope.querySelectorAll<HTMLAnchorElement>(".msg a[href], .pic-card a[href]")].map(picId).filter((x): x is string => !!x);
      const ids = [...new Set(all)];
      const id = picId(a)!;
      const fig = a.closest(".pic-card");
      const redoBtn = fig && [...fig.querySelectorAll<HTMLButtonElement>("figcaption button")].find((b) => /^\s*redo/i.test(b.textContent || ""));
      setV({ ids, i: Math.max(0, ids.indexOf(id)), redo: redoBtn ? () => redoBtn.click() : undefined });
    };
    // Drag a picture out of Burrow onto the desktop or another app.
    const drag = (e: DragEvent) => {
      const img = e.target as HTMLImageElement | null;
      if (!img || img.tagName !== "IMG" || !e.dataTransfer) return;
      const m = /\/api\/images\/([A-Za-z0-9_-]+)\/(file|thumb)/.exec(img.src);
      if (!m) return;
      const url = `${location.origin}/api/images/${m[1]}/file`;
      e.dataTransfer.setData("DownloadURL", `image/png:burrow-${m[1]}.png:${url}`);
      e.dataTransfer.setData("text/uri-list", url);
    };
    // v0.81.2 Right-click a picture: copy it (the app window has no menu of its own for that).
    const menu = (e: MouseEvent) => {
      const img = e.target as HTMLImageElement | null;
      if (!img || img.tagName !== "IMG") return;
      const id = imageIdOf(img.src);
      if (!id) return;
      e.preventDefault();
      copyPicture(id);
    };
    window.addEventListener("click", click, true);
    window.addEventListener("dragstart", drag);
    window.addEventListener("contextmenu", menu);
    return () => { window.removeEventListener("click", click, true); window.removeEventListener("dragstart", drag);
      window.removeEventListener("contextmenu", menu); };
  }, []);
  useEffect(() => {
    if (!v || editing) return;
    const k = (e: KeyboardEvent) => {
      if (e.key === "Escape") setV(null);
      else if (e.key === "ArrowLeft") setV((x) => x && { ...x, i: Math.max(0, x.i - 1) });
      else if (e.key === "ArrowRight") setV((x) => x && { ...x, i: Math.min(x.ids.length - 1, x.i + 1) });
      else return;
      e.preventDefault(); e.stopPropagation();
    };
    window.addEventListener("keydown", k, true);
    return () => window.removeEventListener("keydown", k, true);
  }, [v, editing]);
  if (!v) return null;
  const id = v.ids[v.i];
  const src = `/api/images/${id}/file`;
  if (editing) return <EditWithWords image={{ id } as GalleryImage} onClose={() => setEditing(false)}
    onDone={(g) => { setEditing(false); toast("Saved to Images"); setV({ ids: [g.id, ...v.ids], i: 0 }); }} />;
  return (
    <div className="pv" role="dialog" aria-label="Picture" onMouseDown={(e) => e.target === e.currentTarget && setV(null)}>
      <div className="pv-top">
        <span className="pv-count">{v.ids.length > 1 ? `${v.i + 1} of ${v.ids.length}` : ""}</span>
        <div className="pv-btns">
          <button className="btn small" onClick={() => copyPicture(id)} title="Copy, then paste anywhere with Ctrl+V"><IconCopy className="ico" /> Copy</button>
          <a className="btn small" href={src} download={`burrow-${id}.png`}><IconDownload className="ico" /> Download</a>
          {v.redo && v.i === v.ids.indexOf(id) && <button className="btn small" onClick={() => { v.redo!(); setV(null); }}>Redo</button>}
          <button className="btn small" onClick={() => setEditing(true)}>Change with words</button>
          <a className="btn small" href={`#/video/${id}`} onClick={() => setV(null)}><IconVideo className="ico" /> Animate</a>
          <button className="icon-btn" aria-label="Close" title="Close (Esc)" onClick={() => setV(null)}><IconX /></button>
        </div>
      </div>
      {v.i > 0 && <button className="pv-nav l" aria-label="Previous picture" onClick={() => setV({ ...v, i: v.i - 1 })}><IconChevronLeft /></button>}
      <img className="pv-img" src={src} alt="" draggable />
      {v.i < v.ids.length - 1 && <button className="pv-nav r" aria-label="Next picture" onClick={() => setV({ ...v, i: v.i + 1 })}><IconChevronRight /></button>}
      <div className="pv-hint">Drag the picture out to save it anywhere · ← → for the others · Esc to close</div>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ side panel for files and documents
type Side = { title: string; sub?: string; kind: "text" | "image" | "doc"; url?: string; text?: string };
export function openSide(s: Side) { window.dispatchEvent(new CustomEvent("burrow-open-side", { detail: s })); }

export function SidePanelHost() {
  const [s, setS] = useState<Side | null>(null);
  const [text, setText] = useState<string | null>(null);
  useEffect(() => {
    const f = (e: Event) => setS((e as CustomEvent<Side>).detail);
    window.addEventListener("burrow-open-side", f);
    return () => window.removeEventListener("burrow-open-side", f);
  }, []);
  useEffect(() => {
    setText(null);
    if (!s || s.kind !== "text" || !s.url) return;
    let live = true;
    fetch(s.url).then((r) => r.text()).then((t) => { if (live) setText(t); }).catch(() => { if (live) setText("Couldn't open this file."); });
    return () => { live = false; };
  }, [s]);
  useEffect(() => {
    if (!s) return;
    const k = (e: KeyboardEvent) => { if (e.key === "Escape" && !document.querySelector(".pv, .overlay")) setS(null); };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [s]);
  if (!s) return null;
  return (
    <aside className="code-panel side-panel" role="dialog" aria-label={s.title}>
      <div className="cp-head">
        <span className="sp-title"><b>{s.title}</b>{s.sub && <span className="hint">{s.sub}</span>}</span>
        <span className="cp-btns">
          {s.url && <a className="btn small" href={s.url} download={s.kind === "image" ? s.title : undefined} target="_blank" rel="noreferrer">
            <IconDownload className="ico" /> {s.kind === "image" ? "Download" : "Open"}</a>}
          {s.kind === "doc" && s.text && <button className="btn small" onClick={() => {
            const a = document.createElement("a");
            a.href = URL.createObjectURL(new Blob([s.text!], { type: "text/markdown;charset=utf-8" }));
            a.download = (s.title.replace(/[^\w -]+/g, "").trim() || "report") + ".md"; a.click();
          }}><IconDownload className="ico" /> Download</button>}
          <button className="icon-btn" aria-label="Close" title="Close (Esc)" onClick={() => setS(null)}><IconX /></button>
        </span>
      </div>
      <div className="sp-body">
        {s.kind === "image" && s.url && <img src={s.url} alt={s.title} className="sp-img" />}
        {s.kind === "text" && (text === null ? <span className="spinner" /> : <pre className="sp-text">{text}</pre>)}
        {s.kind === "doc" && <div className="art-doc"><Markdown text={s.text || ""} /></div>}
      </div>
    </aside>
  );
}

// ------------------------------------------------------------------------------------------------ file cards
export function FileCard({ cid, id, name, sub }: { cid: string; id: string; name: string; sub: string }) {
  const url = attachmentUrl(cid, id);
  const [head, setHead] = useState("");
  useEffect(() => {
    let live = true;
    fetch(url).then((r) => r.text()).then((t) => { if (live) setHead(t.replace(/\s+/g, " ").trim().slice(0, 220)); }).catch(() => {});
    return () => { live = false; };
  }, [url]);
  return (
    <button type="button" className="file-card" title="Open beside the chat" onClick={() => openSide({ title: name, sub, kind: "text", url })}>
      <span className="fc-page">{head || "…"}</span>
      <span className="fc-foot"><IconFile className="ico" /><span className="fc-name">{name}</span><span className="hint">{sub}</span></span>
    </button>
  );
}
