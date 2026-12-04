import { useEffect, useRef } from "react";
import { req } from "./api";

const PICTURE = /\b(draw|picture|image|photo|pic|show me|illustrat|paint|portrait|sketch|clip|video|animate)/i;

/** v0.57.0 swap while you type: while the chat model is resting, typing brings it back straight away, and words about
 *  a picture get the picture model ready in spare RAM. Each is asked for once per message. */
export function useSwapWhileTyping(text: string, resting: boolean) {
  const asked = useRef({ chat: false, picture: false });
  useEffect(() => {
    if (!text.trim()) { asked.current = { chat: false, picture: false }; return; }
    const wantChat = resting && !asked.current.chat;
    const wantPic = PICTURE.test(text) && !asked.current.picture;
    if (!wantChat && !wantPic) return;
    const t = setTimeout(() => {
      if (wantChat) asked.current.chat = true;
      if (wantPic) asked.current.picture = true;
      req("POST", "/api/swap/early", { text: text.slice(0, 4000) }).catch(() => {});
    }, 350);
    return () => clearTimeout(t);
  }, [text, resting]);
}
