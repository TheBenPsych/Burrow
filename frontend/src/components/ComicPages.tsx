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

  const [missing, setMissing] = useState(0);
  const [drawing, setDrawing] = useState(0);
  const [plan, setPlan] = useState<{ id: string; state: string; status: string; error: string } | null>(null);
  const load = (first = false) => fetch(`/api/comic/${kind}/${id}`).then((r) => r.json()).then((d) => {
    if (first) setTitle(d.title || "");
    setMissing(d.missing || 0);
    setDrawing(d.drawing || 0);
    setPanels((old) => {  // keep changed captions and unticked panels when new panels arrive
      const was = new Map((old || []).map((p) => [p.image_id, p]));
      return (d.panels || []).map((p: Panel) => was.get(p.image_id) || { ...p, on: true });
    });
  }).catch(() => setErr("Couldn't read the story's pictures."));
  useEffect(() => { load(true); }, [kind, id]);
  const planning = plan?.state === "running";
  useEffect(() => {  // v0.40.0: follow the AI's planning and the drawings it started
    if (!planning && !drawing) return;
    const t = window.setInterval(() => {
      if (plan && planning) fetch(`/api/comic-plan/${plan.id}`).then((r) => r.json()).then(setPlan).catch(() => {});
      load();
    }, 2500);
    return () => window.clearInterval(t);
  }, [planning, drawing, plan?.id]);
  const drawMissing = async () => {
    setErr("");
    const r = await fetch(`/api/comic/plan/${kind}/${id}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ max_new: 12 }) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) { setErr(typeof d.detail === "string" ? d.detail : "Couldn't start."); return; }
    setPlan(d);
  };
  const aiBox = (missing > 0 || planning || drawing > 0 || plan?.state === "error") && (
    <div className="card" style={{ padding: 12, marginBottom: 12 }}>
      {planning ? <div className="row" style={{ gap: 8 }}><span className="spinner" /><span className="grow">{plan!.status}</span>
        <button className="btn small ghost" onClick={() => fetch(`/api/comic-plan/${plan!.id}/cancel`, { method: "POST" })}>Stop</button></div>
        : drawing > 0 ? <div className="row" style={{ gap: 8 }}><span className="spinner" /><span>Drawing {drawing} panel{drawing > 1 ? "s" : ""}… new ones appear here as they finish.</span></div>
        : <div className="row wrap" style={{ gap: 10, alignItems: "center" }}>
          <span className="grow">{missing} part{missing > 1 ? "s" : ""} of the story {missing > 1 ? "have" : "has"} no picture yet.</span>
          <button className="btn small primary" onClick={drawMissing}
            title="The AI reads each part without a picture and writes a panel for it, then they're all drawn in one go (up to 12 at a time)">
            Let the AI draw the missing panels</button></div>}
      {plan?.state === "error" && <ErrorNote>{plan.error}</ErrorNote>}
    </div>);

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
      {aiBox}
      {panels && !panels.length && !missing && <p className="hint">This story has no pictures yet. Turn on Pictures in the chat (or press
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
