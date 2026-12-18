import { useCallback, useEffect, useRef, useState } from "react";
import { api, imageUrl, req } from "../api";
import { Modal } from "./Modal";
import { ErrorNote } from "./CopyForClaude";
import { KitCard, KitStatus } from "./KitCard";

type Fig = { id: string; kind: "3d" | "skin"; file: string; title: string; image_id: string; params: { triangles?: number; height_mm?: number } };
type Model3D = KitStatus & { best: string };  // v0.99.0: TRELLIS.2 or Hunyuan3D 2.1
type Detail = Partial<KitStatus> & { available: boolean; why?: string };
type Job = { id: string; state: string; status: string; error: string; result?: Fig | null };
const LIVE = ["queued", "preparing", "running"];
const fileUrl = (f: Fig, extra = "") => `/api/figures/${f.id}/file${extra}`;

/** v0.40.0: a character as a 3D figure (GLB to spin, STL to print) or as a Minecraft skin, from one picture. */
export function FigureDialog({ imageId, characterId, start, onClose }: {
  imageId: string; characterId?: string; start?: "3d" | "skin"; onClose: () => void;
}) {
  const [tab, setTab] = useState<"3d" | "skin">(start || "skin");
  const [kit, setKit] = useState<KitStatus | null>(null);
  const [models, setModels] = useState<Model3D[]>([]);
  const [model, setModel] = useState("");
  const [detailKit, setDetailKit] = useState<Detail | null>(null);
  const [sharpen, setSharpen] = useState(true);
  const [job, setJob] = useState<Job | null>(null);
  const [fig, setFig] = useState<Fig | null>(null);
  const [height, setHeight] = useState(100);
  const [detail, setDetail] = useState<"normal" | "high">("normal");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const load = useCallback(() => req<{ kit: KitStatus; models: Model3D[]; detail: Detail }>("GET", "/api/figures/status").then((r) => {
    const ready = r.models.filter((m) => m.ready);
    // "kit" stands for "a 3D model is ready" (the first one ready, else the suggested one)
    setKit(ready[0] || r.models[0] || r.kit); setModels(r.models); setDetailKit(r.detail);
    setModel((m) => m && ready.some((x) => x.key === m) ? m : (ready[0]?.key || ""));
  }).catch((e) => setErr(e.message)), []);
  useEffect(() => { load(); }, [load]);
  const live = !!job && LIVE.includes(job.state);
  useEffect(() => {
    if (!live && !kit?.downloading) return;
    const t = setInterval(() => {
      if (job && live) req<Job[]>("GET", "/api/figures/jobs").then((js) => {
        const j = js.find((x) => x.id === job.id);
        if (j) { setJob(j); if (j.state === "done" && j.result) setFig(j.result); }
      }).catch(() => {});
      if (kit?.downloading) load();
    }, 1500);
    return () => clearInterval(t);
  }, [live, job, kit?.downloading, load]);

  const skin = async () => {
    setBusy(true); setErr("");
    try { setFig(await req<Fig>("POST", "/api/figures/skin", { image_id: imageId, character_id: characterId || "" })); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const shape = async () => {
    setBusy(true); setErr(""); setFig(null);
    try { setJob(await req<Job>("POST", "/api/figures/3d", { image_id: imageId, character_id: characterId || "", height_mm: height, detail,
      model, detail_pass: sharpen && !!detailKit?.ready })); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const shown = fig && fig.kind === tab ? fig : null;

  return (
    <Modal title="3D figure and Minecraft skin" onClose={onClose} wide>
      <div className="seg" style={{ maxWidth: 420, marginBottom: 12 }}>
        <button className={tab === "skin" ? "on" : ""} onClick={() => setTab("skin")}>Minecraft skin</button>
        <button className={tab === "3d" ? "on" : ""} onClick={() => setTab("3d")}>3D figure</button>
      </div>
      <div className="row" style={{ gap: 16, alignItems: "flex-start", flexWrap: "wrap" }}>
        <div style={{ width: 150 }}>
          <img src={imageUrl(imageId)} alt="" style={{ width: 150, borderRadius: 10 }} />
          <div className="hint">Works best with a full-body picture, standing, facing you, arms a little away from the body.</div>
        </div>
        <div className="grow" style={{ minWidth: 280 }}>
          {tab === "skin" && <>
            <p className="muted" style={{ marginTop: 0 }}>Turns the picture into a 64×64 Minecraft skin in a second. No download needed.</p>
            {!shown && <button className="btn primary" disabled={busy} onClick={skin}>{busy ? <><span className="spinner" /> Making…</> : "Make the skin"}</button>}
            {shown && <>
              <SkinView url={fileUrl(shown)} />
              <div className="row wrap" style={{ gap: 8, marginTop: 8 }}>
                <a className="btn small primary" href={fileUrl(shown, "?download=true")}>Download skin (.png)</a>
                <button className="btn small ghost" onClick={skin}>Make it again</button>
              </div>
              <ol className="hint" style={{ paddingLeft: 18 }}>
                <li>Open the Minecraft Launcher and click <strong>Skins</strong> (Java Edition) or <strong>Dressing Room</strong> (Bedrock).</li>
                <li>Click <strong>New skin</strong> → <strong>Browse</strong>, pick the .png you downloaded, choose <strong>Classic</strong> arms, and save.</li>
                <li>For a mod, put the .png in your mod's <code>textures/entity</code> folder.</li>
              </ol>
            </>}
          </>}
          {tab === "3d" && <>
            {kit && !kit.ready && <>
              <p className="muted" style={{ marginTop: 0 }}>Pick a 3D model to get. TRELLIS.2 is the one to start with.</p>
              {models.map((m, i) => <div key={m.key} style={{ marginBottom: 8 }}>
                <div className="hint" style={{ marginBottom: 4 }}><b>{m.label}</b>: {m.best}</div>
                <KitCard kit={m} installUrl={`/api/figures/install?model=${m.key}`} onChanged={load} primary={i === 0} /></div>)}
            </>}
            {kit?.ready && !live && !shown && <>
              {models.filter((m) => m.ready).length > 1 && <div className="row wrap" style={{ gap: 6, marginBottom: 8 }}>
                <span className="hint">3D model:</span>
                {models.filter((m) => m.ready).map((m) => <button key={m.key} className={"chip" + (model === m.key ? " on" : "")}
                  onClick={() => setModel(m.key)}>{m.label}</button>)}</div>}
              <p className="muted" style={{ marginTop: 0 }}>{model === "trellis2"
                ? "Makes the 3D model, with its colours, from the picture. Takes a few minutes."
                : "Makes the figure's shape (grey, no colours) from the picture. Takes about 1 to 3 minutes."}</p>
              {detailKit?.available && detailKit.ready && <label className="row" style={{ gap: 6, marginBottom: 6 }}>
                <input type="checkbox" checked={sharpen} onChange={(e) => setSharpen(e.target.checked)} /> Sharpen the shape (detail pass, a little slower)</label>}
              {detailKit?.available && !detailKit.ready && <details className="hint" style={{ marginBottom: 8 }}>
                <summary>Sharper shapes for printing (detail pass)</summary>
                <KitCard kit={detailKit as KitStatus} installUrl="/api/figures/install?model=detail" onChanged={load} /></details>}
              <div className="row wrap" style={{ gap: 14, alignItems: "flex-end" }}>
                <label className="field" style={{ width: 200 }}><span>Printed height: {height} mm</span>
                  <input type="range" min={30} max={300} step={10} value={height} onChange={(e) => setHeight(Number(e.target.value))} /></label>
                <label className="row" style={{ gap: 6 }}><input type="checkbox" checked={detail === "high"}
                  onChange={(e) => setDetail(e.target.checked ? "high" : "normal")} /> Extra detail (slower)</label>
              </div>
              <button className="btn primary" style={{ marginTop: 10 }} disabled={busy} onClick={shape}>
                {busy ? <><span className="spinner" /> Starting…</> : "Make the 3D figure"}</button>
            </>}
            {live && <div className="row" style={{ gap: 10 }}><span className="spinner" /><span className="grow">{job!.status}</span>
              <button className="btn small ghost" onClick={() => req("POST", `/api/figures/jobs/${job!.id}/cancel`)}>Stop</button></div>}
            {job?.state === "error" && <ErrorNote>{job.error}</ErrorNote>}
            {shown && <>
              <ModelView url={fileUrl(shown)} />
              <div className="row wrap" style={{ gap: 8, marginTop: 8 }}>
                <a className="btn small primary" href={fileUrl(shown, "?fmt=stl&download=true")}>Download for 3D printing (.stl)</a>
                <a className="btn small" href={fileUrl(shown, "?fmt=3mf&download=true")}>Download for slicers (.3mf)</a>
                <a className="btn small" href={fileUrl(shown, "?download=true")}>Download 3D model (.glb)</a>
                <button className="btn small ghost" onClick={() => { setFig(null); setJob(null); }}>Make another</button>
              </div>
              <div className="hint">Drag to turn it around. The .glb opens in Windows' 3D Viewer and Blender; the .stl goes into your
                3D printer's slicer ({shown.params.height_mm || height} mm tall).</div>
            </>}
          </>}
          {err && <ErrorNote>{err}</ErrorNote>}
        </div>
      </div>
    </Modal>
  );
}

function SkinView({ url }: { url: string }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    let gone = false;
    let viewer: { dispose: () => void } | null = null;
    import("skinview3d").then((sv) => {
      if (gone || !ref.current) return;
      const v = new sv.SkinViewer({ canvas: ref.current, width: 300, height: 340, skin: url, model: "default" });
      v.autoRotate = true;
      v.animation = new sv.WalkingAnimation();
      viewer = v;
    }).catch(() => {});
    return () => { gone = true; viewer?.dispose(); };
  }, [url]);
  return <canvas ref={ref} style={{ borderRadius: 10, background: "var(--panel-2)" }} />;
}

/** A GLB that spins (v0.70.0: shows vertex colours and plays an animation by name when it has one). */
export function ModelView({ url, clip }: { url: string; clip?: string }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let gone = false;
    let stop = () => {};
    (async () => {
      const THREE = await import("three");
      const { GLTFLoader } = await import("three/examples/jsm/loaders/GLTFLoader.js");
      const { OrbitControls } = await import("three/examples/jsm/controls/OrbitControls.js");
      const el = ref.current;
      if (gone || !el) return;
      const w = el.clientWidth || 420, h = 360;
      const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
      renderer.setPixelRatio(window.devicePixelRatio);
      renderer.setSize(w, h);
      el.appendChild(renderer.domElement);
      const scene = new THREE.Scene();
      const camera = new THREE.PerspectiveCamera(35, w / h, 0.01, 100);
      scene.add(new THREE.HemisphereLight(0xffffff, 0x444444, 1.6));
      const sun = new THREE.DirectionalLight(0xffffff, 1.4);
      sun.position.set(2, 3, 2);
      scene.add(sun);
      const controls = new OrbitControls(camera, renderer.domElement);
      controls.autoRotate = true;
      const gltf = await new GLTFLoader().loadAsync(url);
      if (gone) { renderer.dispose(); return; }
      const mat = new THREE.MeshStandardMaterial({ color: 0xd8c8b8, roughness: 0.6 });
      const painted = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.75, side: THREE.DoubleSide });
      gltf.scene.traverse((o) => {
        const m = o as THREE.Mesh;
        if (m.isMesh) m.material = m.geometry.getAttribute("color") ? painted : mat;
      });
      const mixer = new THREE.AnimationMixer(gltf.scene);
      const anim = gltf.animations.find((a) => a.name === clip) || (clip ? undefined : gltf.animations[0]);
      if (anim) mixer.clipAction(anim).play();
      const clock = new THREE.Clock();
      const box = new THREE.Box3().setFromObject(gltf.scene);
      const size = box.getSize(new THREE.Vector3()).length() || 1;
      const center = box.getCenter(new THREE.Vector3());
      gltf.scene.position.sub(center);
      scene.add(gltf.scene);
      camera.position.set(0, size * 0.2, size * 1.6);
      controls.update();
      let raf = 0;
      const tick = () => { mixer.update(clock.getDelta()); controls.update(); renderer.render(scene, camera); raf = requestAnimationFrame(tick); };
      tick();
      stop = () => { cancelAnimationFrame(raf); controls.dispose(); renderer.dispose(); renderer.domElement.remove(); };
    })().catch(() => {});
    return () => { gone = true; stop(); };
  }, [url, clip]);
  return <div ref={ref} style={{ width: "100%", height: 360, borderRadius: 10, background: "var(--panel-2)", overflow: "hidden" }} />;
}

/** Characters page: draws a full-body picture of them first (their locked look), then opens the figure dialog. */
export function CharacterFigureButton({ characterId, disabled }: { characterId: string; disabled?: boolean }) {
  const [jobId, setJobId] = useState<string | null>(null);
  const [imageId, setImageId] = useState<string | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    if (!jobId) return;
    const t = setInterval(async () => {
      const j = (await api.imageJobs().catch(() => [])).find((x) => x.id === jobId);
      if (!j) return;
      if (j.state === "done") { setJobId(null); if (j.images[0]) setImageId(j.images[0].id); }
      if (j.state === "error" || j.state === "cancelled") { setJobId(null); setErr(j.error || j.status); }
    }, 1200);
    return () => clearInterval(t);
  }, [jobId]);
  const go = async () => {
    setErr("");
    try {
      const j = await api.characterPicture(characterId, { batch: 1, new_seed: true,
        prompt: "full body, standing, facing viewer, front view, arms slightly away from body, feet visible, plain white background" });
      setJobId(j.id);
    } catch (e) { setErr((e as Error).message); }
  };
  return <>
    <button className="btn ghost" disabled={disabled || !!jobId} onClick={go}
      title="Draws a full-body picture of them, then makes a Minecraft skin or a 3D figure from it">
      {jobId ? <><span className="spinner" /> Drawing them…</> : "Minecraft skin / 3D figure"}</button>
    {err && <ErrorNote>{err}</ErrorNote>}
    {imageId && <FigureDialog imageId={imageId} characterId={characterId} onClose={() => setImageId(null)} />}
  </>;
}
