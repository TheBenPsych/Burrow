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
  const [flip, setFlip] = useState(false);  // an "up" menu with no room above opens downward instead
  const menuRef = useRef<HTMLDivElement>(null);
  const cssMax = useRef<number | undefined>(undefined);
  useEffect(() => {
    // v0.85.2: fit the menu inside the visible area. That is the window AND any scrolling box around the button
    // (a project page scrolls, so the old "room up to the top bar" check let the menu go under its edge).
    if (!open || !ref.current) { setRoom(undefined); setFlip(false); cssMax.current = undefined; return; }
    const fit = () => {
      if (!ref.current) return;
      const r = ref.current.getBoundingClientRect();
      let top = up ? 64 : 0, bottom = window.innerHeight;  // 64: never under the top bar
      for (let el = ref.current.parentElement; el && el !== document.body; el = el.parentElement) {
        const cs = getComputedStyle(el);
        if (/(auto|scroll|hidden|clip)/.test(cs.overflowY + cs.overflow)) {
          const b = el.getBoundingClientRect();
          top = Math.max(top, b.top); bottom = Math.min(bottom, b.bottom);
        }
      }
      const above = r.top - top - 12, below = bottom - r.bottom - 12;
      const m = menuRef.current;
      if (m && cssMax.current === undefined) {  // keep any smaller max-height the menu's own CSS asks for
        const v = parseFloat(getComputedStyle(m).maxHeight);
        cssMax.current = Number.isFinite(v) ? v : Infinity;
      }
      const want = m ? m.scrollHeight : 400;
      const flipIt = up ? (above < want && below > above) : (below < want && above > below);
      const opensUp = up !== flipIt;
      const space = Math.min(cssMax.current ?? Infinity, Math.max(160, Math.floor(opensUp ? above : below)));
      setFlip(flipIt);
      setRoom(space);
    };
    fit();
    const raf = requestAnimationFrame(fit);  // again once the menu is drawn and its real height is known
    window.addEventListener("resize", fit);
    window.addEventListener("scroll", fit, true);
    return () => { cancelAnimationFrame(raf); window.removeEventListener("resize", fit); window.removeEventListener("scroll", fit, true); };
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
      {open && <div ref={menuRef} className={"dd-menu" + (align === "right" ? " right" : "") + (up !== flip ? " up" : "")} role="menu"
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
