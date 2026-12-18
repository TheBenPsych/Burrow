import { useEffect, useState } from "react";
import { req } from "../api";
import { Modal } from "./Modal";
import { toast } from "./Toast";

type Opt = { id: string; label: string; recommended?: boolean; note?: string };
type Card = { question: string; items: { kind: string; label: string }[]; options: Opt[] };

/** v0.92.0 (batch 18, 8): jobs left unfinished when Burrow last closed. One question, nothing restarts by itself. */
export function CarryOn({ ready }: { ready: boolean }) {
  const [card, setCard] = useState<Card | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!ready) return;
    req<{ card: Card | null }>("GET", "/api/resume").then((r) => setCard(r.card)).catch(() => {});
  }, [ready]);
  if (!card) return null;
  const answer = (action: string) => {
    setBusy(true);
    req<{ started?: number; failed?: string[]; dropped?: number }>("POST", "/api/resume", { action })
      .then((r) => {
        if (action === "carry_on") {
          toast(r.failed?.length ? `Carrying on with ${r.started ?? 0}. Couldn't restart: ${r.failed.join("; ")}`
            : `Carrying on with ${r.started ?? 0} unfinished job${r.started === 1 ? "" : "s"}.`);
        }
        setCard(null);
      })
      .catch((e) => { toast(String(e?.message ?? e)); setBusy(false); });
  };
  return (
    <Modal title="Carry on where Burrow stopped?" onClose={() => answer("drop")}>
      <div className="stack">
        <div>{card.question}</div>
        <ul className="muted" style={{ margin: 0, paddingLeft: 18, maxHeight: 160, overflowY: "auto" }}>
          {card.items.slice(0, 12).map((it, i) => <li key={i}>{it.label}</li>)}
          {card.items.length > 12 && <li>and {card.items.length - 12} more</li>}
        </ul>
        <div className="row" style={{ justifyContent: "flex-end", gap: 8, flexWrap: "wrap" }}>
          {card.options.slice().reverse().map((o) => (
            <button key={o.id} className={"btn " + (o.recommended ? "primary" : "ghost")} disabled={busy}
              title={o.note} onClick={() => answer(o.id)} autoFocus={o.recommended}>{o.label}</button>
          ))}
        </div>
      </div>
    </Modal>
  );
}
