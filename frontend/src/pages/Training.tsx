import { useCallback, useEffect, useState } from "react";
import { Character, TrainChar, TrainOutfits, TrainOverview, TrainSession, TrainSettings, api, imageUrl } from "../api";
import { IconCheck, IconLock } from "../components/icons";
import { ErrorNote } from "../components/CopyForClaude";
import { FirstTime } from "../tutorials";
import { Face } from "./Characters";

/** "about 35 minutes", "about 1 hour 10 minutes", "under a minute" */
export function minutes(s?: number | null): string {
  if (s == null) return "";
  const m = Math.round(s / 60);
  if (m < 1) return "under a minute";
  if (m < 60) return `about ${m} minute${m === 1 ? "" : "s"}`;
  const h = Math.floor(m / 60), r = m % 60;
  return `about ${h} hour${h > 1 ? "s" : ""}${r ? ` ${r} minute${r === 1 ? "" : "s"}` : ""}`;
}

/** Sidebar page "LoRA training": everyone you can train, and the training itself. */
export function TrainingPage({ id, go }: { id: string | null; go: (page: string, id?: string) => void }) {
  const [o, setO] = useState<TrainOverview | null>(null);
  const [chars, setChars] = useState<Character[]>([]);
  const [err, setErr] = useState("");
  const reload = useCallback(() => {
    api.training().then(setO).catch((e) => setErr(e.message));
    api.characters().then(setChars).catch(() => {});
  }, []);
  useEffect(() => { reload(); }, [reload]);
  const sel = o?.characters.find((c) => c.character_id === id) || null;
  const char = chars.find((c) => c.id === id) || null;

  return (
    <>
      <div className="topbar"><h1>LoRA training</h1></div>
      <div className="page narrow">
        <div>
          <FirstTime id="training" />
          <p className="muted" style={{ marginTop: 0 }}>Train a character's look so their face, hair and outfit stay the same in
            every picture. Burrow makes practice pictures from their locked look, you untick the bad ones, and it learns
            from the rest. Nothing to set up.</p>
          {err && <ErrorNote>{err}</ErrorNote>}
          {o && !o.installed && <SdxlTrainerNotice o={o} onChanged={reload} onError={setErr} />}
          {sel && char && o
            ? <>
                <button className="btn small ghost" style={{ marginBottom: 10 }} onClick={() => go("training")}>← Everyone</button>
                <TrainLook key={sel.character_id} c={char} info={sel} o={o} onChanged={reload} go={go} />
              </>
            : <div className="chars">
                {(o?.characters || []).map((t) => {
                  const c = chars.find((x) => x.id === t.character_id);
                  if (!c) return null;
                  return (
                    <div className="char" key={t.character_id}>
                      <Face c={c} />
                      <strong>{t.name}{t.trained.installed && <span className="lock-badge" title="Has a trained look"><IconCheck className="ico" /> trained</span>}</strong>
                      <div className="desc">{status(t)}</div>
                      <div className="row">
                        <button className="btn small primary" disabled={!t.ready && !t.session && !o?.train_models?.length} onClick={() => go("training", t.character_id)}>
                          {t.session && ["collecting", "picking", "preparing", "training"].includes(t.session.state) ? "Open"
                            : t.trained.installed ? "Train again" : "Train a look"}</button>
                        {!t.ready && <button className="btn small" onClick={() => go("characters")}>Lock their look</button>}
                      </div>
                    </div>
                  );
                })}
                {o && o.characters.length === 0 && <div className="notice">Make a character first (Characters → New character).</div>}
              </div>}
        </div>
      </div>
    </>
  );
}

function status(t: TrainChar): string {
  const s = t.session;
  if (s?.state === "training" || s?.state === "preparing") return `Training now: ${s.progress?.phase || "working"}`;
  if (s?.state === "collecting") return "Making practice pictures…";
  if (s?.state === "picking") return `${s.picked.length} practice pictures picked. Ready to train.`;
  if (t.trained.installed) return `Trained look on${t.trained.off ? " (switched off)" : ""}. Trigger word: ${t.trained.trigger}`;
  if (t.not_ready === "no_lock") return "Lock their look first (Characters → Edit → Lock this look).";
  if (t.not_ready === "wrong_family") return `Their locked look uses ${t.model_name}. Training needs an SDXL-type model (Illustrious, NoobAI, Pony).`;
  if (t.not_ready === "model_missing") return "The image model of their locked look isn't installed any more.";
  return `Ready. Uses their locked look on ${t.model_name}.`;
}

function TrainLook({ c, info, o, onChanged, go }: { c: Character; info: TrainChar; o: TrainOverview; onChanged: () => void;
  go: (page: string, id?: string) => void }) {
  const [s, setS] = useState<TrainSession | null>(info.session);
  const [t, setT] = useState(info.trained);
  const [err, setErr] = useState("");
  const [trigger, setTrigger] = useState(info.session?.trigger || info.trained.trigger || info.default_trigger);
  const [st, setSt] = useState<TrainSettings>({ ...o.defaults, ...(info.session?.settings || {}) });
  const [sure, setSure] = useState("");
  const [otherClothes, setOtherClothes] = useState(info.session?.outfits ? info.session.outfits !== "same" : false);
  const [uncensored, setUncensored] = useState(info.session?.outfits === "varied_nsfw");
  const outfits: TrainOutfits = !otherClothes ? "same" : uncensored ? "varied_nsfw" : "varied";
  const savesPending = !!s?.saves?.some((x) => x.job_id && !["done", "error", "cancelled", ""].includes(x.job_state || ""));
  const live = !!s && (["collecting", "preparing", "training"].includes(s.state) || savesPending);
  // v0.53.0: models to draw practice pictures with / to train on
  const models = o.train_models || [];
  const lockedId = c.look_recipe?.model_id || "";
  const [drawWith, setDrawWith] = useState(info.session?.draw_model_id || lockedId || models[0]?.id || "");
  const [trainOn, setTrainOn] = useState(info.session?.draw_model_id || lockedId || models[0]?.id || "");
  const trainModel = models.find((m) => m.id === trainOn);
  const zWorking = o.zimage_trainer?.state === "working";
  useEffect(() => {  // v1.1.2 follow the Z-Image trainer's setup
    if (!zWorking) return;
    const t = setInterval(onChanged, 3000);
    return () => clearInterval(t);
  }, [zWorking, onChanged]);
  const familyBase = trainModel && !trainModel.is_base ? o.family_bases?.[trainModel.tree] : undefined;
  const haveBase = trainModel ? models.find((m) => m.tree === trainModel.tree && m.is_base) : undefined;
  const [upload, setUpload] = useState<{ done: number; total: number; untagged: number } | null>(null);
  const addFiles = async (files: FileList | null) => {
    if (!files?.length) return;
    setErr("");
    const list = Array.from(files).slice(0, o.max);
    let untagged = 0;
    setUpload({ done: 0, total: list.length, untagged: 0 });
    for (let i = 0; i < list.length; i++) {
      try {
        const data = await new Promise<string>((ok, bad) => { const r = new FileReader(); r.onload = () => ok(String(r.result)); r.onerror = bad; r.readAsDataURL(list[i]); });
        const r = await api.trainUpload(c.id, data);
        if (!r.tagged) untagged++;
        setS(r);
      } catch (e) { setErr(`${list[i].name}: ${(e as Error).message}`); }
      setUpload({ done: i + 1, total: list.length, untagged });
    }
    onChanged();
  };
  const [compared, setCompared] = useState(false);
  useEffect(() => {  // after a run with saves: draw the comparison pictures by themselves, once
    if (s?.state === "done" && (s.saves?.length || 0) >= 2 && !s.saves!.some((x) => x.job_id) && !compared) {
      setCompared(true);
      api.trainCompare(c.id).then(setS).catch((e) => setErr(e.message));
    }
  }, [s, compared, c.id]);

  useEffect(() => {
    if (!live) return;
    const tm = setInterval(async () => {
      try {
        const r = await api.charTraining(c.id);
        setS(r.session); setT(r.trained);
        if (r.session && !["collecting", "preparing", "training"].includes(r.session.state)) onChanged();
      } catch { /* try again next tick */ }
    }, 1500);
    return () => clearInterval(tm);
  }, [live, c.id, onChanged]);

  const run = async (fn: () => Promise<TrainSession | null>) => {
    setErr(""); setSure("");
    try { setS(await fn()); } catch (e) { setErr((e as Error).message); }
  };
  const toggle = (iid: string) => {
    if (!s) return;
    const picked = s.picked.includes(iid) ? s.picked.filter((x) => x !== iid) : [...s.picked, iid];
    setS({ ...s, picked });
    api.trainPick(c.id, picked).then(setS).catch((e) => setErr(e.message));
  };
  const n = s?.picked.length ?? 0;
  // preset lengths follow how many pictures are picked (passes over each picture), see training.preset_steps
  const presetSteps = (key: string) => Math.max(300, Math.min(4000, Math.ceil(Math.max(n, 1) * (o.presets[key]?.passes ?? 90) / Math.max(st.batch, 1))));
  const steps = o.presets[st.preset] ? presetSteps(st.preset) : st.steps;
  const preset = (key: string) => setSt({ ...st, preset: key, steps: presetSteps(key) });
  const estimate = o.prep_s + steps * o.sec_per_step * (st.batch / 2) * (st.resolution / 1024) ** 2;
  const [lo, hi] = o.best;

  return (
    <div className="look-box">
      <div className="row" style={{ alignItems: "flex-start", gap: 14 }}>
        <Face c={c} size="big" />
        <div className="grow">
          <strong>Train {c.name}'s look</strong>
          <p className="hint">Uses {c.name}'s locked look ({info.model_name || "no model"}) and appearance tags.
            {c.look ? <> Tags: <i>{c.look}</i></> : null}</p>
          {!info.ready && !s && <div className="notice">{status(info)} Or add your own pictures of {c.name} below. <button className="btn small" onClick={() => go("characters")}>Open Characters</button></div>}
        </div>
      </div>

      {t.installed && (
        <div className="notice good" style={{ marginTop: 10 }}>
          <IconLock className="ico" /> {c.name} has a trained look{info.tree_label ? ` for ${info.tree_label} models` : ""}{t.off ? " (switched off)" : ""}. Every picture of {c.name} adds
          it automatically, with the trigger word <b>{t.trigger}</b>.
          {!!info.styles?.length && <> Also trained for {info.styles.map((x) => x.tree_label).join(", ")} models: pictures use whichever look fits the model.</>}
          <div className="row wrap" style={{ marginTop: 8 }}>
            <label className="row" style={{ gap: 6 }}>Strength
              <input type="range" min={0.3} max={1.2} step={0.05} value={t.strength ?? 0.8}
                onChange={(e) => setT({ ...t, strength: Number(e.target.value) })}
                onMouseUp={() => api.setTrained(c.id, { strength: t.strength }).then((r) => setT(r.trained)).catch((e) => setErr(e.message))}
                onTouchEnd={() => api.setTrained(c.id, { strength: t.strength }).then((r) => setT(r.trained)).catch((e) => setErr(e.message))} />
              <span>{(t.strength ?? 0.8).toFixed(2)}</span></label>
            <button className="btn small" onClick={() => api.setTrained(c.id, { off: !t.off }).then((r) => setT(r.trained)).catch((e) => setErr(e.message))}>
              {t.off ? "Switch it back on" : "Switch off for now"}</button>
            <button className="btn small" onClick={() => go("characters")}>Make pictures to check</button>
          </div>
          <span className="hint">Looks stiff or always the same pose? Lower the strength to 0.6. Face still drifts? Raise it a little.</span>
          {!!info.tuned?.length && !t.manual && (
            <div className="hint" style={{ marginTop: 6 }}>Tuned by Burrow for each picture model (best face match):{" "}
              {info.tuned.map((x) => `${x.model_name} ${x.strength.toFixed(2)}`).join(", ")}.</div>)}
          {t.manual && (
            <div className="hint" style={{ marginTop: 6 }}>You set this strength by hand, so it's used on every picture model.{" "}
              <button className="linkish" onClick={() => api.setTrained(c.id, { auto: true }).then((r) => setT(r.trained)).catch((e) => setErr(e.message))}>
                Let Burrow tune it per model</button></div>)}
        </div>
      )}

      {!!info.bank && info.bank.count > 0 && (
        <div className="notice" style={{ marginTop: 10 }}>
          Look bank: {info.bank.count} of {info.bank.full} pictures of {c.name} whose face matched very well. When it's full,
          Burrow offers to {t.installed ? "retrain" : "train"} the look from them.
          {info.bank.count >= o.min && !s?.state?.match(/training|preparing|collecting/) && (
            <button className="btn small" style={{ marginLeft: 8 }} onClick={() => api.retrainFromBank(c.id)
              .then((r) => { setErr(r.message.startsWith("Training") ? "" : r.message); setS(r.session); setT(r.trained); })
              .catch((e) => setErr(e.message))}>{t.installed ? "Retrain" : "Train"} from these now</button>)}
        </div>
      )}

      {err && <ErrorNote>{err}</ErrorNote>}

      {/* 1. practice pictures */}
      {(!s || s.state === "new" || s.state === "done" || s.state === "cancelled" || s.state === "error") && (info.ready || models.length > 0) && (
        <div style={{ marginTop: 12 }}>
          {s?.state === "done" && <div className="notice good"><IconCheck className="ico" /> Training finished. The new look is attached
            to {c.name}. Press "Make pictures to check" above to see it.</div>}
          {s?.state === "done" && (s.saves?.length || 0) >= 2 && <div className="card" style={{ marginTop: 10 }}>
            <b>Pick the best save.</b> <span className="hint">The same portrait drawn with each save. Early saves bend more; the last one is the
              strongest but can look stiff. Burrow uses the last one unless you pick another.</span>
            <div className="row wrap" style={{ gap: 8, marginTop: 8 }}>
              {s.saves!.map((x) => <div key={x.lora_id} style={{ width: 150 }}>
                {x.image_id ? <img src={imageUrl(x.image_id)} alt="" style={{ width: "100%", borderRadius: 8 }} />
                  : <div className="look-pick" style={{ height: 150, display: "grid", placeItems: "center" }}>{x.job_state === "error" ? "!" : <span className="spinner" />}</div>}
                <button className={"btn small" + ((x.picked ?? x.final) ? " primary" : "")} style={{ width: "100%", marginTop: 4 }}
                  onClick={() => api.trainUseSave(c.id, x.lora_id).then((r) => { setS(r); onChanged(); }).catch((e) => setErr(e.message))}>
                  {(x.picked ?? x.final) ? <><IconCheck className="ico" /> In use</> : "Use this one"}</button>
                <div className="hint" style={{ textAlign: "center" }}>Step {x.step}{x.final ? " (last)" : ""}</div>
              </div>)}
            </div>
          </div>}
          {s?.state === "cancelled" && <div className="notice">Training was cancelled. Nothing changed.</div>}
          {s?.state === "error" && <ErrorNote>{s.error}</ErrorNote>}
          {s && s.image_ids.length >= o.min && s.state !== "done"
            ? <p className="hint">Your {s.image_ids.length} practice pictures are still here. You can pick again below and start over.</p>
            : <>
                <p><b>Step 1.</b> Burrow draws 24 practice pictures of {c.name}: close-ups, full body, different angles, faces and
                  places. This takes a few minutes.</p>
                <label className="check" style={{ display: "block", margin: "6px 0" }}>
                  <input type="checkbox" checked={otherClothes} onChange={(e) => setOtherClothes(e.target.checked)} />
                  {" "}<b>Learn {c.name}, not the outfit.</b> Some practice pictures show other clothes, so later pictures can
                  change what {c.name} wears without the usual outfit creeping back in.</label>
                {otherClothes && <label className="check" style={{ display: "block", margin: "6px 0 10px 24px" }}>
                  <input type="checkbox" checked={uncensored} onChange={(e) => setUncensored(e.target.checked)} />
                  {" "}<b>Uncensored.</b> About half of those show {c.name} partly or fully undressed, so scenes without
                  clothes keep the same face and body. Off unless you tick it. Adults only, always: characters whose tags
                  read as underage can't use it.</label>}
                {models.length > 1 && <label className="field" style={{ maxWidth: 420 }}>
                  <span>Draw them with{lockedId ? "" : " (pick a model)"}</span>
                  <select value={drawWith} onChange={(e) => { setDrawWith(e.target.value); setTrainOn(e.target.value); }}>
                    {models.map((m) => <option key={m.id} value={m.id}>{m.name} ({m.tree_label || "SDXL"}){m.id === lockedId ? " · their locked look" : ""}</option>)}
                  </select>
                  {drawWith !== lockedId && lockedId && <span className="hint">A second style: {c.name} drawn by this model gets their own trained look for
                    its family, and keeps the one they have for the other family. Pictures use whichever fits the model.</span>}
                </label>}
                <div className="row wrap">
                  <button className="btn primary" disabled={!lockedId && !drawWith} onClick={() => run(async () => {
                    if (s && s.state !== "new") await api.trainDiscard(c.id);
                    return api.trainCollect(c.id, 24, outfits, drawWith !== lockedId ? drawWith : "");
                  })}>Make 24 practice pictures</button>
                  <span className="hint">or</span>
                  <label className="btn">Use your own pictures
                    <input type="file" accept="image/*" multiple hidden onChange={(e) => { addFiles(e.target.files); e.target.value = ""; }} /></label>
                </div>
                <p className="hint">Your own pictures: 15 to 30 of {c.name} from anywhere (art, screenshots, renders), each read for its
                  tags on the processor. They teach details your model has never drawn. You can mix them with practice pictures.</p>
              </>}
          {upload && <p className="hint">{upload.done < upload.total ? <><span className="spinner" /> Adding pictures: {upload.done} of {upload.total}…</>
            : `Added ${upload.done} pictures.`}{upload.untagged ? ` ${upload.untagged} couldn't be tagged yet (the picture reader is downloading); they use the appearance tags only.` : ""}</p>}
        </div>
      )}

      {s && s.state === "collecting" && (
        <div style={{ marginTop: 12 }}>
          <div className="row"><span className="spinner" /><span className="grow">Making practice pictures: {s.image_ids.length} done,
            {" "}{s.pictures_left} to go. {s.picture_status}</span>
            <button className="btn small" onClick={() => run(() => api.trainCancel(c.id))}>Stop making pictures</button></div>
          <div className="progress" style={{ marginTop: 8 }}><div style={{ width: `${Math.min(100, (s.image_ids.length / Math.max(1, s.image_ids.length + s.pictures_left)) * 100)}%` }} /></div>
        </div>
      )}

      {/* 2. picking */}
      {s && s.image_ids.length > 0 && ["collecting", "picking", "error", "cancelled"].includes(s.state) && (
        <div style={{ marginTop: 14 }}>
          <p><b>Step 2.</b> Untick any picture that doesn't look like {c.name}: wrong face or hair, missing scar, wrong clothes,
            extra fingers, or two people. Click a picture to untick it.</p>
          <div className="look-grid">
            {s.image_ids.map((iid) => (
              <button key={iid} className={"look-pick train-pick" + (s.picked.includes(iid) ? " on" : " off")} onClick={() => toggle(iid)}
                title={s.picked.includes(iid) ? "Picked. Click to leave it out." : "Left out. Click to pick it again."}>
                <img src={imageUrl(iid)} alt="" />
                <span className="tick">{s.picked.includes(iid) ? <IconCheck className="ico" /> : null}</span>
              </button>
            ))}
          </div>
          <div className="row wrap">
            <span className={"grow " + (n < o.min ? "bad-text" : "hint")}>{n} picked. {n < o.min ? `At least ${o.min} are needed. ` : ""}
              {lo} to {hi} is best.</span>
            {s.state !== "collecting" && <button className="btn" onClick={() => run(() => api.trainCollect(c.id, 8, s.outfits || "same", s.draw_model_id || ""))}>Make 8 more</button>}
            {s.state !== "collecting" && <label className="btn">Add your own
              <input type="file" accept="image/*" multiple hidden onChange={(e) => { addFiles(e.target.files); e.target.value = ""; }} /></label>}
          </div>
        </div>
      )}

      {/* 3. settings + start */}
      {s && ["picking", "error", "cancelled"].includes(s.state) && s.image_ids.length > 0 && (
        <div style={{ marginTop: 14 }}>
          <p><b>Step 3.</b> Choose how long to train. While it trains, the chat and image models are put away so the trainer
            gets the whole graphics card. Chat and pictures come back by themselves when it's done.</p>
          <div className="seg" role="radiogroup" aria-label="How long">
            {Object.entries(o.presets).map(([k, p]) => (
              <button key={k} className={st.preset === k ? "on" : ""} role="radio" aria-checked={st.preset === k} onClick={() => preset(k)}>
                {p.label}</button>
            ))}
          </div>
          <p className="hint">{o.presets[st.preset]?.hint} Takes {minutes(estimate)}. Two saves are kept along the way, so afterwards you
            can pick the one that looks most like {c.name}.</p>
          {models.length > 0 && <label className="field" style={{ maxWidth: 420 }}><span>Train on</span>
            <select value={trainOn} onChange={(e) => setTrainOn(e.target.value)}>
              {models.map((m) => <option key={m.id} value={m.id}>{m.name} ({m.tree_label || "SDXL"}){m.is_base ? " · family base: works on the whole family" : ""}</option>)}
            </select></label>}
          {trainModel?.family === "zimage" && !(o.zimage_trainer?.ready && o.zimage_trainer?.adapter) && (
            <div className="notice">Z-Image looks need their own trainer (Musubi Tuner, a few hundred MB of parts, plus a
              small add-on that keeps Z-Image Turbo fast). Training takes about an hour on an RTX 3090.
              {" "}{o.zimage_trainer?.state === "working"
                ? <span><span className="spinner" /> {o.zimage_trainer.step}</span>
                : <button className="btn small primary" onClick={() => api.zimageTrainerInstall().then(() => { setErr(""); onChanged(); })
                    .catch((e) => setErr((e as Error).message))}>Get the Z-Image trainer</button>}
              {o.zimage_trainer?.error && <span className="hint"> {o.zimage_trainer.error}</span>}
            </div>)}
          {trainModel && !trainModel.is_base && (haveBase
            ? <p className="hint">Tip: train on <button className="link" onClick={() => setTrainOn(haveBase.id)}>{haveBase.name}</button> instead and the look works
                about equally well on every {trainModel.tree_label} model. Training on {trainModel.name} makes it best on that one model.</p>
            : familyBase && <p className="hint">For a look that works on every {trainModel.tree_label} model, train on the family's base model,
                {" "}{familyBase.name} ({familyBase.size_gb} GB). <button className="btn small" onClick={() => api.downloadCivitaiModel(familyBase.civitai_model)
                  .then(() => setErr("")).catch((e) => setErr((e as Error).message))}>Get {familyBase.name}</button> Then pick it here.</p>)}
          <details className="advanced">
            <summary>Advanced (you don't need these)</summary>
            <label className="field"><span>Trigger word (calls up the look; added to pictures for you)</span>
              <input type="text" value={trigger} onChange={(e) => setTrigger(e.target.value.replace(/\s+/g, "_"))} /></label>
            <div className="row wrap">
              <label className="field"><span>Training steps</span>
                <input type="number" min={100} max={6000} step={100} value={steps} onChange={(e) => setSt({ ...st, steps: Number(e.target.value), preset: "custom" })} /></label>
              <label className="field"><span>Pictures at a time</span>
                <select value={st.batch} onChange={(e) => setSt({ ...st, batch: Number(e.target.value) })}>
                  {[1, 2, 3, 4].map((b) => <option key={b} value={b}>{b}{b === 2 ? " (recommended)" : b === 1 ? " (least VRAM)" : ""}</option>)}</select></label>
              <label className="field"><span>Picture size</span>
                <select value={st.resolution} onChange={(e) => setSt({ ...st, resolution: Number(e.target.value) })}>
                  <option value={1024}>1024 (recommended)</option><option value={768}>768 (faster, less detail)</option></select></label>
            </div>
            <div className="row wrap">
              <label className="field"><span>Rank (detail it can hold)</span>
                <select value={st.rank} onChange={(e) => setSt({ ...st, rank: Number(e.target.value), alpha: Math.min(st.alpha, Number(e.target.value)) })}>
                  {[8, 16, 32, 64].map((r) => <option key={r} value={r}>{r}{r === 16 ? " (recommended)" : ""}</option>)}</select></label>
              <label className="field"><span>Alpha</span>
                <input type="number" min={1} max={st.rank} value={st.alpha} onChange={(e) => setSt({ ...st, alpha: Number(e.target.value) })} /></label>
              <label className="field"><span>Learning rate</span>
                <input type="number" min={0.000001} max={0.01} step={0.00001} value={st.learning_rate} onChange={(e) => setSt({ ...st, learning_rate: Number(e.target.value) })} /></label>
              <label className="field"><span>Optimizer</span>
                <select value={st.optimizer} onChange={(e) => setSt({ ...st, optimizer: e.target.value })}>
                  {o.optimizers.map((x) => <option key={x}>{x}</option>)}</select></label>
            </div>
            <label className="field"><span>Strength in pictures</span>
              <input type="number" min={0.1} max={1.5} step={0.05} value={st.strength} onChange={(e) => setSt({ ...st, strength: Number(e.target.value) })} /></label>
            <button className="btn small ghost" onClick={() => { setSt({ ...o.defaults }); setTrigger(info.default_trigger); }}>Back to the recommended settings</button>
          </details>
          <div className="row wrap">
            <button className="btn primary" disabled={n < o.min || (trainModel?.family === "zimage" ? !o.zimage_trainer?.ready : !o.installed)} onClick={() => run(() => api.trainStart(c.id, { ...st, steps: o.presets[st.preset] ? undefined : st.steps, trigger, base_model_id: trainOn || undefined }))}>
              Start training</button>
            {trainModel?.family !== "zimage" && !o.installed && <span className="hint">{o.sdxl_trainer?.can_install
              ? "Get the look trainer first (the button at the top of this page)." : "Update Burrow first (Settings → Update)."}</span>}
            <span className="grow" />
            <button className="btn ghost" onClick={async () => {
              if (sure !== "discard") { setSure("discard"); return; }
              await api.trainDiscard(c.id).catch(() => {}); setS(null); onChanged();
            }}>{sure === "discard" ? "Press again to start over" : "Start over"}</button>
          </div>
          {sure === "discard" && <p className="hint">Start over forgets which pictures you picked. The pictures stay in your gallery.</p>}
        </div>
      )}

      {/* 4. training */}
      {s && (s.state === "preparing" || s.state === "training") && <Progress s={s} onCancel={async () => {
        if (sure !== "cancel") { setSure("cancel"); return; }
        await run(() => api.trainCancel(c.id));
      }} sure={sure === "cancel"} />}
    </div>
  );
}

function Progress({ s, onCancel, sure }: { s: TrainSession; onCancel: () => void; sure: boolean }) {
  const p = s.progress || {};
  const pct = p.steps ? Math.min(100, ((p.step || 0) / p.steps) * 100) : 0;
  return (
    <div style={{ marginTop: 14 }}>
      <p><b>Training {s.name}'s look.</b> You can leave this page, and even close the browser tab. Burrow keeps going and the bar at
        the top shows how far it is. Chat and pictures wait until it's done.</p>
      <div className="row"><span className="spinner" /><span className="grow">{p.phase || "Getting ready…"}
        {p.step ? ` Step ${p.step} of ${p.steps}.` : ""}{p.eta_s != null ? ` ${cap(minutes(p.eta_s))} left.` : ""}</span>
        <button className={"btn small" + (sure ? " danger" : "")} onClick={onCancel}>{sure ? "Press again to cancel" : "Cancel"}</button></div>
      <div className="progress" style={{ marginTop: 8 }}><div style={{ width: `${pct}%` }} /></div>
      <p className="hint">{s.image_count ? `${s.image_count} pictures. ` : ""}{s.elapsed_s ? `Running for ${minutes(s.elapsed_s).replace("about ", "")}. ` : ""}
        {p.loss != null ? `Learning score ${p.loss.toFixed(3)} (lower is better; it wobbles, that's normal).` : ""}</p>
      {sure && <p className="hint">Cancelling throws this training away. {s.name}'s current look stays as it is.</p>}
    </div>
  );
}

const cap = (t: string) => t.charAt(0).toUpperCase() + t.slice(1);

/** The SDXL look trainer: the Windows app sets it up on one press; the Docker version brings it with the update. */
function SdxlTrainerNotice({ o, onChanged, onError }: { o: TrainOverview; onChanged: () => void; onError: (e: string) => void }) {
  const t = o.sdxl_trainer;
  const working = t?.state === "working";
  useEffect(() => {
    if (!working) return;
    const id = setInterval(onChanged, 3000);
    return () => clearInterval(id);
  }, [working, onChanged]);
  if (!t?.can_install) {
    return <div className="notice">The trainer isn't in this copy of Burrow yet. Update Burrow from Settings → Update, then come back.</div>;
  }
  return (
    <div className="notice">Training looks for Illustrious, NoobAI, Pony and other SDXL-type models needs the look trainer
      (kohya-ss sd-scripts, a few hundred MB). It runs on the picture engine, so nothing else changes.
      {" "}{working
        ? <span><span className="spinner" /> {t.step}</span>
        : <button className="btn small primary" onClick={() => api.sdxlTrainerInstall().then(() => { onError(""); onChanged(); })
            .catch((e) => onError((e as Error).message))}>Get the trainer</button>}
      {t.error && <span className="hint"> {t.error}</span>}
    </div>
  );
}
