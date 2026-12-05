/** v0.77.0 chats finishing: a soft done sound (off unless you turn it on) and a dot on chats that finished while you
 * were somewhere else. Both are kept in this browser. */

const SOUND_KEY = "burrow.doneSound";
const UNSEEN_KEY = "burrow.unseen";

export function getDoneSound(): boolean { try { return localStorage.getItem(SOUND_KEY) === "on"; } catch { return false; } }
export function setDoneSound(on: boolean) { try { localStorage.setItem(SOUND_KEY, on ? "on" : "off"); } catch { /* private window */ } }

let ctx: AudioContext | null = null;
const played = new Map<string, number>();

/** Two soft notes, quiet. */
export function playChime() {
  try {
    ctx = ctx || new AudioContext();
    const t0 = ctx.currentTime + 0.02;
    [[660, 0], [880, 0.14]].forEach(([f, d]) => {
      const o = ctx!.createOscillator(), g = ctx!.createGain();
      o.type = "sine"; o.frequency.value = f;
      g.gain.setValueAtTime(0, t0 + d);
      g.gain.linearRampToValueAtTime(0.06, t0 + d + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, t0 + d + 0.5);
      o.connect(g).connect(ctx!.destination);
      o.start(t0 + d); o.stop(t0 + d + 0.55);
    });
  } catch { /* no sound on this browser */ }
}

/** A reply finished in chat `id`: play the sound once (if it's on). */
export function replyDone(id: string) {
  const now = Date.now();
  if ((played.get(id) || 0) > now - 8000) return;
  played.set(id, now);
  if (getDoneSound()) playChime();
}

export function getUnseen(): string[] { try { return JSON.parse(localStorage.getItem(UNSEEN_KEY) || "[]"); } catch { return []; } }
function saveUnseen(l: string[]) {
  try { localStorage.setItem(UNSEEN_KEY, JSON.stringify(l.slice(-50))); } catch { /* private window */ }
  window.dispatchEvent(new Event("burrow-unseen"));
}
export function markUnseen(id: string) { const l = getUnseen(); if (!l.includes(id)) saveUnseen([...l, id]); }
export function markSeen(id: string) { const l = getUnseen(); if (l.includes(id)) saveUnseen(l.filter((x) => x !== id)); }
