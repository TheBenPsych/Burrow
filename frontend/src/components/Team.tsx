import { useEffect, useState } from "react";
import { InstalledModel, api, fmtGB, req } from "../api";
import { ErrorNote } from "./CopyForClaude";
import { toast } from "./Toast";

// v0.27.0: model teamwork. A small helper model on the processor for quick jobs, and Smart / Fast / Writer roles.

type Team = {
  helper: { state: string; model_id: string | null; model_name: string | null; error: string; picked: string };
  helper_choices: { id: string; name: string; size_bytes: number }[];
  recommended_helper: { repo: string; name: string; size_gb: number };
  roles: { smart: string; fast: string; writer: string }; roles_auto: boolean; threads: number;
};
const team = {
  get: () => req<Team>("GET", "/api/team"),
  put: (b: Partial<{ helper_model: string; roles: Partial<Team["roles"]>; roles_auto: boolean }>) => req<Team>("PUT", "/api/team", b),
  test: () => req<{ ok: boolean; seconds: number; sample: string }>("POST", "/api/team/helper/test"),
};
const ROLE_INFO: [keyof Team["roles"], string, string][] = [
  ["smart", "Smart", "Hard questions, plans, code"],
  ["fast", "Fast", "Quick everyday chat"],
  ["writer", "Writer", "Stories and role-play"],
];

export function TeamCard({ go }: { go?: (page: string, id?: string) => void }) {
  const [t, setT] = useState<Team | null>(null);
  const [models, setModels] = useState<InstalledModel[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  useEffect(() => { team.get().then(setT).catch((e) => setErr(e.message)); api.models().then(setModels).catch(() => {}); }, []);
  if (!t) return err ? <ErrorNote>{err}</ErrorNote> : null;
  const chat = models;
  const save = async (b: Parameters<typeof team.put>[0]) => { try { setT(await team.put(b)); setErr(""); toast("Saved"); } catch (e) { setErr((e as Error).message); } };
  return (
    <div className="card">
      <h2>Model teamwork</h2>
      <p className="hint" style={{ marginTop: 0 }}>Like Claude, Burrow can use more than one model. A small <b>helper</b> runs on your processor (never
        the graphics card) and does the quick jobs: chat titles, web search wording and research planning, so the big model
        doesn't have to stop. Without a helper, the big model does them as before.</p>
      <label className="field"><span>Helper model (small, under 4 GB)</span>
        <select value={t.helper.picked} onChange={(e) => save({ helper_model: e.target.value })}>
          <option value="">No helper (the big model does everything)</option>
          {t.helper_choices.map((m) => <option key={m.id} value={m.id}>{m.name} ({fmtGB(m.size_bytes / 1024 / 1024)})</option>)}
        </select></label>
      {t.helper_choices.length === 0 && <p className="hint">You have no small model yet. Get <b>{t.recommended_helper.name}</b> (about
        {" "}{t.recommended_helper.size_gb} GB): <b>More → Models → Get chat models</b>, search <code>{t.recommended_helper.repo}</code>, and download
        the Q4_K_M file. {go && <button className="linkish" onClick={() => go("models")}>Open Models</button>}</p>}
      {t.helper.picked && <div className="row" style={{ gap: 10, alignItems: "center" }}>
        <button className="btn small" disabled={busy} onClick={async () => {
          setBusy(true); setErr("");
          try { const r = await team.test(); toast(`Helper works (${r.seconds}s): "${r.sample}"`); setT(await team.get()); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
        }}>{busy ? <><span className="spinner" /> Starting the helper…</> : "Test the helper"}</button>
        <span className="faint small">{t.helper.state === "ready" ? `Running on ${t.threads} processor threads` : "Starts when it's first needed, stops after 20 quiet minutes"}</span>
      </div>}
      {t.helper.error && t.helper.picked && <p className="hint">{t.helper.error}</p>}

      <h3 className="sub-h">Roles</h3>
      <p className="hint" style={{ marginTop: 0 }}>Name a model for each kind of job. With <b>Switch by itself</b> on, story and role-play chats use your
        Writer and other chats use Smart. Burrow loads it when you send (one big model at a time, with the usual fit checks).</p>
      <div className="role-grid">
        {ROLE_INFO.map(([k, name, blurb]) => (
          <label key={k} className="field"><span>{name} <small className="faint">{blurb}</small></span>
            <select value={t.roles[k]} onChange={(e) => save({ roles: { [k]: e.target.value } })}>
              <option value="">Not set</option>
              {chat.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
            </select></label>
        ))}
      </div>
      <label className="toggle"><input type="checkbox" checked={t.roles_auto} onChange={(e) => save({ roles_auto: e.target.checked })} />
        Switch by itself (Writer for stories, Smart for everything else)</label>
      {err && <ErrorNote style={{ marginTop: 10 }}>{err}</ErrorNote>}
    </div>
  );
}
