import { ReactNode, useEffect, useRef, useState } from "react";

/** Claude-style drop-down menu: a trigger button and a floating list that closes on an outside click or Escape.
 * `children` gets a close() so items can shut the menu after they run. */
export function Dropdown({ trigger, title, label, className = "", btnClass = "icon-btn", align = "left", up = false, children, onOpenChange }: {
  trigger: ReactNode; title?: string; label?: string; className?: string; btnClass?: string;
  align?: "left" | "right"; up?: boolean; children: (close: () => void) => ReactNode; onOpenChange?: (open: boolean) => void;
}) {
  const [open, setOpenRaw] = useState(false);
  const setOpen = (v: boolean) => { setOpenRaw(v); onOpenChange?.(v); };
  const ref = useRef<HTMLDivElement>(null);
  const [room, setRoom] = useState<number | undefined>(undefined);
  useEffect(() => {  // v0.30.0: a menu that opens upward never goes under the top bar; it scrolls instead
    if (!open || !up || !ref.current) { setRoom(undefined); return; }
    const fit = () => { if (ref.current) setRoom(Math.max(180, ref.current.getBoundingClientRect().top - 64)); };
    fit();
    window.addEventListener("resize", fit);
    return () => window.removeEventListener("resize", fit);
  }, [open, up]);
  useEffect(() => {
    if (!open) return;
    const off = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") { e.stopPropagation(); setOpen(false); } };
    window.addEventListener("mousedown", off);
    window.addEventListener("keydown", key, true);
    return () => { window.removeEventListener("mousedown", off); window.removeEventListener("keydown", key, true); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);
  return (
    <div className={"dd " + className + (open ? " open" : "")} ref={ref}>
      <button className={btnClass} title={open ? undefined : title} aria-label={label || title} aria-haspopup="menu" aria-expanded={open}
        onClick={(e) => { e.stopPropagation(); setOpen(!open); }}>{trigger}</button>
      {open && <div className={"dd-menu" + (align === "right" ? " right" : "") + (up ? " up" : "")} role="menu"
        style={room ? { maxHeight: room, overflowY: "auto" } : undefined} onClick={(e) => e.stopPropagation()}>{children(() => setOpen(false))}</div>}
    </div>
  );
}

export function MenuItem({ icon, children, onClick, danger, hint, right, disabled, href }: {
  icon?: ReactNode; children: ReactNode; onClick?: () => void; danger?: boolean; hint?: string; right?: ReactNode;
  disabled?: boolean; href?: string;
}) {
  const body = <>{icon && <span className="mi-ico">{icon}</span>}
    <span className="mi-txt">{children}{hint && <small>{hint}</small>}</span>{right && <span className="mi-right">{right}</span>}</>;
  if (href) return <a className={"mi" + (danger ? " danger" : "")} role="menuitem" href={href} onClick={onClick}>{body}</a>;
  return <button className={"mi" + (danger ? " danger" : "")} role="menuitem" onClick={onClick} disabled={disabled}>{body}</button>;
}

export const MenuLine = () => <div className="mi-line" role="separator" />;
