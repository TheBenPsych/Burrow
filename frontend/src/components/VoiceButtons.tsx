import { useEffect, useRef, useState } from "react";
import { CharVoice, FeelingStatus, onSpeech, playingId, record, speak, stopSpeaking, transcribe, voiceApi, voiceStatus } from "../voice";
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
      <FeelingPicker value={value} onChange={onChange} sample={sample} />
    </div>
  );
}

/** v0.36.0: a voice with feeling for this character (Qwen3-TTS), from a preset voice or copied from a short clip. */
function FeelingPicker({ value, onChange, sample }: { value: CharVoice; onChange: (v: CharVoice) => void; sample: string }) {
  const [st, setSt] = useState<FeelingStatus | null>(null);
  const [on, setOn] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const file = useRef<HTMLInputElement>(null);
  useEffect(() => { voiceApi.feeling().then(setSt).catch(() => setSt(null)); }, []);
  useEffect(() => onSpeech((pid, e) => { setOn(pid === "feeling-try"); if (e) setErr(e); }), []);
  if (!st?.installed) return null;
  const f = value.feeling || {};
  const set = (x: CharVoice["feeling"]) => onChange({ ...value, feeling: x && (x.speaker || x.sample) ? x : undefined });
  const mode = f.sample ? "clip" : f.speaker || "";
  const upload = async (blob: File) => {
    setBusy(true); setErr("");
    try { const r = await voiceApi.sample(blob); set({ sample: r.sample, sample_text: r.sample_text }); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <div style={{ flex: "1 1 100%" }}>
      <div className="row wrap" style={{ gap: 10, alignItems: "flex-end" }}>
        <label className="field" style={{ flex: "1 1 220px" }}><span>Voice with feeling (uses the graphics card when there's room)</span>
          <select value={mode} onChange={(e) => {
            const v = e.target.value;
            if (v === "clip") file.current?.click();
            else set(v ? { speaker: v, style: f.style } : undefined);
          }}>
            <option value="">Off (use the voice above)</option>
            {st.speakers.map((s) => <option key={s.id} value={s.id}>{s.id.replace("_", " ")} · {s.about}</option>)}
            <option value="clip">{f.sample ? "Copied from your clip" : "Copy a voice from a clip…"}</option>
          </select></label>
        {f.speaker && <label className="field" style={{ flex: "1 1 220px" }}><span>How they sound (optional)</span>
          <input value={f.style || ""} maxLength={160} placeholder="e.g. deep and calm, a little sarcastic"
            onChange={(e) => set({ ...f, style: e.target.value })} /></label>}
        {(f.speaker || f.sample) && <button type="button" className="btn small" style={{ alignSelf: "flex-end" }}
          onClick={() => on ? stopSpeaking() : speak("feeling-try", sample, "", { feeling: f })}>
          {on ? <><IconStop /> Stop</> : <><IconSpeaker /> Try it</>}</button>}
      </div>
      <input ref={file} type="file" accept="audio/*" hidden onChange={(e) => { const x = e.target.files?.[0]; if (x) upload(x); e.target.value = ""; }} />
      {busy && <div className="hint"><span className="spinner" /> Reading the clip…</div>}
      {f.sample && <div className="hint">A clip of 5 to 20 seconds of clear talking works best. Only use voices you have the right to copy.
        {" "}<button type="button" className="linkish" onClick={() => file.current?.click()}>Use another clip</button></div>}
      {f.speaker && <div className="hint">The voice also follows the scene by itself: whispering, shouting, laughing or crying.</div>}
      {err && <div className="hint bad">{err}</div>}
    </div>
  );
}
