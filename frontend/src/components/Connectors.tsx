import { useEffect, useState } from "react";
import { req } from "../api";
import { ErrorNote } from "./CopyForClaude";
import { Modal } from "./Modal";
import { toast } from "./Toast";
import { IconPlus, IconRefresh, IconTrash } from "./icons";

// v0.25.0: Connectors, like Claude's: tools from MCP servers the AI can use while answering.

type Tool = { name: string; description: string };
export type Connector = { id: string; name: string; url: string; enabled: boolean; ask_changes: boolean; tools: Tool[]; error: string; has_token: boolean };
const capi = {
  list: () => req<Connector[]>("GET", "/api/connectors"),
  add: (c: { name: string; url: string; token?: string }) => req<Connector[]>("POST", "/api/connectors", c),
  patch: (id: string, p: Partial<Pick<Connector, "enabled" | "ask_changes">>) => req<Connector[]>("PATCH", `/api/connectors/${id}`, p),
  refresh: (id: string) => req<Connector[]>("POST", `/api/connectors/${id}/refresh`),
  remove: (id: string) => req<Connector[]>("DELETE", `/api/connectors/${id}`),
};

export function ConnectorsCard() {
  const [list, setList] = useState<Connector[] | null>(null);
  const [adding, setAdding] = useState<{ name: string; url: string; token: string } | null>(null);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  useEffect(() => { capi.list().then(setList).catch((e) => setErr(e.message)); }, []);
  const add = async () => {
    if (!adding) return;
    setBusy("add"); setErr("");
    try {
      const l = await capi.add({ name: adding.name.trim(), url: adding.url.trim(), token: adding.token.trim() || undefined });
      setList(l); setAdding(null);
      const c = l[l.length - 1];
      toast(c.error ? "Added, but it couldn't be reached yet" : `Added, with ${c.tools.length} tools`);
    } catch (e) { setErr((e as Error).message); } finally { setBusy(""); }
  };
  return (
    <div className="card">
      <h2>Connectors</h2>
      <p className="hint" style={{ marginTop: 0 }}>Let the AI use tools from other apps through <b>MCP servers</b> (the same kind Claude
        uses), for example your notes or a calendar. In a normal chat, the AI calls a tool when your message needs it, and each
        call shows as a step. Tools that change or delete things are left out unless you allow them.</p>
      {err && !adding && <ErrorNote>{err}</ErrorNote>}
      <div className="skill-rows">
        {list && list.length === 0 && <div className="hint">No connectors yet.</div>}
        {(list || []).map((c) => (
          <div key={c.id} className={"conn-item" + (c.enabled ? "" : " off")}>
            <div className="skill-row">
              <input type="checkbox" aria-label={`Use ${c.name}`} checked={c.enabled} title={c.enabled ? "On" : "Off"}
                onChange={async () => setList(await capi.patch(c.id, { enabled: !c.enabled }))} />
              <div className="grow"><b>{c.name}</b>
                <small className={c.error ? "bad-txt" : ""}>{c.error || `${c.tools.length} tools · ${c.url}`}</small></div>
              <button className="btn small ghost" onClick={() => setOpen(open === c.id ? null : c.id)}>{open === c.id ? "Hide tools" : "Tools"}</button>
              <button className="icon-btn" title="Check again" aria-label="Check again" disabled={busy === c.id}
                onClick={async () => { setBusy(c.id); try { setList(await capi.refresh(c.id)); } finally { setBusy(""); } }}>
                {busy === c.id ? <span className="spinner" /> : <IconRefresh />}</button>
              <button className="icon-btn" title="Remove" aria-label="Remove" onClick={async () => { setList(await capi.remove(c.id)); toast("Connector removed"); }}><IconTrash /></button>
            </div>
            {open === c.id && <div className="conn-tools">
              <label className="toggle"><input type="checkbox" checked={!c.ask_changes}
                onChange={async () => setList(await capi.patch(c.id, { ask_changes: !c.ask_changes }))} />
                Allow tools that change or delete things (only for connectors you trust)</label>
              <ul>{c.tools.map((t) => <li key={t.name}><code>{t.name}</code> {t.description}</li>)}</ul>
            </div>}
          </div>
        ))}
      </div>
      <button className="btn small" style={{ marginTop: 10 }} onClick={() => { setErr(""); setAdding({ name: "", url: "", token: "" }); }}>
        <IconPlus className="ico" /> Add a connector</button>
      {adding && (
        <Modal title="Add a connector" onClose={() => setAdding(null)}>
          <label className="field"><span>Name</span>
            <input type="text" value={adding.name} autoFocus maxLength={60} placeholder="e.g. My notes" onChange={(e) => setAdding({ ...adding, name: e.target.value })} /></label>
          <label className="field"><span>MCP server address</span>
            <input type="text" value={adding.url} maxLength={500} placeholder="e.g. http://host.docker.internal:8000/mcp"
              onChange={(e) => setAdding({ ...adding, url: e.target.value })} />
            <span className="hint" style={{ display: "block", marginTop: 4 }}>For a server running on this PC, use <code>host.docker.internal</code>
              {" "}instead of <code>localhost</code> (Burrow runs inside Docker). Addresses on the internet must start with https://.</span></label>
          <label className="field"><span>Key or token (optional)</span>
            <input type="password" value={adding.token} maxLength={4000} autoComplete="off" onChange={(e) => setAdding({ ...adding, token: e.target.value })} />
            <span className="hint" style={{ display: "block", marginTop: 4 }}>Kept on this PC only, never put in backups.</span></label>
          {err && <ErrorNote>{err}</ErrorNote>}
          <div className="row" style={{ marginTop: 8 }}>
            <button className="btn primary" disabled={!adding.name.trim() || !adding.url.trim() || busy === "add"} onClick={add}>
              {busy === "add" ? <><span className="spinner" /> Connecting…</> : "Add"}</button>
            <button className="btn ghost" onClick={() => setAdding(null)}>Cancel</button>
          </div>
        </Modal>
      )}
    </div>
  );
}
