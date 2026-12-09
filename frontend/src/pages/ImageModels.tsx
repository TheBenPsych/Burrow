import { useCallback, useEffect, useState } from "react";
import {
  CivitaiModel, HfImageRepo, HfImageResult, ImageModel, ImageOptions, ModelUpdate, api, fmtBytes, fmtGB, fmtNum,
} from "../api";
import { IconDownload, IconHeart, IconRefresh, IconTrash } from "../components/icons";
import { GlyphSvg } from "../components/glyphs";
import { Modal } from "../components/Modal";
import { ErrorNote } from "../components/CopyForClaude";

/** The website's own words behind a plain error, when the server sent them (ApiError.details). */
const detailText = (e: unknown): string => {
  const d = (e as { details?: unknown })?.details;
  return typeof d === "string" ? d : "";
};

const KIND_LABEL: Record<string, string> = {
  checkpoint: "Model", diffusion_model: "Model", lora: "LoRA", vae: "Helper", text_encoder: "Helper", controlnet: "Pose guide",
};
const ADULT_KEY = "burrow.showAdultPreviews";
const readAdult = () => { try { return localStorage.getItem(ADULT_KEY) === "1"; } catch { return false; } };

// ---------------- installed ----------------

export function ImageInstalled({ reloadKey, onGet, onStarted }: { reloadKey: number; onGet: () => void; onStarted: () => void }) {
  const [models, setModels] = useState<ImageModel[] | null>(null);
  const [opts, setOpts] = useState<ImageOptions | null>(null);
  const [updates, setUpdates] = useState<Record<string, ModelUpdate> | null>(null);
  const [checking, setChecking] = useState(false);
  const [confirm, setConfirm] = useState<ImageModel | null>(null);
  const [err, setErr] = useState("");
  const reload = useCallback(() => api.imageModels().then(setModels).catch(() => setModels([])), []);
  useEffect(() => { reload(); }, [reload, reloadKey]);
  useEffect(() => { api.imageOptions().then(setOpts).catch(() => {}); }, []);
  const check = useCallback(async (auto = false) => {
    setChecking(true);
    try { setUpdates(await api.imageModelUpdates(auto)); } catch (e) { setErr((e as Error).message); } finally { setChecking(false); }
  }, []);
  useEffect(() => { if (models?.some((m) => m.meta.source)) check(true); }, [models?.length, check]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!models) return <div className="muted">Loading…</div>;
  if (!models.length) {
    return <div className="empty"><div className="big"><GlyphSvg name="palette" /></div>No image models yet.
      <div style={{ marginTop: 14 }}><button className="btn primary" onClick={onGet}>Find an image model</button></div></div>;
  }
  const groups: [string, ImageModel[]][] = [
    ["Image models", models.filter((m) => m.kind === "checkpoint" || m.kind === "diffusion_model")],
    ["LoRAs", models.filter((m) => m.kind === "lora")],
    ["Helper files (text encoders, VAEs and pose guides)", models.filter((m) => m.kind === "vae" || m.kind === "text_encoder" || m.kind === "controlnet")],
  ];
  return (
    <div className="stack">
      <div className="row wrap">
        <span className="hint grow">Burrow checks each file to see what kind of model it is. VRAM is an estimate for one 1024×1024 picture.</span>
        <button className="btn small" onClick={() => api.scanImageModels().then(reload)} title="Pick up .safetensors files you copied in yourself">Rescan folders</button>
        <button className="btn small" onClick={() => check()} disabled={checking}><IconRefresh /> {checking ? "Checking…" : "Check for updates"}</button>
      </div>
      {err && <ErrorNote>{err}</ErrorNote>}
      {groups.map(([title, list]) => list.length > 0 && (
        <div key={title}>
          <h2>{title}</h2>
          <div className="list">
            {list.map((m) => {
              const up = updates?.[m.id];
              return (
                <div className="item" key={m.id}>
                  {m.meta.preview?.url && <img src={m.meta.preview.url} alt="" className={"mini-prev" + (m.meta.preview.adult && !readAdult() ? " adult" : "")} />}
                  <div className="grow">
                    <div className="title">{m.name}</div>
                    <div className="sub">{m.repo === "local" ? "Added by hand" : m.meta.source === "civitai" ? "Civitai" : m.repo} · {fmtBytes(m.size_bytes)}
                      {m.meta.base_model ? ` · ${m.meta.base_model}` : ""}
                      {m.meta.trained_words?.length ? ` · trigger: ${m.meta.trained_words.slice(0, 3).join(", ")}` : ""}</div>
                  </div>
                  {m.kind !== "vae" && m.kind !== "text_encoder" && m.kind !== "controlnet" && (m.supported
                    ? <span className="badge">{m.family_label}</span>
                    : <select value="" onChange={(e) => api.patchImageModel(m.id, { family: e.target.value }).then(reload)} title="Burrow couldn't tell. What kind of model is it?">
                      <option value="">Unknown type: pick one…</option>
                      {opts && Object.entries(opts.families).map(([k, f]) => <option key={k} value={k}>{f.label}</option>)}
                    </select>)}
                  {m.need_mb ? <span className="badge" title="Estimated VRAM for one picture">{fmtGB(m.need_mb)} VRAM</span> : null}
                  {!!m.missing_helpers?.length && <button className="btn small" onClick={async () => {
                    setErr(""); try { await api.downloadHelpers(m.missing_helpers!); onStarted(); } catch (e) { setErr((e as Error).message); }
                  }} title={m.helper_labels?.join(", ")}><IconDownload /> Get helper files</button>}
                  {up?.update && <>
                    <span className={"badge " + (up.fit || "accent")}>
                      New: {up.version_name || "update"}{up.size_bytes ? ` · ${fmtBytes(up.size_bytes)}` : ""}
                      {up.fit === "too_big" ? " · too big for your GPU" : up.need_mb ? " · fits" : ""}</span>
                    <button className="btn small primary" onClick={async () => {
                      setErr(""); try { await api.updateImageModel(m.id); onStarted(); } catch (e) { setErr((e as Error).message); }
                    }} title="Downloads the new version, then removes this one">Update</button></>}
                  {up && !up.update && !up.error && m.meta.source && <span className="badge">Up to date</span>}
                  <button className="icon-btn" title="Delete" onClick={() => setConfirm(m)}><IconTrash /></button>
                </div>
              );
            })}
          </div>
        </div>
      ))}
      {confirm && (
        <Modal title="Delete this file?" onClose={() => setConfirm(null)}>
          <p className="muted">{confirm.name} ({fmtBytes(confirm.size_bytes)}) will be removed from your disk. Pictures you made stay.</p>
          <div className="row" style={{ justifyContent: "flex-end" }}>
            <button className="btn ghost" onClick={() => setConfirm(null)}>Keep it</button>
            <button className="btn danger" onClick={async () => { await api.deleteModel(confirm.id); setConfirm(null); reload(); }}>Delete</button>
          </div>
        </Modal>
      )}
    </div>
  );
}

// ---------------- browse ----------------

const BASES = ["", "Illustrious", "NoobAI", "Pony", "SDXL 1.0", "SD 1.5", "Flux.1 D", "Flux.1 S", "Chroma", "ZImageTurbo"];
// v0.53.0: a model family -> the Civitai base models that make LoRAs for it (the LoRA finder that knows your model)
const TREE_BASES: Record<string, string> = { illustrious: "Illustrious,NoobAI", pony: "Pony", sdxl: "SDXL 1.0", sd15: "SD 1.5",
  flux: "Flux.1 D,Flux.1 S", chroma: "Chroma", zimage: "ZImageTurbo" };
const civitaiPage = (id: number, adult: boolean) => `https://${adult ? "civitai.red" : "civitai.com"}/models/${id}`;

export function ImageBrowse({ onStarted }: { onStarted: () => void }) {
  const [source, setSource] = useState<"civitai" | "hf">("civitai");
  const [kind, setKind] = useState<"checkpoint" | "lora">("checkpoint");
  const [q, setQ] = useState("");
  const [sort, setSort] = useState("popular");
  const [base, setBase] = useState("");
  const [adult, setAdult] = useState(readAdult);
  const [civ, setCiv] = useState<CivitaiModel[] | null>(null);
  const [next, setNext] = useState("");
  const [hfRes, setHfRes] = useState<HfImageResult[] | null>(null);
  const [err, setErr] = useState("");
  const [errMore, setErrMore] = useState("");  // Civitai's own words, folded under the plain sentence
  const [openCiv, setOpenCiv] = useState<CivitaiModel | null>(null);
  const [openHf, setOpenHf] = useState<string | null>(null);
  const [recBusy, setRecBusy] = useState(false);
  const [site, setSite] = useState("");
  const [mine, setMine] = useState<ImageModel[]>([]);
  useEffect(() => { api.imageModels().then((ms) => setMine(ms.filter((m) => m.kind === "checkpoint" || m.kind === "diffusion_model"))).catch(() => setMine([])); }, []);
  // "Fits <model>" choices: one per family of the picture models you have, newest model first
  const fits = Object.values(mine.reduce((acc, m) => {
    const b = m.tree && TREE_BASES[m.tree];
    if (b && !acc[b]) acc[b] = { base: b, label: `Fits ${m.name} (${m.tree_label || m.family_label})` };
    return acc;
  }, {} as Record<string, { base: string; label: string }>));
  // LoRAs: start with the ones that fit your newest picture model
  useEffect(() => { if (kind === "lora" && !base && fits.length) setBase(fits[0].base); }, [kind, fits.length]); // eslint-disable-line react-hooks/exhaustive-deps

  const search = useCallback(async (more = false) => {
    setErr(""); setErrMore("");
    if (source === "civitai") {
      if (!more) setCiv(null);
      try {
        const r = await api.civitai(q, kind, sort, base, more ? next : "");
        setCiv((c) => (more && c ? [...c, ...r.items] : r.items)); setNext(r.next); setSite(r.site || "");
      } catch (e) { setErr((e as Error).message); setErrMore(detailText(e)); setCiv([]); }
    } else {
      setHfRes(null);
      try { setHfRes(await api.hfImages(q, kind, sort === "popular" ? "downloads" : sort === "new" ? "new" : sort === "liked" ? "likes" : "trending")); }
      catch (e) { setErr((e as Error).message); setErrMore(detailText(e)); setHfRes([]); }
    }
  }, [source, kind, sort, base, q, next]);
  useEffect(() => { search(); }, [source, kind, sort, base]); // eslint-disable-line react-hooks/exhaustive-deps

  const toggleAdult = (v: boolean) => { setAdult(v); try { localStorage.setItem(ADULT_KEY, v ? "1" : "0"); } catch { /* ignore */ } };

  return (
    <div>
      <div className="card row wrap" style={{ marginBottom: 16 }}>
        <div className="grow"><b>Quick pick for anime:</b> JANKU v7 (Illustrious / NoobAI, uncensored, 6.5 GB). Works with the Anime style.</div>
        <button className="btn small primary" disabled={recBusy} onClick={async () => {
          setRecBusy(true); setErr("");
          try { await api.downloadCivitaiModel(1277670); onStarted(); } catch (e) { setErr((e as Error).message); } finally { setRecBusy(false); }
        }}><IconDownload /> Get JANKU v7</button>
      </div>
      <div className="row wrap" style={{ marginBottom: 12 }}>
        <div className="tabs" style={{ margin: 0 }}>
          <button className={source === "civitai" ? "on" : ""} onClick={() => setSource("civitai")}>Civitai</button>
          <button className={source === "hf" ? "on" : ""} onClick={() => setSource("hf")}>Hugging Face</button>
        </div>
        <div className="tabs" style={{ margin: 0 }}>
          <button className={kind === "checkpoint" ? "on" : ""} onClick={() => setKind("checkpoint")}>Models</button>
          <button className={kind === "lora" ? "on" : ""} onClick={() => setKind("lora")}>LoRAs</button>
        </div>
        <span className="grow" />
        <label className="toggle hint"><input type="checkbox" checked={adult} onChange={(e) => toggleAdult(e.target.checked)} /> Show adult previews</label>
      </div>
      <form className="search" onSubmit={(e) => { e.preventDefault(); search(); }}>
        <input type="text" placeholder={source === "civitai" ? "Search Civitai (e.g. anime, realistic, a character name)" : "Search Hugging Face"}
          value={q} onChange={(e) => setQ(e.target.value)} />
        {source === "civitai" && <select value={base} onChange={(e) => setBase(e.target.value)} aria-label="Model type">
          {fits.map((f) => <option key={"fit" + f.base} value={f.base}>{f.label}</option>)}
          {BASES.map((b) => <option key={b} value={b}>{b || "All types"}</option>)}</select>}
        <select value={sort} onChange={(e) => setSort(e.target.value)} aria-label="Sort">
          <option value="popular">Most downloaded</option><option value="rated">Highest rated</option>
          <option value="liked">Most liked</option><option value="new">Newest</option>
        </select>
        <button className="btn primary" type="submit">Search</button>
      </form>
      {err && <ErrorNote style={{ marginBottom: 12 }} details={errMore}>{err}</ErrorNote>}
      {source === "civitai" && site === "Civitai Red" && civ !== null &&
        <div className="hint" style={{ marginBottom: 10 }}>Results from Civitai Red, where adult models live since April 2026 (turn adult results off in Settings to search only civitai.com).</div>}
      {source === "civitai" ? (
        civ === null ? <div className="muted"><span className="spinner" /> Searching…</div>
          : civ.length === 0 && !err ? <div className="empty">Nothing found. Try another word or type.</div>
            : <>
              <div className="cards">
                {civ.map((m) => (
                  <button key={m.id} className="mcard" onClick={() => setOpenCiv(m)}>
                    <div className="pic">{m.preview ? <img src={m.preview.url} alt="" loading="lazy" className={m.preview.adult && !adult ? "adult" : ""} /> : "No preview"}</div>
                    <div className="body">
                      <div className="title">{m.name}</div>
                      <div className="sub">{m.base_model || "?"}{!m.family && " · not supported yet"}</div>
                      <div className="sub row" style={{ gap: 10 }}>
                        <span className="row" style={{ gap: 3 }}><IconDownload className="ico" />{fmtNum(m.downloads)}</span>
                        <span className="row" style={{ gap: 3 }}><IconHeart className="ico" />{fmtNum(m.likes)}</span>
                      </div>
                    </div>
                  </button>
                ))}
              </div>
              {next && <div style={{ textAlign: "center", marginTop: 14 }}><button className="btn small" onClick={() => search(true)}>Show more</button></div>}
            </>
      ) : (
        hfRes === null ? <div className="muted"><span className="spinner" /> Searching…</div>
          : hfRes.length === 0 && !err ? <div className="empty">Nothing found.</div>
            : <div className="list">{hfRes.map((r) => (
              <div key={r.repo} className="item clickable" onClick={() => setOpenHf(r.repo)}>
                <div className="grow"><div className="title">{r.name}</div><div className="sub">by {r.author}{r.family ? ` · looks like ${r.family.toUpperCase()}` : ""}{r.format === "gguf" ? " · GGUF (smaller sizes)" : ""}</div>
                  {r.unsupported && <div className="sub" style={{ color: "var(--bad)" }}>Won't run in Burrow. {r.unsupported_text}</div>}</div>
                {r.unsupported && <span className="badge too_big" title={r.unsupported_text}>Won't run in Burrow</span>}
                {r.gated && <span className="badge tight">Login needed</span>}
                <span className="sub row" style={{ gap: 4 }}><IconDownload className="ico" />{fmtNum(r.downloads)}</span>
              </div>))}</div>
      )}
      {openCiv && <CivitaiModal m={openCiv} adult={adult} onClose={() => setOpenCiv(null)} onStarted={() => { onStarted(); setOpenCiv(null); }} />}
      {openHf && <HfImageModal key={openHf} repo={openHf} onOpen={setOpenHf} onClose={() => setOpenHf(null)} onStarted={() => { onStarted(); setOpenHf(null); }} />}
    </div>
  );
}

function CivitaiModal({ m, adult, onClose, onStarted }: { m: CivitaiModel; adult: boolean; onClose: () => void; onStarted: () => void }) {
  const [err, setErr] = useState("");
  const [vi, setVi] = useState(0);
  const v = m.versions[vi];
  return (
    <Modal title={m.name} onClose={onClose}>
      <div className="stack">
        <div className="row wrap" style={{ gap: 6 }}>
          <a href={civitaiPage(m.id, m.nsfw)} target="_blank" rel="noreferrer" className="ext-link">View on {m.nsfw ? "Civitai Red" : "Civitai"} <GlyphSvg name="external" /></a>
          <span className="badge">{m.type === "lora" ? "LoRA" : "Model"}</span>
          {m.creator && <span className="badge">by {m.creator}</span>}
          {m.nsfw && <span className="badge tight">Adult content</span>}
        </div>
        {v?.preview && <img src={v.preview.url} alt="" className={"civ-prev" + (v.preview.adult && !adult ? " adult" : "")} />}
        {m.versions.length > 1 && <label className="field"><span>Version</span>
          <select value={vi} onChange={(e) => setVi(+e.target.value)} style={{ width: "100%" }}>
            {m.versions.map((x, i) => <option key={x.id} value={i}>{x.name} ({x.base_model}){i === 0 ? " · newest" : ""}</option>)}</select></label>}
        {v && !v.family && <div className="notice warn">Burrow can't use {v.base_model} models yet. It supports SD 1.5, SDXL (Pony, Illustrious, NoobAI), Flux.1, Chroma and Z-Image.</div>}
        {v?.trained_words.length ? <div className="hint">Trigger words: {v.trained_words.join(", ")}</div> : null}
        {v?.suggested_strength ? <div className="hint">Strength its maker used: {v.suggested_strength}. Burrow starts it there.</div> : null}
        {err && <ErrorNote>{err}</ErrorNote>}
        <div className="list">
          {v?.files.map((f) => (
            <div className="item" key={f.id} style={{ padding: "10px 12px" }}>
              <div className="grow"><div className="title" style={{ fontSize: 14 }}>{f.name}</div>
                <div className="sub">{fmtBytes(f.size_bytes)}{f.fp ? ` · ${f.fp}` : ""}{f.size ? ` · ${f.size}` : ""}{f.primary ? " · main file" : ""}</div></div>
              {f.installed ? <span className="badge fits">Installed</span>
                : <button className={"btn small" + (f.primary ? " primary" : "")} disabled={!v.family} onClick={async () => {
                  setErr(""); try { await api.downloadCivitai(m, v, f); onStarted(); } catch (e) { setErr((e as Error).message); }
                }}><IconDownload /> Download</button>}
            </div>
          ))}
        </div>
        <div className="hint">Some Civitai downloads need a free account: add your Civitai API key in Settings if a download is refused.</div>
      </div>
    </Modal>
  );
}

const FIT_LABEL: Record<string, [string, string]> = {
  fits: ["Fits your card", "fits"], slow: ["Runs, slower (part waits in RAM)", "tight"], too_big: ["Too big for your card", "too_big"],
};

function HfImageModal({ repo, onOpen, onClose, onStarted }: { repo: string; onOpen: (repo: string) => void; onClose: () => void; onStarted: () => void }) {
  const [data, setData] = useState<HfImageRepo | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { api.hfImageRepo(repo).then(setData).catch((e) => setErr(e.message)); }, [repo]);
  const hasGguf = !!data?.files.some((f) => f.format === "gguf");
  return (
    <Modal title={repo.split("/")[1] ?? repo} onClose={onClose}>
      <div className="stack">
        <div className="row wrap" style={{ gap: 6 }}>
          <a href={`https://huggingface.co/${repo}`} target="_blank" rel="noreferrer" className="ext-link">View on Hugging Face <GlyphSvg name="external" /></a>
          {data?.license && <span className="badge">License: {data.license}</span>}
          {data?.gated && <span className="badge tight">Login needed</span>}
        </div>
        {err && <ErrorNote>{err}</ErrorNote>}
        {!data && !err && <div className="muted"><span className="spinner" /> Loading files…</div>}
        {data?.unsupported && <div className="notice bad"><b>This one won't run in Burrow.</b> {data.unsupported_text}
          {data.ready_copy && <div style={{ marginTop: 8 }}><button className="btn small primary" onClick={() => onOpen(data.ready_copy!.repo)}>Open the one-file {data.ready_copy.label}</button></div>}</div>}
        {hasGguf && <div className="hint">GGUF files are the same model packed smaller. A lower number (Q4, Q5) is smaller and a little less sharp; Q8 is close to the full model. Burrow marks the best one for your graphics card.</div>}
        <div className="list">
          {data?.files.map((f) => {
            const fl = f.fit ? FIT_LABEL[f.fit] : null;
            return (
              <div className="item" key={f.path} style={{ padding: "10px 12px" }}>
                <div className="grow"><div className="title" style={{ fontSize: 14 }}>{f.path}</div>
                  <div className="sub">{fmtBytes(f.size_bytes)} · {KIND_LABEL[f.kind] ?? f.kind}{f.family ? ` · ${f.family.toUpperCase()}` : ""}{f.quant ? ` · ${f.quant}` : ""}{f.need_mb ? ` · about ${fmtGB(f.need_mb)} VRAM` : ""}</div></div>
                {f.best && <span className="badge fits">Best for you</span>}
                {fl && <span className={"badge " + fl[1]}>{fl[0]}</span>}
                {f.installed ? <span className="badge fits">Installed</span>
                  : <button className={"btn small" + (f.best ? " primary" : "")} onClick={async () => {
                    setErr(""); try { await api.downloadHfImage(repo, f); onStarted(); } catch (e) { setErr((e as Error).message); }
                  }}><IconDownload /> Download</button>}
              </div>
            );
          })}
        </div>
      </div>
    </Modal>
  );
}
