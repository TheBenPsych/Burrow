// v0.81.2: "Recommended for your PC" at the top of Models → Get chat models, so the picks are where people look for
// models. Same list as the Recommended setups page (fetched from GitHub daily), chat models only.
import { useCallback, useEffect, useMemo, useState } from "react";
import { RamPick, RecOverview, RecPick, recApi } from "../recommend";
import "../setups.css";
import { IconCheck, IconDownload } from "./icons";
import { ErrorNote } from "./CopyForClaude";
import { useMemoryLimitChange } from "./MemorySlider";

const FIT: Record<string, string> = { fits: "Fits your card", tight: "Fits (just)", too_big: "Too big for your card" };

export function ChatPicks({ go, onStarted, external }: {
  go: (page: string, id?: string) => void; onStarted: () => void;
  external?: RecOverview;  // v1.1.0: inside Models → Recommended, which already has the card and Standard/Uncensored
}) {
  const [own, setData] = useState<RecOverview | null>(null);
  const data = external ?? own;
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState("");
  const [done, setDone] = useState<Record<string, string>>({});
  // Folded or open: saved in Burrow's own settings (not the browser), so it stays that way through updates.
  const [folded, setFolded] = useState<boolean | null>(null);

  const load = useCallback((uncensored?: boolean) =>
    recApi.overview(uncensored === undefined ? {} : { uncensored }).then(setData).catch((e) => setErr((e as Error).message)), []);
  useEffect(() => { if (!external) load(); }, [load, external]);
  useMemoryLimitChange(() => { if (!external) load(); });

  // Every chat model the setups recommend for this card, best (the default setup's) first, no repeats.
  const picks = useMemo(() => {
    const seen = new Set<string>();
    const out: { pick: RecPick; job: string }[] = [];
    const projects = [...(data?.projects || [])].sort((a, b) => Number(!!b.default) - Number(!!a.default));
    for (const p of projects) {
      const s = p.setup;
      if (!s) continue;
      for (const pick of [...s.picks, ...(s.alternatives || [])]) {
        if (pick.slot !== "chat" || pick.soon || seen.has(pick.key)) continue;
        seen.add(pick.key);
        out.push({ pick, job: p.label });
      }
    }
    return out.slice(0, 5);
  }, [data]);

  if (!data) return err ? <ErrorNote>{err}</ErrorNote> : null;
  const collapsed = !external && (folded ?? !!data.picks_collapsed);
  const toggle = () => {
    const v = !collapsed;
    setFolded(v);
    recApi.setPicksCollapsed(v).catch(() => {});
  };

  const get = async (key: string) => {
    setBusy(key); setErr("");
    try {
      const r = await recApi.getModel(key);
      setDone((d) => ({ ...d, [key]: r.state === "installed" ? "Already downloaded." : "Downloading. You can watch it at the top of this page." }));
      onStarted();
    } catch (e) { setErr((e as Error).message); }
    setBusy("");
  };
  const setUncensored = async (v: boolean) => { await recApi.setUncensored(v).catch(() => {}); load(v); };

  return (
    <div className={external ? "chat-picks bare" : "card chat-picks"} style={{ marginBottom: 18 }}>
      {!external && <><div className="row wrap" style={{ gap: 10, alignItems: "center", marginBottom: collapsed ? 0 : 6 }}>
        <button className="chat-picks-fold grow" aria-expanded={!collapsed} onClick={toggle}
          title={collapsed ? "Show the picks" : "Hide the picks (Burrow remembers this)"}>
          <span className={"chev" + (collapsed ? "" : " open")} aria-hidden>▸</span>
          <h2 style={{ margin: 0, fontSize: 17 }}>Recommended for your PC</h2>
          {collapsed && <span className="hint">{picks.length} pick{picks.length === 1 ? "" : "s"} hidden. Click to show.</span>}
        </button>
        {!collapsed && <div className="seg" role="radiogroup" aria-label="Censorship">
          <button role="radio" aria-checked={!data.uncensored} className={!data.uncensored ? "on" : ""} onClick={() => setUncensored(false)}>Standard</button>
          <button role="radio" aria-checked={data.uncensored} className={data.uncensored ? "on" : ""} onClick={() => setUncensored(true)}>Uncensored</button>
        </div>}
      </div>
      {!collapsed && <div className="hint" style={{ marginBottom: 8 }}>
        {data.detected_tier ? <>Picked for your <b>{data.gpu_name}</b>. </> : <>Burrow couldn't read your graphics card, so these are for {data.tiers.find((t) => t.id === data.tier)?.label ?? data.tier} cards. </>}
        The list is updated on GitHub as better models come out (last update {data.updated}).
      </div>}</>}
      {err && <ErrorNote>{err}</ErrorNote>}
      {!collapsed && <>
      <div className="setup-picks">
        <div className="lbl">Fits on your graphics card: fastest</div>
        {picks.length === 0 && <div className="hint">No chat picks for this card yet.</div>}
        {picks.map(({ pick: p, job }, i) => (
          <div key={p.key} className="setup-pick">
            <div className="row wrap" style={{ gap: 8 }}>
              <a className="pick-name" href={p.link || undefined} target="_blank" rel="noreferrer">{p.name}</a>
              {i === 0 && <span className="badge accent">Best pick</span>}
              {p.quant && <span className="badge" title="Size option (quantization)">{p.quant}</span>}
              <span className="badge">{p.size_gb.toFixed(1)} GB file</span>
              {FIT[p.fit] && <span className={"badge " + p.fit} title="Worked out for your graphics card">
                {FIT[p.fit]}{p.card_gb ? ` · about ${p.card_gb.toFixed(0)} GB` : ""}</span>}
              <span className="grow" />
              {p.installed ? <span className="badge fits"><IconCheck className="ico" /> Downloaded</span>
                : p.fit !== "too_big" && <button className={"btn small" + (i === 0 ? " primary" : "")} disabled={busy === p.key}
                  onClick={() => get(p.key)}><IconDownload /> {busy === p.key ? "Starting…" : "Get"}</button>}
            </div>
            <div className="sub">{p.why}{i > 0 ? "" : ` Good for: ${job}.`}</div>
            {done[p.key] && <div className="hint"><IconDownload className="ico" /> {done[p.key]}</div>}
          </div>
        ))}
      </div>
      <RamPicks picks={data.ram_picks || []} busy={busy} done={done} get={get} />
      {!external && <div className="row" style={{ marginTop: 6 }}>
        <button className="btn small ghost" onClick={() => go("models", "setups")}>See full setups (chat + pictures)</button>
      </div>}
      </>}
    </div>
  );
}

/** "Uses your graphics card and RAM together" picks (also on the Recommended setups page). */
export function RamPicks({ picks, busy, done, get }: {
  picks: RamPick[]; busy: string; done: Record<string, string>; get: (key: string) => void;
}) {
  if (!picks.length) return null;
  return (
    <div className="setup-picks">
        <div className="lbl">Uses your graphics card and RAM together: smarter, a little slower</div>
        {picks.map((p: RamPick, i) => (
          <div key={"ram" + p.key} className="setup-pick">
            <div className="row wrap" style={{ gap: 8 }}>
              <a className="pick-name" href={p.link || undefined} target="_blank" rel="noreferrer">{p.name}</a>
              {i === 0 && p.ram_ok && <span className="badge accent">Best quality</span>}
              {p.quant && <span className="badge" title="Size option (quantization)">{p.quant}</span>}
              <span className="badge">{p.size_gb.toFixed(1)} GB file</span>
              {p.ram_ok
                ? <span className="badge tight" title="Part of its experts sit in normal RAM">{p.ram_gb > 0 ? `About ${(p.card_gb || 0).toFixed(0)} GB on your card + ${p.ram_gb.toFixed(0)} GB in RAM` : "Fits on your card"}</span>
                : <span className="badge too_big">Needs more RAM than this PC has{p.ram_total_gb ? ` (${p.ram_total_gb} GB)` : ""}</span>}
              <span className="grow" />
              {p.installed ? <span className="badge fits"><IconCheck className="ico" /> Downloaded</span>
                : p.ram_ok && <button className="btn small" disabled={busy === p.key}
                  onClick={() => get(p.key)}><IconDownload /> {busy === p.key ? "Starting…" : "Get"}</button>}
            </div>
            <div className="sub">{p.why}{p.speed ? ` ${p.speed}` : ""}</div>
            {done[p.key] && <div className="hint"><IconDownload className="ico" /> {done[p.key]}</div>}
          </div>
        ))}
        <div className="hint">Keep a browser with lots of tabs closed while these run: they share your normal RAM.</div>
      </div>
  );
}

/** RamPicks with its own Get buttons, for pages that don't have them. */
export function RamPicksCard({ picks, onStarted }: { picks: RamPick[]; onStarted?: () => void }) {
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [done, setDone] = useState<Record<string, string>>({});
  if (!picks.length) return null;
  const get = async (key: string) => {
    setBusy(key); setErr("");
    try {
      const r = await recApi.getModel(key);
      setDone((d) => ({ ...d, [key]: r.state === "installed" ? "Already downloaded." : "Downloading. Watch it on the Models page." }));
      onStarted?.();
    } catch (e) { setErr((e as Error).message); }
    setBusy("");
  };
  return (
    <div className="card setup-card">
      <h2>Bigger and smarter: uses your RAM too</h2>
      <div className="hint">These don't fit on your graphics card alone, so Burrow keeps part of them in normal RAM. They write
        better and run a little slower. The picks above fit on the card and are the fastest.</div>
      {err && <ErrorNote>{err}</ErrorNote>}
      <RamPicks picks={picks} busy={busy} done={done} get={get} />
    </div>
  );
}
