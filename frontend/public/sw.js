// Burrow's app window (v0.29.0). It only lets Windows install Burrow as an app; it keeps nothing offline,
// so every page and reply always comes fresh from Burrow on your PC.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", () => {});
