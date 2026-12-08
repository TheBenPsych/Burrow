// v0.81.2: "Recommended for your PC" at the top of Models → Get chat models, so the picks are where people look for
// models. Same list as the Recommended setups page (fetched from GitHub daily), chat models only.
import { useCallback, useEffect, useMemo, useState } from "react";
import { RecOverview, RecPick, recApi } from "../recommend";
import "../setups.css";
import { IconCheck, IconDownload } from "./icons";
import { ErrorNote } from "./CopyForClaude";

const FIT: Record<string, string> = { fits: "Fits your card", tight: "Fits (just)", too_big: "Too big for your card" };

export function ChatPicks({ go, onStarted }: { go: (page: string, id?: string) => void; onStarted: () => void }) {
  const [data, setData] = useState<RecOverview | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState("");
  const [done, setDone] = useState<Record<string, string>>({});

  const load = useCallback((uncensored?: boolean) =>
    recApi.overview(uncensored === undefined ? {} : { uncensored }).then(setData).catch((e) => setErr((e as Error).message)), []);
  useEffect(() => { load(); }, [load]);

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
    <div className="card" style={{ marginBottom: 18 }}>
      <div className="row wrap" style={{ gap: 10, alignItems: "center", marginBottom: 6 }}>
        <h2 className="grow" style={{ margin: 0, fontSize: 17 }}>Recommended for your PC</h2>
        <div className="seg" role="radiogroup" aria-label="Censorship">
          <button role="radio" aria-checked={!data.uncensored} className={!data.uncensored ? "on" : ""} onClick={() => setUncensored(false)}>Standard</button>
          <button role="radio" aria-checked={data.uncensored} className={data.uncensored ? "on" : ""} onClick={() => setUncensored(true)}>Uncensored</button>
        </div>
      </div>
      <div className="hint" style={{ marginBottom: 8 }}>
        {data.detected_tier ? <>Picked for your <b>{data.gpu_name}</b>. </> : <>Burrow couldn't read your graphics card, so these are for {data.tiers.find((t) => t.id === data.tier)?.label ?? data.tier} cards. </>}
        The list is updated on GitHub as better models come out (last update {data.updated}).
      </div>
      {err && <ErrorNote>{err}</ErrorNote>}
      <div className="setup-picks">
        {picks.length === 0 && <div className="hint">No chat picks for this card yet.</div>}
        {picks.map(({ pick: p, job }, i) => (
          <div key={p.key} className="setup-pick">
            <div className="row wrap" style={{ gap: 8 }}>
              <a className="pick-name" href={p.link || undefined} target="_blank" rel="noreferrer">{p.name}</a>
              {i === 0 && <span className="badge accent">Best pick</span>}
              {p.quant && <span className="badge" title="Size option (quantization)">{p.quant}</span>}
              <span className="badge">{p.size_gb.toFixed(1)} GB file</span>
              {FIT[p.fit] && <span className={"badge " + p.fit}>{FIT[p.fit]}</span>}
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
      <div className="row" style={{ marginTop: 6 }}>
        <button className="btn small ghost" onClick={() => go("setups")}>See full setups (chat + pictures)</button>
      </div>
    </div>
  );
}
