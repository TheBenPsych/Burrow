// v0.81.4: the desktop window's right-click menu. The window's own menu is on again (desktop/launcher.py), so a
// red-underlined word offers its fixes and text boxes get Cut, Copy and Paste. Everywhere else (empty page, buttons)
// that menu would only offer browser things like Back, Reload, Save as and Print, so it is kept away there.
// Selected text still gets it, so Copy works. Pictures keep their own "copy picture" (components/Viewers.tsx).
// In a normal browser (phone, Edge, Chrome) nothing changes.

const TEXT_INPUTS = new Set(["", "text", "search", "email", "url", "tel", "password", "number"]);

export function wantsTextMenu(target: EventTarget | null): boolean {
  const el = target instanceof Element ? target : target instanceof Node ? target.parentElement : null;
  if (!el) return false;
  const field = el.closest("textarea, input, [contenteditable]");
  if (field instanceof HTMLTextAreaElement) return true;
  if (field instanceof HTMLInputElement) return TEXT_INPUTS.has((field.getAttribute("type") || "").toLowerCase());
  if (field instanceof HTMLElement && field.isContentEditable) return true;
  const sel = window.getSelection();
  return !!sel && !sel.isCollapsed && sel.toString().trim() !== "";
}

export function setupTextMenu() {
  window.addEventListener("contextmenu", (e) => {
    if (e.defaultPrevented || !("pywebview" in window)) return;
    if (!wantsTextMenu(e.target)) e.preventDefault();
  });
}
