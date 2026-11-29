import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource-variable/lexend";
import "@fontsource-variable/newsreader";
import { App } from "./App";
import "./theme.css";
import "./styles.css";
import "./artifacts.css";
import { applyAppearance } from "./theme";

applyAppearance();
createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
