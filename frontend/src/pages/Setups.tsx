import { useCallback, useEffect, useState } from "react";
import { SetupCard } from "../components/RecommendedSetup";
import { RamPicksCard } from "../components/ChatPicks";
import { IconRefresh } from "../components/icons";
import { RecOverview, recApi } from "../recommend";
import { ErrorNote } from "../components/CopyForClaude";

export function SetupsPage({ go }: { go: (page: string, id?: string) => void }) {
  const [data, setData] = useState<RecOverview | null>(null);
  const [tier, setTier] = useState<string | undefined>(undefined);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback((o: { uncensored?: boolean; tier?: string; refresh?: boolean } = {}) => {
    setBusy(true);
    return recApi.overview(o).then((d) => { setData(d); setErr(""); }).catch((e) => setErr(e.message)).finally(() => setBusy(false));
  }, []);
  useEffect(() => { load(); }, [load]);

  const setUncensored = async (v: boolean) => {
    await recApi.setUncensored(v).catch(() => {});
    load({ uncensored: v, tier });
  };
  const pickTier = (t: string) => { setTier(t); load({ uncensored: data?.uncensored, tier: t }); };

  const tierInfo = data?.tiers.find((t) => t.id === data.tier);
  return (
    <>
      <div className="topbar"><h1>Recommended setups</h1></div>
      <div className="page narrow">
        <div className="stack">
          <p className="muted" style={{ marginTop: 0 }}>
            Not sure which models to get? Pick what you want to do and Burrow downloads the best models for your graphics card,
            with the right settings. The list is updated on GitHub as better models come out, and Burrow checks it every day.</p>
          {err && <ErrorNote>{err}</ErrorNote>}
          {data && <>
            <div className="setup-bar">
              <div className="seg" role="radiogroup" aria-label="Censorship">
                <button role="radio" aria-checked={!data.uncensored} className={!data.uncensored ? "on" : ""}
                  onClick={() => setUncensored(false)}>Standard</button>
                <button role="radio" aria-checked={data.uncensored} className={data.uncensored ? "on" : ""}
                  onClick={() => setUncensored(true)}>Uncensored</button>
              </div>
              <label className="row" style={{ gap: 6 }}>
                <span className="hint">Graphics card memory</span>
                <select value={data.tier} onChange={(e) => pickTier(e.target.value)}>
                  {data.tiers.map((t) => <option key={t.id} value={t.id}>
                    {t.label}{t.id === data.detected_tier ? " (your card)" : ""}</option>)}
                </select>
              </label>
              <button className="btn small ghost" disabled={busy} onClick={() => load({ uncensored: data.uncensored, tier, refresh: true })}
                title="Get the newest list from GitHub now"><IconRefresh className="ico" /> Check for newer picks</button>
            </div>
            <div className="hint">
              {data.detected_tier
                ? <>Your card: <b>{data.gpu_name}</b>. </>
                : <>Burrow couldn't read your graphics card, so pick its memory size above. </>}
              {data.tier !== data.detected_tier && tierInfo && <>Showing picks for {tierInfo.label} cards ({tierInfo.examples}). </>}
              <b>Standard</b> models keep the usual safety rules. <b>Uncensored</b> ones have them removed, for adult stories and pictures.
              {" "}List updated {data.updated} ({data.source === "downloaded" ? "newest from GitHub" : "built into this version"}).
            </div>
            {data.error && <div className="hint">{data.error}</div>}
            {data.newer.length > 0 && (
              <div className="notice warn">
                Better models are now recommended for: {data.newer.map((n) => n.label).join(", ")}. Install the updated setup below to get
                them. Your old models stay until you delete them on the Models page.
              </div>
            )}
            <div className="setup-grid">
              {data.projects.map((p) => (
                <SetupCard key={p.id + (p.setup?.id ?? "")} project={p} startHere={!!p.default}
                  onInstalled={() => load({ uncensored: data.uncensored, tier })} />
              ))}
            </div>
            <RamPicksCard picks={data.ram_picks || []} onStarted={() => load({ uncensored: data.uncensored, tier })} />
            <div className="row"><button className="btn ghost" onClick={() => go("models")}>See downloads on the Models page</button></div>
          </>}
          {!data && !err && <div className="empty"><span className="spinner" /> Loading…</div>}
        </div>
      </div>
    </>
  );
}
