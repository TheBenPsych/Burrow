import { ReactNode, useEffect } from "react";

export function Modal({ title, onClose, children, wide }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  return (
    <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={"modal" + (wide ? " wide" : "")} role="dialog" aria-label={title}>
        <h2>{title}</h2>
        {children}
      </div>
    </div>
  );
}

/** A small "are you sure?" box (Claude-style). Clicks inside never reach whatever row it was opened from. */
export function ConfirmDialog({ title, children, yes, no = "Cancel", danger, onYes, onNo }: {
  title: string; children: ReactNode; yes: string; no?: string; danger?: boolean; onYes: () => void; onNo: () => void;
}) {
  return (
    <div onClick={(e) => e.stopPropagation()}>
      <Modal title={title} onClose={onNo}>
        <p className="confirm-text">{children}</p>
        <div className="row" style={{ justifyContent: "flex-end", marginTop: 18 }}>
          <button className="btn ghost" onClick={onNo}>{no}</button>
          <button className={"btn " + (danger ? "danger-solid" : "primary")} onClick={onYes} autoFocus>{yes}</button>
        </div>
      </Modal>
    </div>
  );
}
