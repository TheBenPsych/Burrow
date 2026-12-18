import { setupAppWindow } from "./appwindow";
import { setupTextMenu } from "./textmenu";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource-variable/lexend";
import "@fontsource-variable/newsreader";
import "@fontsource-variable/inter";
import { App } from "./App";
import "./theme.css";
import "./styles.css";
import "./artifacts.css";
import "./calm.css";
import "./threads.css";
import "./everyday.css";
import "./learning.css";
import "./studio.css";
import "./avstudio.css";
import "./design.css";
import "./minecraft.css";
import "./chatkit.css";
import "./ui/claude.css";
import "./ui/v1.css";
import { applyAppearance, watchSystemTheme } from "./theme";

applyAppearance();
watchSystemTheme();
setupAppWindow();
setupTextMenu();

// v0.51.2: if this page is older than the one Burrow now serves (a window or browser kept it from before an update),
// load the new one once. Without this, an updated Burrow could keep showing old menus.
fetch("/", { cache: "no-store" }).then((r) => r.text()).then((html) => {
  const now = html.match(/assets\/index-[\w-]+\.js/)?.[0];
  const mine = Array.from(document.scripts).map((x) => x.src).find((x) => /assets\/index-/.test(x));
  let tried = "";
  try { tried = sessionStorage.getItem("burrow.reloadedFor") || ""; } catch { /* private window */ }
  if (now && mine && !mine.includes(now) && tried !== now) {
    try { sessionStorage.setItem("burrow.reloadedFor", now); } catch { /* private window */ }
    window.location.reload();
  }
}).catch(() => {});
createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
