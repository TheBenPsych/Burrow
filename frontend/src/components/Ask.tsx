import { useEffect, useState } from "react";
import { ConfirmDialog } from "./Modal";

// v0.74.0 one kind of pop-up: every "are you sure?" in Burrow uses the same box (Enter = yes, Esc = cancel),
// instead of the browser's grey window.confirm box.
type Ask = { title: string; text: string; yes: string; danger?: boolean; done: (ok: boolean) => void };
let push: ((a: Ask | null) => void) | null = null;

/** Shows the Burrow "are you sure?" box. Resolves true for yes, false for cancel. */
export function askYes(title: string, text: string, opts: { yes?: string; danger?: boolean } = {}): Promise<boolean> {
  return new Promise((done) => {
    if (!push) { done(window.confirm(`${title}\n\n${text}`)); return; }
    push({ title, text, yes: opts.yes || "Yes", danger: opts.danger, done });
  });
}

export function AskHost() {
  const [a, setA] = useState<Ask | null>(null);
  useEffect(() => { push = setA; return () => { push = null; }; }, []);
  if (!a) return null;
  const end = (ok: boolean) => { setA(null); a.done(ok); };
  return <ConfirmDialog title={a.title} yes={a.yes} danger={a.danger} onYes={() => end(true)} onNo={() => end(false)}>
    {a.text.split("\n").map((l, i) => <span key={i}>{l}<br /></span>)}
  </ConfirmDialog>;
}
