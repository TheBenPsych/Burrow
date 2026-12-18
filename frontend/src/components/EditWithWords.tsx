import { useEffect, useRef, useState } from "react";
import { Character, EditJob, EditorStatus, GalleryImage, api, imageUrl, portraitUrl } from "../api";
import { Modal } from "./Modal";
import { ErrorNote } from "./CopyForClaude";

const gb = (mb: number) => `${(mb / 1024).toFixed(mb >= 10240 ? 0 : 1)} GB`;

/** Edit with words (v0.35.0). With `image`: change that picture ("make her jacket red"). Without: a new picture of
 *  your characters from their portraits ("Ann and Ben at the beach"). Uses the Qwen-Image-2.1 picture editor. */
export function EditWithWords({ image, onClose, onDone }: {
  image?: GalleryImage; onClose: () => void; onDone: (g: GalleryImage) => void;
}) {
  const [st, setSt] = useState<EditorStatus | null>(null);
  const [chars, setChars] = useState<Character[]>([]);
  const [picked, setPicked] = useState<string[]>([]);
  const [text, setText] = useState("");
  const [shape, setShape] = useState<"tall" | "square" | "wide">("tall");
  const [job, setJob] = useState<EditJob | null>(null);
  const [engine, setEngine] = useState<"" | "ideogram" | "qwen">("");
  const [err, setErr] = useState("");
  const timer = useRef<number | null>(null);

  const load = () => api.editor().then(setSt).catch((e) => setErr((e as Error).message));
  useEffect(() => {
    load();
    api.characters().then((cs) => setChars(cs.filter((c) => c.portrait))).catch(() => setChars([]));
    return () => { if (timer.current) window.clearTimeout(timer.current); };
  }, []);
  useEffect(() => {  // while downloading, check every few seconds
    if (!st || !(st.downloading || st.ideogram?.downloading)) return;
    const t = window.setTimeout(load, 4000);
    return () => window.clearTimeout(t);
  }, [st]);

  const follow = (id: string) => {
    timer.current = window.setTimeout(async () => {
      try {
        const j = await api.editJob(id);
        setJob(j);
        if (j.state === "done" && j.image) { onDone(j.image); return; }
        if (j.state === "error") { setErr(j.error); return; }
        if (j.state !== "cancelled") follow(id);
      } catch (e) { setErr((e as Error).message); }
    }, 700);
  };
  const start = async () => {
    setErr("");
    try {
      const j = await api.startEdit({ engine: image ? engine : "qwen", prompt: text.trim(), image_id: image?.id, character_ids: picked, shape: image ? "" : shape });
      setJob(j); follow(j.id);
    } catch (e) { setErr((e as Error).message); }
  };
  const live = job && ["queued", "preparing", "running"].includes(job.state);
  const title = image ? "Change with words" : "Your characters in a new scene";

  if (!st) return <Modal title={title} onClose={onClose}>{err ? <ErrorNote>{err}</ErrorNote> : <div className="row muted"><span className="spinner" /> Loading…</div>}</Modal>;
  const ideo = st.ideogram;
  const getIdeo = () => api.installEditor("ideogram").then(setSt).catch((e) => setErr((e as Error).message));
  const offer = image && ideo && !ideo.ready ? <IdeogramOffer s={ideo} onGet={getIdeo} /> : null;
  if (!st.ready && !(image && ideo?.ready)) {
    const got = st.files.filter((f) => f.download && f.download.total).reduce((a, f) => a + (f.download!.downloaded || 0), 0);
    return (
      <Modal title={title} onClose={onClose}>
        <p>This needs the picture editor, <b>Qwen-Image-2.1</b>: one model that changes pictures from plain words and
          keeps people's faces the same from reference pictures. It's a one-time download of about <b>{gb(st.missing_mb)}</b>
          {st.fit === "fits" ? " and fits your graphics card." : "."}</p>
        <p className="hint">{st.licence}</p>
        {st.downloading
          ? <div className="row muted"><span className="spinner" /> Downloading… {got ? gb(got / 1048576) : ""} so far. You can close this; it keeps going.</div>
          : <button className="btn primary" onClick={() => api.installEditor().then(setSt).catch((e) => setErr((e as Error).message))}>Get it ({gb(st.missing_mb)})</button>}
        {offer && <><p className="hint" style={{ marginTop: 14 }}>Or, for changing a picture:</p>{offer}</>}
        {err && <ErrorNote>{err}</ErrorNote>}
      </Modal>
    );
  }
  return (
    <Modal title={title} onClose={onClose}>
      <div className="stack">
        {image && (live && job?.has_preview
          ? <img className="lightbox-img" src={`/api/editor/jobs/${job.id}/preview?n=${job.preview_n ?? 0}`} alt="" />
          : <img className="lightbox-img" src={imageUrl(image.id)} alt="" style={{ maxHeight: "40vh" }} />)}
        {image && ideo?.ready && st.ready && <div className="row wrap" style={{ gap: 6 }}>
          <span className="hint">Editor:</span>
          {([["", "Ideogram 4.6 (only that changes)"], ["qwen", "Qwen-Image (freer changes)"]] as const).map(([k, l]) =>
            <button key={k} className={"chip" + (engine === k ? " on" : "")}
              onClick={() => setEngine(k)} disabled={!!live}>{l}</button>)}
        </div>}
        {offer && !live && <details className="hint"><summary>Sharper edits: only what you ask for changes</summary>{offer}</details>}
        <label className="field"><span>{image ? "What should change?" : "What should the picture show?"}</span>
          <textarea rows={2} value={text} onChange={(e) => setText(e.target.value)} disabled={!!live} maxLength={1200}
            placeholder={image ? "e.g. make her jacket red, add rain, she's smiling now" : "e.g. the two of them sharing an umbrella in the rain, anime style"} /></label>
        {chars.length > 0 && <div>
          <div className="hint" style={{ marginBottom: 6 }}>{image ? "Keep someone's face from their portrait (optional):" : "Who is in it? Their portrait shows the editor what they look like."}</div>
          <div className="row wrap" style={{ gap: 6 }}>
            {chars.slice(0, 30).map((c) => (
              <button key={c.id} className={"chip" + (picked.includes(c.id) ? " on" : "")} disabled={!!live}
                onClick={() => setPicked(picked.includes(c.id) ? picked.filter((x) => x !== c.id) : [...picked, c.id].slice(0, 9))}>
                <img src={portraitUrl(c)} alt="" className="chip-face" /> {c.name}</button>))}
          </div>
        </div>}
        {!image && chars.length === 0 && <p className="hint">Give a character a portrait first (Characters → open them → pick a
          picture as their portrait). The editor copies their face from it.</p>}
        {!image && <div className="row wrap" style={{ gap: 6 }}>
          <span className="hint">Shape:</span>
          {(["tall", "square", "wide"] as const).map((s) => <button key={s} className={"chip" + (shape === s ? " on" : "")} onClick={() => setShape(s)} disabled={!!live}>
            {s === "tall" ? "Tall" : s === "square" ? "Square" : "Wide"}</button>)}
        </div>}
        {err && <ErrorNote>{err}</ErrorNote>}
        {live && <div>
          <div className="hint">{job!.status}</div>
          <div className="progress" style={{ marginTop: 6 }}><div style={{ width: `${job!.steps ? (job!.step / job!.steps) * 100 : 3}%` }} /></div>
        </div>}
        <div className="row">
          <button className="btn ghost" onClick={onClose}>{live ? "Hide (it keeps going)" : "Cancel"}</button>
          <span className="grow" />
          {live ? <button className="btn" onClick={() => api.cancelEdit(job!.id)}>Stop</button>
            : <button className="btn primary" disabled={!text.trim() || (!image && picked.length === 0)} onClick={start}>
              {image ? "Change it" : "Draw it"}</button>}
        </div>
      </div>
    </Modal>
  );
}


/** v0.99.0: the offer to get Ideogram 4.6 Dev, with the Hugging Face steps (its files are gated). */
function IdeogramOffer({ s, onGet }: { s: NonNullable<EditorStatus["ideogram"]>; onGet: () => void }) {
  const got = s.files.filter((f) => f.download && f.download.total).reduce((a, f) => a + (f.download!.downloaded || 0), 0);
  const steps = !s.hf_token_set || s.gated_error;
  return (
    <div className="card" style={{ marginTop: 8 }}>
      <p style={{ marginTop: 0 }}><b>Ideogram 4.6 Dev</b> changes only what you ask for: the face, pose and framing stay
        put, and you can stack one change on another. It's a one-time download of about <b>{gb(s.missing_mb)}</b>
        {s.fit === "fits" ? " and fits your graphics card." : s.fit === "too_big" ? ", but it's too big for your graphics card." : "."}</p>
      <p className="hint">{s.licence}</p>
      {steps && <>
        <p className="hint" style={{ marginBottom: 4 }}>{s.gated_error ? "Hugging Face said no to the download. " : ""}Its
          maker asks you to accept their terms first (free):</p>
        <ol className="hint" style={{ marginTop: 0 }}>
          <li>Sign in or make a free account at <a href="https://huggingface.co/join" target="_blank" rel="noreferrer">huggingface.co</a>.</li>
          <li>Open <a href={s.terms_url} target="_blank" rel="noreferrer">the Ideogram 4.6 page</a> and press the button to agree and get access.</li>
          <li>Make a "Read" token at <a href="https://huggingface.co/settings/tokens" target="_blank" rel="noreferrer">huggingface.co/settings/tokens</a> and
            paste it in <a href="#/settings/privacy">Settings → Privacy and online → Hugging Face token</a>.</li>
          <li>Come back here and press Get it.</li>
        </ol>
      </>}
      {s.downloading
        ? <div className="row muted"><span className="spinner" /> Downloading… {got ? gb(got / 1048576) : ""} so far. You can close this; it keeps going.</div>
        : <button className="btn primary" disabled={s.fit === "too_big"} onClick={onGet}>Get it ({gb(s.missing_mb)})</button>}
    </div>
  );
}
