import { useEffect, useState } from "react";
import { auto } from "../auto";
import { Assistant, Feel, ProjectGoal, StoryPilot, work } from "../work";
import { startTranslating } from "../i18n";
import { toast } from "./Toast";

// v0.46.0 The AI does the work: settings for Burrow's own tools, and a project's goal.

const LEVELS: { key: Assistant["ask_level"]; label: string; hint: string }[] = [
  { key: "always", label: "Ask me before every change", hint: "Anything that makes or saves something waits in your Inbox for an OK." },
  { key: "big", label: "Only ask about big steps (recommended)", hint: "Characters, memory notes and drafts happen straight away (each with Undo). New tools wait for an OK." },
  { key: "never", label: "Never ask", hint: "Everything happens straight away. Every change still shows in \"What Burrow did by itself\" with Undo." },
];

export function AssistantCard() {
  const [a, setA] = useState<Assistant | null>(null);
  const [s, setS] = useState<{ auto_memory: boolean; cpu_quick_answers: boolean } | null>(null);
  const [input, setInput] = useState<Record<string, string>>({});
  const [out, setOut] = useState<Record<string, string>>({});
  useEffect(() => {
    work.assistant().then(setA).catch(() => {});
    auto.setting({}).then((x) => setS({ auto_memory: x.auto_memory !== false, cpu_quick_answers: x.cpu_quick_answers !== false })).catch(() => {});
  }, []);
  if (!a) return null;
  const set = async (b: { ask_level?: string; on?: boolean; rules?: Record<string, string> }) => { setA(await work.setAssistant(b)); toast("Saved"); };
  const flip = async (k: "auto_memory" | "cpu_quick_answers", v: boolean) => {
    const x = await auto.setting({ [k]: v });
    setS({ auto_memory: x.auto_memory !== false, cpu_quick_answers: x.cpu_quick_answers !== false });
    toast("Saved");
  };
  const run = async (name: string) => {
    try { const r = await work.runTool(name, input[name] || ""); setOut({ ...out, [name]: r.output }); }
    catch (e) { setOut({ ...out, [name]: (e as Error).message }); }
  };
  return (
    <div className="card">
      <h2>The AI does the work</h2>
      <label className="toggle"><input type="checkbox" checked={a.on} onChange={(e) => set({ on: e.target.checked })} />
        Let the AI use Burrow's own tools in chats</label>
      <p className="hint">Ask in plain words, like "make a character for my story", "remember I'm vegetarian", "start a project for my
        novel" or "make me a dice roller", and the AI does it. Not in story chats.</p>
      <h3 style={{ marginTop: 12 }}>How much should it ask you?</h3>
      {LEVELS.map((l) => <label key={l.key} className="radio-row" style={{ display: "block", marginBottom: 6 }}>
        <input type="radio" name="ask_level" checked={a.ask_level === l.key} disabled={!a.on} onChange={() => set({ ask_level: l.key })} />
        {" "}<b>{l.label}</b><br /><span className="hint">{l.hint}</span></label>)}
      {a.kinds && a.rules && <>
        <h3 style={{ marginTop: 12 }}>Rules for each kind of action</h3>
        <p className="hint" style={{ marginTop: 0 }}>These win over the choice above. "Always ask" waits for your OK in the Inbox, "Just do it" never asks.</p>
        {a.kinds.map((k) => <div key={k.key} className="row" style={{ justifyContent: "space-between", marginBottom: 6 }}>
          <span>{k.label}</span>
          <select value={a.rules?.[k.key] || ""} disabled={!a.on} onChange={(e) => set({ rules: { [k.key]: e.target.value } })}>
            <option value="">Follow the choice above</option>
            <option value="ask">Always ask</option>
            <option value="do">Just do it</option>
          </select>
        </div>)}
      </>}
      {s && <>
        <label className="toggle" style={{ marginTop: 12 }}><input type="checkbox" checked={s.auto_memory}
          onChange={(e) => flip("auto_memory", e.target.checked)} />Memory fills itself</label>
        <p className="hint">Every few messages in ordinary chats, the AI saves lasting facts about you (never from stories or incognito
          chats). Each one shows in "What Burrow did by itself" with Undo.</p>
        <label className="toggle" style={{ marginTop: 8 }}><input type="checkbox" checked={s.cpu_quick_answers}
          onChange={(e) => flip("cpu_quick_answers", e.target.checked)} />Quick answers while pictures are drawn</label>
        <p className="hint">When pictures are being made and you ask a short question, the small helper model answers on the processor
          instead of stopping the pictures. Needs a helper model (Settings, Models working together).</p>
      </>}
      <h3 style={{ marginTop: 16 }}>Tools the AI made for you</h3>
      {!a.tools.length ? <p className="hint" style={{ marginTop: 0 }}>None yet. Ask in a chat: "make me a tool that rolls dice".</p>
        : a.tools.map((t) => <div key={t.name} style={{ marginBottom: 10 }}>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <span><b>{t.name}</b>{t.description && ` · ${t.description}`}</span>
            <button className="btn small ghost" onClick={async () => { setA(await work.deleteTool(t.name)); toast("Removed"); }}>Remove</button>
          </div>
          <div className="row" style={{ marginTop: 4 }}>
            <input type="text" value={input[t.name] || ""} placeholder="Input (optional)"
              onChange={(e) => setInput({ ...input, [t.name]: e.target.value })} />
            <button className="btn small" onClick={() => run(t.name)}>Run</button>
          </div>
          {out[t.name] && <pre className="tool-out">{out[t.name]}</pre>}
        </div>)}
    </div>
  );
}

/** A project's goal: Burrow keeps its progress and next step up to date, and "Do it" hands the step to big-goal mode. */
export function ProjectGoalCard({ pid, go }: { pid: string; go: (page: string, id?: string) => void }) {
  const [g, setG] = useState<ProjectGoal | null>(null);
  const [text, setText] = useState("");
  const [editing, setEditing] = useState(false);
  const [err, setErr] = useState("");
  useEffect(() => { work.projectGoal(pid).then((x) => { setG(x); setText(x.goal || ""); }).catch(() => setG({})); }, [pid]);
  if (!g) return null;
  const save = async () => {
    setErr("");
    try { const x = await work.setProjectGoal(pid, text.trim()); setG(x); setEditing(false); toast("Saved"); }
    catch (e) { setErr((e as Error).message); }
  };
  const doIt = async () => {
    setErr("");
    try { const x = await work.doNext(pid); toast("Working on it"); go("chat", x.conversation_id); }
    catch (e) { setErr((e as Error).message); }
  };
  return (
    <div className="card">
      <h2>Project goal</h2>
      {editing || !g.goal ? <>
        <p className="hint">What is this project for? Burrow keeps track of how far it has come and what to do next.</p>
        <textarea rows={2} value={text} onChange={(e) => setText(e.target.value)} placeholder="For example: finish a 10-chapter fantasy novel" />
        <div className="row" style={{ marginTop: 6 }}>
          <button className="btn small primary" onClick={save}>Save</button>
          {editing && <button className="btn small ghost" onClick={() => { setEditing(false); setText(g.goal || ""); }}>Cancel</button>}
        </div>
      </> : <>
        <p><b>{g.goal}</b> <button className="btn small ghost" onClick={() => setEditing(true)}>Change</button></p>
        <p className="hint">{g.progress || "Progress shows here after a few chats in the project."}</p>
        {g.next_step && <div className="row" style={{ justifyContent: "space-between" }}>
          <span>Next: {g.next_step}</span>
          <button className="btn small primary" onClick={doIt}>Do it</button>
        </div>}
      </>}
      {err && <div className="notice bad">{err}</div>}
    </div>
  );
}

/** v0.47.0 Stories and pictures on autopilot: one switch per helper, and the picture taste Burrow learned. */
export function StoryPilotCard() {
  const [s, setS] = useState<StoryPilot | null>(null);
  useEffect(() => { work.storyPilot().then(setS).catch(() => {}); }, []);
  if (!s) return null;
  const flip = async (key: string, on: boolean) => { setS(await work.setStoryPilot({ [key]: on })); toast("Saved"); };
  return (
    <div className="card">
      <h2>Stories and pictures on autopilot</h2>
      <p className="hint">Things Burrow does by itself while you write and make pictures. Offers wait in your Inbox; changes show in
        "What Burrow did by itself" with Undo.</p>
      {s.settings.map((x) => <label key={x.key} className="toggle" style={{ display: "flex", marginTop: 6 }}>
        <input type="checkbox" checked={x.on} onChange={(e) => flip(x.key, e.target.checked)} />{x.label}</label>)}
      {(s.taste.add.length > 0 || s.taste.avoid.length > 0) && <>
        <h3 style={{ marginTop: 14 }}>Your picture taste</h3>
        {s.taste.add.length > 0 && <p className="hint" style={{ margin: 0 }}>Added to new pictures: {s.taste.add.join(", ")}</p>}
        {s.taste.avoid.length > 0 && <p className="hint" style={{ margin: 0 }}>Kept out: {s.taste.avoid.join(", ")}</p>}
        <button className="btn small ghost" style={{ marginTop: 6 }}
          onClick={async () => { setS(await work.setStoryPilot({ clear_taste: true })); toast("Forgot your picture taste"); }}>Forget it</button>
      </>}
    </div>
  );
}

const LANGS = ["", "Spanish", "French", "German", "Italian", "Portuguese", "Dutch", "Polish", "Russian", "Ukrainian", "Turkish",
  "Arabic", "Hindi", "Japanese", "Korean", "Chinese", "Vietnamese", "Indonesian", "Thai", "Swedish"];

/** v0.49.0 Feels like Claude: next steps, artifacts changed in place, chats that file themselves, drafts ahead,
 *  Windows pop-ups and the language. */
export function FeelCard() {
  const [f, setF] = useState<Feel | null>(null);
  const [perm, setPerm] = useState(typeof Notification !== "undefined" ? Notification.permission : "denied");
  useEffect(() => { work.feel().then(setF).catch(() => {}); }, []);
  if (!f) return null;
  const set = async (b: Partial<Feel>) => {
    const n = await work.setFeel(b);
    setF(n);
    toast("Saved");
    if (b.language !== undefined) startTranslating(n.language);
  };
  const row = (k: keyof Feel, label: string, hint: string) => <>
    <label className="toggle" style={{ marginTop: 8 }}><input type="checkbox" checked={!!f[k]} onChange={(e) => set({ [k]: e.target.checked })} />{label}</label>
    <p className="hint">{hint}</p>
  </>;
  return (
    <div className="card">
      <h2>Feels like Claude</h2>
      {row("next_steps", "Next-step buttons", "Two or three suggested next messages under a reply (needs the small helper model, so the graphics card isn't used).")}
      {row("artifact_edits", "Change artifacts in place", "For a small change to a big page, the AI writes only the change and Burrow updates the page. Much faster.")}
      {row("auto_file", "Chats file themselves", "A new chat that clearly belongs to one of your projects is moved into it (with Undo). Needs the small helper model.")}
      {row("draft_ahead", "Write ahead in stories", "While you read, the story's next part is written, so Keep writing shows it at once. Anything else you do stops it straight away.")}
      {row("popups", "Windows pop-ups", "When a long job finishes and you're in another window (only while Burrow is open).")}
      {f.popups && perm !== "granted" && <button className="btn small" onClick={async () => setPerm(await Notification.requestPermission())}>
        Allow pop-ups</button>}
      <h3 style={{ marginTop: 14 }}>Language</h3>
      <select value={f.language} onChange={(e) => set({ language: e.target.value })}>
        {LANGS.map((l) => <option key={l} value={l}>{l || "English (no translation)"}</option>)}
      </select>
      <p className="hint">Replies are written in this language, and the app's own words are translated by the helper model the first
        time they show (it takes a little while, then it's instant).</p>
    </div>
  );
}
