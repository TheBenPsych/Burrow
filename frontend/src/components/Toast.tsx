import { useEffect, useState } from "react";
import { api } from "../api";

// v0.21.0: small notes at the bottom of the screen ("Copied", "Chat deleted · Undo"), like Claude.
// Deleting a chat waits a few seconds before it really happens, so Undo can bring it back.

export type Toast = { id: number; text: string; undo?: () => void; action?: { label: string; run: () => void }; ms: number };
type Listener = (t: Toast[]) => void;

let list: Toast[] = [];
let next = 1;
const listeners = new Set<Listener>();
const emit = () => listeners.forEach((l) => l(list));

export function toast(text: string, opts: { undo?: () => void; action?: Toast["action"]; ms?: number } = {}): number {
  const t: Toast = { id: next++, text, undo: opts.undo, action: opts.action, ms: opts.ms ?? (opts.undo || opts.action ? 6000 : 2400) };
  list = [...list.slice(-2), t];
  emit();
  setTimeout(() => dismiss(t.id), t.ms);
  return t.id;
}
export function dismiss(id: number) { list = list.filter((t) => t.id !== id); emit(); }

// ---------------------------------------------------------------- replies that finish in the background (v0.29.0)
// Leave a chat while it's still writing and the reply keeps going on the server. When it's done, a note says so
// (and, if Burrow is in the background and you allowed it, a Windows notification).
const watching = new Map<string, string>();  // chat id → title
let watchTimer: ReturnType<typeof setInterval> | undefined;
let openChat: ((id: string) => void) | undefined;
export function setOpenChat(f: (id: string) => void) { openChat = f; }
export function watchReply(id: string, title: string) {
  watching.set(id, title);
  if (watchTimer) return;
  watchTimer = setInterval(async () => {
    for (const [cid, name] of [...watching]) {
      try {
        const c = await api.conversation(cid);
        if (c.busy) continue;
        watching.delete(cid);
        const here = location.hash.startsWith(`#/chat/${cid}`);
        if (!here) {
          toast(`Reply ready in "${c.title || name}"`, { ms: 12000, action: { label: "Open", run: () => openChat?.(cid) } });
          if (document.hidden && "Notification" in window && Notification.permission === "granted") {
            try { new Notification("Burrow", { body: `Reply ready in "${c.title || name}"`, tag: cid }); } catch { /* ignore */ }
          }
        }
      } catch { watching.delete(cid); }
    }
    if (!watching.size) { clearInterval(watchTimer); watchTimer = undefined; }
  }, 2500);
}

// ---------------------------------------------------------------- delete with Undo
const hidden = new Set<string>();
const hiddenListeners = new Set<() => void>();
export const isHidden = (id: string) => hidden.has(id);
export function onHiddenChange(f: () => void) { hiddenListeners.add(f); return () => { hiddenListeners.delete(f); }; }
const hiddenChanged = () => hiddenListeners.forEach((f) => f());

/** Hide the chats now, delete them for real after the Undo note goes away. */
export function deleteChatsWithUndo(ids: string[], label: string, after?: () => void) {
  if (!ids.length) return;
  ids.forEach((i) => hidden.add(i));
  hiddenChanged();
  let undone = false;
  const ms = 6000;
  toast(label, { ms, undo: () => { undone = true; ids.forEach((i) => hidden.delete(i)); hiddenChanged(); } });
  const run = async () => {
    if (undone) return;
    for (const i of ids) await api.deleteConversation(i).catch(() => {});
    ids.forEach((i) => hidden.delete(i));
    hiddenChanged();
    after?.();
  };
  const timer = setTimeout(run, ms);
  // Closing the tab during the wait still deletes (as the note promised).
  const unload = () => { if (!undone) { clearTimeout(timer); ids.forEach((i) => navigator.sendBeacon?.(`/api/conversations/${i}/delete`)); } };
  window.addEventListener("pagehide", unload, { once: true });
  setTimeout(() => window.removeEventListener("pagehide", unload), ms + 100);
}

export function Toasts() {
  const [items, setItems] = useState<Toast[]>(list);
  useEffect(() => { listeners.add(setItems); return () => { listeners.delete(setItems); }; }, []);
  if (!items.length) return null;
  return (
    <div className="toasts" role="status" aria-live="polite">
      {items.map((t) => (
        <div key={t.id} className="toast">
          <span>{t.text}</span>
          {t.undo && <button onClick={() => { t.undo!(); dismiss(t.id); }}>Undo</button>}
          {t.action && <button onClick={() => { t.action!.run(); dismiss(t.id); }}>{t.action.label}</button>}
        </div>
      ))}
    </div>
  );
}
