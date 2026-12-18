import { useEffect, useState } from "react";
import { ApiError, InstalledModel, LoadPlan, SystemInfo, api, fmtGB, req } from "../api";
import { sortModels } from "../pages/Models";
import { ProblemDetails } from "./ChatKit";
import { Dropdown, MenuItem, MenuLine } from "./Menu";
import { GpuMeter } from "./GpuMeter";
import { IconBox, IconCheck, IconChevronDown, IconChevronRight, IconChip, IconPower } from "./icons";

const CTX_CHOICES = [4096, 8192, 16384, 32768, 65536, 131072];

/** A plain description of what a model is good at, from its name and size (like Claude's model menu). */
/** v0.58.0 real speed, timed on this PC as the model is used. */
function speedNote(r?: { words_s?: number; load_s?: number }, tested?: number): string {
  const words = r?.words_s ?? (tested ? Math.round(tested * 0.75) : 0);
  return (words ? ` · ${words} words/s` : "") + (r?.load_s ? ` · loads in ${r.load_s} s` : "");
}

export function describe(m: InstalledModel): string {
  const n = `${m.name} ${m.repo}`.toLowerCase();
  const b = Number((n.match(/(\d+(?:\.\d+)?)\s*b\b/) || [])[1] || 0);
  const parts: string[] = [];
  if (/coder|code|devstral|starcoder/.test(n)) parts.push("Best for code");
  else if (/story|rp|roleplay|writer|mag-?mell|cydonia|nemo/.test(n)) parts.push("Best for stories");
  else if (b >= 24) parts.push("Smartest, for hard questions");
  else if (b && b <= 10) parts.push("Fast, for everyday chat");
  else parts.push("Good all-rounder");
  if (/abl|uncensor|heretic|derestrict/.test(n)) parts.push("answers anything");
  if (m.can_see) parts.push("can see pictures");
  return parts.join(", ");
}

const short = (name: string) => name.replace(/-GGUF$/i, "").replace(/[-_.]?(Q\d[_A-Z0-9]*|IQ\d[_A-Z0-9]*)$/i, "");

/** Claude-style model button next to Send: the loaded model's name, a menu to switch, and memory size. */
/** v0.77.0 a plain fit tag from the model's size and this PC's graphics card. Loading still goes through the fit checks. */
export function fitTag(m: InstalledModel, sys: SystemInfo | null): { t: string; cls: string } | null {
  if (m.unsupported) return { t: "Won't run", cls: "bad" };
  const total = sys?.gpu?.available ? sys.gpu.total_mb || 0 : 0;
  if (!total || !m.need_mb) return null;
  const room = total - (sys?.safety_mb || 0);
  if (m.need_mb <= room * 0.85) return { t: "Fits", cls: "ok" };
  // v0.91.5: the loaded model already runs whole on the card, so it plainly fits (it was "Tight fit" at 20.3 of 24 GB)
  const llm = sys?.llm;
  if (llm?.model_id === m.id && llm.state === "ready" && (llm.gpu_layers ?? -1) < 0 && !llm.cpu_moe)
    return { t: "Fits", cls: "ok" };
  if (m.need_mb <= room) return { t: "Tight fit", cls: "warn" };
  return { t: "Needs RAM too", cls: "bad" };
}

const TOP = 4;
function gpuLine(sys: SystemInfo | null): string {
  if (!sys) return "Connecting…";
  const g = sys.gpu;
  if (g.available) return `${fmtGB(g.used_mb || 0)} of ${fmtGB(g.total_mb || 0)} in use`;
  const r = sys.ram;
  return r?.total_mb ? `RAM ${fmtGB(r.total_mb - r.available_mb)} of ${fmtGB(r.total_mb)}` : "No graphics card found";
}  // models shown before "More models" (like Claude's menu)

export function ModelMenu({ sys, refresh, onGoModels, think, onThink }: { sys: SystemInfo | null; refresh: () => void; onGoModels: () => void;
  /** v0.77.0 Think longer, inside the model menu like Claude's. Only in a chat. */ think?: "auto" | "on" | "off"; onThink?: (on: boolean) => void }) {
  const [moreOpen, setMoreOpen] = useState(false);
  const [gpuOpen, setGpuOpen] = useState(false);
  const [models, setModels] = useState<InstalledModel[] | null>(null);
  const [ctx, setCtx] = useState(8192);
  const [busy, setBusy] = useState("");
  const [problem, setProblem] = useState<{ id: string; msg: string; log?: string; plan?: LoadPlan } | null>(null);
  const llm = sys?.llm;
  const [roles, setRoles] = useState<Record<string, string>>({});
  const [real, setReal] = useState<Record<string, { words_s?: number; load_s?: number }>>({});
  const reload = () => {
    req<Record<string, { words_s?: number; load_s?: number }>>("GET", "/api/speed/real").then(setReal).catch(() => {});
    api.models().then((m) => setModels(sortModels(m))).catch(() => setModels([]));
    req<{ roles: Record<string, string> }>("GET", "/api/team").then((t) => setRoles(t.roles)).catch(() => {});
  };
  useEffect(() => {
    reload();
    api.settings().then((s) => setCtx((c) => llm?.ctx || s.default_ctx || c)).catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => { if (llm?.ctx) setCtx(llm.ctx); }, [llm?.ctx]);

  const load = async (id: string, c = ctx, layers?: number | null) => {
    setBusy(id); setProblem(null);
    try { await api.load(id, c, layers); setCtx(c); }
    catch (e) {
      const err = e as ApiError;
      if (err.code !== "superseded") setProblem({ id, msg: err.message, log: err.details?.log,
        plan: err.code === "too_big" || err.code === "ram_short" ? err.details : undefined });
    } finally { setBusy(""); refresh(); }
  };
  const unload = async () => { setBusy("unload"); try { await api.unload(); } finally { setBusy(""); refresh(); } };

  if (models && models.length === 0) return <button className="model-btn get" onClick={onGoModels}>Get a chat model</button>;
  const loading = !!busy || llm?.state === "loading";
  const current = models?.find((m) => m.id === llm?.model_id);
  const label = loading ? "Loading…" : llm?.state === "ready" ? short(llm.model_name || current?.name || "Model")
    : sys?.chat_swapped_out ? "Resting" : "Pick a model";
  return (
    <>
      <Dropdown up align="right" className="model-dd" btnClass={"model-btn" + (llm?.state === "ready" ? "" : " none")}
        title="Choose the chat model" onOpenChange={(o) => { if (o) reload(); else { setMoreOpen(false); setGpuOpen(false); } }}
        trigger={<>{loading && <span className="spinner" />}<span className="mb-name">{label}</span><IconChevronDown className="ico" /></>}>
        {(close) => <div className="model-menu">
          {Object.values(roles).some(Boolean) && <><div className="mm-roles" role="group" aria-label="Roles">
            {([["smart", "Smart"], ["fast", "Fast"], ["writer", "Writer"]] as const).filter(([k]) => roles[k]).map(([k, name]) => {
              const id = roles[k];
              const on = id === llm?.model_id && llm?.state === "ready";
              const nm = models?.find((x) => x.id === id)?.name || "";
              return <button key={k} className={"mm-role" + (on ? " on" : "")} disabled={loading} title={nm}
                onClick={() => { if (!on) load(id); close(); }}><b>{name}</b><small>{short(nm)}</small></button>;
            })}
          </div><MenuLine /></>}
          {(() => {
            const all = models || [];
            const onId = llm?.state === "ready" ? llm.model_id : "";
            const top = all.filter((m) => m.id === onId || m.meta?.favorite).concat(all).filter((m, i, a) => a.indexOf(m) === i).slice(0, TOP);
            const rest = all.filter((m) => !top.includes(m));
            const row = (m: InstalledModel) => {
              const on = m.id === onId;
              const fit = fitTag(m, sys);
              return (
                <button key={m.id} className={"mi model-item" + (on ? " picked" : "")} disabled={loading}
                  onClick={() => { if (!on) { load(m.id); } close(); }}>
                  <span className="mi-txt"><span className="mm-name">{m.meta?.favorite ? "★ " : ""}{short(m.name)}
                    {fit && <span className={"fit-tag " + fit.cls} title="How it fits your graphics card. Burrow checks again before loading.">{fit.t}</span>}</span>
                    <small>{describe(m)}{speedNote(real[m.id], m.meta?.speed?.tok_s)} · {fmtGB(m.need_mb)}</small></span>
                  {on ? <IconCheck className="ico mm-check" /> : busy === m.id ? <span className="spinner" /> : null}
                </button>
              );
            };
            return <>
              {top.map(row)}
              {rest.length > 0 && <button className={"mi mm-more" + (moreOpen ? " open" : "")} aria-expanded={moreOpen} onClick={() => setMoreOpen((o) => !o)}>
                <span className="mi-txt">More models<small>{rest.length} more on this PC</small></span><IconChevronRight className="ico chev" /></button>}
              {moreOpen && <div className="mm-rest">{rest.map(row)}</div>}
            </>;
          })()}
          {onThink && <><MenuLine />
            <label className="mi mm-think" title="The AI thinks it through before answering. Slower, better for hard questions.">
              <span className="mi-txt">Think longer<small>{think === "auto" ? "Now: decides by itself" : "Slower, better for hard questions"}</small></span>
              <span className="switch"><input type="checkbox" role="switch" aria-label="Think longer" checked={think === "on"} onChange={(e) => onThink(e.target.checked)} /><span /></span>
            </label></>}
          <MenuLine />
          <div className="mm-ctx">
            <span>Memory size</span>
            <select aria-label="Memory size" value={ctx} disabled={loading}
              onChange={(e) => { const c = +e.target.value; setCtx(c); if (llm?.model_id && llm.state === "ready") { close(); load(llm.model_id, c); } }}
              title="How much of the conversation the model can remember at once. Bigger uses more graphics memory.">
              {[...new Set([...CTX_CHOICES, llm?.ctx || 0])].filter(Boolean).sort((a, b) => a - b).map((c) => <option key={c} value={c}>{c / 1024}k</option>)}
            </select>
          </div>
          {llm?.state === "ready" && <MenuItem icon={<IconPower />} onClick={() => { close(); unload(); }} hint="Free your graphics card">Unload</MenuItem>}
          <MenuItem icon={<IconBox />} onClick={() => { close(); onGoModels(); }}>Get more models</MenuItem>
          {/* v1.0 the graphics card and memory meter moved here from the bottom of the sidebar */}
          <button className={"mi mm-more" + (gpuOpen ? " open" : "")} aria-expanded={gpuOpen} onClick={() => setGpuOpen((o) => !o)}>
            <IconChip className="ico" /><span className="mi-txt">Graphics card and memory<small>{gpuLine(sys)}</small></span><IconChevronRight className="ico chev" /></button>
          {gpuOpen && <div className="mm-gpu"><GpuMeter sys={sys} refresh={refresh} /></div>}
        </div>}
      </Dropdown>
      {problem && (
        <div className="model-problem notice warn" role="alert">
          <div className="mp-msg">{problem.msg}</div>
          {problem.log && <ProblemDetails text={problem.log} />}
          <div className="row wrap" style={{ marginTop: 8 }}>
            {problem.plan?.suggested_ctx && <button className="btn small" onClick={() => load(problem.id, problem.plan!.suggested_ctx!)}>
              Use {problem.plan.suggested_ctx / 1024}k memory instead</button>}
            {problem.plan?.partial_layers != null && problem.plan.partial_layers > 0 && (
              <button className="btn small" onClick={() => load(problem.id, ctx, problem.plan!.partial_layers)}
                title={`Borrows normal RAM for the part that doesn't fit (about ${fmtGB(problem.plan.ram_needed_mb || 0)}). Works, but replies are much slower.`}>Load partly on CPU (slower)</button>)}
            {problem.plan?.ram_short && <div className="muted" style={{ width: "100%" }}>Borrowing normal RAM isn't offered: your PC doesn't have enough free RAM right now, and it could freeze.</div>}
            <button className="btn small ghost" onClick={() => setProblem(null)}>Dismiss</button>
          </div>
        </div>
      )}
    </>
  );
}
