import { useEffect, useRef, useState } from "react";
import { thumbUrl } from "../api";
import { Modal } from "./Modal";
import { ErrorNote } from "./CopyForClaude";

type Panel = { image_id: string; width: number; height: number; caption: string; chat?: string; on: boolean };

/** v0.36.0: the story's pictures laid out as comic pages with narration boxes, saved as a PDF. */
export function ComicDialog({ kind, id, onClose }: { kind: "conversations" | "projects"; id: string; onClose: () => void }) {
  const [title, setTitle] = useState("");
  const [panels, setPanels] = useState<Panel[] | null>(null);
  const [page, setPage] = useState<"a4" | "letter" | "phone">("a4");
  const [perPage, setPerPage] = useState(0);
  const [captions, setCaptions] = useState(true);
  const [dark, setDark] = useState(false);
  const [pageNo, setPageNo] = useState(0);
  const [pages, setPages] = useState(0);
  const [preview, setPreview] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const timer = useRef<number | undefined>(undefined);

  useEffect(() => {
    fetch(`/api/comic/${kind}/${id}`).then((r) => r.json()).then((d) => {
      setTitle(d.title || "");
      setPanels((d.panels || []).map((p: Panel) => ({ ...p, on: true })));
    }).catch(() => setErr("Couldn't read the story's pictures."));
  }, [kind, id]);

  const body = (format: "pdf" | "png") => ({
    title, page, per_page: perPage, captions, dark, format, page_no: pageNo,
    panels: (panels || []).filter((p) => p.on).map((p) => ({ image_id: p.image_id, caption: p.caption })),
  });
  const chosen = (panels || []).filter((p) => p.on).length;

  const post = async (format: "pdf" | "png") => {
    const r = await fetch("/api/comic/render", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body(format)) });
    if (!r.ok) {
      let d: any = {};
      try { d = await r.json(); } catch { /* not json */ }
      throw new Error(typeof d.detail === "string" ? d.detail : "Making the comic pages failed.");
    }
    setPages(Number(r.headers.get("X-Pages") || 0));
    return r.blob();
  };

  useEffect(() => {  // a fresh preview shortly after each change
    if (!panels || !chosen) { setPreview(""); return; }
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => {
      post("png").then((b) => setPreview((old) => { if (old) URL.revokeObjectURL(old); return URL.createObjectURL(b); }))
        .catch((e) => setErr(e.message));
    }, 500);
    return () => window.clearTimeout(timer.current);
  }, [panels, title, page, perPage, captions, dark, pageNo]);
  useEffect(() => { if (pages && pageNo >= pages) setPageNo(pages - 1); }, [pages]);

  const download = async () => {
    setBusy(true); setErr("");
    try {
      const b = await post("pdf");
      const a = document.createElement("a");
      a.href = URL.createObjectURL(b);
      a.download = `${(title || "comic").replace(/[^\w -]+/g, "_").slice(0, 80)}.pdf`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    } catch (e: any) { setErr(e.message); }
    setBusy(false);
  };

  const edit = (i: number, x: Partial<Panel>) => setPanels((ps) => (ps || []).map((p, k) => (k === i ? { ...p, ...x } : p)));

  return (
    <Modal title="Comic pages" onClose={onClose} wide>
      {panels === null && !err && <p className="hint">Reading the story…</p>}
      {panels && !panels.length && <p className="hint">This story has no pictures yet. Turn on Pictures in the chat (or press
        Draw this under a reply), then come back here.</p>}
      {panels && panels.length > 0 && <div className="comic-wrap">
        <div className="comic-side">
          <label className="field"><span>Title (on the first page)</span>
            <input value={title} maxLength={120} onChange={(e) => setTitle(e.target.value)} /></label>
          <div className="row wrap" style={{ gap: 8 }}>
            <label className="field" style={{ flex: "1 1 120px" }}><span>Page</span>
              <select value={page} onChange={(e) => setPage(e.target.value as typeof page)}>
                <option value="a4">A4 (print)</option><option value="letter">Letter (print)</option><option value="phone">Phone (tall)</option>
              </select></label>
            <label className="field" style={{ flex: "1 1 120px" }}><span>Panels per page</span>
              <select value={perPage} onChange={(e) => setPerPage(Number(e.target.value))}>
                <option value={0}>As many as fit</option>{[1, 2, 3, 4, 5, 6].map((n) => <option key={n} value={n}>Up to {n}</option>)}
              </select></label>
          </div>
          <label className="toggle"><input type="checkbox" checked={captions} onChange={(e) => setCaptions(e.target.checked)} /> Narration boxes</label>
          <label className="toggle"><input type="checkbox" checked={dark} onChange={(e) => setDark(e.target.checked)} /> Black pages</label>
          <div className="hint" style={{ margin: "8px 0 4px" }}>Panels ({chosen} of {panels.length}). Untick a picture to leave it out; change or clear its words.
            For speech bubbles, click the picture in the chat → Add words first.</div>
          <div className="comic-panels">
            {panels.map((p, i) => (
              <div key={p.image_id + i} className={"comic-panel" + (p.on ? "" : " off")}>
                <label><input type="checkbox" checked={p.on} onChange={(e) => edit(i, { on: e.target.checked })} />
                  <img src={thumbUrl(p.image_id)} alt="" /></label>
                <textarea rows={2} value={p.caption} maxLength={600} disabled={!p.on || !captions}
                  placeholder="No narration box" onChange={(e) => edit(i, { caption: e.target.value })} />
              </div>
            ))}
          </div>
        </div>
        <div className="comic-preview">
          {preview ? <img src={preview} alt="Page preview" /> : <div className="hint">{chosen ? "Making a preview…" : "Pick at least one picture."}</div>}
          {pages > 1 && <div className="row" style={{ gap: 6, justifyContent: "center", marginTop: 6 }}>
            <button className="btn small" disabled={pageNo <= 0} onClick={() => setPageNo(pageNo - 1)}>‹</button>
            <span className="hint">Page {pageNo + 1} of {pages}</span>
            <button className="btn small" disabled={pageNo >= pages - 1} onClick={() => setPageNo(pageNo + 1)}>›</button>
          </div>}
        </div>
      </div>}
      {err && <ErrorNote style={{ marginTop: 8 }}>{err}</ErrorNote>}
      <div className="row" style={{ justifyContent: "flex-end", gap: 8, marginTop: 16 }}>
        <button className="btn ghost" onClick={onClose}>Close</button>
        {!!chosen && <button className="btn primary" disabled={busy} onClick={download}>{busy ? "Making the PDF…" : "Download PDF"}</button>}
      </div>
    </Modal>
  );
}
