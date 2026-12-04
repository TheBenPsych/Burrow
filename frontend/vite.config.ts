import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));

/**
 * v0.45.1: Three.js for pages the AI makes. Artifact previews have no internet, so a 3D page that loads Three.js from
 * a CDN stays black. Burrow ships its own copy of Three.js and the add-ons pages use most (plus whatever those
 * import), under /vendor/three/, and the preview swaps the CDN links for it (src/libraries.ts).
 */
const THREE_ADDONS = [
  "controls/OrbitControls.js", "controls/MapControls.js", "controls/PointerLockControls.js",
  "controls/FirstPersonControls.js", "controls/FlyControls.js", "controls/TrackballControls.js",
  "controls/TransformControls.js", "controls/DragControls.js",
  "math/ImprovedNoise.js", "math/SimplexNoise.js", "utils/BufferGeometryUtils.js", "utils/SkeletonUtils.js",
  "geometries/RoundedBoxGeometry.js", "geometries/ConvexGeometry.js", "geometries/ParametricGeometry.js",
  "geometries/TextGeometry.js",
  "objects/Sky.js", "objects/Water.js", "objects/Water2.js", "objects/Reflector.js", "objects/Refractor.js",
  "environments/RoomEnvironment.js", "lights/RectAreaLightUniformsLib.js",
  "postprocessing/EffectComposer.js", "postprocessing/RenderPass.js", "postprocessing/UnrealBloomPass.js",
  "postprocessing/ShaderPass.js", "postprocessing/OutputPass.js", "postprocessing/BokehPass.js",
  "postprocessing/SSAOPass.js", "postprocessing/FilmPass.js", "postprocessing/GlitchPass.js",
  "postprocessing/AfterimagePass.js", "postprocessing/SMAAPass.js",
  "shaders/FXAAShader.js", "shaders/VignetteShader.js", "shaders/GammaCorrectionShader.js",
  "shaders/RGBShiftShader.js", "shaders/CopyShader.js",
  "loaders/GLTFLoader.js", "loaders/FontLoader.js", "renderers/CSS2DRenderer.js", "renderers/CSS3DRenderer.js",
  "misc/GPUComputationRenderer.js", "modifiers/SimplifyModifier.js", "curves/NURBSCurve.js",
];

function threeVendor(): Plugin {
  const root = path.join(HERE, "node_modules", "three");
  const jsm = path.join(root, "examples", "jsm");
  const files = new Map<string, string>(); // served path -> file on disk
  const addAddon = (rel: string) => {
    const key = `addons/${rel}`;
    const abs = path.join(jsm, rel);
    if (files.has(key) || !existsSync(abs)) return;
    files.set(key, abs);
    const src = readFileSync(abs, "utf8");
    for (const m of src.matchAll(/(?:from|import)\s*['"](\.{1,2}\/[^'"]+)['"]/g)) {
      addAddon(path.posix.normalize(path.posix.join(path.posix.dirname(rel), m[1])));
    }
  };
  const collect = () => {
    if (files.size) return;
    files.set("three.module.js", path.join(root, "build", "three.module.min.js"));
    files.set("three.min.js", path.join(root, "build", "three.min.js"));
    THREE_ADDONS.forEach(addAddon);
  };
  return {
    name: "burrow-three-vendor",
    configureServer(server) {
      collect();
      server.middlewares.use("/vendor/three/", (req, res, next) => {
        const abs = files.get(decodeURIComponent((req.url || "").split("?")[0].replace(/^\//, "")));
        if (!abs) return next();
        res.setHeader("Content-Type", "text/javascript; charset=utf-8");
        res.end(readFileSync(abs));
      });
    },
    generateBundle() {
      collect();
      for (const [rel, abs] of files) this.emitFile({ type: "asset", fileName: `vendor/three/${rel}`, source: readFileSync(abs) });
      this.emitFile({ type: "asset", fileName: "vendor/three/list.json", source: JSON.stringify([...files.keys()]) });
    },
  };
}

export default defineConfig({
  plugins: [react(), threeVendor()],
  build: { outDir: "dist", emptyOutDir: true },
  server: { proxy: { "/api": "http://127.0.0.1:7700" } },
});
