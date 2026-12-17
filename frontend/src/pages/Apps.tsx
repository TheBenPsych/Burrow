import { useEffect, useState } from "react";
import { askYes } from "../components/Ask";

import { req } from "../api";
import { ErrorNote } from "../components/CopyForClaude";

type Go = (page: string, id?: string) => void;
type Proj = { id: string; name: string; starter: string };
type Check = { starter: string; problems: string[]; python: boolean; windows: boolean; token: boolean; bot: string; has_index: boolean };
type Kind = "windows" | "firefox" | "discord" | "website";
const KINDS: [Kind, string, string][] = [
  ["windows", "Windows app", "A real app with its own window and .exe. Its screen is a web page; Python does the work behind it."],
  ["firefox", "Firefox add-on", "A toolbar button and popup, or something that changes web pages. Burrow checks it and packs the .xpi."],
  ["discord", "Discord bot", "A bot with slash commands for your server. Burrow runs it in the locked sandbox until you stop it."],
  ["website", "Publish a website", "Put any Code project with an index.html on the internet with GitHub Pages (free). Only after you confirm."],
];
const err = (e: unknown) => (e as Error).message || "Something went wrong.";

function useRun() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true); setError("");
    try { await fn(); } catch (e) { setError(err(e)); }
    setBusy(false);
  };
  return { busy, error, run };
}

/** v0.73.0 Apps, bots and websites page. */
export function AppsPage({ id, go }: { id: string | null; go: Go }) {
  const [kind, setKind] = useState<Kind>(() => (KINDS.some(([k]) => k === id) ? id as Kind : "windows"));
  const [projects, setProjects] = useState<Proj[]>([]);
  const load = () => req<Proj[]>("GET", "/api/code/projects").then(setProjects).catch(() => {});
  useEffect(() => { load(); }, []);
  const info = KINDS.find(([k]) => k === kind)!;
  const mine = kind === "website" ? projects : projects.filter((p) => p.starter === kind);
  return <div className="page calm-page"><div className="calm-inner wide">
    <div className="calm-head"><h1>Apps, bots and websites</h1></div>
    <p className="calm-lead">Describe what you want and the coding helper builds it on the Code page. This page does the last step: build the .exe,
      pack the add-on, run the bot, or publish the site.</p>
    <div className="tabs">{KINDS.map(([k, l]) => <button key={k} className={kind === k ? "on" : ""} onClick={() => { setKind(k); window.location.hash = `#/apps/${k}`; }}>{l}</button>)}</div>
    <p className="muted small">{info[2]}</p>
    {kind !== "website" && <NewApp kind={kind} go={go} onMade={load} />}
    {mine.length === 0 && <p className="muted">{kind === "website" ? "No Code projects yet. Make a web page on the Code page first." : "Nothing made yet."}</p>}
    {mine.map((p) => <ProjectCard key={p.id} p={p} kind={kind} go={go} />)}
  </div></div>;
}

function NewApp({ kind, go, onMade }: { kind: Kind; go: Go; onMade: () => void }) {
  const [name, setName] = useState("");
  const [idea, setIdea] = useState("");
  const { busy, error, run } = useRun();
  const hint = { windows: "A to-do list app that reminds me at set times", firefox: "Hides YouTube Shorts everywhere", discord: "Rolls dice and keeps score for our D&D game" }[kind as "windows"];
  return <div className="card">
    <h3>New {KINDS.find(([k]) => k === kind)![1].toLowerCase()}</h3>
    <label>Name <input value={name} onChange={(e) => setName(e.target.value)} /></label>
    <label>What should it do? (optional: the coding helper starts building it) <textarea className="tool-box" rows={3} value={idea} onChange={(e) => setIdea(e.target.value)} placeholder={hint} /></label>
    <button className="btn primary" disabled={busy || !name.trim()} onClick={() => run(async () => {
      const r = await req<{ project: Proj; task: string | null }>("POST", "/api/apps/new", { kind, name, idea });
      onMade(); go("code", r.project.id);
    })}>Make it</button>
    {error && <ErrorNote>{error}</ErrorNote>}
  </div>;
}

function ProjectCard({ p, kind, go }: { p: Proj; kind: Kind; go: Go }) {
  const [c, setC] = useState<Check | null>(null);
  const load = () => req<Check>("GET", `/api/apps/${p.id}/check`).then(setC).catch(() => {});
  useEffect(() => { load(); }, [p.id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (kind === "website" && c && !c.has_index) return null;
  return <div className="card">
    <div className="row" style={{ gap: 10, alignItems: "center" }}><b>{p.name}</b>
      <button className="btn small" onClick={() => go("code", p.id)}>Open in Code</button></div>
    {kind === "windows" && <WindowsBuild pid={p.id} c={c} />}
    {kind === "firefox" && c && <>
      {c.problems.length ? <ul className="small">{c.problems.map((x, i) => <li key={i}>{x}</li>)}</ul> : <p className="small">Checked: Firefox can load it.</p>}
      <a className={"btn" + (c.problems.length ? " disabled" : "")} href={`/api/apps/${p.id}/xpi`}>Download .xpi</a>
      <ol className="muted small"><li>To try it: Firefox → type <code>about:debugging</code> → This Firefox → Load Temporary Add-on → pick the .xpi.</li>
        <li>To keep it for good, Firefox needs it signed: upload the .xpi at addons.mozilla.org → Submit a New Add-on → "On your own". Burrow never uploads it.</li></ol>
    </>}
    {kind === "discord" && <Bot pid={p.id} />}
    {kind === "website" && <Publish pid={p.id} />}
  </div>;
}

function WindowsBuild({ pid, c }: { pid: string; c: Check | null }) {
  const [job, setJob] = useState<{ state: string; status?: string; log?: string; file?: string }>({ state: "none" });
  const { busy, error, run } = useRun();
  useEffect(() => { req<typeof job>("GET", `/api/apps/${pid}/exe`).then(setJob).catch(() => {}); }, [pid]);
  useEffect(() => {
    if (job.state !== "running") return;
    const t = setTimeout(() => req<typeof job>("GET", `/api/apps/${pid}/exe`).then(setJob).catch(() => {}), 3000);
    return () => clearTimeout(t);
  }, [job, pid]);
  return <div>
    {c && !c.python && <p className="small">{c.windows ? <>Building the .exe needs Python once: get it from <a href="https://www.python.org/downloads/" target="_blank" rel="noreferrer">python.org</a>,
      and tick "Add python.exe to PATH" in the installer. Then come back here.</> : <>Building the .exe works in the Windows desktop app. Here you can download the project and double-click build.bat on Windows.</>}</p>}
    <button className="btn primary" disabled={busy || job.state === "running" || !c?.python} onClick={() => run(async () => setJob(await req("POST", `/api/apps/${pid}/exe`)))}>Build .exe</button>
    {job.status && <p className="small">{job.status}</p>}
    {job.state === "done" && <a className="btn" href={`/api/apps/${pid}/exe/file`}>Download the .exe</a>}
    {job.state === "error" && job.log && <details><summary>Build log</summary><pre className="mc-console">{job.log}</pre></details>}
    {error && <ErrorNote>{error}</ErrorNote>}
  </div>;
}

function Bot({ pid }: { pid: string }) {
  const [b, setB] = useState<{ state: string; log: string; token: boolean }>({ state: "stopped", log: "", token: false });
  const [token, setToken] = useState("");
  const { busy, error, run } = useRun();
  const load = () => req<typeof b>("GET", `/api/apps/${pid}/bot`).then(setB).catch(() => {});
  useEffect(() => { load(); const t = setInterval(load, 3000); return () => clearInterval(t); }, [pid]); // eslint-disable-line react-hooks/exhaustive-deps
  const live = b.state === "starting" || b.state === "online";
  return <div>
    {!b.token && <>
      <ol className="small">
        <li>Open the <a href="https://discord.com/developers/applications" target="_blank" rel="noreferrer">Discord Developer Portal</a> → New Application → give it a name.</li>
        <li>Bot (left side) → Reset Token → Copy. Paste it below. Burrow keeps it only on this PC, never in the project or backups.</li>
        <li>OAuth2 → URL Generator → tick <b>bot</b> and <b>applications.commands</b> → open the link at the bottom to add the bot to your server.</li>
      </ol>
      <div className="row" style={{ gap: 8 }}><input type="password" style={{ flex: 1 }} value={token} onChange={(e) => setToken(e.target.value)} placeholder="Bot token" />
        <button className="btn" disabled={busy || !token.trim()} onClick={() => run(async () => { await req("PUT", `/api/apps/${pid}/token`, { token }); setToken(""); load(); })}>Save token</button></div>
    </>}
    {b.token && <div className="row" style={{ gap: 8, alignItems: "center" }}>
      <span className={"pill" + (b.state === "online" ? " on" : "")}>{b.state}</span>
      {!live ? <button className="btn primary" disabled={busy} onClick={() => run(async () => { await req("POST", `/api/apps/${pid}/bot/start`); load(); })}>Run bot</button>
        : <button className="btn" disabled={busy} onClick={() => run(async () => { await req("POST", `/api/apps/${pid}/bot/stop`); load(); })}>Stop bot</button>}
      <button className="btn small" disabled={live} onClick={() => run(async () => { await req("PUT", `/api/apps/${pid}/token`, { token: "" }); load(); })}>Forget token</button>
    </div>}
    {b.log && <pre className="mc-console">{b.log}</pre>}
    <p className="muted small">The bot runs only while Burrow is open and you haven't pressed Stop. After you change its code, stop and run it again.</p>
    {error && <ErrorNote>{error}</ErrorNote>}
  </div>;
}

function Publish({ pid }: { pid: string }) {
  const [gh, setGh] = useState<{ login: string; sites: Record<string, { url: string; repo: string }> } | null>(null);
  const [token, setToken] = useState("");
  const [repo, setRepo] = useState("my-site");
  const [done, setDone] = useState<{ url: string; repo: string; note: string } | null>(null);
  const { busy, error, run } = useRun();
  const load = () => req<typeof gh>("GET", "/api/apps/github").then(setGh).catch(() => {});
  useEffect(() => { load(); }, []);
  const site = gh?.sites[pid];
  return <div>
    {site && <p className="small">Live at <a href={site.url} target="_blank" rel="noreferrer">{site.url}</a></p>}
    {!gh?.login ? <>
      <ol className="small">
        <li>Sign in at <a href="https://github.com/settings/personal-access-tokens/new" target="_blank" rel="noreferrer">GitHub → new fine-grained token</a> (make a free account first if you need one).</li>
        <li>Name it "Burrow", Repository access: <b>All repositories</b>. Permissions: <b>Administration</b>, <b>Contents</b> and <b>Pages</b> set to Read and write.</li>
        <li>Generate token → copy it → paste it here.</li>
      </ol>
      <div className="row" style={{ gap: 8 }}><input type="password" style={{ flex: 1 }} value={token} onChange={(e) => setToken(e.target.value)} placeholder="GitHub token" />
        <button className="btn" disabled={busy || !token.trim()} onClick={() => run(async () => { await req("PUT", "/api/apps/github-token", { token }); setToken(""); load(); })}>Connect</button></div>
    </> : <div className="row" style={{ gap: 8, alignItems: "center", flexWrap: "wrap" }}>
      <span className="small">GitHub: {gh.login}</span>
      <label>Site name <input value={repo} onChange={(e) => setRepo(e.target.value.replace(/[^A-Za-z0-9._-]/g, "-"))} /></label>
      <button className="btn primary" disabled={busy || !repo} onClick={async () => {
        if (!(await askYes("Publish this site?", `Publish this project to https://${gh.login}.github.io/${repo}/ ?\n\nEveryone on the internet will be able to see the site and its files. You can delete it later on GitHub.`, { yes: "Publish" }))) return;
        run(async () => { setDone(await req("POST", `/api/apps/${pid}/publish`, { repo, confirmed: true })); load(); });
      }}>{site ? "Update the site" : "Publish"}</button>
    </div>}
    {done && <p className="small">Done: <a href={done.url} target="_blank" rel="noreferrer">{done.url}</a>. {done.note}</p>}
    <p className="muted small">Or <a href={`/api/apps/${pid}/site.zip`}>download the site as a ZIP</a> and drop it on <a href="https://app.netlify.com/drop" target="_blank" rel="noreferrer">Netlify Drop</a>.</p>
    {error && <ErrorNote>{error}</ErrorNote>}
  </div>;
}
