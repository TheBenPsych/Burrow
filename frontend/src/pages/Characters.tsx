import { KnownCharacterFinder, KnownNote, TagBox } from "../components/TagBox";
import { useEffect, useRef, useState } from "react";
import { CharacterFigureButton } from "../components/Figure";
import { SharePackButton } from "../components/SharePack";
import { Character, GalleryImage, ImageModel, ImageOptions, Wardrobe, WardrobeItem, api, imageUrl, thumbUrl, portraitUrl } from "../api";
import { IconLock, IconPlus, IconUpload } from "../components/icons";
import { Modal } from "../components/Modal";
import { CHARACTER_ICONS, Glyph, GlyphPicker } from "../components/glyphs";
import { FirstTime } from "../tutorials";
import { ErrorNote } from "../components/CopyForClaude";
import { toast } from "../components/Toast";
import { work } from "../work";
import { VoicePicker } from "../components/VoiceButtons";

type Edit = Omit<Character, "id"> & { id?: string };
const EMPTY: Edit = { name: "", avatar: "🙂", description: "", system_prompt: "", greeting: "", look: "" };

export function Face({ c, size = "" }: { c: Pick<Character, "id" | "avatar" | "portrait"> & { name?: string }; size?: string }) {
  const [broken, setBroken] = useState(false);
  if (c.portrait && !broken) return <img className={"face-img " + size} src={portraitUrl(c)} alt="" onError={() => setBroken(true)} />;
  return <div className={"face " + size}><Glyph v={c.avatar} label={c.name} /></div>;
}

const readFile = (f: File) => new Promise<string>((ok, bad) => {
  const r = new FileReader();
  r.onload = () => ok(String(r.result));
  r.onerror = () => bad(new Error("Couldn't read that file."));
  r.readAsDataURL(f);
});

export function CharactersPage({ onChat }: { onChat: (characterId: string) => void }) {
  const [chars, setChars] = useState<Character[]>([]);
  const [edit, setEdit] = useState<Edit | null>(null);
  const [err, setErr] = useState("");
  const [note, setNote] = useState("");
  const [sure, setSure] = useState("");
  const [newPortrait, setNewPortrait] = useState(""); // an uploaded picture waiting to become the portrait on Save
  const [lore, setLore] = useState<{ c: Character; lore: { title: string; keys: string[]; content: string }[] } | null>(null);
  const makeWorld = async () => {
    if (!lore) return;
    try {
      const p = await api.createProject({ name: `${lore.c.name}'s story`, icon: lore.c.avatar, character_id: lore.c.id, character_ids: [lore.c.id] });
      for (const e of lore.lore) await api.addNote(p.id, { title: e.title, content: e.content, keys: e.keys.join(", ") });
      setLore(null); setEdit(null);
      window.location.hash = `/project/${p.id}`;
    } catch (e) { setErr((e as Error).message); }
  };
  const fileRef = useRef<HTMLInputElement>(null);
  const reload = () => api.characters().then(setChars).catch((e) => setErr(e.message));
  useEffect(() => { reload(); }, []);

  // stay: keep the window open (used when a picture is made right after changing the look)
  const save = async (stay = false) => {
    if (!edit) return;
    try {
      const { id, look_recipe: _r, portrait: _p, ...body } = edit;
      body.wardrobe = edit.wardrobe || {};
      if (id) {
        await api.updateCharacter(id, body);
        if (newPortrait) { const c = await api.setPortrait(id, newPortrait); setNewPortrait(""); if (stay) setEdit({ ...edit, portrait: c.portrait }); }
      } else {
        let c = await api.createCharacter(body);
        if (newPortrait) { c = await api.setPortrait(c.id, newPortrait); setNewPortrait(""); }
        setEdit({ ...c }); reload(); return; // stay open so they can make a portrait right away
      }
      if (stay) { await reload(); return; }
      setEdit(null); reload();
    } catch (e) { setErr((e as Error).message); }
  };

  const importCard = async (f: File | undefined) => {
    if (!f) return;
    setErr(""); setNote("");
    if (f.name.toLowerCase().endsWith(".burrowchar")) {  // v0.45.0 share pack
      try {
        setNote(`Adding ${f.name}…`);
        const r = await fetch("/api/characters/pack", { method: "POST", body: f });
        const j = await r.json();
        if (!r.ok) throw new Error(j.detail || "Couldn't add that pack");
        setNote(`Added ${j.character.name}${j.loras ? ` with ${j.loras} LoRA${j.loras === 1 ? "" : "s"}` : ""}${j.voice_clip ? " and their voice" : ""}.`
          + (j.base_model_missing ? ` Their locked look was made with ${j.base_model_missing}, which isn't installed here; pictures use another model until you get it.` : ""));
        reload(); setEdit({ ...j.character });
      } catch (e) { setErr((e as Error).message); setNote(""); }
      if (fileRef.current) fileRef.current.value = "";
      return;
    }
    try {
      const c = await api.importCharacter(f.name, await readFile(f));
      setNote(`Imported ${c.name}.`);
      if (c.lore.length) setLore({ c, lore: c.lore });
      reload(); setEdit({ ...c });
    } catch (e) { setErr((e as Error).message); }
    if (fileRef.current) fileRef.current.value = "";
  };

  return (
    <>
      <div className="topbar"><h1>Characters</h1>
        <div className="row">
          <input ref={fileRef} type="file" accept=".png,.json,.burrowchar,image/png,application/json" hidden onChange={(e) => importCard(e.target.files?.[0])} />
          <button className="btn" onClick={() => fileRef.current?.click()} title="Import a Burrow share pack (.burrowchar) or a SillyTavern / Chub character card (.png or .json)"><IconUpload /> Import</button>
          <button className="btn primary" onClick={() => { setNewPortrait(""); setEdit({ ...EMPTY }); }}><IconPlus /> New character</button>
        </div></div>
      <div className="page narrow">
        <div>
          <FirstTime id="characters" />
          <p className="muted" style={{ marginTop: 0 }}>A character is a saved personality: who the AI is, how it talks, how it says hello,
            and how it looks in pictures. Start a chat with one and it stays in character.</p>
          {err && <ErrorNote>{err}</ErrorNote>}
          {note && <div className="notice good">{note}</div>}
          {lore && <div className="notice good">{lore.c.name}'s card came with {lore.lore.length} lore entr{lore.lore.length === 1 ? "y" : "ies"} (places, people
            and facts from their world). <button className="btn small primary" onClick={makeWorld}>Make a story project with them</button>
            {" "}<button className="btn small ghost" onClick={() => setLore(null)}>No thanks</button></div>}
          <div className="chars">
            {chars.map((c) => (
              <div className="char" key={c.id}>
                <Face c={c} />
                <strong>{c.name}{c.look_recipe?.image_id && <span className="lock-badge" title="Look is locked"><IconLock className="ico" /></span>}</strong>
                <div className="desc">{c.description || <span className="faint">No description</span>}</div>
                <div className="row">
                  <button className="btn small primary" onClick={() => onChat(c.id)}>Chat</button>
                  <button className="btn small" onClick={() => { setNewPortrait(""); setEdit({ ...c }); }}>Edit</button>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
      {edit && (
        <Modal title={edit.id ? `Edit ${edit.name}` : "New character"} onClose={() => { setEdit(null); reload(); }}>
          <PictureStart key={edit.id || "new"} edit={edit} onLook={(d) => setEdit((e) => (e ? { ...e, ...d } : e))}
            portraitId={newPortrait} onPortrait={setNewPortrait} />
          {!edit.id && <IdeaBox onDraft={(d) => setEdit({ ...edit, ...d })} />}
          <KnownCharacterFinder onPick={(h) => {
            const rest = (edit.look || "").split(",").map((t) => t.trim())
              .filter((t) => t && t.toLowerCase() !== "adult" && t.toLowerCase() !== h.tag.toLowerCase());
            const base = h.tag.replace(/\s*\([^()]*\)\s*$/, "");
            setEdit({ ...edit, look: ["adult", h.tag, ...rest].join(", ") + (rest.length ? "" : ", "),
              name: edit.name || base.replace(/\b\w/g, (c) => c.toUpperCase()) });
          }} />
          <div className="row" style={{ alignItems: "flex-end", gap: 14 }}>
            <div className="face"><Glyph v={edit.avatar} label={edit.name} /></div>
            <label className="field grow"><span>Name</span>
              <input type="text" value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} placeholder="e.g. Captain Mira" /></label>
          </div>
          <div className="field"><span className="label">Icon</span>
            <GlyphPicker value={edit.avatar} options={CHARACTER_ICONS} onPick={(avatar) => setEdit({ ...edit, avatar })} /></div>
          <label className="field"><span>Short description (just for you)</span>
            <input type="text" value={edit.description} onChange={(e) => setEdit({ ...edit, description: e.target.value })} /></label>
          <label className="field"><span>Personality and instructions</span>
            <textarea rows={7} value={edit.system_prompt} onChange={(e) => setEdit({ ...edit, system_prompt: e.target.value })}
              placeholder={"Describe who they are, how they talk, and any rules.\ne.g. You are Captain Mira, a sharp-tongued sky pirate..."} /></label>
          <label className="field"><span>First message (optional)</span>
            <textarea rows={3} value={edit.greeting} onChange={(e) => setEdit({ ...edit, greeting: e.target.value })} /></label>
          <label className="field"><span>Appearance for pictures</span>
            <TagBox rows={3} value={edit.look || ""} onChange={(v) => setEdit({ ...edit, look: v })}
              placeholder="adult, young woman, long wavy pink hair, green eyes, mole under left eye, cream sweater, denim apron" />
            <KnownNote text={edit.look || ""} />
            <span className="hint" style={{ display: "block", marginTop: 4 }}>Tags, used word for word in every picture of this
              character so they look the same each time. Start with "adult", then hair, eyes, one standout feature and the
              full outfit. No ages in numbers. For a known character, start with their exact tag (found above), then their usual
              hair, eyes and outfit.</span></label>
          <WardrobeEditor value={edit.wardrobe || {}} onChange={(w) => setEdit({ ...edit, wardrobe: w })} />
          <VoicePicker value={edit.voice || {}} onChange={(v) => setEdit({ ...edit, voice: v })}
            sample={(edit.greeting || "").trim().slice(0, 300) || `Hello, I'm ${edit.name || "your new character"}. Shall we begin?`} />
          {edit.id
            ? <LockedLook c={edit as Character} onChanged={(c) => setEdit({ ...edit, look_recipe: c.look_recipe, portrait: c.portrait })}
                needsSave={!!edit.look?.trim() && edit.look !== chars.find((x) => x.id === edit.id)?.look} onSave={() => save(true)} />
            : <p className="hint">Save first, then you can make their portrait and lock their look.</p>}
          {edit.id && <TrainBox c={edit as Character} onGo={() => { setEdit(null); window.location.hash = `/training/${edit.id}`; }} />}
          <div className="row" style={{ marginTop: 12 }}>
            {edit.id && <button className="btn danger" onClick={async () => {
              if (sure !== edit.id) { setSure(edit.id!); return; }
              await api.deleteCharacter(edit.id!); setSure(""); setEdit(null); reload();
            }}>{sure === edit.id ? "Press again to delete" : "Delete"}</button>}
            <span className="grow" />
            <button className="btn ghost" onClick={() => { setEdit(null); reload(); }}>Close</button>
            <button className="btn primary" disabled={!edit.name.trim()} onClick={() => save()}>Save</button>
          </div>
        </Modal>
      )}
    </>
  );
}

function IdeaBox({ onDraft }: { onDraft: (d: Partial<Character>) => void }) {
  const [idea, setIdea] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const go = async () => {
    setBusy(true); setErr("");
    try { onDraft(await api.generateCharacter(idea)); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <div className="idea-box">
      <label className="field"><span>Start from an idea (optional)</span>
        <div className="row">
          <input type="text" className="grow" value={idea} onChange={(e) => setIdea(e.target.value)} placeholder="e.g. a grumpy elf blacksmith who secretly writes poetry"
            onKeyDown={(e) => { if (e.key === "Enter" && idea.trim().length > 1 && !busy) go(); }} />
          <button className="btn primary" disabled={busy || idea.trim().length < 2} onClick={go}>{busy ? <><span className="spinner" /> Writing…</> : "Write it for me"}</button>
        </div></label>
      <span className="hint">The loaded chat model fills in everything below. You can change any of it before saving.</span>
      {err && <ErrorNote>{err}</ErrorNote>}
    </div>
  );
}

/** Is this look a character anime models already know well (a known tag at "well" or "probably")? */
function useKnown(look: string | undefined): boolean {
  const [known, setKnown] = useState(false);
  useEffect(() => {
    if (!look?.includes("(") && (look || "").split(",").length < 2) { setKnown(false); return; }
    const t = setTimeout(() => api.checkTags(look || "").then((r) => setKnown(r.tags.some((x) => x.how === "well" || x.how === "probably")))
      .catch(() => setKnown(false)), 300);
    return () => clearTimeout(t);
  }, [look]);
  return known;
}

function LockedLook({ c, onChanged, needsSave, onSave }: { c: Character; onChanged: (c: Character) => void; needsSave: boolean; onSave: () => Promise<void> }) {
  const known = useKnown(c.look);
  const [models, setModels] = useState<ImageModel[]>([]);
  const [opts, setOpts] = useState<ImageOptions | null>(null);
  const [modelId, setModelId] = useState(c.look_recipe?.model_id || "");
  const [style, setStyle] = useState(c.look_recipe?.style || "");
  const [jobId, setJobId] = useState<string | null>(null);
  const [status, setStatus] = useState("");
  const [results, setResults] = useState<GalleryImage[]>([]);
  const [pick, setPick] = useState<string | null>(null);
  const [err, setErr] = useState("");
  const [outfit, setOutfit] = useState("");
  const [expression, setExpression] = useState("");
  const locked = !!c.look_recipe?.image_id;

  useEffect(() => {
    api.imageModels().then((ms) => {
      const usable = ms.filter((m) => (m.kind === "checkpoint" || m.kind === "diffusion_model") && m.supported);
      setModels(usable);
      setModelId((cur) => cur || usable[0]?.id || "");
    }).catch(() => {});
    api.imageOptions().then(setOpts).catch(() => {});
  }, []);

  useEffect(() => {
    if (!jobId) return;
    const t = setInterval(async () => {
      const j = (await api.imageJobs().catch(() => [])).find((x) => x.id === jobId);
      if (!j) return;
      setStatus(j.status);
      if (j.state === "done") { setResults(j.images); setJobId(null); }
      if (j.state === "error" || j.state === "cancelled") { setErr(j.error || j.status); setJobId(null); }
    }, 1200);
    return () => clearInterval(t);
  }, [jobId]);

  const make = async (newSeed = false) => {
    setErr(""); setResults([]); setPick(null);
    try {
      if (needsSave) await onSave();
      const j = await api.characterPicture(c.id, locked ? { batch: 4, new_seed: newSeed, outfit, expression }
        : { model_id: modelId, style: style || null, batch: 4, outfit, expression });
      setJobId(j.id); setStatus(j.status);
    } catch (e) { setErr((e as Error).message); }
  };
  const lock = async () => { if (pick) onChanged(await api.lockLook(c.id, pick)); setResults([]); setPick(null); };
  const portraitOnly = async () => { if (pick) onChanged(await api.setPortrait(c.id, pick)); setResults([]); setPick(null); };
  const unlock = async () => onChanged(await api.unlockLook(c.id));
  const model = models.find((m) => m.id === (c.look_recipe?.model_id || modelId));
  const styles = Object.entries(opts?.styles || {}).filter(([, s]) => !model || s.families.includes(model.family));

  return (
    <div className="look-box">
      <div className="row" style={{ alignItems: "flex-start", gap: 14 }}>
        <Face c={c} size="big" />
        <div className="grow">
          <strong>Locked look {locked && <span className="lock-badge"><IconLock className="ico" /> locked</span>}</strong>
          {locked ? (
            <p className="hint">Every picture of {c.name} reuses this portrait's model ({model?.name ?? "missing model"})
              {c.look_recipe?.style ? `, ${opts?.styles[c.look_recipe.style]?.label ?? c.look_recipe.style} style` : ""}
              {c.look_recipe?.loras?.length ? `, ${c.look_recipe.loras.length} LoRA${c.look_recipe.loras.length > 1 ? "s" : ""}` : ""} and settings,
              so they keep looking like themselves.
              {(c.look_recipe?.loras || []).map((lo) => <button key={lo.id} className="btn small ghost" style={{ marginLeft: 6 }}
                title="Draws three test pictures at strengths 0.6, 0.8 and 1.0 and keeps the one that matches their look best"
                onClick={() => work.testLora(c.id, lo.id).then(() => toast("Drawing three test pictures; the answer comes to your Inbox"))
                  .catch((e) => toast((e as Error).message))}>Test strengths</button>)}</p>
          ) : known ? (
            <p className="hint">{c.name} is a known character, so pictures already show them from their tag. You don't need
              to do anything here. Locking a look is optional: it only pins one model, style and settings for every picture.</p>
          ) : (
            <p className="hint">Make a few test pictures, pick the one that looks right, and lock it. Later pictures of {c.name} reuse
              its model, style, LoRAs and settings.</p>
          )}
          {!c.look?.trim() && <div className="notice">Add appearance tags above first (or use "Write it for me").</div>}
          {!locked && (models.length === 0
            ? <div className="notice">No image model yet. Get one from Recommended setups or Models → Image models.</div>
            : <div className="row wrap">
                <select value={modelId} onChange={(e) => setModelId(e.target.value)}>
                  {models.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
                </select>
                <select value={style} onChange={(e) => setStyle(e.target.value)}>
                  <option value="">No style</option>
                  {styles.map(([k, s]) => <option key={k} value={k}>{s.label}</option>)}
                </select>
              </div>)}
          {(c.wardrobe?.outfits?.length || c.wardrobe?.expressions?.length) ? (
            <div className="row wrap" style={{ marginTop: 6 }}>
              {!!c.wardrobe?.outfits?.length && <select value={outfit} onChange={(e) => setOutfit(e.target.value)}>
                <option value="">Usual outfit</option>{c.wardrobe.outfits.map((o) => <option key={o.name}>{o.name}</option>)}</select>}
              {!!c.wardrobe?.expressions?.length && <select value={expression} onChange={(e) => setExpression(e.target.value)}>
                <option value="">Usual expression</option>{c.wardrobe.expressions.map((o) => <option key={o.name}>{o.name}</option>)}</select>}
            </div>) : null}
          <div className="row wrap" style={{ marginTop: 8 }}>
            <button className="btn primary" disabled={!!jobId || !c.look?.trim() || (!locked && !modelId)} onClick={() => make(locked)}>
              {jobId ? <><span className="spinner" /> Working…</> : locked ? "Make 4 new pictures" : "Make 4 pictures"}</button>
            {locked && <button className="btn ghost" onClick={unlock}>Unlock</button>}
            {locked && <CharacterFigureButton characterId={c.id} disabled={!!jobId} />}
            {c.id && <SharePackButton characterId={c.id} name={c.name} />}
          </div>
          {jobId && status && <div className="hint" style={{ marginTop: 6 }}>{status}</div>}
          {err && <ErrorNote>{err}</ErrorNote>}
        </div>
      </div>
      {results.length > 0 && (
        <>
          <div className="look-grid">
            {results.map((im) => (
              <button key={im.id} className={"look-pick" + (pick === im.id ? " on" : "")} onClick={() => setPick(im.id)}>
                <img src={thumbUrl(im.id)} loading="lazy" alt="" /></button>
            ))}
          </div>
          <div className="row">
            <span className="hint grow">{pick ? "Good choice." : "Click the one that looks most like them."} The others stay in your gallery.</span>
            <button className="btn" disabled={!pick} onClick={portraitOnly}>Just use as portrait</button>
            <button className="btn primary" disabled={!pick} onClick={lock}><IconLock className="ico" /> Lock this look</button>
          </div>
        </>
      )}
    </div>
  );
}

function WardrobeEditor({ value, onChange }: { value: Wardrobe; onChange: (w: Wardrobe) => void }) {
  const [open, setOpen] = useState(!!(value.outfits?.length || value.expressions?.length));
  const list = (kind: "outfits" | "expressions") => value[kind] || [];
  const set = (kind: "outfits" | "expressions", items: WardrobeItem[]) => onChange({ ...value, [kind]: items });
  if (!open) return <button className="btn small ghost" style={{ marginBottom: 10 }} onClick={() => setOpen(true)}>+ Outfits and expressions</button>;
  const section = (kind: "outfits" | "expressions", label: string, ph: [string, string]) => (
    <div className="wardrobe-col">
      <strong>{label}</strong>
      {list(kind).map((it, i) => (
        <div key={i} className="row" style={{ gap: 6 }}>
          <input type="text" style={{ width: 110 }} value={it.name} placeholder={ph[0]}
            onChange={(e) => set(kind, list(kind).map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))} />
          <input type="text" className="grow" value={it.tags} placeholder={ph[1]}
            onChange={(e) => set(kind, list(kind).map((x, j) => (j === i ? { ...x, tags: e.target.value } : x)))} />
          <button className="icon-btn" title="Remove" onClick={() => set(kind, list(kind).filter((_, j) => j !== i))}>×</button>
        </div>
      ))}
      <button className="btn small" onClick={() => set(kind, [...list(kind), { name: "", tags: "" }])}>+ Add</button>
    </div>
  );
  return (
    <div className="look-box" style={{ marginBottom: 10 }}>
      <strong>Outfits and expressions</strong>
      <p className="hint">Saved extras you can pick when making pictures of them. Tip: if you use outfits, keep clothing out of
        the appearance tags above.</p>
      <div className="wardrobe">
        {section("outfits", "Outfits", ["Armor", "silver plate armor, red cape"])}
        {section("expressions", "Expressions", ["Angry", "angry, frown, clenched teeth"])}
      </div>
    </div>
  );
}

/** Under the locked look: the character's trained look (Stage 6), and the way to make one. */
function TrainBox({ c, onGo }: { c: Character; onGo: () => void }) {
  const t = c.trained || {};
  const locked = !!c.look_recipe?.image_id;
  const known = useKnown(c.look);
  return (
    <div className="look-box" style={{ marginTop: 10 }}>
      <strong>Trained look (LoRA)</strong>
      {t.lora_id
        ? <p className="hint">{c.name} has a trained look{t.off ? " (switched off)" : ""}, made from {t.images ?? "their"} pictures.
            Every picture of them adds it with the trigger word <b>{t.trigger}</b>, at strength {(t.strength ?? 0.8).toFixed(2)}.</p>
        : <p className="hint">The surest way to keep {c.name}'s face the same in every picture. Burrow makes practice pictures from
            the locked look, you untick the bad ones, and it trains on the rest (about 45 minutes).</p>}
      <div className="row wrap">
        <button className="btn" disabled={!locked && !t.lora_id} onClick={onGo}>{t.lora_id ? "Open LoRA training" : "Train a look"}</button>
        {!locked && !t.lora_id && <span className="hint">{known
          ? `${c.name} is a known character, so this usually isn't needed. To train one anyway, lock a look above first: the practice pictures start from it.`
          : "Lock a look above first: the practice pictures start from it."}</span>}
      </div>
    </div>
  );
}

const sleep = (ms: number) => new Promise((ok) => setTimeout(ok, ms));

/** "Start from a picture": drop a picture, the picture reader (CPU only) writes the appearance tags. */
function PictureStart({ edit, onLook, portraitId, onPortrait }: {
  edit: Edit; onLook: (d: Partial<Character>) => void;
  portraitId: string; onPortrait: (imageId: string) => void;
}) {
  const [open, setOpen] = useState(!edit.id);
  const [drag, setDrag] = useState(false);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [preview, setPreview] = useState("");
  const [dropped, setDropped] = useState<string[]>([]);
  const [undo, setUndo] = useState<Partial<Character> | null>(null);
  const [asPortrait, setAsPortrait] = useState(!edit.look_recipe?.image_id);
  const [lastImage, setLastImage] = useState("");
  const [writing, setWriting] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  const ready = async () => {
    let s = await api.taggerStatus();
    if (s.ready) return true;
    if (!s.downloading) s = await api.taggerFetch();
    for (;;) {
      if (s.ready) return true;
      if (!s.downloading && s.error) throw new Error(s.error);
      setBusy(`Getting the picture reader ready (one time only): ${s.done_mb} of about ${s.total_mb} MB…`);
      await sleep(1500);
      s = await api.taggerStatus();
    }
  };

  const read = async (p: { data?: string; image_id?: string }) => {
    setErr(""); setDropped([]);
    try {
      setBusy("Getting ready…");
      await ready();
      setBusy("Reading the picture…");
      const r = await api.describePicture({ ...p, keep: true });
      const before = { look: edit.look || "", name: edit.name };
      setUndo(before);
      onLook({ look: r.look, name: edit.name.trim() ? edit.name : r.name });
      setDropped(r.dropped);
      setLastImage(r.image_id);
      if (p.data && r.image_id && asPortrait) onPortrait(r.image_id);
    } catch (e) { setErr((e as Error).message); } finally { setBusy(""); }
  };

  const take = async (f: File | undefined) => {
    if (!f) return;
    if (!f.type.startsWith("image/")) { setErr("That isn't a picture. Use a PNG, JPG or WEBP."); return; }
    const data = await readFile(f);
    setPreview(data);
    await read({ data });
    if (fileRef.current) fileRef.current.value = "";
  };

  const writeRest = async () => {
    setWriting(true); setErr("");
    try {
      const d = await api.generateCharacter(`${edit.name.trim() || "A character"} who looks like this: ${edit.look}`);
      onLook({ ...d, look: edit.look, name: edit.name.trim() || d.name });
    } catch (e) { setErr((e as Error).message); } finally { setWriting(false); }
  };

  const addBack = (t: string) => {
    onLook({ look: [(edit.look || "").replace(/[,\s]+$/, ""), t].filter(Boolean).join(", ") });
    setDropped(dropped.filter((x) => x !== t));
  };

  if (!open) return (
    <div className="row wrap" style={{ marginBottom: 10 }}>
      <button className="btn small ghost" onClick={() => setOpen(true)}>Read the look from a picture</button>
    </div>);

  return (
    <div className="idea-box">
      <span className="label"><strong>Start from a picture (optional)</strong></span>
      <input ref={fileRef} type="file" accept="image/png,image/jpeg,image/webp" hidden onChange={(e) => take(e.target.files?.[0])} />
      <div className="row" style={{ alignItems: "stretch", gap: 12, marginTop: 6 }}>
        {preview && <img src={preview} alt="" style={{ width: 84, height: 84, objectFit: "cover", borderRadius: 8 }} />}
        <div className={"dropzone grow" + (drag ? " on" : "")} role="button" tabIndex={0}
          onClick={() => !busy && fileRef.current?.click()}
          onKeyDown={(e) => { if (e.key === "Enter" && !busy) fileRef.current?.click(); }}
          onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
          onDrop={(e) => { e.preventDefault(); setDrag(false); if (!busy) take(e.dataTransfer.files[0]); }}>
          {busy ? <><span className="spinner" /> {busy}</> : "Drop a picture of them here, or click to pick one"}
        </div>
      </div>
      <div className="row wrap" style={{ marginTop: 6, gap: 12 }}>
        <label className="row" style={{ gap: 6 }}>
          <input type="checkbox" checked={asPortrait} onChange={(e) => {
            setAsPortrait(e.target.checked);
            if (e.target.checked && lastImage) onPortrait(lastImage);
            if (!e.target.checked) onPortrait("");
          }} /> <span className="hint">Use the picture as their portrait</span></label>
        {edit.portrait && !busy && <button className="btn small ghost" onClick={() => read({ image_id: edit.portrait })}>
          Read their current portrait instead</button>}
      </div>
      <span className="hint">Burrow reads the picture and writes their "Appearance for pictures" tags below. Chat pictures of
        them use those tags. Best with one person, drawn or anime style.</span>
      {undo && !busy && <div className="notice good" style={{ marginTop: 8 }}>
        Filled in the appearance tags from the picture. Look them over below and remove anything that isn't really them.
        {" "}<button className="btn small ghost" onClick={() => { onLook(undo); setUndo(null); setDropped([]); }}>Undo</button>
        {" "}<button className="btn small" disabled={writing} onClick={writeRest}>
          {writing ? <><span className="spinner" /> Writing…</> : "Write their personality too"}</button>
      </div>}
      {dropped.length > 0 && <div style={{ marginTop: 8 }}>
        <span className="hint">Left out, because they belong to one picture, not to who they are (pose, mood, background,
          nudity). Click one to add it anyway:</span>
        <div className="row wrap" style={{ gap: 6, marginTop: 4 }}>
          {dropped.map((t) => <button key={t} className="chip" onClick={() => addBack(t)}>+ {t}</button>)}
        </div></div>}
      {portraitId && <span className="hint" style={{ display: "block", marginTop: 4 }}>The picture becomes their portrait when you press Save.</span>}
      {err && <ErrorNote>{err}</ErrorNote>}
    </div>
  );
}
