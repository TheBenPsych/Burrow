const P = (d: string) => (props: { className?: string }) => (
  <svg className={props.className ?? "ico"} viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d={d} /></svg>
);
export const IconChat = P("M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12Z");
export const IconBox = P("M21 8 12 3 3 8v8l9 5 9-5V8ZM3 8l9 5 9-5M12 13v8");
export const IconImage = P("M4 5h16v14H4zM4 15l4-4 4 4 3-3 5 5M15 9h.01");
export const IconClip = P("M21 11.5l-8.6 8.6a5.5 5.5 0 0 1-7.8-7.8l8.6-8.6a3.7 3.7 0 0 1 5.2 5.2l-8.6 8.6a1.8 1.8 0 0 1-2.6-2.6l7.9-7.9");
export const IconFile = P("M14 3H6v18h12V7zM14 3v4h4M9 13h6M9 17h6");
export const IconVideo = P("M3 6h13v12H3zM16 10l5-3v10l-5-3");
export const IconSpark = P("M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18M6 18l2.5-2.5M15.5 8.5 18 6");
export const IconUsers = P("M16 20v-1a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v1M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8M22 20v-1a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8");
export const IconCog = P("M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1Z");
export const IconWand = P("M15 4V2M15 10V8M11 6h2M17 6h2M3 21l12-12M13.5 7.5l3 3");
export const IconPlus = P("M12 5v14M5 12h14");
export const IconX = P("M18 6 6 18M6 6l12 12");
export const IconSend = P("M5 12h14M13 6l6 6-6 6");
export const IconPlay = P("M8 5v14l11-7z");
export const IconPower = P("M12 3v9M6.4 6.4a8 8 0 1 0 11.2 0");
export const IconStop = P("M7 7h10v10H7z");
export const IconRefresh = P("M21 12a9 9 0 1 1-2.6-6.4M21 4v5h-5");
export const IconEdit = P("M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z");
export const IconTrash = P("M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14");
export const IconCopy = P("M9 9h11v11H9zM5 15H4V4h11v1");
export const IconSliders = P("M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6");
export const IconDownload = P("M12 3v12M7 10l5 5 5-5M5 21h14");
export const IconSidebar = P("M4 4h16v16H4zM9 4v16");
export const IconFolder = P("M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z");
export const IconBulb = P("M9 18h6M10 21h4M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3Z");
export const IconCheck = P("M5 12.5 10 17 19 7");
export const IconNote = P("M6 3h9l4 4v14H6zM14 3v5h5M9 13h7M9 17h5");
export const IconGlobe = P("M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM3.6 9h16.8M3.6 15h16.8M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18");
export const IconCode = P("M8 7 3 12l5 5M16 7l5 5-5 5M14 4l-4 16");
export const IconPin = P("M12 17v5M9 3h6l-1 6 4 4v2H6v-2l4-4-1-6Z");
export const IconSearch = P("M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14ZM21 21l-4.3-4.3");
export const IconUpload = P("M12 21V9M7 14l5-5 5 5M5 3h14");
export const IconHeart = P("M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1-1.1a5.5 5.5 0 0 0-7.8 7.8L12 21l8.8-8.6a5.5 5.5 0 0 0 0-7.8Z");

export const IconPalette = P("M12 21a9 9 0 1 1 9-9c0 2.2-1.8 3.5-4 3.5h-2a2 2 0 0 0-1.4 3.4A1.3 1.3 0 0 1 12 21ZM7.5 11h.01M10 7h.01M15 7.5h.01M17 11.5h.01");
export const IconChip = P("M7 7h10v10H7zM10 3v4M14 3v4M10 17v4M14 17v4M3 10h4M3 14h4M17 10h4M17 14h4");
export const IconDrive = P("M3 13h18v6H3zM5 13l2.5-8h9L19 13M7 16h.01M11 16h.01");
export const IconShield = P("M12 21s8-3.5 8-10V5l-8-2-8 2v6c0 6.5 8 10 8 10Z");
export const IconLifebuoy = P("M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM5.6 5.6l3.6 3.6M14.8 14.8l3.6 3.6M18.4 5.6l-3.6 3.6M9.2 14.8l-3.6 3.6");

// Burrow's "Tunnel" mark: three arches going deeper. Single color, follows the color scheme's accent.
// The 28px sidebar slot uses the full mark; `small` is the simpler version for 20px and under.
// v1.0 spiral logo (Ben, batch 22 #1): an even spiral winding in to a small light at the centre.
const SPIRAL = "M34.0 32.0L34.3 32.6L34.4 33.3L34.2 34.1L33.8 34.9L33.1 35.6L32.2 36.2L31.0 36.4L29.8 36.3L28.5 35.9L27.3 35.1L26.4 34.0L25.7 32.5L25.4 30.8L25.6 29.1L26.3 27.3L27.4 25.7L29.0 24.4L31.0 23.6L33.2 23.3L35.5 23.5L37.8 24.4L39.8 25.9L41.4 27.9L42.5 30.3L42.9 33.1L42.6 35.9L41.6 38.7L39.8 41.2L37.4 43.2L34.5 44.5L31.2 45.1L27.8 44.8L24.5 43.7L21.6 41.7L19.1 38.9L17.5 35.5L16.7 31.7L16.9 27.8L18.2 23.9L20.4 20.4L23.5 17.6L27.4 15.5L31.7 14.6L36.2 14.7L40.6 16.0L44.6 18.4L47.9 21.8L50.3 26.1L51.6 30.8L51.6 35.9L50.3 40.9L47.7 45.4L44.0 49.3L39.4 52.1L34.1 53.7L28.5 53.9L23.0 52.6L17.9 49.9L13.5 46.0L10.2 41.0L8.3 35.3L7.9 29.1L9.1 23.0L11.8 17.3";
export const Logo = ({ small = false }: { small?: boolean }) => (
  <svg viewBox="0 0 64 64" fill="none" stroke="currentColor" strokeWidth={small ? 6.5 : 5} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className="logo-spiral">
    <path d={SPIRAL} />{!small && <circle cx="32" cy="32" r="3.2" fill="currentColor" stroke="none" className="logo-dot" />}</svg>
);
export const IconClapper = P("M3 10h18v10H3zM3 10l2-5h14l2 5M8 5l-2 5M13 5l-2 5M18 5l-2 5");
export const IconHelp = P("M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM9.5 9a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6V14M12 17.5h.01");
export const IconLock = P("M6 11h12v10H6zM8.5 11V7.5a3.5 3.5 0 0 1 7 0V11");
export const IconBook = P("M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2V5ZM4 19a2 2 0 0 1 2-2h13M8 7h7");
export const IconKey = P("M14 10a4 4 0 1 0-3.5 4L4 20.5V22h3v-2h2v-2h2l1.5-1.5A4 4 0 0 0 14 10ZM15 9h.01");
export const IconStar = P("M12 3l2.8 5.7 6.2.9-4.5 4.4 1 6.2L12 17.3 6.5 20.2l1-6.2L3 9.6l6.2-.9Z");
export const IconPause = P("M8 5v14M16 5v14");
export const IconGauge = P("M12 14l4-4M3.5 18a9 9 0 1 1 17 0");
export const IconMic = P("M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3ZM5 11a7 7 0 0 0 14 0M12 18v3");
export const IconSpeaker = P("M4 9h4l5-4v14l-5-4H4zM16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12");
export const IconChevronDown = P("M6 9l6 6 6-6");
export const IconChevronRight = P("M9 6l6 6-6 6");
export const IconDots = P("M5 12h.01M12 12h.01M19 12h.01");
export const IconSort = P("M7 4v16M3 16l4 4 4-4M17 20V4M13 8l4-4 4 4");
export const IconLayers = P("M12 3 2 8l10 5 10-5-10-5ZM2 13l10 5 10-5M2 17.5l10 5 10-5");
export const IconUpdate = P("M12 3v12M7 10l5 5 5-5M4 21h16");
export const IconChevronLeft = P("M15 6l-6 6 6 6");
export const IconShapes = P("M4 4h7v7H4zM17.5 4a3.5 3.5 0 1 1 0 7 3.5 3.5 0 0 1 0-7ZM13 20l4.5-7 4.5 7zM4 14h7v6H4z");
export const IconExpand = P("M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7");
export const IconShrink = P("M4 14h6v6M20 10h-6V4M14 10l7-7M3 21l7-7");
export const IconKeyboard = P("M3 6.5h18v11H3ZM7 10h.01M11 10h.01M15 10h.01M19 10h.01M7 14h10");
export const IconGhost = P("M5 20V10a7 7 0 0 1 14 0v10l-2.3-1.6L14.3 20 12 18.4 9.7 20l-2.4-1.6ZM9.5 10.5h.01M14.5 10.5h.01");
export const IconPixels = P("M4 4h5v5H4zM9 9h6v6H9zM15 4h5v5h-5zM4 15h5v5H4zM15 15h5v5h-5z");
// v0.71.0 a grass block, for the Minecraft page
export const IconCube = P("M12 2 3 7v10l9 5 9-5V7zM3 7l9 5 9-5M12 12v10M3 10l4 2M17 12l4-2");
// v0.72.0 a game pad, for the Game maker page
export const IconPad = P("M6 8h12a4 4 0 0 1 4 4v1a4 4 0 0 1-7 2.6L14 14h-4l-1 1.6A4 4 0 0 1 2 13v-1a4 4 0 0 1 4-4ZM7 10v4M5 12h4M15.5 11.5h.01M17.5 13.5h.01");
export const IconMusic = P("M9 18V5l12-2v13M9 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0ZM21 16a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z");
export const IconFilm = P("M4 3h16v18H4zM8 3v18M16 3v18M4 8h4M4 12h4M4 16h4M16 8h4M16 12h4M16 16h4");
export const IconThumbDown = P("M17 14V3M7 3h10v11l-4 7a2 2 0 0 1-2.8-1.6L11 15H5a2 2 0 0 1-2-2.3l1.2-7A2 2 0 0 1 6.2 4H7");
export const IconThumbUp = P("M7 10v11M17 21H7V10l4-7a2 2 0 0 1 2.8 1.6L13 9h6a2 2 0 0 1 2 2.3l-1.2 7A2 2 0 0 1 17.8 20H17");
export const IconChart = P("M4 20V10M10 20V4M16 20v-7M22 20H2");
