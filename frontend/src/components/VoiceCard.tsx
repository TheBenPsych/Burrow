import { ReactNode, useEffect, useState } from "react";
import { IconCheck, IconMic, IconPlay, IconSpeaker } from "./icons";
import { fmtBytes } from "../api";
import { VoiceStatus, speak, stopSpeaking, voiceApi, voiceStatus } from "../voice";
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
    </div>
  );
}
