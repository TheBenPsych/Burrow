import { useState } from "react";
import { Project } from "../api";
import { Glyph, GlyphSvg, PROJECT_ICONS, glyphFor } from "./glyphs";

/** v1.0.0 project icon colours (Ben: each project its own colour, like Claude's project list). "" = plain grey. */
export const PROJECT_COLORS: { id: string; name: string; dark: string; light: string }[] = [
  { id: "", name: "Grey", dark: "#c3c8ca", light: "#4b5155" },
  { id: "teal", name: "Teal", dark: "#3ec7b5", light: "#0b7a70" },
  { id: "blue", name: "Blue", dark: "#58a8ff", light: "#1f62c4" },
  { id: "violet", name: "Violet", dark: "#a594ff", light: "#5b45d6" },
  { id: "pink", name: "Pink", dark: "#ff7a9c", light: "#b8325a" },
  { id: "red", name: "Red", dark: "#ff6b6b", light: "#b42323" },
  { id: "orange", name: "Orange", dark: "#ffa45c", light: "#a14e0b" },
  { id: "green", name: "Green", dark: "#7fd18b", light: "#2c7a3c" },
];

/** The project's icon in its colour, on a soft tinted square. */
export function ProjectIcon({ p, size = "md" }: { p: Pick<Project, "icon"> & { color?: string }; size?: "sm" | "md" | "lg" }) {
  return <span className={`p-icon ${size}`} data-c={p.color || ""}><Glyph v={p.icon} fallback="folder" /></span>;
}

/** Pick an icon and a colour. Used in the New project box (inside the Name field) and when editing a project. */
export function IconColorPicker({ icon, color, onIcon, onColor }: { icon: string; color: string; onIcon: (v: string) => void; onColor: (v: string) => void }) {
  const dark = document.documentElement.dataset.mode !== "light";
  return <div className="icp">
    <div className="icp-colors" role="radiogroup" aria-label="Colour">
      {PROJECT_COLORS.map((c) => <button key={c.id || "grey"} type="button" role="radio" aria-checked={color === c.id} title={c.name} aria-label={c.name}
        className={"swatch sm" + (color === c.id ? " on" : "")} style={{ background: dark ? c.dark : c.light }} onClick={() => onColor(c.id)} />)}
    </div>
    <div className="icp-icons" role="radiogroup" aria-label="Icon">
      {PROJECT_ICONS.map((o) => { const g = glyphFor(o); return g && <button key={o} type="button" role="radio" aria-checked={glyphFor(icon) === g}
        className={"icp-i" + (glyphFor(icon) === g ? " on" : "")} data-c={color} title={g} onClick={() => onIcon(o)}><GlyphSvg name={g} /></button>; })}
    </div>
  </div>;
}

/** An icon button that opens the picker below it. */
export function IconButtonPicker({ icon, color, onIcon, onColor }: { icon: string; color: string; onIcon: (v: string) => void; onColor: (v: string) => void }) {
  const [open, setOpen] = useState(false);
  return <span className="icp-wrap">
    <button type="button" className="icp-btn" onClick={() => setOpen(!open)} aria-expanded={open} title="Pick an icon and colour" aria-label="Pick an icon and colour">
      <ProjectIcon p={{ icon, color }} size="sm" /></button>
    {open && <div className="icp-pop" onMouseLeave={() => setOpen(false)}>
      <IconColorPicker icon={icon} color={color} onIcon={(v) => { onIcon(v); }} onColor={onColor} /></div>}
  </span>;
}
