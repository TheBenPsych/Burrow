import { useEffect, useMemo, useRef, useState } from "react";
import { req } from "../api";
import { IconFolder, IconX } from "./icons";

// v0.48: the files of a project's folder that an answer names, as buttons that open the file at the matching part.

type FFile = { path: string };
const lists = new Map<string, Promise<string[]>>();
function folderPaths(pid: string): Promise<string[]> {
  let p = lists.get(pid);
  if (!p) {
    p = req<{ files: FFile[] }>("GET", `/api/projects/${pid}/folder`).then((r) => r.files.map((f) => f.path)).catch(() => []);
    lists.set(pid, p);
    setTimeout(() => lists.delete(pid), 60_000);
  }
  return p;
}

/** Each file the text names (by its path or its name), with the sentence that named it. */
export function namedFiles(text: string, paths: string[]): { path: string; near: string }[] {
  const out: { path: string; near: string }[] = [];
  const low = text.toLowerCase();
  const byName = new Map<string, string[]>();
  for (const p of paths) {
    const n = p.split("/").pop()!.toLowerCase();
    byName.set(n, [...(byName.get(n) || []), p]);
  }
  for (const p of paths) {
    const full = low.indexOf(p.toLowerCase());
    const name = p.split("/").pop()!.toLowerCase();
    const at = full >= 0 ? full : (byName.get(name)!.length === 1 && name.length > 3 ? low.indexOf(name) : -1);
    if (at < 0) continue;
    const s = Math.max(text.lastIndexOf(".", at - 2), text.lastIndexOf("\n", at)) + 1;
    let e = text.indexOf("\n", at);
    if (e < 0) e = text.length;
    out.push({ path: p, near: text.slice(Math.max(0, s, at - 400), Math.min(e, at + 400)) });
  }
  return out.slice(0, 8);
}

export function FolderSources({ pid, text }: { pid: string; text: string }) {
  const [paths, setPaths] = useState<string[]>([]);
  const [open, setOpen] = useState<{ path: string; near: string } | null>(null);
  useEffect(() => { folderPaths(pid).then(setPaths); }, [pid]);
  const named = useMemo(() => paths.length ? namedFiles(text, paths) : [], [text, paths]);
  if (!named.length) return null;
  return (
    <div className="folder-sources">
      <span className="hint small">From your folder:</span>
      {named.map((n) => (
        <button key={n.path} className="chip" title={`Open ${n.path} at the part this answer used`} onClick={() => setOpen(n)}>
          <IconFolder className="ico" /> {n.path.split("/").pop()}</button>
      ))}
      {open && <FolderFileView pid={pid} path={open.path} near={open.near} onClose={() => setOpen(null)} />}
    </div>
  );
}

type Opened = { path: string; text: string; start: number; end: number; full_path: string; on_disk: boolean };

export function FolderFileView({ pid, path, near, onClose }: { pid: string; path: string; near: string; onClose: () => void }) {
  const [f, setF] = useState<Opened | null>(null);
  const [err, setErr] = useState("");
  const mark = useRef<HTMLElement>(null);
  useEffect(() => {
    req<Opened>("GET", `/api/projects/${pid}/folder/open?path=${encodeURIComponent(path)}&near=${encodeURIComponent(near.slice(0, 1500))}`)
      .then(setF).catch((e) => setErr(e.message));
  }, [pid, path, near]);
  useEffect(() => { mark.current?.scrollIntoView({ block: "center" }); }, [f]);
  return (
    <div className="overlay" onClick={onClose}>
      <div className="modal folder-view" onClick={(e) => e.stopPropagation()} role="dialog" aria-label={path}>
        <div className="row" style={{ gap: 8, alignItems: "center", marginBottom: 8 }}>
          <strong className="grow" title={f?.full_path || path}>{path}</strong>
          <button className="icon-btn" title="Close" onClick={onClose}><IconX /></button>
        </div>
        {err && <p className="hint">{err}</p>}
        {!f && !err && <span className="spinner" />}
        {f && <pre className="folder-text">{f.end > f.start ? <>
          {f.text.slice(0, f.start)}<mark ref={mark}>{f.text.slice(f.start, f.end)}</mark>{f.text.slice(f.end)}</> : f.text}</pre>}
        {f?.full_path && <p className="hint small" style={{ marginBottom: 0 }}>On this PC: {f.full_path}</p>}
      </div>
    </div>
  );
}
