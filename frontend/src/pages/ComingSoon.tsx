import { GlyphSvg } from "../components/glyphs";

export function ComingSoon({ title, stage, text }: { title: string; stage: number; text: string }) {
  return (
    <>
      <div className="topbar"><h1>{title}</h1></div>
      <div className="page"><div className="empty"><div className="big"><GlyphSvg name="cone" /></div>
        <div style={{ color: "var(--text)", fontSize: 17 }}>Coming in Stage {stage}</div><div>{text}</div></div></div>
    </>
  );
}
