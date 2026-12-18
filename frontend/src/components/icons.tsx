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

// Burrow's mark. Single colour, follows the accent. v1.1.1: one line thickness at every size, same as the icon
// files (docs/brand/make_logo.py STROKE = 5, the in-app thickness Ben picked); `small` is kept so callers don't change.
// v1.0 spiral logo (Ben, batch 22 #1): an even spiral. v1.0.2: no centre dot (Ben); path made by docs/brand/make_logo.py.
const SPIRAL = "M34.00 32.00L34.08 32.13L34.16 32.27L34.23 32.42L34.28 32.59L34.32 32.75L34.35 32.93L34.37 33.12L34.37 33.30L34.36 33.50L34.33 33.70L34.29 33.90L34.23 34.10L34.16 34.30L34.06 34.50L33.96 34.69L33.83 34.88L33.69 35.07L33.53 35.25L33.35 35.42L33.16 35.58L32.96 35.74L32.74 35.88L32.51 36.00L32.26 36.11L32.00 36.21L31.73 36.29L31.45 36.35L31.16 36.40L30.86 36.42L30.56 36.43L30.25 36.41L29.94 36.37L29.63 36.31L29.32 36.23L29.00 36.12L28.70 35.99L28.39 35.84L28.09 35.67L27.80 35.47L27.52 35.26L27.25 35.02L26.99 34.75L26.75 34.47L26.52 34.17L26.31 33.85L26.12 33.51L25.95 33.15L25.80 32.78L25.68 32.40L25.58 32.00L25.50 31.59L25.45 31.17L25.43 30.75L25.44 30.31L25.47 29.88L25.53 29.44L25.63 29.00L25.75 28.56L25.90 28.13L26.09 27.70L26.30 27.29L26.54 26.88L26.82 26.48L27.12 26.10L27.44 25.73L27.80 25.38L28.18 25.05L28.59 24.75L29.02 24.47L29.47 24.21L29.94 23.98L30.43 23.78L30.94 23.61L31.46 23.47L32.00 23.37L32.55 23.29L33.10 23.26L33.67 23.26L34.24 23.29L34.80 23.37L35.37 23.48L35.94 23.63L36.50 23.81L37.05 24.04L37.60 24.30L38.12 24.60L38.64 24.93L39.13 25.30L39.61 25.71L40.06 26.14L40.49 26.61L40.88 27.12L41.25 27.65L41.59 28.20L41.89 28.79L42.16 29.39L42.39 30.02L42.59 30.66L42.74 31.32L42.85 32.00L42.91 32.69L42.94 33.38L42.91 34.08L42.85 34.79L42.74 35.49L42.58 36.19L42.37 36.88L42.12 37.57L41.83 38.24L41.49 38.90L41.11 39.53L40.68 40.15L40.21 40.74L39.70 41.31L39.16 41.85L38.57 42.35L37.95 42.82L37.30 43.25L36.61 43.65L35.90 44.00L35.16 44.30L34.40 44.57L33.61 44.78L32.81 44.94L32.00 45.06L31.17 45.12L30.34 45.13L29.50 45.09L28.66 44.99L27.83 44.84L27.00 44.63L26.18 44.38L25.37 44.06L24.58 43.70L23.80 43.28L23.06 42.81L22.33 42.29L21.64 41.73L20.98 41.11L20.36 40.46L19.78 39.76L19.24 39.02L18.74 38.24L18.30 37.43L17.90 36.58L17.55 35.71L17.26 34.81L17.03 33.89L16.85 32.95L16.73 32.00L16.67 31.04L16.68 30.06L16.74 29.09L16.87 28.11L17.06 27.14L17.31 26.18L17.62 25.24L18.00 24.30L18.44 23.39L18.93 22.51L19.49 21.65L20.10 20.82L20.76 20.03L21.48 19.28L22.25 18.57L23.06 17.91L23.92 17.30L24.82 16.74L25.76 16.24L26.73 15.80L27.74 15.41L28.77 15.09L29.83 14.83L30.91 14.64L32.00 14.52L33.10 14.47L34.21 14.48L35.33 14.57L36.44 14.73L37.54 14.95L38.63 15.25L39.71 15.62L40.76 16.06L41.79 16.57L42.79 17.14L43.76 17.78L44.69 18.48L45.58 19.25L46.42 20.07L47.22 20.95L47.95 21.87L48.64 22.85L49.26 23.88L49.82 24.95L50.31 26.05L50.73 27.19L51.08 28.36L51.36 29.55L51.57 30.77L51.69 32.00L51.74 33.24L51.71 34.49L51.60 35.74L51.42 36.99L51.15 38.22L50.80 39.44L50.38 40.65L49.88 41.83L49.30 42.98L48.65 44.09L47.92 45.17L47.13 46.21L46.27 47.19L45.34 48.13L44.35 49.00L43.31 49.82L42.21 50.57L41.06 51.26L39.87 51.87L38.63 52.41L37.36 52.87L36.05 53.26L34.72 53.56L33.37 53.77L32.00 53.90L30.62 53.95L29.23 53.91L27.85 53.78L26.46 53.56L25.09 53.25L23.74 52.86L22.41 52.38L21.11 51.81L19.84 51.17L18.61 50.44L17.42 49.63L16.28 48.74L15.19 47.78L14.17 46.75L13.21 45.65L12.31 44.50L11.49 43.28L10.74 42.00L10.07 40.68L9.49 39.32L8.98 37.91L8.57 36.47L8.25 35.00L8.02 33.51L7.88 32.00L7.84 30.48L7.90 28.96L8.05 27.43L8.30 25.91L8.64 24.41L9.08 22.93L9.62 21.47L10.25 20.04L10.97 18.65L11.77 17.31";
export const Logo = ({ small = false }: { small?: boolean }) => (
  <svg viewBox="0 0 64 64" fill="none" stroke="currentColor" strokeWidth={5} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className={"logo-spiral" + (small ? " small" : "")}>
    <path d={SPIRAL} /></svg>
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
