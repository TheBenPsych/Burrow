import { ReactNode, useEffect, useState } from "react";
import { IconCheck, IconMic, IconPlay, IconSpeaker } from "./icons";
import { fmtBytes } from "../api";
import { FeelingStatus, VoiceStatus, speak, stopSpeaking, voiceApi, voiceStatus } from "../voice";
import { ErrorNote } from "./CopyForClaude";

const SAMPLE = "The lantern flickered as the door creaked open. Somewhere below, something was waiting.";

/** Settings → Voice: install read aloud and talk to type, pick the default voice, auto-read replies. */
export function VoiceCard() {
  const [st, setSt] = useState<VoiceStatus | null>(null);
  const load = () => voiceApi.status().then((s) => { setSt(s); voiceStatus(true); }).catch(() => {});
  useEffect(() => { load(); }, []);
  const busy = st && (st.tts.state === "downloading" || st.stt.state === "downloading");
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(load, 1500);
    return () => clearInterval(t);
  }, [busy]);
  if (!st) return null;
  const part = (key: "tts" | "stt", title: ReactNode, what: string, size: string) => {
    const p = st[key];
    return (
      <div className="item">
        <div className="grow">
          <div className="title">{title}</div>
          <div className="sub">{what}</div>
          {p.state === "downloading" && <div className="progress" style={{ marginTop: 8 }}>
            <div style={{ width: `${p.total ? (p.done / p.total) * 100 : 2}%` }} /></div>}
          {p.state === "downloading" && <div className="hint" style={{ marginTop: 4 }}>{fmtBytes(p.done)} of {fmtBytes(p.total)}</div>}
          {p.error && <ErrorNote style={{ marginTop: 8 }}>{p.error}</ErrorNote>}
        </div>
        {p.installed ? <span className="badge fits"><IconCheck className="ico" /> Installed</span>
          : <button className="btn small primary" disabled={p.state === "downloading"} onClick={() => voiceApi.install(key).then(setSt)}>
            {p.state === "downloading" ? "Downloading…" : `Install (${size})`}</button>}
      </div>
    );
  };
  const save = (s: Parameters<typeof voiceApi.save>[0]) => voiceApi.save(s).then((x) => { setSt(x); voiceStatus(true); });
  return (
    <div className="card">
      <h2>Voice</h2>
      <p className="hint" style={{ marginTop: 0 }}>Hear replies read out, and talk instead of typing. Both run on your PC's processor, not the graphics card,
        so they never slow down or push out the chat and picture models. Nothing you say leaves your PC.</p>
      <div className="list">
        {part("tts", <><IconSpeaker className="ico" /> Read aloud</>, "Press the speaker under any reply. Each character can have their own voice (Characters → Edit).", "about 350 MB")}
        {part("stt", <><IconMic className="ico" /> Talk to type</>, "Press the microphone in the message box, talk, press it again. Works in many languages.", "about 490 MB")}
      </div>
      {st.tts.installed && <>
        <div className="row wrap" style={{ gap: 10, marginTop: 14, alignItems: "flex-end" }}>
          <label className="field" style={{ flex: "1 1 220px" }}><span>Default voice (narrator and characters without their own)</span>
            <select value={st.default.id} onChange={(e) => save({ default: { ...st.default, id: e.target.value } })}>
              {st.voices.map((v) => <option key={v.id} value={v.id}>{v.name} · {v.accent} {v.gender}</option>)}
            </select></label>
          <label className="field" style={{ width: 150 }}><span>Speed {st.default.speed.toFixed(1)}×</span>
            <input type="range" min={0.7} max={1.4} step={0.1} value={st.default.speed}
              onChange={(e) => save({ default: { ...st.default, speed: +e.target.value } })} /></label>
          <button className="btn small" onClick={() => speak("voice-try", SAMPLE, "", st.default)}><IconPlay className="ico" /> Try it</button>
          <button className="btn small ghost" onClick={stopSpeaking}>Stop</button>
        </div>
        <label className="toggle" style={{ marginTop: 12 }}>
          <input type="checkbox" checked={st.auto_read} onChange={(e) => save({ auto_read: e.target.checked })} />
          Read every new reply out loud automatically</label>
      </>}
      <FeelingPart />
    </div>
  );
}

/** v0.36.0: voices with feeling (Qwen3-TTS on the graphics card) and the audiobook narrator. */
function FeelingPart() {
  const [f, setF] = useState<FeelingStatus | null>(null);
  const load = () => voiceApi.feeling().then(setF).catch(() => {});
  useEffect(() => { load(); }, []);
  const working = f?.install.state === "working";
  useEffect(() => {
    if (!working) return;
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
  }, [working]);
  if (!f) return null;
  const n = f.narrator || {};
  const save = (x: Parameters<typeof voiceApi.saveFeeling>[0]) => voiceApi.saveFeeling(x).then(setF);
  return (
    <>
      <div className="list" style={{ marginTop: 14 }}>
        <div className="item">
          <div className="grow">
            <div className="title"><IconSpeaker className="ico" /> Voices with feeling</div>
            <div className="sub">Voices that whisper, laugh, shout or cry with the story, and voices copied from a short clip
              (Characters → Edit). They run on the graphics card (about 6 GB) only when there's room beside the chat model;
              otherwise the normal voice reads. They also make audiobooks. Free to use (Apache 2.0).</div>
            {working && <><div className="progress" style={{ marginTop: 8 }}><div style={{ width: `${f.install.total ? (f.install.done / f.install.total) * 100 : 2}%` }} /></div>
              <div className="hint" style={{ marginTop: 4 }}>{f.install.step} {f.install.total ? `${fmtBytes(f.install.done)} of ${fmtBytes(f.install.total)}` : ""}</div></>}
            {f.install.error && <ErrorNote style={{ marginTop: 8 }}>{f.install.error}</ErrorNote>}
            {!f.picture_engine && !f.installed && <div className="hint">Set up the picture engine first (it brings what these voices run on).</div>}
          </div>
          {f.installed ? <span className="badge fits"><IconCheck className="ico" /> Installed</span>
            : <button className="btn small primary" disabled={working || !f.picture_engine} onClick={() => voiceApi.installFeeling().then(setF)}>
              {working ? "Getting it…" : `Install (about ${Math.round(f.size_mb / 1024)} GB)`}</button>}
        </div>
      </div>
      {f.installed && <>
        <label className="toggle" style={{ marginTop: 12 }}>
          <input type="checkbox" checked={f.on} onChange={(e) => save({ on: e.target.checked })} />
          Read aloud with feeling when there's room on the graphics card</label>
        <div className="row wrap" style={{ gap: 10, marginTop: 10, alignItems: "flex-end" }}>
          <label className="field" style={{ flex: "1 1 200px" }}><span>Audiobook narrator (with feeling)</span>
            <select value={n.speaker || "Ryan"} onChange={(e) => save({ narrator: { ...n, speaker: e.target.value } })}>
              {f.speakers.map((s) => <option key={s.id} value={s.id}>{s.id.replace("_", " ")} · {s.about}</option>)}
            </select></label>
          <label className="field" style={{ flex: "1 1 220px" }}><span>Narrator's style</span>
            <input defaultValue={n.style || ""} maxLength={200} placeholder="A calm, warm storyteller."
              onBlur={(e) => save({ narrator: { ...n, style: e.target.value } })} /></label>
        </div>
      </>}
    </>
  );
}
