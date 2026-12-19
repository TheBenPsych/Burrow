// v1.2.3: Civitai refuses most downloads without a free account key. This box explains how to get one in three
// steps, saves it, and retries any Civitai download that was refused, so nothing else has to be clicked.
import { useState } from "react";
import { recApi } from "../recommend";
import { ErrorNote } from "./CopyForClaude";
import { IconKey } from "./icons";

export function CivitaiKeyBox({ intro, button = "Save key", onSaved, onSkip }: {
  intro?: string; button?: string; onSaved: (retried: number) => void; onSkip?: () => void;
}) {
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const save = async () => {
    setBusy(true); setErr("");
    try { const r = await recApi.saveCivitaiKey(key); onSaved(r.retried); } catch (e) { setErr((e as Error).message); }
    setBusy(false);
  };
  return (
    <div className="civ-key">
      <div className="civ-key-head"><IconKey className="ico" /> <b>{intro || "Civitai needs a free account key for this download"}</b></div>
      <ol>
        <li>Open <a href="https://civitai.com/user/account" target="_blank" rel="noreferrer">civitai.com/user/account</a> and sign in
          (or make a free account).</li>
        <li>Scroll down to <b>API Keys</b>, click <b>Add API key</b>, give it any name and click <b>Save</b>.</li>
        <li>Copy the key it shows, paste it below and press <b>{button}</b>. You only do this once.</li>
      </ol>
      <form className="row" style={{ gap: 8 }} onSubmit={(e) => { e.preventDefault(); if (key.trim()) save(); }}>
        <input type="password" className="grow" placeholder="Paste your Civitai API key" value={key} autoComplete="off"
          onChange={(e) => setKey(e.target.value)} aria-label="Civitai API key" />
        <button className="btn primary" type="submit" disabled={busy || !key.trim()}>{busy ? "Saving…" : button}</button>
        {onSkip && <button className="btn ghost" type="button" onClick={onSkip}>Skip</button>}
      </form>
      {err && <ErrorNote>{err}</ErrorNote>}
      <div className="hint">Burrow keeps the key on this PC only and sends it to Civitai alone. You can change it later in Settings.</div>
    </div>
  );
}
