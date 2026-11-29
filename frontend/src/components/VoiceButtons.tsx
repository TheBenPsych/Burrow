import { useEffect, useRef, useState } from "react";
import { CharVoice, onSpeech, playingId, record, speak, stopSpeaking, transcribe, voiceStatus } from "../voice";
import { IconMic, IconSpeaker, IconStop } from "./icons";

/** Read a message out loud in the character's voice. Only shows once read aloud is installed. */
export function SpeakButton({ id, text, characterId = "", voice }: { id: string; text: string; characterId?: string; voice?: CharVoice }) {
  const [ready, setReady] = useState(false);
  const [on, setOn] = useState(playingId() === id);
  const [err, setErr] = useState("");
  useEffect(() => { voiceStatus().then((s) => setReady(!!s?.tts.installed)); }, []);
  useEffect(() => onSpeech((pid, e) => { setOn(pid === id); if (e && playingId() === null) setErr(e); }), [id]);
  if (!ready) return null;
  return <>
    <button className={"icon-btn" + (on ? " on" : "")} title={on ? "Stop reading" : "Read aloud"} aria-label={on ? "Stop reading" : "Read aloud"}
      onClick={() => { setErr(""); if (on) stopSpeaking(); else speak(id, text, characterId, voice); }}>
      {on ? <IconStop /> : <IconSpeaker />}</button>
    {err && <span className="hint speak-err" title={err}>{err.length > 60 ? err.slice(0, 60) + "…" : err}</span>}
  </>;
}

/** Hold-free microphone: click to start talking, click again to turn it into text. */
export function MicButton({ onText }: { onText: (t: string) => void }) {
  const [ready, setReady] = useState(false);
  const [state, setState] = useState<"" | "rec" | "busy">("");
  const [err, setErr] = useState("");
  const rec = useRef<Awaited<ReturnType<typeof record>> | null>(null);
  const [secs, setSecs] = useState(0);
  useEffect(() => { voiceStatus().then((s) => setReady(!!s?.stt.installed)); }, []);
  useEffect(() => {
    if (state !== "rec") return;
    setSecs(0);
    const t = setInterval(() => setSecs((s) => s + 1), 1000);
    return () => clearInterval(t);
  }, [state]);
  useEffect(() => () => rec.current?.cancel(), []);
  if (!ready) return null;
  const click = async () => {
    setErr("");
    if (state === "rec" && rec.current) {
      setState("busy");
      try { const blob = await rec.current.stop(); rec.current = null; const t = await transcribe(blob); if (t) onText(t); else setErr("Didn't catch anything. Try again a bit closer to the mic."); }
      catch (e) { setErr((e as Error).message); }
      finally { setState(""); }
      return;
    }
    try { rec.current = await record(); setState("rec"); }
    catch (e) { setErr((e as Error).name === "NotAllowedError" ? "The browser wasn't allowed to use the microphone. Click the lock icon next to the address and allow it." : (e as Error).message); }
  };
  return <span className="mic-wrap">
    <button type="button" className={"pill mic" + (state === "rec" ? " rec" : "")} onClick={click} disabled={state === "busy"}
      title={state === "rec" ? "Stop and turn it into text" : "Talk to type: click, speak, click again"}>
      {state === "busy" ? <><span className="spinner" /> Writing…</> : state === "rec" ? <><IconStop /> {secs}s</> : <IconMic />}
    </button>
    {err && <span className="hint mic-err">{err}</span>}
  </span>;
}

/** Pick a character's read-aloud voice and speed, with a "Try it" button. */
export function VoicePicker({ value, onChange, sample }: { value: CharVoice; onChange: (v: CharVoice) => void; sample: string }) {
  const [st, setSt] = useState<Awaited<ReturnType<typeof voiceStatus>>>(null);
  const [on, setOn] = useState(false);
  useEffect(() => { voiceStatus().then(setSt); }, []);
  useEffect(() => onSpeech((pid) => setOn(pid === "voice-try")), []);
  if (!st) return null;
  if (!st.tts.installed) return <div className="hint">Voices: install <b>Read aloud</b> in Settings → Voice to give this character a voice.</div>;
  const groups = new Map<string, typeof st.voices>();
  for (const v of st.voices) { const k = `${v.accent} ${v.gender}`; groups.set(k, [...(groups.get(k) || []), v]); }
  return (
    <div className="voice-pick row wrap">
      <label className="field" style={{ flex: "1 1 220px" }}><span>Voice for reading aloud</span>
        <select value={value.id || ""} onChange={(e) => onChange({ ...value, id: e.target.value || undefined })}>
          <option value="">Same as the default voice</option>
          {[...groups].map(([g, list]) => <optgroup key={g} label={g}>
            {list.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}</optgroup>)}
        </select></label>
      <label className="field" style={{ width: 150 }}><span>Speed {(value.speed || 1).toFixed(1)}×</span>
        <input type="range" min={0.7} max={1.4} step={0.1} value={value.speed || 1} onChange={(e) => onChange({ ...value, speed: +e.target.value })} /></label>
      <button type="button" className="btn small" style={{ alignSelf: "flex-end" }}
        onClick={() => on ? stopSpeaking() : speak("voice-try", sample, "", { id: value.id || st.default.id, speed: value.speed || st.default.speed })}>
        {on ? <><IconStop /> Stop</> : <><IconSpeaker /> Try it</>}</button>
    </div>
  );
}
