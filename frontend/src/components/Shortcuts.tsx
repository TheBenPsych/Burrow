import { Modal } from "./Modal";

// v0.21.0: the keyboard shortcut list (Ctrl+/), like Claude's.
const ROWS: [string[], string][] = [
  [["Ctrl", "Shift", "O"], "New chat"],
  [["Ctrl", "K"], "Search your chats"],
  [["Ctrl", "Shift", "S"], "Open or close the sidebar"],
  [["Ctrl", "/"], "Show this list"],
  [["Ctrl", "Alt", "Space"], "Open Burrow from anywhere in Windows (after Settings → Look and feel → Quick open)"],
  [["Enter"], "Send your message"],
  [["Shift", "Enter"], "New line in your message"],
  [["Esc"], "Close a menu, dialog or full-screen artifact"],
];

export function ShortcutsDialog({ onClose }: { onClose: () => void }) {
  return (
    <Modal title="Keyboard shortcuts" onClose={onClose}>
      <div className="keys">
        {ROWS.map(([k, what]) => (
          <div key={what} className="keys-row"><span>{what}</span>
            <span className="keys-k">{k.map((x) => <kbd key={x}>{x}</kbd>)}</span></div>
        ))}
      </div>
      <p className="hint">On a Mac, use Cmd instead of Ctrl.</p>
    </Modal>
  );
}
