import { useCallback, useEffect, useState } from "react";
import { req } from "../api";
import { ErrorNote } from "./CopyForClaude";
import { IconFolder, IconTrash, IconUpload } from "./icons";

type FFile = { id: string; path: string; size: number; chars: number };
const READABLE = /\.(txt|md|markdown|csv|tsv|json|jsonl|xml|html?|ya?ml|toml|ini|log|py|js|ts|tsx|jsx|java|kt|c|h|cpp|hpp|cs|go|rs|rb|php|sh|bat|ps1|sql|css|scss|gradle|properties|lua|swift|tex|rtf|pdf|docx|epub|odt|xlsx|pptx)$/i;
const SKIP = /(^|\/)(\.git|node_modules|__pycache__|\.gradle|build|dist|\.idea|\.venv|venv|target)(\/|$)/;

const b64 = (f: File) => new Promise<string>((ok, bad) => {
  const r = new FileReader();
  r.onload = () => ok(String(r.result).split(",")[1] || "");
  r.onerror = () => bad(new Error(`Couldn't read ${f.name}`));
  r.readAsDataURL(f);
});

/** v0.45.0 ask your folder: a project holds a folder of files, and the AI answers from them with sources. */
export function FolderCard({ projectId }: { projectId: string }) {
  const [files, setFiles] = useState<FFile[]>([]);
  const [meaningOn, setMeaningOn] = useState(false);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [open, setOpen] = useState(false);
  const load = useCallback(() => req<{ files: FFile[]; meaning: boolean }>("GET", `/api/projects/${projectId}/folder`)
    .then((r) => { setFiles(r.files); setMeaningOn(r.meaning); }).catch(() => {}), [projectId]);
  useEffect(() => { load(); }, [load]);
  const add = async (list: FileList | null) => {
    if (!list?.length) return;
    setErr("");
    const all = Array.from(list).map((f) => ({ f, path: (f as File & { webkitRelativePath?: string }).webkitRelativePath || f.name }))
      .filter((x) => READABLE.test(x.path) && !SKIP.test(x.path) && x.f.size <= 25 * 1024 * 1024);
    if (!all.length) { setErr("No files Burrow can read in there (it reads documents, PDFs, notes, code and spreadsheets)."); return; }
    let added = 0, skipped = 0;
    try {
      for (let i = 0; i < all.length;) {
        const batch: { path: string; data: string }[] = [];
        let bytes = 0;
        while (i < all.length && batch.length < 40 && (bytes < 20 * 1024 * 1024 || !batch.length)) {
          setBusy(`Reading ${i + 1} of ${all.length}…`);
          batch.push({ path: all[i].path, data: await b64(all[i].f) });
          bytes += all[i].f.size; i++;
        }
        const r = await req<{ added: number; skipped_count: number }>("POST", `/api/projects/${projectId}/folder`, { files: batch });
        added += r.added; skipped += r.skipped_count;
      }
      setErr(skipped ? `Added ${added} files. ${skipped} had no text Burrow could read (for example scanned PDFs) and were skipped.` : "");
    } catch (e) { setErr((e as Error).message); } finally { setBusy(""); load(); }
  };
  const total = files.reduce((s, f) => s + f.chars, 0);
  return (
    <div className="card">
      <div className="row" style={{ justifyContent: "space-between" }}><h2 style={{ margin: 0 }}>Your folder</h2>
        <div className="row" style={{ gap: 6 }}>
          <label className="btn small" title="Pick a whole folder: every document, PDF, note and code file in it">
            <IconFolder className="ico" /> Folder
            <input type="file" hidden multiple {...{ webkitdirectory: "", directory: "" }} onChange={(e) => { add(e.target.files); e.target.value = ""; }} /></label>
          <label className="btn small" title="Pick some files"><IconUpload className="ico" /> Files
            <input type="file" hidden multiple onChange={(e) => { add(e.target.files); e.target.value = ""; }} /></label>
        </div></div>
      <p className="hint">Add a folder of your own files and the AI answers from them in this project's chats, saying which file each
        answer came from. Only the parts that match each message are used, so big folders are fine.
        {!meaningOn && " Tip: turn on Search by meaning (Settings → Chat) so it finds things by what they mean, not only by matching words."}</p>
      {busy && <div className="row" style={{ gap: 8 }}><span className="spinner" /><span className="hint">{busy}</span></div>}
      {err && <ErrorNote>{err}</ErrorNote>}
      {files.length === 0 ? <div className="hint">No files yet.</div> : <>
        <div className="row" style={{ justifyContent: "space-between" }}>
          <button className="btn small ghost" onClick={() => setOpen(!open)}>{files.length} file{files.length === 1 ? "" : "s"} · {total < 4000 ? "under 1k tokens" : `about ${Math.round(total / 4 / 1000)}k tokens`} {open ? "▴" : "▾"}</button>
          <button className="btn small ghost danger" onClick={async () => { await req("DELETE", `/api/projects/${projectId}/folder`); load(); }}>Remove all</button>
        </div>
        {open && <div className="stack" style={{ gap: 2, maxHeight: 260, overflow: "auto", marginTop: 6 }}>
          {files.map((f) => <div key={f.id} className="note"><span className="t small" title={f.path}>{f.path}</span>
            <button className="icon-btn" title="Remove" onClick={async () => { await req("DELETE", `/api/projects/${projectId}/folder/${f.id}`); load(); }}><IconTrash className="ico" /></button></div>)}
        </div>}
      </>}
    </div>
  );
}
