import { useEffect, useState } from "react";
import DOMPurify from "dompurify";
import { IconCopy, IconDownload, IconX } from "./icons";
import { toast } from "./Toast";

// v0.75.0 "Open" on a code box: the code in a roomy side panel, with Copy, Download and Wrap.
type Open = { lang: string; code: string; html: string; file: string };

export function CodePanelHost() {
  const [o, setO] = useState<Open | null>(null);
  const [wrap, setWrap] = useState(false);
  useEffect(() => {
    const f = (e: Event) => setO((e as CustomEvent<Open>).detail);
    window.addEventListener("burrow-open-code", f);
    return () => window.removeEventListener("burrow-open-code", f);
  }, []);
  useEffect(() => {
    if (!o) return;
    const k = (e: KeyboardEvent) => { if (e.key === "Escape") setO(null); };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [o]);
  if (!o) return null;
  const save = () => {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([o.code], { type: "text/plain;charset=utf-8" })); a.download = o.file; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 4000);
  };
  return (
    <aside className="code-panel" role="dialog" aria-label={`${o.lang} code`}>
      <div className="cp-head">
        <b>{o.lang}</b><span className="hint">{o.code.split("\n").length} lines</span>
        <span className="cp-btns">
          <button className={"btn small" + (wrap ? " on" : "")} onClick={() => setWrap(!wrap)}>Wrap</button>
          <button className="btn small" onClick={save}><IconDownload className="ico" /> Download</button>
          <button className="btn small" onClick={() => navigator.clipboard?.writeText(o.code).then(() => toast("Copied")).catch(() => {})}><IconCopy className="ico" /> Copy</button>
          <button className="icon-btn" aria-label="Close" title="Close (Esc)" onClick={() => setO(null)}><IconX /></button>
        </span>
      </div>
      <pre className={"cp-body" + (wrap ? " wrapped" : "")}><code className="hljs" dangerouslySetInnerHTML={{ __html: DOMPurify.sanitize(o.html) }} /></pre>
    </aside>
  );
}
