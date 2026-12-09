import { RecipesCard } from "../components/Bridges";
import { KnownNote, TagBox } from "../components/TagBox";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ApiError, Character, GalleryImage, ImageJob, ImageModel, ImageOptions, ImageParams, ImageStyle, LoraPick, SystemInfo, api, fmtGB, loraFit,
  imageUrl, inputUrl, req, thumbUrl,
} from "../api";
import { IconCheck, IconDownload, IconImage, IconLock, IconPlus, IconRefresh, IconStar, IconStop, IconTrash, IconVideo, IconX } from "../components/icons";
import { TalkDialog } from "../components/Talk";
import { FigureDialog } from "../components/Figure";
import { Modal } from "../components/Modal";
import { Glyph, GlyphSvg } from "../components/glyphs";
import { PaintMask } from "../components/PaintMask";
import { canLetter, Lettering } from "../components/Lettering";
import { FirstTime } from "../tutorials";
import { ErrorNote } from "../components/CopyForClaude";
import { EditWithWords } from "../components/EditWithWords";

const STORE = "burrow.images.form.v1";
const load = <T,>(k: string, d: T): T => { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : d; } catch { return d; } };
const save = (k: string, v: unknown) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* private mode */ } };

const GENERIC_NEGATIVE = "lowres, blurry, bad anatomy, bad hands, extra fingers, extra limbs, deformed, jpeg artifacts, text, watermark";

/** A starting list for "Things to avoid": the style's own list when there is one, otherwise a general one. */
function suggestNegative(styleNegative?: string): string {
  return (styleNegative || GENERIC_NEGATIVE).trim();
}

const EMPTY: ImageParams = { model_id: "", prompt: "", negative: "", width: 1024, height: 1024, batch: 1, seed: -1,
  loras: [], steps: null, cfg: null, sampler: null, scheduler: null, clip_skip: null, guidance: null, shift: null,
  init_image: null, denoise: 0.6, style: "", character_ids: [], people: "", tamer: false };

export function ImagesPage({ sys, refreshSys, go }: {
  sys: SystemInfo | null; refreshSys: () => void; go: (page: string, id?: string) => void;
}) {
  const [realPic, setRealPic] = useState<Record<string, { pic_s?: number }>>({});
  useEffect(() => { req<Record<string, { pic_s?: number }>>("GET", "/api/speed/real").then(setRealPic).catch(() => {}); }, []);
  const [models, setModels] = useState<ImageModel[] | null>(null);
  const [opts, setOpts] = useState<ImageOptions | null>(null);
  const [p, setP] = useState<ImageParams>(() => {
    // v0.7.22: where-they-stand, the pose guide and "fix each person" left this page, so old saved choices are dropped,
    // and so are characters' trained looks ticked by hand (the character buttons add those)
    const saved = { ...EMPTY, ...load(STORE, {}) } as ImageParams;
    return { ...saved, layout: "", pose: null, pose_strength: undefined, fix_people: undefined };
  });
  const [jobs, setJobs] = useState<ImageJob[]>([]);
  const [err, setErr] = useState<{ msg: string; code?: string; details?: any } | null>(null);
  const [gallery, setGallery] = useState<GalleryImage[]>([]);
  const [favs, setFavs] = useState(false);
  const [filterChar, setFilterChar] = useState("");
  const [query, setQuery] = useState("");
  const [helperBusy, setHelperBusy] = useState(false);
  const [beforeHelper, setBeforeHelper] = useState<string | null>(null);
  const [open, setOpen] = useState<GalleryImage | null>(null);
  const [scene, setScene] = useState(false);
  const [recipesOpen, setRecipesOpen] = useState(false);
  // Select mode: pick many pictures, then delete / favorite / save / tag them together
  const [selecting, setSelecting] = useState(false);
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [anchor, setAnchor] = useState<number | null>(null);
  const [askDelete, setAskDelete] = useState(false);
  const [bulkBusy, setBulkBusy] = useState("");
  const [bulkErr, setBulkErr] = useState("");
  const [lastSeed, setLastSeed] = useState<number | null>(null);
  const [chars, setChars] = useState<Character[]>([]);
  useEffect(() => {
    api.characters().then((cs) => {
      setChars(cs);
      // a character deleted since this form was last used can't stay picked
      const have = new Set(cs.map((c) => c.id));
      setP((x) => ((x.character_ids || []).every((id) => have.has(id)) ? x
        : { ...x, character_ids: (x.character_ids || []).filter((id) => have.has(id)) }));
    }).catch(() => {});
  }, []);

  const reloadModels = useCallback(() => api.imageModels().then(setModels).catch(() => setModels([])), []);
  useEffect(() => { reloadModels(); api.imageOptions().then(setOpts).catch(() => {}); }, [reloadModels]);
  // Pictures that are a character's locked look: shown with a lock, and can't be picked or deleted until unlocked.
  const lockedFor = useMemo(() => {
    const m = new Map<string, string>();
    chars.forEach((c) => { if (c.portrait && c.look_recipe && Object.keys(c.look_recipe).length) m.set(c.portrait, c.name); });
    return m;
  }, [chars]);
  const reloadGallery = useCallback(() => api.gallery(favs, undefined, filterChar, query).then(setGallery).catch(() => {}), [favs, filterChar, query]);
  useEffect(() => { reloadGallery(); }, [reloadGallery]);
  useEffect(() => { setSel(new Set()); setAnchor(null); }, [favs, filterChar, query]);
  const stopSelecting = useCallback(() => { setSelecting(false); setSel(new Set()); setAnchor(null); setBulkErr(""); }, []);
  useEffect(() => {
    if (!selecting) return;
    const k = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement)?.closest?.("input, textarea, select, .modal")) return;
      if (e.key === "Escape") stopSelecting();
      if (e.key === "a" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); setSel(new Set(gallery.filter((g) => !lockedFor.has(g.id)).map((g) => g.id))); }
    };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [selecting, gallery, stopSelecting, lockedFor]);

  function clickThumb(e: React.MouseEvent, g: GalleryImage, i: number) {
    const multi = e.shiftKey || e.ctrlKey || e.metaKey;
    if (!selecting && !multi) { setOpen(g); return; }
    if (lockedFor.has(g.id)) return;
    if (!selecting) setSelecting(true);
    setSel((old) => {
      const next = new Set(old);
      if (e.shiftKey && anchor != null) {  // shift-click: everything between the last click and this one
        const [a, b] = anchor < i ? [anchor, i] : [i, anchor];
        gallery.slice(a, b + 1).forEach((x) => { if (!lockedFor.has(x.id)) next.add(x.id); });
      } else if (next.has(g.id)) next.delete(g.id);
      else next.add(g.id);
      return next;
    });
    setAnchor(i);
  }

  async function bulk(action: "delete" | "favorite" | "unfavorite" | "tag" | "untag", charId = "") {
    const ids = gallery.filter((g) => sel.has(g.id)).map((g) => g.id);
    if (!ids.length) return;
    setBulkBusy(action); setBulkErr("");
    try {
      await api.bulkImages(ids, action, charId);
      const hit = new Set(ids);
      setGallery((all) => all.flatMap((g) => {
        if (!hit.has(g.id)) return [g];
        if (action === "delete") return [];
        if (action === "favorite" || action === "unfavorite") {
          if (favs && action === "unfavorite") return [];
          return [{ ...g, favorite: action === "favorite" }];
        }
        const tagged = (g.params.tagged || []).filter((t: string) => t !== charId).concat(action === "tag" ? [charId] : []);
        const ng = { ...g, params: { ...g.params, tagged } };
        if (filterChar && filterChar === charId && action === "untag" && !(g.params.character_ids || []).includes(charId)) return [];
        return [ng];
      }));
      if (action === "delete") { setSel(new Set()); setAnchor(null); setAskDelete(false); }
    } catch (e: any) {
      setBulkErr(e.message || String(e));
    } finally { setBulkBusy(""); }
  }

  async function saveSelected() {
    const picked = gallery.filter((g) => sel.has(g.id));
    if (!picked.length) return;
    setBulkBusy("save"); setBulkErr("");
    try {
      const a = document.createElement("a");
      if (picked.length === 1) {
        a.href = imageUrl(picked[0].id); a.download = picked[0].file;
      } else {
        a.href = URL.createObjectURL(await api.zipImages(picked.map((g) => g.id)));
        a.download = "burrow-pictures.zip";
        setTimeout(() => URL.revokeObjectURL(a.href), 60_000);
      }
      document.body.appendChild(a); a.click(); a.remove();
    } catch (e: any) {
      setBulkErr(e.message || String(e));
    } finally { setBulkBusy(""); }
  }
  useEffect(() => { save(STORE, { ...p, init_image: null }); }, [p]);
  // the "Burrow adds words" switch (a setting, so chat pictures follow it too)
  const [addWords, setAddWords] = useState(true);
  useEffect(() => { api.settings().then((s) => setAddWords(s.add_words !== false)).catch(() => {}); }, []);
  const flipAddWords = (on: boolean) => { setAddWords(on); api.saveSettings({ add_words: on }).catch(() => setAddWords(!on)); };
  const [quick, setQuick] = useState(false);
  useEffect(() => { api.settings().then((s) => setQuick(!!s.quick_test)).catch(() => {}); }, []);
  const flipQuick = (on: boolean) => { setQuick(on); api.saveSettings({ quick_test: on }).catch(() => setQuick(!on)); };

  const mains = useMemo(() => (models || []).filter((m) => m.kind === "checkpoint" || m.kind === "diffusion_model"), [models]);
  const loras = useMemo(() => (models || []).filter((m) => m.kind === "lora"), [models]);
  const model = mains.find((m) => m.id === p.model_id);
  const fam = model && opts?.families[model.family];
  const style = p.style ? opts?.styles[p.style] : undefined;
  const styleFits = !!style && !!model && style.families.includes(model.family);
  const tagMode = !!style?.adult_only || model?.family === "sdxl" || model?.family === "sd15";

  // get the image engine ready (and the picked model into spare RAM) while you type, so the first picture starts sooner
  useEffect(() => {
    if (!p.model_id) return;
    const t = setTimeout(() => { api.prepareImages(p.model_id).catch(() => {}); }, 400);
    return () => clearTimeout(t);
  }, [p.model_id]);

  // pick a model, and use its recommended settings
  useEffect(() => {
    if (!mains.length) return;
    if (!model) choose(mains[0], false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mains.length]);
  const choose = (m: ImageModel, resetSize = true) => {
    const d = m.defaults;
    setP((x) => ({
      ...x, model_id: m.id, steps: null, cfg: null, sampler: null, scheduler: null, clip_skip: null, guidance: null,
      shift: null,
      ...(resetSize || !x.width ? { width: d?.width ?? 1024, height: d?.height ?? 1024 } : {}),
    }));
  };

  // poll jobs: fast while something is happening
  const active = jobs.some((j) => ["queued", "preparing", "running"].includes(j.state));
  const doneIds = useRef<Set<string>>(new Set());
  useEffect(() => {
    let alive = true;
    let last = "";
    const tick = async () => {
      if (document.hidden && !active) return;  // v0.37.1: no polling in a hidden tab with nothing running
      try {
        const js = await api.imageJobs();
        if (!alive) return;
        const key = JSON.stringify(js);
        if (key !== last) { last = key; setJobs(js); }  // nothing changed: don't redraw the whole page and gallery
        let fresh = false;
        for (const j of js) {
          if (j.state === "done" && !doneIds.current.has(j.id)) { doneIds.current.add(j.id); fresh = true; }
        }
        if (fresh) reloadGallery();
      } catch { /* ignore */ }
    };
    tick();
    const t = setInterval(tick, active ? 700 : 3000);
    return () => { alive = false; clearInterval(t); };
  }, [active, reloadGallery]);

  // v0.53.0 strength tester: one LoRA at four strengths, same seed, side by side
  const [test, setTest] = useState<{ lora_id: string; name: string; jobs: { id: string; strength: number }[] } | null>(null);
  const runTest = async (loraId: string) => {
    if (!p.model_id || !p.prompt.trim()) { setErr({ msg: "Describe the picture first, then test the strengths." }); return; }
    setErr(null);
    try {
      const r = await api.strengthTest({ ...p, loras: p.loras.map((l) => ({ ...l, enabled: l.id === loraId ? true : l.enabled })) }, loraId);
      setTest(r);
      refreshSys();
    } catch (e) { const a = e as ApiError; setErr({ msg: a.message, code: a.code, details: a.details }); }
  };
  const pickStrength = async (loraId: string, strength: number) => {
    setP((x) => ({ ...x, loras: x.loras.map((l) => (l.id === loraId ? { ...l, strength } : l)) }));
    const owner = chars.find((c) => c.trained?.lora_id === loraId);
    if (owner) { try { await api.setTrained(owner.id, { strength }); } catch { /* the pick above still counts */ } }
    setTest(null);
  };

  const generate = async (override?: Partial<ImageParams>) => {
    const body = { ...p, ...override };
    if (!body.model_id) return;
    if (!body.prompt.trim()) { setErr({ msg: "Describe the picture you want first." }); return; }
    setErr(null);
    try {
      const j = await api.startImage(body);
      setJobs((js) => [j, ...js]);
      refreshSys();
    } catch (e) {
      const a = e as ApiError;
      setErr({ msg: a.message, code: a.code, details: a.details });
    }
  };
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) generate(); };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  });

  useEffect(() => {
    const done = jobs.find((j) => j.state === "done" && j.images.length);
    if (done) setLastSeed(done.images[0].params?.seed ?? null);
  }, [jobs]);

  if (models && !mains.length) {
    return (
      <>
        <div className="topbar"><h1>Images</h1></div>
        <div className="page"><div className="empty"><div className="big"><GlyphSvg name="palette" /></div>
          <div style={{ color: "var(--text)", fontSize: 17 }}>No image models yet</div>
          <div>Get one from Civitai or Hugging Face. A good first pick: an SDXL or Illustrious model (about 7 GB).</div>
          <div className="row wrap" style={{ marginTop: 14, justifyContent: "center" }}>
            <button className="btn primary" onClick={async () => { try { await api.downloadCivitaiModel(1277670); go("models", "images"); } catch (e) { setErr({ msg: (e as Error).message }); } }}>
              <IconDownload /> Get JANKU v7 for anime (6.5 GB)</button>
            <button className="btn" onClick={() => go("models", "get-image")}>Browse image models</button></div>
          {err && <ErrorNote style={{ marginTop: 14 }}>{err.msg}</ErrorNote>}
        </div></div>
      </>
    );
  }

  const missing = model?.missing_helpers?.length ? model : null;
  const recommended = styleFits ? { ...model!.defaults!, ...style!.settings } : model?.defaults;
  const presets = (styleFits && style!.presets) || model?.presets || fam?.presets || [];
  const lookChars = chars.filter((c) => (c.look || "").trim());
  const pickStyle = (key: string) => {
    const st = key ? opts?.styles[key] : undefined;
    setP((x) => ({ ...x, style: key, steps: null, cfg: null, sampler: null, scheduler: null, clip_skip: null,
      ...(st?.presets?.[0] ? { width: st.presets[0].width, height: st.presets[0].height } : {}) }));
    if (st) {
      const fitting = mains.find((m) => st.families.includes(m.family) && /janku/i.test(m.name))
        || mains.find((m) => st.families.includes(m.family) && /illustrious|noob|pony/i.test(m.meta.base_model || ""))
        || mains.find((m) => st.families.includes(m.family));
      if (fitting && !st.families.includes(model?.family || "")) setP((x) => ({ ...x, model_id: fitting.id }));
    }
  };
  const helpWrite = async () => {
    setHelperBusy(true); setErr(null);
    try {
      const r = await api.promptHelper(p.prompt, p.model_id, p.style || null, p.people || "", p.character_ids || []);
      setBeforeHelper(p.prompt);
      setP((x) => ({ ...x, prompt: r.prompt }));
    } catch (e) { setErr({ msg: (e as Error).message }); } finally { setHelperBusy(false); refreshSys(); }
  };
  const addTags = (tags: string) => setP((x) => ({ ...x, prompt: x.prompt.includes(tags) ? x.prompt : (x.prompt.trim() ? x.prompt.replace(/[,\s]*$/, ", ") : "") + tags }));
  // Two or more people need room side by side: switch a tall or square picture to the Wide size
  const widen = (next: typeof p): typeof p => {
    const m = (next.people || "").match(/\d+/g);
    const count = Math.max((next.character_ids || []).length, m ? m.reduce((a, n) => a + Number(n), 0) : 0);
    if (count < 2 || next.width > next.height) return next;
    const wide = presets.find((s) => /wide/i.test(s.label || "")) || presets.find((s) => s.width > s.height);
    return wide ? { ...next, width: wide.width, height: wide.height } : next;
  };
  // in the order they were picked: that's left to right in the picture
  const picked = (p.character_ids || []).map((id) => lookChars.find((c) => c.id === id)).filter((c): c is Character => !!c);
  // a character's trained look: with several people it's used only on its own character (and left out if they aren't in it)
  const loraNote = (id: string): string => {
    const owner = chars.find((c) => c.trained?.lora_id === id);
    if (!owner || picked.length < 2) return "";
    return picked.some((c) => c.id === owner.id)
      ? `Used only on ${owner.name}'s part of the picture. Picking ${owner.name} adds it by itself, so ticking it here isn't needed.`
      : `Left out: ${owner.name} isn't in this picture, and their trained look would pull everyone towards them.`;
  };
  const chatMb = sys?.llm.state === "ready" ? sys.llm.est_mb : 0;
  const total = sys?.gpu.available ? (sys.gpu.total_mb || 0) - (sys.safety_mb || 0) : 0;
  const willSwap = model?.need_mb && chatMb && total && model.need_mb > total - chatMb - Math.max((sys?.gpu.used_mb || 0) - chatMb - (sys?.image.vram_mb || 0), 0);

  return (
    <>
      <div className="topbar">
        <h1>Images</h1>
        <button className="btn small" onClick={() => setScene(true)} title="Draw your characters somewhere new, keeping their faces from their portraits">
          <GlyphSvg name="users" /> Characters in a new scene</button>
        <button className="btn small ghost" onClick={() => setRecipesOpen(true)} title="Run a ComfyUI workflow file as a simple form">Workflows</button>
        {sys?.image.state === "ready" && !sys.image.busy &&
          <button className="btn small ghost" onClick={() => api.stopImageEngine().then(refreshSys)} title="Free your GPU">
            Unload image model</button>}
      </div>
      <div className="img-layout">
        <div className="img-controls">
          <label className="field"><span>Image model</span>
            <div className="row">
              <select value={p.model_id} onChange={(e) => { const m = mains.find((x) => x.id === e.target.value); if (m) choose(m); }} style={{ width: "100%" }}>
                {mains.map((m) => <option key={m.id} value={m.id}>{m.name} ({m.family_label}){realPic[m.id]?.pic_s ? ` · about ${realPic[m.id].pic_s} s a picture` : ""}</option>)}
              </select>
              <button className="icon-btn" title="Get more models" onClick={() => go("models", "get-image")}><IconPlus /></button>
            </div>
          </label>
          {model && (
            <div className="hint" style={{ marginTop: -8, marginBottom: 12 }}>
              {model.family_label}{model.meta.base_model ? ` · ${model.meta.base_model}` : ""}{model.need_mb ? ` · needs about ${fmtGB(model.need_mb)} VRAM` : ""}
              {willSwap ? " · your chat model will rest while it draws" : ""}
            </div>
          )}
          {model && !model.supported && <div className="notice warn" style={{ marginBottom: 12 }}>Burrow couldn't tell what kind of model this is. Set its type in Models → My image models.</div>}
          {missing && <HelpersNotice model={missing} onStarted={() => go("models", "images")} />}

          {opts && Object.keys(opts.styles).length > 0 && (
            <div className="field"><span className="lbl">Style</span>
              <div className="row wrap" style={{ gap: 6 }}>
                <button className={"btn small" + (!p.style ? " primary" : "")} onClick={() => pickStyle("")}
                  title="Settings from the model itself">Standard</button>
                {Object.entries(opts.styles).map(([k, st]) => (
                  <button key={k} className={"btn small" + (p.style === k ? " primary" : "")} onClick={() => pickStyle(k)} title={st.about}>{st.label}</button>
                ))}
              </div>
              {style && !styleFits && <StyleModelNotice style={style} onStarted={() => go("models", "images")} />}
            </div>
          )}
          <div className="panel-sec">Describe it</div>
          {style?.people?.length ? (
            <div className="field"><span className="lbl">Who's in it</span>
              <div className="row wrap" style={{ gap: 6 }}>
                {style.people.map((w) => <button key={w} className={"btn small" + (p.people === w ? " primary" : "")}
                  onClick={() => setP(widen({ ...p, people: p.people === w ? "" : w }))}>{w}</button>)}
              </div></div>
          ) : null}
          <div className="field"><span className="lbl" title="Their saved look is added word for word">Characters</span>
            {lookChars.length === 0
              ? <div className="hint">Characters with an "Appearance for pictures" line show up here (<a href="#/characters">Characters</a>).</div>
              : <div className="row wrap" style={{ gap: 6 }}>
                {lookChars.map((c) => {
                  const on = (p.character_ids || []).includes(c.id);
                  return <button key={c.id} className={"btn small" + (on ? " primary" : "")} title={c.look}
                    onClick={() => setP(widen({ ...p, character_ids: on ? (p.character_ids || []).filter((x) => x !== c.id)
                      : [...(p.character_ids || []), c.id].slice(-3) }))}><Glyph v={c.avatar} label={c.name} /> {c.name}</button>;
                })}
              </div>}
            {picked.map((c) => {
              // v0.51: a trained look only really works on a model from its own family tree
              const lo = c.trained?.lora_id && !c.trained?.off ? loras.find((l) => l.id === c.trained!.lora_id) : undefined;
              const f = lo ? loraFit(lo, model) : "unknown";
              if (!lo || (f !== "weak" && f !== "no")) return null;
              const home = mains.find((m) => m.id === lo.base_id) || mains.find((m) => loraFit(lo, m) === "good");
              return <div key={"fit" + c.id} className="hint" style={{ color: "var(--warn)", marginTop: 6 }}>
                {c.name}'s trained look was made for {lo.tree_label || lo.family_label} models, so {f === "no" ? "it can't be used" : "it only works weakly"} with {model?.name}.
                {home ? <> <button className="btn small" onClick={() => choose(home, false)}>Use {home.name}</button></> : " Get a model from that family for the full effect."}
              </div>;
            })}
            {picked.filter((c) => c.wardrobe?.outfits?.length || c.wardrobe?.expressions?.length).map((c) => (
              <div key={c.id} className="row wrap" style={{ gap: 6, marginTop: 6 }}>
                <span className="hint">{c.name}:</span>
                {(c.wardrobe?.outfits || []).map((o) => <button key={"o" + o.name} className="chip" title={o.tags} onClick={() => addTags(o.tags)}><GlyphSvg name="shirt" /> {o.name}</button>)}
                {(c.wardrobe?.expressions || []).map((o) => <button key={"e" + o.name} className="chip" title={o.tags} onClick={() => addTags(o.tags)}><GlyphSvg name="smile" /> {o.name}</button>)}
              </div>
            ))}
          </div>

          <div className="field"><span className="lbl">Describe the picture</span>
            <TagBox rows={4} value={p.prompt} onChange={(v) => setP({ ...p, prompt: v })} on={tagMode}
              placeholder={style?.example || "A cozy fox reading in a candle-lit library, detailed, warm light"} />
            {tagMode && <KnownNote text={p.prompt} />}
            <div className="row wrap" style={{ marginTop: 8, gap: 6 }}>
              <button className="btn small" disabled={helperBusy || p.prompt.trim().length < 2} onClick={helpWrite}
                title="Write what you want in plain words, then press this: the helper model (or the chat model) turns it into a prompt this image model understands">
                {helperBusy ? <><span className="spinner" /> Writing…</> : <><GlyphSvg name="sparkles" /> Turn into a prompt</>}</button>
              {beforeHelper !== null && <button className="btn small ghost" onClick={() => { setP({ ...p, prompt: beforeHelper }); setBeforeHelper(null); }}>Undo</button>}
            </div>
            {(helperBusy || sys?.chat_swapped_out) && sys?.llm.state !== "ready" &&
              <div className="hint" style={{ marginTop: 6 }}>{sys?.helper_picked
                ? (helperBusy ? "Your small helper model is writing it on the processor, so nothing gets swapped." : "Your small helper model writes it on the processor, so the image model stays loaded.")
                : helperBusy
                ? "Waking up your chat model to write it. The image model comes back by itself when you make the picture."
                : "Your chat model writes the prompt, so it loads first (a short wait). Pick a helper model in Settings → Chat → Model teamwork to skip that."}</div>}
          </div>
          <label className="toggle" style={{ marginBottom: 4 }}>
            <input type="checkbox" checked={addWords} onChange={(e) => flipAddWords(e.target.checked)} />
            Let Burrow add its own words</label>
          <div className="hint" style={{ marginBottom: 12 }}>{addWords
            ? "On: Burrow adds quality words in front, who's in it (\"1girl, 1boy\") and automatic things to avoid."
            : "Off: only your words and your characters' looks are used (plus the adults-only safety words, always)."}</div>
          <label className="toggle" style={{ marginBottom: 4 }}>
            <input type="checkbox" checked={quick} onChange={(e) => flipQuick(e.target.checked)} />
            Quick test (skip the touch-ups)</label>
          <div className="hint" style={{ marginBottom: 12 }}>{quick
            ? "On: one drawing only, with no redrawing of each person and no face touch-up. Much faster, so faces and trained looks are rougher. Good for checking the pose and the people count. Chat pictures use it too."
            : "Off: the full picture. With two or three people Burrow draws 4 scenes, keeps the best, redraws each person in their own look and touches up the faces."}</div>
          {(!fam || fam.negative || model?.negative) && (
            <label className="field"><span>Things to avoid (optional)</span>
              <textarea rows={2} value={p.negative} onChange={(e) => setP({ ...p, negative: e.target.value })}
                placeholder="Empty means nothing extra is avoided. Press Suggest for a good starting list." />
              <div className="row wrap" style={{ gap: 6, marginTop: 4 }}>
                <button type="button" className="btn small" onClick={() => setP({ ...p, negative: suggestNegative(style?.negative) })}
                  title="Fill in a list of things this kind of model usually gets wrong. Edit or clear it as you like.">
                  <GlyphSvg name="sparkles" /> Suggest</button>
                {p.negative && <button type="button" className="btn small ghost" onClick={() => setP({ ...p, negative: "" })}>Clear</button>}
                {style?.tamer_tag && <label className="toggle hint" style={{ marginLeft: "auto" }}>
                  <input type="checkbox" checked={!!p.tamer} onChange={(e) => setP({ ...p, tamer: e.target.checked })} /> Keep it tamer</label>}
              </div>
              {style?.adult_only && <span className="hint" style={{ display: "block", marginTop: 6 }}>Always avoided in this style: child, loli, shota, underage.</span>}
              {(model?.family === "sdxl" || model?.family === "sd15") && addWords &&
                <span className="hint" style={{ display: "block", marginTop: 6 }}>Burrow also adds words to avoid based on who's in it{autoNegative(picked, p.people || "") ? `, here: ${autoNegative(picked, p.people || "")}` : ""}.
                  (Settings → Pictures in chat)</span>}
            </label>
          )}

          {p.init_image && <StartPicture name={p.init_image} denoise={p.denoise ?? 0.6}
            onChange={(init_image, denoise) => setP({ ...p, init_image, denoise })} />}

          <div className="panel-sec">Size</div>
          <div className="field">
            <div className="row wrap" style={{ gap: 6 }}>
              {presets.map((s) => (
                <button key={s.label} className={"btn small" + (p.width === s.width && p.height === s.height ? " primary" : "")}
                  onClick={() => setP({ ...p, width: s.width, height: s.height })} title={`${s.width}×${s.height}`}>{s.label}</button>
              ))}
            </div></div>
          <div className="field row" style={{ gap: 6 }}><span className="lbl" style={{ margin: "0 6px 0 0" }}>How many</span>
            {[1, 2, 3, 4].map((n) => <button key={n} className={"btn small" + (p.batch === n ? " primary" : "")} onClick={() => setP({ ...p, batch: n })}>{n}</button>)}
            <span className="hint" style={{ marginLeft: "auto" }}>{p.width}×{p.height}</span>
          </div>

          <details className="advanced">
            <summary>Advanced</summary>
            <div className="adv-grid">
              <label><span>Steps</span><input type="number" min={1} max={150} value={p.steps ?? recommended?.steps ?? 20}
                onChange={(e) => setP({ ...p, steps: +e.target.value || null })} /></label>
              <label title="How strictly it follows your description"><span>Guidance (CFG)</span>
                <input type="number" min={0} max={30} step={0.5} value={p.cfg ?? recommended?.cfg ?? 6}
                  onChange={(e) => setP({ ...p, cfg: e.target.value === "" ? null : +e.target.value })} /></label>
              <label><span>Sampler</span><select value={p.sampler ?? recommended?.sampler ?? "euler"} onChange={(e) => setP({ ...p, sampler: e.target.value })}>
                {(opts?.samplers || []).map((s) => <option key={s}>{s}</option>)}</select></label>
              <label><span>Scheduler</span><select value={p.scheduler ?? recommended?.scheduler ?? "normal"} onChange={(e) => setP({ ...p, scheduler: e.target.value })}>
                {(opts?.schedulers || []).map((s) => <option key={s}>{s}</option>)}</select></label>
              <label><span>Width</span><input type="number" step={64} min={256} max={2048} value={p.width} onChange={(e) => setP({ ...p, width: +e.target.value })} /></label>
              <label><span>Height</span><input type="number" step={64} min={256} max={2048} value={p.height} onChange={(e) => setP({ ...p, height: +e.target.value })} /></label>
              <label title="-1 means a new random picture every time"><span>Seed</span>
                <input type="number" min={-1} value={p.seed} onChange={(e) => setP({ ...p, seed: Math.max(-1, Math.floor(+e.target.value)) })} /></label>
              <div className="row" style={{ alignItems: "flex-end", gap: 6 }}>
                <button className="btn small" onClick={() => setP({ ...p, seed: -1 })}>Random</button>
                {lastSeed != null && <button className="btn small" onClick={() => setP({ ...p, seed: lastSeed })} title="Keep the same picture and tweak it">Last</button>}
              </div>
              {(model?.family === "sd15" || model?.family === "sdxl") &&
                <label title="Pony and Illustrious models like 2"><span>CLIP skip</span>
                  <input type="number" min={1} max={12} value={p.clip_skip ?? recommended?.clip_skip ?? 1} onChange={(e) => setP({ ...p, clip_skip: +e.target.value })} /></label>}
              {model?.family === "flux" && model.meta.variant !== "schnell" &&
                <label><span>Flux guidance</span><input type="number" step={0.1} min={0} max={30} value={p.guidance ?? recommended?.guidance ?? 3.5} onChange={(e) => setP({ ...p, guidance: +e.target.value })} /></label>}
              {model?.family === "zimage" &&
                <label><span>Shift</span><input type="number" step={0.1} min={0} max={20} value={p.shift ?? recommended?.shift ?? 3} onChange={(e) => setP({ ...p, shift: +e.target.value })} /></label>}
            </div>
            <div className="hint" style={{ margin: "8px 0 4px" }}>Add-ons (LoRAs): only for extra styles or effects. Your characters'
              trained looks are added by the character buttons, so you never need to pick them here.</div>
            <LoraStack loras={loras} picks={p.loras} model={model} onTest={runTest} onChange={(l) => setP({ ...p, loras: l })} noteFor={loraNote}
              onWord={(w) => setP({ ...p, prompt: p.prompt.includes(w) ? p.prompt : (p.prompt ? p.prompt.replace(/[,\s]*$/, ", ") : "") + w })}
              onGet={() => go("models", "get-image")} />
            {!p.init_image && <StartPicture name={null} denoise={p.denoise ?? 0.6}
              onChange={(init_image, denoise) => setP({ ...p, init_image, denoise })} />}
            {style && addWords && <div className="hint" style={{ margin: "4px 0 8px" }}>Quality tags this style adds in front: {style.prefix}</div>}
            <button className="btn small ghost" onClick={() => model && choose(model)}><IconRefresh /> Back to recommended settings</button>
          </details>

          {err && <ErrorNotice err={err} sys={sys} onRetry={() => generate()} onHelpers={() => go("models", "images")} refreshSys={refreshSys} />}
          <button className="btn primary big" disabled={!model || !!missing} onClick={() => generate()}>
            <IconImage /> {active ? "Add to queue" : "Make picture"}{p.batch > 1 ? "s" : ""}</button>
          <div className="hint" style={{ textAlign: "center" }}>Ctrl + Enter also works</div>
        </div>

        <div className="img-results">
          <FirstTime id="images" />
          {test && <div className="card" style={{ marginBottom: 12 }}>
            <div className="row"><b className="grow">Strength test: {test.name}</b>
              <button className="icon-btn" title="Close" onClick={() => setTest(null)}><IconX /></button></div>
            <div className="hint">Same picture, four strengths. Tap the one that looks best{chars.some((c) => c.trained?.lora_id === test.lora_id) ? " (it's saved for that character's pictures too)" : ""}.</div>
            <div className="row wrap" style={{ gap: 8, marginTop: 8 }}>
              {test.jobs.map((t) => {
                const j = jobs.find((x) => x.id === t.id);
                const img = j?.images?.[0];
                return <div key={t.id} style={{ width: 150 }}>
                  {img ? <img src={thumbUrl(img.id)} alt="" style={{ width: "100%", borderRadius: 8 }} />
                    : <div className="job-preview empty-prev" style={{ width: "100%", height: 150 }}>{j?.state === "error" ? "!" : <span className="spinner" />}</div>}
                  <button className="btn small" style={{ width: "100%", marginTop: 4 }} disabled={!img} onClick={() => pickStrength(test.lora_id, t.strength)}>Use {t.strength.toFixed(2)}</button>
                </div>;
              })}
            </div>
          </div>}
          {queueSummary(jobs)}
          {jobs.filter((j) => j.state !== "done").map((j) => (
            <JobCard key={j.id} job={j} sys={sys} refreshSys={refreshSys} onRetry={() => generate(j.params)}
              onClear={() => api.clearImageJob(j.id).then(() => setJobs((js) => js.filter((x) => x.id !== j.id)))} />
          ))}
          <div className="row" style={{ marginBottom: 12 }}>
            <h2 className="grow" style={{ margin: 0 }}>Your pictures</h2>
            {gallery.length > 0 && !selecting &&
              <button className="btn small" onClick={() => setSelecting(true)} title="Pick several pictures to delete, favorite, save or tag together (tip: Shift-click picks a range)">
                <IconCheck /> Select</button>}
            <div className="tabs" style={{ margin: 0, border: 0 }}>
              <button className={!favs ? "on" : ""} onClick={() => setFavs(false)}>All</button>
              <button className={favs ? "on" : ""} onClick={() => setFavs(true)}><IconStar className="ico filled" /> Favorites</button>
            </div>
          </div>
          {selecting && <SelectBar count={sel.size} total={gallery.length} busy={bulkBusy} chars={chars}
            onAll={() => setSel(new Set(gallery.filter((g) => !lockedFor.has(g.id)).map((g) => g.id)))} onNone={() => { setSel(new Set()); setAnchor(null); }}
            onFav={(on) => bulk(on ? "favorite" : "unfavorite")} onSave={saveSelected}
            onTag={(cid, on) => bulk(on ? "tag" : "untag", cid)} onDelete={() => setAskDelete(true)} onDone={stopSelecting} />}
          {bulkErr && <ErrorNote>{bulkErr}</ErrorNote>}
          <div className="row wrap" style={{ gap: 8, marginBottom: 12 }}>
            <select value={filterChar} onChange={(e) => setFilterChar(e.target.value)} title="Only pictures with this character">
              <option value="">Everyone</option>
              {chars.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
            <input type="text" className="grow" placeholder="Search pictures by words in their prompt" value={query}
              onChange={(e) => setQuery(e.target.value)} />
          </div>
          {gallery.length === 0
            ? <div className="empty" style={{ padding: 40 }}>{filterChar || query ? "No pictures match." : favs ? "No favorites yet. Open a picture you love and press Favorite." : "Pictures you make show up here."}</div>
            : <div className={"gallery" + (selecting ? " selecting" : "")}>
              {gallery.map((g, i) => (
                <button key={g.id} className={"thumb" + (sel.has(g.id) ? " picked" : "") + (lockedFor.has(g.id) ? " locked" : "")} onClick={(e) => clickThumb(e, g, i)}
                  title={lockedFor.has(g.id) ? `${lockedFor.get(g.id)}'s locked look. It can't be picked or deleted. To free it, open Characters, open ${lockedFor.get(g.id)} and press Unlock.`
                    : selecting ? "Click to pick, Shift-click to pick a range" : g.prompt} aria-pressed={selecting ? sel.has(g.id) : undefined}>
                  <img src={thumbUrl(g.id)} alt={g.prompt} loading="lazy" decoding="async" style={{ aspectRatio: `${g.width} / ${g.height}` }} />
                  {g.favorite && <span className="fav"><IconStar className="ico filled" /></span>}
                  {lockedFor.has(g.id) && <span className="lock-tag"><IconLock className="ico" /> {lockedFor.get(g.id)}</span>}
                  {selecting && !lockedFor.has(g.id) && <span className="pick-box">{sel.has(g.id) && <IconCheck />}</span>}
                </button>
              ))}
            </div>}
          {gallery.length >= 120 && <div style={{ textAlign: "center", marginTop: 14 }}>
            <button className="btn small" onClick={() => api.gallery(favs, gallery[gallery.length - 1].created_at, filterChar, query)
              .then((more) => setGallery((g) => [...g, ...more]))}>Show older</button></div>}
        </div>
      </div>
      {askDelete && (() => {
        const n = gallery.filter((g) => sel.has(g.id)).length;
        const faces = chars.filter((c) => c.portrait && sel.has(c.portrait)).map((c) => c.name);
        return (
          <Modal title={`Delete ${n} picture${n === 1 ? "" : "s"}?`} onClose={() => setAskDelete(false)}>
            <div className="stack">
              <p style={{ margin: 0 }}>They're removed from your PC for good. This can't be undone.</p>
              <p className="hint" style={{ margin: 0 }}>If any of them are in a chat, that chat shows "This picture was deleted" with a Redo button.</p>
              {faces.length > 0 && <p className="hint" style={{ margin: 0 }}>Used as the face of: {faces.join(", ")}. They'll go back to their plain avatar.</p>}
              <div className="row" style={{ gap: 8, justifyContent: "flex-end" }}>
                <button className="btn" onClick={() => setAskDelete(false)}>Keep them</button>
                <button className="btn danger" disabled={!!bulkBusy} onClick={() => bulk("delete")}>
                  {bulkBusy === "delete" ? <><span className="spinner" /> Deleting…</> : <><IconTrash /> Delete {n}</>}</button>
              </div>
            </div>
          </Modal>
        );
      })()}
      {recipesOpen && <Modal title="Workflows" onClose={() => { setRecipesOpen(false); reloadGallery(); }} wide><RecipesCard /></Modal>}
      {scene && <EditWithWords onClose={() => setScene(false)} onDone={(g) => { setScene(false); reloadGallery(); setOpen(g); }} />}
      {open && <Lightbox img={open} lockedFor={lockedFor.get(open.id) || ""} onClose={() => setOpen(null)}
        onJob={(j) => { setJobs((js) => [j, ...js]); refreshSys(); setOpen(null); }}
        onLettered={(g) => { setOpen(g); reloadGallery(); }}
        onChange={(g) => { setOpen(g); setGallery((all) => all.map((x) => x.id === g.id ? g : x)); }}
        onDelete={() => { api.deleteImage(open.id).then(() => { setOpen(null); reloadGallery(); }); }}
        onReuse={() => {
          const q = open.params;
          setP((x) => ({
            ...x, model_id: mains.some((m) => m.id === q.model_id) ? q.model_id : x.model_id,
            prompt: q.user_prompt ?? q.prompt ?? open.prompt, negative: q.user_negative ?? q.negative ?? "",
            style: q.style ?? "", character_ids: q.character_ids ?? [], people: q.people ?? "", tamer: !!q.tamer, width: q.width ?? open.width, height: q.height ?? open.height, seed: q.seed ?? -1,
            steps: q.steps ?? null, cfg: q.cfg ?? null, sampler: q.sampler ?? null, scheduler: q.scheduler ?? null,
            clip_skip: q.clip_skip ?? null, guidance: q.guidance ?? null, shift: q.shift ?? null,
            loras: (q.loras || []).filter((l: any) => loras.some((m) => m.id === l.id))
              .map((l: any) => ({ id: l.id, strength: l.strength, enabled: true })),
          }));
          setOpen(null);
        }}
        onStart={async () => { const r = await api.galleryAsStart(open.id); setP((x) => ({ ...x, init_image: r.name })); setOpen(null); }} />}
    </>
  );
}

function SelectBar({ count, total, busy, chars, onAll, onNone, onFav, onSave, onTag, onDelete, onDone }: {
  count: number; total: number; busy: string; chars: Character[]; onAll: () => void; onNone: () => void;
  onFav: (on: boolean) => void; onSave: () => void; onTag: (cid: string, on: boolean) => void; onDelete: () => void; onDone: () => void;
}) {
  const [tag, setTag] = useState("");
  const none = count === 0 || !!busy;
  return (
    <div className="select-bar">
      <b>{count} picked</b>
      {count < total ? <button className="linkish" onClick={onAll}>Select all {total}</button>
        : <button className="linkish" onClick={onNone}>Clear</button>}
      <span className="sep" />
      <button className="btn small" disabled={none} onClick={() => onFav(true)}><IconStar className="ico filled" /> Favorite</button>
      <button className="btn small" disabled={none} onClick={() => onFav(false)}><IconStar className="ico" /> Unfavorite</button>
      <button className="btn small" disabled={none} onClick={onSave} title={count > 1 ? "Saves one .zip file with all of them" : "Save to PC"}>
        {busy === "save" ? <span className="spinner" /> : <IconDownload />} Save to PC</button>
      {chars.length > 0 && <>
        <select value={tag} onChange={(e) => setTag(e.target.value)} disabled={!!busy} title="Tag pictures to a character, so the character filter finds them">
          <option value="">Tag to character…</option>
          {chars.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select>
        <button className="btn small" disabled={none || !tag} onClick={() => onTag(tag, true)}>Tag</button>
        <button className="btn small" disabled={none || !tag} onClick={() => onTag(tag, false)} title="Removes tags you added by hand. Pictures drawn with the character stay linked to them.">Untag</button>
      </>}
      <span className="grow" />
      <button className="btn small danger" disabled={none} onClick={onDelete}><IconTrash /> Delete</button>
      <button className="btn small" onClick={onDone}>Done</button>
    </div>
  );
}

function StyleModelNotice({ style, onStarted }: { style: ImageStyle; onStarted: () => void }) {
  const [busy, setBusy] = useState(false);
  const [e, setE] = useState("");
  const rec = style.recommended;
  return (
    <div className="notice warn" style={{ marginTop: 8 }}>
      This style needs an {style.families.map((f) => f.toUpperCase()).join(" / ")} model (Illustrious, NoobAI or Pony work best).
      {rec && <div className="row" style={{ marginTop: 8 }}>
        <button className="btn small primary" disabled={busy} onClick={async () => {
          setBusy(true); setE("");
          try { await api.downloadCivitaiModel(rec.civitai_model); onStarted(); } catch (x) { setE((x as Error).message); setBusy(false); }
        }}><IconDownload /> Get {rec.name} ({rec.size_gb} GB)</button></div>}
      {e && <div style={{ marginTop: 6 }}>{e}</div>}
    </div>
  );
}

function HelpersNotice({ model, onStarted }: { model: ImageModel; onStarted: () => void }) {
  const [busy, setBusy] = useState(false);
  const [e, setE] = useState("");
  return (
    <div className="notice warn" style={{ marginBottom: 12 }}>
      {model.name} needs some helper files first: {model.helper_labels?.join(", ")}. They're downloaded once and shared by
      every model of this type.
      <div className="row" style={{ marginTop: 8 }}>
        <button className="btn small primary" disabled={busy} onClick={async () => {
          setBusy(true); setE("");
          try { await api.downloadHelpers(model.missing_helpers || []); onStarted(); } catch (x) { setE((x as Error).message); setBusy(false); }
        }}><IconDownload /> Download helper files</button>
      </div>
      {e && <div style={{ marginTop: 6 }}>{e}</div>}
    </div>
  );
}

function LoraStack({ loras, picks, model, onChange, onWord, onGet, noteFor, onTest }: {
  loras: ImageModel[]; picks: LoraPick[]; model?: ImageModel | null; onChange: (l: LoraPick[]) => void; onTest?: (id: string) => void;
  onWord: (w: string) => void; onGet: () => void; noteFor?: (id: string) => string;
}) {
  const shown = picks.filter((x) => loras.some((l) => l.id === x.id));
  const free = loras.filter((l) => !shown.some((x) => x.id === l.id));
  const set = (i: number, patch: Partial<LoraPick>) => onChange(shown.map((x, j) => (j === i ? { ...x, ...patch } : x)));
  return (
    <div className="field"><span className="lbl" title="Add a character or a drawing style">LoRAs</span>
      {shown.map((pick, i) => {
        const l = loras.find((m) => m.id === pick.id)!;
        const fit = loraFit(l, model);
        return (
          <div key={pick.id} className={"lora" + (pick.enabled ? "" : " off")}>
            <div className="row">
              <input type="checkbox" checked={pick.enabled} onChange={(e) => set(i, { enabled: e.target.checked })} title="Turn on or off" />
              <span className="grow title" title={l.name}>{l.name}</span>
              <span className="hint">{pick.strength.toFixed(2)}</span>
              {onTest && fit !== "no" && <button className="btn small ghost" title="Draw the same picture at 4 strengths, side by side" onClick={() => onTest(pick.id)}>Test</button>}
              <button className="icon-btn" title="Remove" onClick={() => onChange(shown.filter((_, j) => j !== i))}><IconX /></button>
            </div>
            <input type="range" min={-1} max={2} step={0.05} value={pick.strength} onChange={(e) => set(i, { strength: +e.target.value })} style={{ width: "100%" }} />
            {fit === "no" && <div className="hint" style={{ color: "var(--warn)" }}>Made for {l.tree_label || l.family_label} models, so it can't be used with this one. Burrow will leave it out.</div>}
            {fit === "weak" && <div className="hint" style={{ color: "var(--warn)" }}>Made for {l.tree_label} models and this one is {model?.tree_label}, so it only works weakly here. Pick a {l.tree_label} model for the full effect.</div>}
            {fit === "exact" && <div className="hint">Made on this model: best fit.</div>}
            {pick.enabled && noteFor?.(pick.id) && <div className="hint">{noteFor(pick.id)}</div>}
            {!!l.meta.trained_words?.length && <div className="row wrap" style={{ gap: 4 }}>
              {l.meta.trained_words.slice(0, 6).map((w) => <button key={w} className="chip" onClick={() => onWord(w)} title="Add to the description">+ {w}</button>)}
            </div>}
          </div>
        );
      })}
      {loras.length === 0
        ? <button className="btn small" onClick={onGet}><IconPlus /> Get LoRAs</button>
        : free.length > 0 && (
          <select value="" onChange={(e) => e.target.value && onChange([...shown, { id: e.target.value, strength: loras.find((l) => l.id === e.target.value)?.meta.suggested_strength || 0.8, enabled: true }])}>
            <option value="">+ Add a LoRA…</option>
            {free.map((l) => { const f = loraFit(l, model); return <option key={l.id} value={l.id}>{l.name}{f === "no" ? " (won't work with this model)" : f === "weak" ? " (other family: weak)" : ""}</option>; })}
          </select>
        )}
    </div>
  );
}

/** A preview of the words Burrow adds to "Things to avoid" (mirrors backend images.auto_negative; the real list
 * is worked out when the picture is made and saved with it). */
function autoNegative(picked: Character[], people: string): string {
  let genders: string[] = picked.map((c) => (/\b(girl|woman|female|futanari)\b/i.test(c.look || "") ? "girl"
    : /\b(boy|man|male)\b/i.test(c.look || "") ? "boy" : ""));
  if (!picked.length) {
    genders = [];
    for (const m of people.matchAll(/(\d)\s*(girl|boy)s?/gi)) for (let i = 0; i < +m[1]; i++) genders.push(m[2].toLowerCase());
  }
  if (!genders.length) return "";
  const out: string[] = genders.length >= 2 ? ["solo", "fused bodies", "merged bodies", "extra limbs", "out of frame", "head out of frame", "pov", "cropped"] : [];
  const girls = genders.filter((g) => g === "girl").length, boys = genders.filter((g) => g === "boy").length;
  if (girls < 2) out.push("multiple girls");
  if (boys < 2) out.push("multiple boys");
  if (!boys && !genders.includes("")) out.push("1boy", "male focus", "faceless male", "muscular male");
  return out.join(", ");
}


function StartPicture({ name, denoise, onChange }: { name: string | null; denoise: number; onChange: (n: string | null, d: number) => void }) {
  const [err, setErr] = useState("");
  const [drag, setDrag] = useState(false);
  const file = useRef<HTMLInputElement>(null);
  const take = (f?: File) => {
    if (!f) return;
    setErr("");
    const r = new FileReader();
    r.onload = async () => {
      try { onChange((await api.uploadStart(String(r.result))).name, denoise); } catch (e) { setErr((e as Error).message); }
    };
    r.readAsDataURL(f);
  };
  return (
    <div className="field"><span className="lbl">Start from a picture (optional)</span>
      {name ? (
        <div className="row" style={{ alignItems: "flex-start" }}>
          <img src={inputUrl(name)} alt="" className="start-thumb" />
          <div className="grow">
            <div className="hint">How much to change it: {Math.round(denoise * 100)}%</div>
            <input type="range" min={0.05} max={1} step={0.05} value={denoise} onChange={(e) => onChange(name, +e.target.value)} style={{ width: "100%" }} />
            <div className="hint">Low keeps it close to the original, high only borrows the layout.</div>
            <button className="btn small ghost" onClick={() => onChange(null, denoise)}><IconX /> Remove</button>
          </div>
        </div>
      ) : (
        <div className={"dropzone" + (drag ? " on" : "")} onClick={() => file.current?.click()}
          onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
          onDrop={(e) => { e.preventDefault(); setDrag(false); take(e.dataTransfer.files[0]); }}>
          Drop a picture here or click to choose one
          <input ref={file} type="file" accept="image/png,image/jpeg,image/webp" hidden onChange={(e) => take(e.target.files?.[0])} />
        </div>
      )}
      {err && <ErrorNote style={{ marginTop: 6 }}>{err}</ErrorNote>}
    </div>
  );
}

function ErrorNotice({ err, sys, onRetry, onHelpers, refreshSys }: {
  err: { msg: string; code?: string; details?: any }; sys: SystemInfo | null; onRetry: () => void; onHelpers: () => void;
  refreshSys: () => void;
}) {
  return (
    <div className="notice bad" style={{ marginBottom: 10 }}>
      {err.msg}
      {err.code === "needs_room" && sys?.llm.state === "ready" &&
        <div style={{ marginTop: 8 }}><button className="btn small" onClick={async () => { await api.unload(); refreshSys(); onRetry(); }}>
          Unload the chat model and try again</button></div>}
      {err.code === "missing_helpers" && <div style={{ marginTop: 8 }}><button className="btn small" onClick={async () => {
        await api.downloadHelpers(err.details?.helpers || []); onHelpers();
      }}><IconDownload /> Download helper files</button></div>}
    </div>
  );
}

function queueSummary(jobs: ImageJob[]) {
  const live = jobs.filter((j) => ["queued", "preparing", "running"].includes(j.state));
  if (live.length < 2) return null;
  const last = [...live].sort((a, b) => b.created_at - a.created_at)[0];
  return <div className="notice" style={{ marginBottom: 10 }}>{live.length} pictures in the queue
    {last.wait_s != null ? `, all done in about ${fmtSecs(last.wait_s)}` : ""}. You can keep adding more, or leave this page: they keep going.</div>;
}

const fmtSecs = (s: number) => s < 60 ? `${Math.max(1, Math.round(s))} s` : `${Math.round(s / 60)} min`;
function timeLeft(job: ImageJob): string {
  if (job.state === "queued" && job.wait_s != null) return ` · done in about ${fmtSecs(job.wait_s)}`;
  if (job.eta_s != null) return ` · about ${fmtSecs(job.eta_s)} left`;
  return "";
}

/** v0.58.0 "Why was that slow?": each step's time, the slowest marked, and a Fix it when something helps. */
function WhySlow({ t }: { t: NonNullable<ImageJob["timeline"]> }) {
  const [open, setOpen] = useState(false);
  const [done, setDone] = useState("");
  const fix = t.fix;
  const doFix = async () => {
    if (!fix) return;
    if (fix.action === "open" && fix.to) { window.location.hash = `/${fix.to}`; return; }
    try { if (fix.action === "setting" && fix.key) await req("PUT", "/api/settings", { [fix.key]: fix.value }); setDone("Done."); }
    catch (e) { setDone((e as Error).message); }
  };
  return <div className="hint" style={{ marginTop: 4 }}>
    <button className="linkish" onClick={() => setOpen((v) => !v)}>{open ? "Hide times" : `Took ${fmtSecs(t.total)}${t.why ? " · Why was that slow?" : " · See times"}`}</button>
    {open && <ul className="build-steps">{t.parts.map((p) => <li key={p.what} className={p.slowest ? "error" : "done"}>
      <span className="tick">{p.slowest ? "!" : "✓"}</span>{p.what} · {fmtSecs(p.seconds)}{p.slowest ? " (slowest)" : ""}</li>)}</ul>}
    {open && t.why && <div>{t.why} {fix && !done && <button className="btn small" onClick={doFix}>{fix.label}</button>} {done}</div>}
  </div>;
}

function JobCard({ job, sys, refreshSys, onRetry, onClear }: {
  job: ImageJob; sys: SystemInfo | null; refreshSys: () => void; onRetry: () => void; onClear: () => void;
}) {
  const live = ["queued", "preparing", "running"].includes(job.state);
  const pct = job.steps ? (job.step / job.steps) * 100 : 0;
  return (
    <div className="job card">
      <div className="row">
        {job.has_preview && live
          ? <img className="job-preview" src={`/api/images/jobs/${job.id}/preview?n=${job.preview_n ?? 0}`} alt="" />
          : <div className="job-preview empty-prev">{live ? <span className="spinner" /> : job.state === "error" ? "!" : "–"}</div>}
        <div className="grow">
          <div className="title" title={job.params.prompt}>{job.params.prompt.slice(0, 90)}{job.params.prompt.length > 90 ? "…" : ""}</div>
          <div className="sub">{job.model_name} · {job.batch > 1 ? `${job.batch} pictures · ` : ""}{job.status}{live && timeLeft(job)}</div>
          {(job.lora_notes || []).map((n) => <div key={n} className="hint" style={{ color: "var(--warn)" }}>{n}</div>)}
          {job.state === "queued" && job.moved_up && <div className="hint">Moved up: it uses the picture model that's already loaded.</div>}
          {job.state === "done" && job.timeline && job.timeline.parts.length > 1 && <WhySlow t={job.timeline} />}
          {live && <div className="progress" style={{ marginTop: 8 }}><div style={{ width: `${job.state === "running" ? pct : 3}%` }} /></div>}
        </div>
        {live ? <button className="btn small" onClick={() => api.cancelImage(job.id)}><IconStop /> Cancel</button>
          : <button className="icon-btn" title="Hide" onClick={onClear}><IconX /></button>}
      </div>
      {job.state === "error" && (
        <div className="notice bad" style={{ marginTop: 10 }}>{job.error}
          <div className="row wrap" style={{ marginTop: 8 }}>
            {job.code === "needs_room" && sys?.llm.state === "ready" &&
              <button className="btn small" onClick={async () => { await api.unload(); refreshSys(); onRetry(); onClear(); }}>
                Unload the chat model and try again</button>}
            {job.code !== "needs_room" && <button className="btn small" onClick={() => { onRetry(); onClear(); }}>Try again</button>}
          </div>
        </div>
      )}
    </div>
  );
}

function Lightbox({ img, lockedFor, onClose, onChange, onDelete, onReuse, onStart, onJob, onLettered }: {
  img: GalleryImage; lockedFor: string; onClose: () => void; onChange: (g: GalleryImage) => void; onDelete: () => void;
  onReuse: () => void; onStart: () => void; onJob: (j: ImageJob) => void; onLettered: (g: GalleryImage) => void;
}) {
  const q = img.params || {};
  const [sure, setSure] = useState(false);
  const [talk, setTalk] = useState(false);
  const [figure, setFigure] = useState(false);
  const [paint, setPaint] = useState(false);
  const [words, setWords] = useState(false);
  const [editing, setEditing] = useState(false);
  const [mask, setMask] = useState<string | null>(null);
  const [fix, setFix] = useState<"face" | "hands" | "custom">("face");
  const [extra, setExtra] = useState("");
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const tool = async (mode: "more" | "close" | "upscale" | "repaint") => {
    setBusy(mode); setErr("");
    try { onJob(await api.redo(img.id, mode === "repaint" ? { mode, mask: mask!, fix, extra } : { mode })); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(""); }
  };
  if (editing) {
    return <EditWithWords image={img} onClose={() => setEditing(false)} onDone={(g) => { setEditing(false); onLettered(g); }} />;
  }
  if (words) {
    return <Lettering imageId={img.id} onClose={() => setWords(false)} onSaved={(g) => { setWords(false); onLettered(g); }} />;
  }
  if (paint) {
    return (
      <Modal title="Fix an area" onClose={onClose}>
        <div className="stack">
          <PaintMask src={imageUrl(img.id)} onMask={setMask} />
          <div className="row wrap" style={{ gap: 6 }}>
            <span className="hint">What is it?</span>
            {(["face", "hands", "custom"] as const).map((f) => (
              <button key={f} className={"chip" + (fix === f ? " on" : "")} onClick={() => setFix(f)}>
                {f === "face" ? <><GlyphSvg name="smile" /> A face</> : f === "hands" ? <><GlyphSvg name="hand" /> Hands</> : <><GlyphSvg name="pencil" /> Something else</>}</button>
            ))}
          </div>
          <label className="field"><span>{fix === "custom" ? "What should be there instead?" : "Anything to add? (optional)"}</span>
            <input type="text" value={extra} onChange={(e) => setExtra(e.target.value)}
              placeholder={fix === "custom" ? "e.g. a red scarf, an open window, a sword" : "e.g. smiling, green eyes"} /></label>
          {err && <ErrorNote>{err}</ErrorNote>}
          <div className="row">
            <button className="btn ghost" onClick={() => { setPaint(false); setMask(null); }}>Back</button>
            <span className="grow" />
            <button className="btn primary" disabled={!mask || !!busy || (fix === "custom" && !extra.trim())} onClick={() => tool("repaint")}>
              {busy ? <><span className="spinner" /> Starting…</> : "Redraw painted area (2 tries)"}</button>
          </div>
        </div>
      </Modal>
    );
  }
  return (
    <Modal title="Picture" onClose={onClose}>
      <div className="stack">
        <img src={imageUrl(img.id)} alt={img.prompt} className="lightbox-img" />
        <div className="row wrap" style={{ gap: 6 }}>
          <button className="btn small" onClick={() => api.favoriteImage(img.id, !img.favorite).then(onChange)}><IconStar className={"ico" + (img.favorite ? " filled" : "")} /> {img.favorite ? "Favorite" : "Add to favorites"}</button>
          <a className="btn small" href={imageUrl(img.id)} download={img.file}><IconDownload /> Save to PC</a>
          <button className="btn small" onClick={onReuse} title="Put this picture's settings back in the form">Use these settings</button>
          <button className="btn small" onClick={onStart} title="Make new versions of this picture">Use as starting picture</button>
          <a className="btn small" href={`#/video/${img.id}`} title="Turn this picture into a short moving clip"><IconVideo /> Animate</a>
          <button className="btn small" onClick={() => setTalk(true)} title="They say a line in their own voice, lips in time">Talk</button>
          <button className="btn small" onClick={() => setFigure(true)} title="Make a Minecraft skin or a 3D figure from this picture">Skin / 3D</button>
          <span className="grow" />
          {lockedFor ? <span className="lock-badge" title={`To delete this picture, open Characters, open ${lockedFor} and press Unlock first.`}><IconLock className="ico" /> {lockedFor}'s locked look</span>
            : sure ? <button className="btn small danger" onClick={onDelete}>Really delete</button>
            : <button className="icon-btn" title="Delete" onClick={() => setSure(true)}><IconTrash /></button>}
        </div>
        <div className="row wrap tools-row" style={{ gap: 6 }}>
          <button className="btn small" disabled={!!busy} onClick={() => tool("more")} title="Same settings, 4 new pictures"><GlyphSvg name="dice" /> More like this</button>
          <button className="btn small" disabled={!!busy} onClick={() => tool("close")} title="4 pictures with small changes to this exact one"><GlyphSvg name="wand" /> Small changes</button>
          <button className="btn small" disabled={!!busy} onClick={() => tool("upscale")} title="Twice the size, with sharper detail"><GlyphSvg name="search" /> Upscale 2×</button>
          <button className="btn small" disabled={!!busy} onClick={() => setEditing(true)} title="Type what should change, like &quot;make her jacket red&quot;"><GlyphSvg name="pencil" /> Change with words</button>
          <button className="btn small" disabled={!!busy} onClick={() => setPaint(true)} title="Paint over a face, hands or anything else and have just that part redrawn"><GlyphSvg name="brush" /> Fix an area</button>
          {canLetter(img.prompt, q) && (
            <button className="btn small" onClick={() => setWords(true)} title="Click a speech bubble and type what they say">
              <GlyphSvg name="chat" /> {q.lettered_from ? "Change the words" : "Add words"}</button>)}
        </div>
        {err && <ErrorNote>{err}</ErrorNote>}
        <div className="muted" style={{ whiteSpace: "pre-wrap" }}>{img.prompt}</div>
        <div className="hint">
          {[q.model_name, `${img.width}×${img.height}`, q.seed != null && `seed ${q.seed}`, q.steps && `${q.steps} steps`,
            q.cfg != null && `CFG ${q.cfg}`, q.sampler, q.init_image && `changed ${Math.round((q.denoise ?? 0.6) * 100)}% from a picture`,
            ...(q.loras || []).map((l: any) => `${l.name} ${l.strength}`), new Date(img.created_at * 1000).toLocaleString()]
            .filter(Boolean).join(" · ")}
        </div>
      </div>
      {talk && <TalkDialog imageId={img.id} onClose={() => setTalk(false)} />}
      {figure && <FigureDialog imageId={img.id} onClose={() => setFigure(false)} />}
    </Modal>
  );
}
