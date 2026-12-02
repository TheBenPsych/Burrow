import { setupAppWindow } from "./appwindow";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource-variable/lexend";
import "@fontsource-variable/newsreader";
import { App } from "./App";
import "./theme.css";
import "./styles.css";
import "./artifacts.css";
import "./calm.css";
import { applyAppearance, watchSystemTheme } from "./theme";

applyAppearance();
watchSystemTheme();
setupAppWindow();
createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
