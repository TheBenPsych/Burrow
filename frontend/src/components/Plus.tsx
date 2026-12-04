import { ReactNode } from "react";
import { Dropdown, MenuLine } from "./Menu";
import { ReplyStyle } from "../api";
import { IconCog, IconEdit as IconPen, IconPlus, IconX } from "./icons";

/** v0.51.2: the "+" in the message box only adds files and pictures, like Claude. */
export function AddFilesButton({ onClick, hint }: { onClick: () => void; hint?: string }) {
  return <button type="button" className="plus-btn" onClick={onClick} title={hint || "Add files or pictures"}
    aria-label="Add files or pictures"><IconPlus /></button>;
}

// v0.18.0: one menu in the message box, like Claude (v0.51.2: behind a cog; the "+" next to it adds files). Modes are automatic by default (the AI decides per
// message); each can be forced on or off here. Only modes you forced show as small chips next to the "+".

export type Tri = "auto" | "on" | "off";
export type ModeRow = {
  key: string; icon: ReactNode; label: string; value: Tri; onChange: (v: Tri) => void;
  /** Words for the three choices, e.g. { auto: "Auto", on: "Always", off: "Off" }. */ names?: Partial<Record<Tri, string>>;
  hint?: string; disabled?: string; extra?: ReactNode;
  /** Short words on the chip when forced, e.g. "Web on". */ chip?: Partial<Record<Tri, string>>;
};
export type ActionRow = { key: string; icon: ReactNode; label: string; hint?: string; onClick: () => void; on?: boolean; disabled?: boolean };

export const triOf = (v: unknown): Tri => (v === true ? "on" : v === false ? "off" : "auto");
export const fromTri = (t: Tri): boolean | undefined => (t === "on" ? true : t === "off" ? false : undefined);
/** A chat's settings with one mode set; "auto" removes the key, so the chat follows the automatic choice. */
export function withMode(settings: Record<string, unknown>, key: string, t: Tri): Record<string, unknown> {
  const s = { ...settings };
  if (t === "auto") delete s[key]; else s[key] = t === "on";
  return s;
}

/** v0.22.0: reply styles (Normal, Concise, Explanatory, Formal and your own). */
export type StylePick = { value: string; styles: ReplyStyle[]; onChange: (id: string) => void; onManage: () => void };

export function PlusMenu({ actions, modes, after, style, add }: { actions: ActionRow[]; modes: ModeRow[]; after?: ActionRow[]; style?: StylePick;
  /** The "+" before the cog: adds files and pictures. */ add?: { onClick: () => void; hint?: string } }) {
  const styleNow = style?.styles.find((s) => s.id === style.value);
  const forced = modes.filter((m) => m.value !== "auto" && !m.disabled);
  const active = (after || []).filter((a) => a.on);
  return (
    <div className="plus-row">
      {add && <AddFilesButton onClick={add.onClick} hint={add.hint} />}
      <Dropdown up className="plus-dd" btnClass="plus-btn cog" title="Chat settings: modes, style and tools" label="Chat settings: modes, style and tools" trigger={<IconCog />}>
        {(close) => <div className="plus-menu">
          {actions.map((a) => <button key={a.key} className="mi" disabled={a.disabled} onClick={() => { close(); a.onClick(); }}>
            <span className="mi-ico">{a.icon}</span><span className="mi-txt">{a.label}{a.hint && <small>{a.hint}</small>}</span></button>)}
          {actions.length > 0 && <MenuLine />}
          <div className="plus-head">Modes <small>Auto lets the AI decide for each message</small></div>
          {modes.map((m) => (
            <div key={m.key} className={"mode-row" + (m.disabled ? " off" : "")} title={m.disabled || m.hint}>
              <span className="mi-ico">{m.icon}</span>
              <span className="mi-txt">{m.label}{(m.disabled || m.hint) && <small>{m.disabled || m.hint}</small>}{m.extra}</span>
              {!m.disabled && <span className="tri" role="radiogroup" aria-label={m.label}>
                {(["auto", "on", "off"] as Tri[]).map((t) => (
                  <button key={t} role="radio" aria-checked={m.value === t} className={m.value === t ? "on" : ""}
                    onClick={() => m.onChange(t)}>{m.names?.[t] ?? (t === "auto" ? "Auto" : t === "on" ? "Always" : "Off")}</button>
                ))}
              </span>}
            </div>
          ))}
          {style && style.styles.length > 0 && <><MenuLine />
            <div className="plus-head">Style <small>How replies are written</small></div>
            <div className="style-list" role="radiogroup" aria-label="Reply style">
              {style.styles.map((s) => <button key={s.id} role="radio" aria-checked={style.value === s.id}
                className={"style-opt" + (style.value === s.id ? " on" : "")} title={s.blurb || s.text}
                onClick={() => style.onChange(s.id)}>{s.name}</button>)}
              <button className="style-opt add" onClick={() => { close(); style.onManage(); }}>Your styles…</button>
            </div></>}
          {after && after.length > 0 && <><MenuLine />
            {after.map((a) => <button key={a.key} className={"mi" + (a.on ? " picked" : "")} disabled={a.disabled} onClick={() => { close(); a.onClick(); }}>
              <span className="mi-ico">{a.icon}</span><span className="mi-txt">{a.label}{a.hint && <small>{a.hint}</small>}</span></button>)}</>}
        </div>}
      </Dropdown>
      {forced.map((m) => (
        <button key={m.key} className={"mode-chip " + m.value} onClick={() => m.onChange("auto")}
          title={`${m.label}: ${m.names?.[m.value] ?? (m.value === "on" ? "always" : "off")} in this chat. Click to go back to Auto.`}>
          {m.icon}{m.chip?.[m.value] ?? (m.value === "on" ? m.label : `No ${m.label.toLowerCase()}`)}<IconX className="ico x" /></button>
      ))}
      {style && styleNow && styleNow.id !== "normal" && <button className="mode-chip on" onClick={() => style.onChange("normal")}
        title={`Style: ${styleNow.name}. Click to go back to Normal.`}><IconPen />{styleNow.name}<IconX className="ico x" /></button>}
      {active.map((a) => <button key={a.key} className="mode-chip on" onClick={a.onClick} title={a.hint}>{a.icon}{a.label}</button>)}
    </div>
  );
}
