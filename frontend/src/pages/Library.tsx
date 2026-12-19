import { useEffect, useState } from "react";
import { LibraryItem, LibraryKind, LibraryList, api, fmtAgo } from "../api";
import { ErrorNote } from "../components/CopyForClaude";
import { GlyphName, GlyphSvg } from "../components/glyphs";
import { IconDownload, IconSearch } from "../components/icons";
import { OPEN_ART_KEY } from "./Chat";

const KINDS: { key: "" | LibraryKind; label: string }[] = [
  { key: "", label: "Everything" }, { key: "picture", label: "Pictures" }, { key: "clip", label: "Clips" },
  { key: "sound", label: "Songs and sounds" }, { key: "studio", label: "Video and audio" }, { key: "3d", label: "3D models" },
  { key: "page", label: "Pages" }, { key: "file", label: "Documents" },
];
const ICON: Record<LibraryKind, GlyphName> = { picture: "image", clip: "clapper", sound: "music", studio: "sliders", "3d": "box", page: "globe", file: "page" };
const NAME: Record<LibraryKind, string> = { picture: "Picture", clip: "Clip", sound: "Sound", studio: "Video and audio", "3d": "3D model", page: "Page", file: "Document" };

// v1.3.1 (Ben: the page and Word document a chat made were nowhere to be found): a page opens beside its chat
function openItem(it: LibraryItem) {
  if (it.art) { try { sessionStorage.setItem(OPEN_ART_KEY, JSON.stringify(it.art)); } catch { /* private window */ } }
  window.location.assign(it.open);
}

/** v0.100.0 (batch 20, idea 7): one place for everything Burrow made. Each thing still lives on its own page. */
export function LibraryPage() {
  const [list, setList] = useState<LibraryList | null>(null);
  const [kind, setKind] = useState<"" | LibraryKind>("");
  const [q, setQ] = useState("");
  const [err, setErr] = useState("");
  const [playing, setPlaying] = useState("");
  useEffect(() => {
    const t = setTimeout(() => {
      api.library(kind, q.trim()).then((l) => { setList(l); setErr(""); })
        .catch((e) => { setList({ items: [], counts: {} as LibraryList["counts"], more: false }); setErr("Couldn't load your library: " + ((e as Error).message || "unknown error")); });
    }, q ? 250 : 0);
    return () => clearTimeout(t);
  }, [kind, q]);
  const more = () => {
    if (!list || !list.items.length) return;
    const last = list.items[list.items.length - 1].at;
    api.library(kind, q.trim(), last).then((l) => setList({ ...l, items: [...list.items, ...l.items] })).catch(() => {});
  };
  const total = list ? Object.values(list.counts || {}).reduce((a, b) => a + (b || 0), 0) : 0;
  const thumb = (it: LibraryItem) => {
    if (it.thumb) return <img alt="" loading="lazy" src={it.thumb} />;
    if (it.kind === "sound" && playing === it.id) return <audio controls autoPlay src={it.file} onEnded={() => setPlaying("")} />;
    return <span className="art-thumb-ico"><GlyphSvg name={ICON[it.kind]} /></span>;
  };
  return (
    <div className="page calm-page">
      <div className="calm-inner wide">
        <div className="calm-head"><h1>Library</h1></div>
        <p className="calm-lead">Everything Burrow made for you in one place: pictures, clips, songs and sounds, Video and audio results and 3D models.
          Open one to go to the page it came from.</p>
        <label className="calm-search"><IconSearch className="ico" />
          <input type="text" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search your library…" aria-label="Search your library" /></label>
        <div className="kind-row" role="tablist">
          {KINDS.map((k) => <button key={k.key} role="tab" aria-selected={kind === k.key} className={kind === k.key ? "on" : ""}
            onClick={() => setKind(k.key)}>{k.label}{list && k.key && list.counts?.[k.key] ? ` (${list.counts[k.key]})` : ""}</button>)}
        </div>
        {err && <ErrorNote>{err}</ErrorNote>}
        {list === null ? <div className="art-grid">{[0, 1, 2, 3, 4, 5].map((i) => <div key={i} className="art-tile skel" />)}</div>
          : list.items.length === 0 ? <div className="empty">{total ? "Nothing matches that." : <>Nothing here yet. Ask for a picture, a song
            or a clip in any chat, and it shows up here.</>}</div>
          : <div className="art-grid">
            {list.items.map((it) => (
              <div key={it.kind + it.id} className="art-tile lib-tile" title={it.title}>
                <button className="art-thumb" onClick={() => it.kind === "sound" ? setPlaying(it.id) : openItem(it)}
                  aria-label={it.kind === "sound" ? `Play ${it.title}` : `Open ${it.title}`}>{thumb(it)}</button>
                <div className="art-tile-txt">
                  <strong>{it.title}</strong>
                  <span>{NAME[it.kind]}{it.sub ? ` · ${it.sub}` : ""}{it.seconds ? ` · ${Math.round(it.seconds)} s` : ""} · {fmtAgo(it.at)}</span>
                </div>
                <div className="lib-actions">
                  <a className="btn small ghost" href={it.open} onClick={(e) => { if (it.art) { e.preventDefault(); openItem(it); } }}>
                    {it.kind === "page" || it.kind === "file" ? "Open its chat" : "Open its page"}</a>
                  {it.file && <a className="btn small ghost" href={it.file + (it.file.includes("?") ? "&" : "?") + "download=true"} download title="Download"><IconDownload /></a>}
                </div>
              </div>
            ))}
          </div>}
        {list?.more && <div className="lib-more"><button className="btn" onClick={more}>Show more</button></div>}
      </div>
    </div>
  );
}
