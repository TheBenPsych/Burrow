// v0.29.0: Burrow in its own window. Edge and Chrome can install Burrow as an app (its own window, taskbar icon and
// Start menu entry, no tabs or address bar). This keeps the browser's install offer so Settings can show a button.

type InstallEvent = Event & { prompt: () => Promise<void>; userChoice: Promise<{ outcome: string }> };
let offer: InstallEvent | null = null;
const subs = new Set<() => void>();

export function setupAppWindow() {
  if ("serviceWorker" in navigator && window.isSecureContext) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }
  window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); offer = e as InstallEvent; subs.forEach((f) => f()); });
  window.addEventListener("appinstalled", () => { offer = null; subs.forEach((f) => f()); });
}
export const canInstall = () => !!offer;
export const inAppWindow = () => window.matchMedia?.("(display-mode: standalone)").matches || window.matchMedia?.("(display-mode: window-controls-overlay)").matches;
export function onInstallChange(f: () => void) { subs.add(f); return () => { subs.delete(f); }; }
export async function install(): Promise<boolean> {
  if (!offer) return false;
  await offer.prompt();
  const r = await offer.userChoice;
  offer = null;
  subs.forEach((f) => f());
  return r.outcome === "accepted";
}
