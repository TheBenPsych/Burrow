import { useEffect, useMemo, useState } from "react";
import { ArtifactItem, api, fmtAgo } from "../api";
import { TYPE_LABEL } from "../artifacts";
import { frameDoc } from "../components/ArtifactPanel";
import { ErrorNote } from "../components/CopyForClaude";
import { GlyphName, GlyphSvg } from "../components/glyphs";
import { IconSearch } from "../components/icons";
import { OPEN_ART_KEY } from "./Chat";

const ICON: Record<ArtifactItem["type"], GlyphName> = { html: "globe", svg: "image", mermaid: "diagram", markdown: "page", code: "code" };
const KINDS: { key: "" | ArtifactItem["type"]; label: string }[] = [
  { key: "", label: "All" }, { key: "html", label: "Web pages" }, { key: "svg", label: "Pictures" },
  { key: "mermaid", label: "Diagrams" }, { key: "markdown", label: "Documents" }, { key: "code", label: "Code" },
];

/** v0.20.0: every page, picture, diagram, document and code file the AI has made, across all chats (like Claude). */
export function ArtifactsPage({ go }: { go: (page: string, id?: string) => void }) {
  const [items, setItems] = useState<ArtifactItem[] | null>(null);
  const [q, setQ] = useState("");
  const [kind, setKind] = useState<"" | ArtifactItem["type"]>("");
  const [err, setErr] = useState("");
  useEffect(() => {
    api.artifacts().then(setItems).catch((e) => { setItems([]); setErr("Couldn't list your artifacts: " + ((e as Error).message || "unknown error")); });
  }, []);
  const shown = useMemo(() => (items || []).filter((a) => (!kind || a.type === kind)
    && (!q.trim() || `${a.title} ${a.chat_title}`.toLowerCase().includes(q.trim().toLowerCase()))), [items, q, kind]);
  const open = (a: ArtifactItem) => {
    try { sessionStorage.setItem(OPEN_ART_KEY, JSON.stringify({ cid: a.conversation_id, id: a.id })); } catch { /* private window */ }
    go("chat", a.conversation_id);
  };
  return (
    <div className="page calm-page">
      <div className="calm-inner wide">
        <div className="calm-head"><h1>Artifacts</h1></div>
        <p className="calm-lead">Pages, pictures, diagrams, documents and code the AI made in your chats. Click one to open it next to its chat.</p>
        <label className="calm-search"><IconSearch className="ico" />
          <input type="text" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search artifacts…" aria-label="Search artifacts" /></label>
        <div className="kind-row" role="tablist">
          {KINDS.map((k) => <button key={k.key} role="tab" aria-selected={kind === k.key} className={kind === k.key ? "on" : ""}
            onClick={() => setKind(k.key)}>{k.label}</button>)}
        </div>
        {err && <ErrorNote>{err}</ErrorNote>}
        {items === null ? <div className="art-grid">{[0, 1, 2, 3, 4, 5].map((i) => <div key={i} className="art-tile skel" />)}</div>
          : shown.length === 0 ? <div className="empty">{items.length ? "Nothing matches that." : <>No artifacts yet. Ask for a web page, a diagram or a
            little game in any chat, and it shows up here.</>}</div>
          : <div className="art-grid">
            {shown.map((a) => (
              <button key={a.conversation_id + a.id} className="art-tile" onClick={() => open(a)} title={`${a.title}\nfrom "${a.chat_title}"`}>
                <div className="art-thumb">
                  {a.preview && a.type === "svg"
                    ? <img alt="" loading="lazy" src={"data:image/svg+xml;charset=utf-8," + encodeURIComponent(a.preview)} />
                    : a.preview && a.type === "html"
                      ? <iframe title={a.title} tabIndex={-1} loading="lazy" sandbox="" srcDoc={frameDoc(a.preview, "html")} />
                      : <span className="art-thumb-ico"><GlyphSvg name={ICON[a.type]} /></span>}
                </div>
                <div className="art-tile-txt">
                  <strong>{a.title}</strong>
                  <span>{TYPE_LABEL[a.type]}{a.type === "code" && a.language ? ` · ${a.language}` : ""}{a.versions > 1 ? ` · ${a.versions} versions` : ""} · {fmtAgo(a.updated_at)}</span>
                  <span className="from">in {a.chat_title}</span>
                </div>
              </button>
            ))}
          </div>}
      </div>
    </div>
  );
}
