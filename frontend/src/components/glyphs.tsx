/* Burrow's own picture icons: characters, projects, guides and setups.
   Same drawing rules as icons.tsx (24×24 grid, 1.8 round strokes, no fill) so everything matches the Tunnel logo
   and takes its colour from the color scheme (currentColor).

   Characters and projects still SAVE an emoji (old chats, backups and character cards keep working, and the AI can
   pick one), but the app never shows the emoji: <Glyph> turns it into the matching drawn icon. Anything it doesn't
   know shows the character's first letter instead. */

type Def = string | { d: string; dots?: [number, number][] };

const G = {
  // ---- characters ----
  smile: { d: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM8.5 14.5a4.5 4.5 0 0 0 7 0", dots: [[9, 10], [15, 10]] },
  fox: { d: "M4 3.5 8 8h8l4-4.5V11l-8 10-8-10ZM4 11c3.2 0 5.5 1.6 8 4.6 2.5-3 4.8-4.6 8-4.6", dots: [[9.2, 11.6], [14.8, 11.6]] },
  wolf: { d: "M5 2.5 8.5 8h7L19 2.5l1.5 9-3.5 3.5-5 6-5-6-3.5-3.5ZM10.5 18h3", dots: [[9.5, 12], [14.5, 12]] },
  cat: { d: "M5 3.5 8.5 7h7L19 3.5V12a7 7 0 0 1-14 0ZM10.5 15.5l1.5 1 1.5-1M2 13.5h4M18 13.5h4M2.5 16.5 6 15.5M21.5 16.5 18 15.5", dots: [[9.5, 11.5], [14.5, 11.5]] },
  elf: { d: "M12 19.5a6 6 0 0 0 6-6V10a6 6 0 0 0-12 0v3.5a6 6 0 0 0 6 6ZM6 11 2 7.5l4.2 6.8M18 11l4-3.5-4.2 6.8M6 9.5c2.8 0 5-1.8 6-4.5 1 2.7 3.2 4.5 6 4.5", dots: [[9.5, 13], [14.5, 13]] },
  wizard: { d: "M2.5 19.5c3.5 1.6 15.5 1.6 19 0M5 19 11.5 3 18 19M8.6 11.5c2 .7 4.3.7 6.4 0M18.5 4l.5 1.5 1.5.5-1.5.5-.5 1.5-.5-1.5-1.5-.5 1.5-.5Z" },
  dragon: { d: "M6.5 21c-1.3-2.8-1.9-6-1.3-9L6 9 3 3l5.8 4H14l7 3.2v2.6h-6.5l4.5 2.4-5.8 2.3-1.2 3.5M3.5 15.5 5.5 15M3.5 18.5l2.6-.6", dots: [[11.6, 9.6]] },
  robot: { d: "M7 8.5h10a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2ZM12 8.5V5.5M9.5 16.5h5M2.5 12.5v3M21.5 12.5v3", dots: [[12, 4.2], [9.5, 13], [14.5, 13]] },
  astronaut: { d: "M12 20.5a8.5 8.5 0 1 0 0-17 8.5 8.5 0 0 0 0 17ZM8.5 8.5h7a2 2 0 0 1 2 2v.5a4 4 0 0 1-4 4h-3a4 4 0 0 1-4-4v-.5a2 2 0 0 1 2-2ZM14.5 10.5l1 1" },
  detective: { d: "M3 14.5c3.5 1.8 14.5 1.8 18 0M6 14 7.4 6.2c.2-1.1 1.3-1.6 2.3-1.2L12 6l2.3-1c1-.4 2.1.1 2.3 1.2L18 14M6.8 10.8c3.4.9 7 .9 10.4 0M8 21.5a2 2 0 1 0 0-4 2 2 0 0 0 0 4ZM16 21.5a2 2 0 1 0 0-4 2 2 0 0 0 0 4ZM10 19.5h4" },
  bat: { d: "M12 9 10.8 6.5 10.2 9.4C8.2 8 5.2 7.5 2 8.5c1.6 1 2.3 3 2.2 5 1.8-1 3.8-.9 5.3.3.4 1.6 1.2 3 2.5 4.2 1.3-1.2 2.1-2.6 2.5-4.2 1.5-1.2 3.5-1.3 5.3-.3-.1-2 .6-4 2.2-5-3.2-1-6.2-.5-8.2.9l-.6-2.9Z" },
  unicorn: { d: "M18 21v-8.5A8 8 0 0 0 13 5.2L10.2 7 5 13l1.6 2.5L10.5 14v7M10.6 6.8 6.5 2M13 5.2c2.2 1.3 3.5 3.6 3.5 6.3", dots: [[10.3, 10.2]] },
  ghost: { d: "M5 21V10a7 7 0 0 1 14 0v11l-2.3-1.8-2.4 1.8-2.3-1.8-2.3 1.8-2.4-1.8Z", dots: [[9.5, 10.5], [14.5, 10.5]] },
  skull: { d: "M12 3a8 8 0 0 0-8 8c0 2.6 1.1 4.3 3 5.3V20h10v-3.7c1.9-1 3-2.7 3-5.3a8 8 0 0 0-8-8ZM9 13.5a1.6 1.6 0 1 0 0-3.2 1.6 1.6 0 0 0 0 3.2ZM15 13.5a1.6 1.6 0 1 0 0-3.2 1.6 1.6 0 0 0 0 3.2ZM10.5 20v-2M13.5 20v-2" },
  knight: { d: "M12 3 4.5 6v5.5c0 4.8 3.2 8.2 7.5 9.5 4.3-1.3 7.5-4.7 7.5-9.5V6ZM12 7.5v9M8.5 11h7" },
  crown: { d: "M4.5 17.5 3 7.5l5 4 4-6.5 4 6.5 5-4-1.5 10ZM5 21h14" },
  swords: { d: "M14.5 17.5 3 6V3h3l11.5 11.5M13 19l6-6M16 16l4 4M19 21l2-2M14.5 6.5 18 3h3v3l-3.5 3.5M5 14l4 4M7 17l-3 3M3 19l2 2" },
  moon: "M20 14.5A8.5 8.5 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5Z",
  flame: "M12 21.5a7 7 0 0 0 7-7c0-4-2.6-6.3-4-10.5-1.9 1.8-3 3.9-3 6-1.2-.8-2-2.2-2.2-4C7.3 8 5 10.7 5 14.5a7 7 0 0 0 7 7ZM12 21.5a2.8 2.8 0 0 1-2.8-2.8c0-1.8 1.6-2.8 2.8-4.7 1.2 1.9 2.8 2.9 2.8 4.7a2.8 2.8 0 0 1-2.8 2.8Z",
  heart: "M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1-1.1a5.5 5.5 0 0 0-7.8 7.8L12 21l8.8-8.6a5.5 5.5 0 0 0 0-7.8Z",
  star: "M12 3l2.8 5.7 6.2.9-4.5 4.4 1 6.2L12 17.3 6.5 20.2l1-6.2L3 9.6l6.2-.9Z",
  leaf: "M5 20C5 10.5 10 5 20 4c0 10-5 15.5-14.5 15.5M5 20l8-8",
  music: "M9 18V5.5l11-2V16M9 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0ZM20 16a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z",
  // ---- projects and places ----
  folder: "M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z",
  book: "M2.5 5H8a4 4 0 0 1 4 4v11.5a3 3 0 0 0-3-3H2.5ZM21.5 5H16a4 4 0 0 0-4 4v11.5a3 3 0 0 1 3-3h6.5Z",
  castle: "M3 21h18M4.5 21V5.5H6V7h1.5V5.5H9V21M15 21V5.5h1.5V7H18V5.5h1.5V21M9 11h6M10.5 21v-3.5a1.5 1.5 0 0 1 3 0V21",
  wave: "M2 7c2 0 2-2 4-2s2 2 4 2 2-2 4-2 2 2 4 2 2-2 4-2M2 12c2 0 2-2 4-2s2 2 4 2 2-2 4-2 2 2 4 2 2-2 4-2M2 17c2 0 2-2 4-2s2 2 4 2 2-2 4-2 2 2 4 2 2-2 4-2",
  tree: "M12 2.5 6 10.5h3L5 16.5h14l-4-6h3ZM12 16.5V21.5",
  rocket: { d: "M12 2.5c3 2.4 4.5 5.9 4.5 10v4.5h-9v-4.5c0-4.1 1.5-7.6 4.5-10ZM7.5 12.5 5 15.5V19h2.5M16.5 12.5l2.5 3V19h-2.5M10 20l2 1.8 2-1.8", dots: [[12, 9.5]] },
  flower: "M12 21.5v-7.5M6 4.5c0 5.3 2.6 9.5 6 9.5s6-4.2 6-9.5l-3 2.2-3-4-3 4ZM12 18.5c1.5-1.6 3.4-2.3 5.5-2.3M12 19.5c-1.5-1.6-3.4-2.3-5.5-2.3",
  mask: { d: "M4 4.5c5.3 1.6 10.7 1.6 16 0v6.5a8 8 0 0 1-16 0ZM8.5 10.5h2.2M13.3 10.5h2.2M9 15a4 4 0 0 0 6 0" },
  sparkles: "M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8ZM19 15l.7 1.8 1.8.7-1.8.7L19 20l-.7-1.8-1.8-.7 1.8-.7ZM5 3.5l.5 1.5L7 5.5l-1.5.5L5 7.5l-.5-1.5L3 5.5l1.5-.5Z",
  globe: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM3 12h18M12 3c2.5 2.5 3.8 5.5 3.8 9s-1.3 6.5-3.8 9c-2.5-2.5-3.8-5.5-3.8-9S9.5 5.5 12 3Z",
  // ---- things ----
  chat: "M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12Z",
  chats: "M3 4.5h12v8.5H8l-5 3.5ZM18 8.5h3V20l-3.8-2.8H10V16",
  box: "M21 8 12 3 3 8v8l9 5 9-5V8ZM3 8l9 5 9-5M12 13v8",
  palette: { d: "M12 21a9 9 0 1 1 9-9c0 2.5-2 3.5-4 3.5h-1.6a1.8 1.8 0 0 0-1.3 3c.6.8.1 2.5-2.1 2.5Z", dots: [[7.5, 11], [10, 7.5], [14.5, 7.5], [17, 11]] },
  image: { d: "M4 5h16v14H4ZM4 15l4-4 4 4 3-3 5 5", dots: [[15.5, 9]] },
  camera: "M3 8h4l2-3h6l2 3h4v12H3ZM12 17a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7Z",
  laptop: "M5 5h14v10H5ZM2.5 19h19L19 15H5Z",
  clapper: "M3 10h18v10H3zM3 10l2-5h14l2 5M8 5l-2 5M13 5l-2 5M18 5l-2 5",
  help: { d: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM9.5 9a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6V14", dots: [[12, 17.3]] },
  keyboard: { d: "M3 6h18v12H3ZM7.5 14.5h9", dots: [[7.5, 10], [12, 10], [16.5, 10]] },
  refresh: "M21 12a9 9 0 1 1-2.6-6.4M21 4v5h-5",
  restore: "M3 12a9 9 0 1 0 2.6-6.4L3 8M3 3v5h5",
  play: "M8 5v14l11-7z",
  pause: "M8 5v14M16 5v14",
  bulb: "M9 18h6M10 21h4M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3Z",
  ring: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8Z",
  pen: "M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z",
  pencil: "M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4ZM14.5 5.5l3 3",
  hidden: "M3 3l18 18M10.6 5.1A10 10 0 0 1 12 5c6 0 9.5 7 9.5 7a17 17 0 0 1-2.6 3.4M6.6 6.6A17 17 0 0 0 2.5 12s3.5 7 9.5 7a9.6 9.6 0 0 0 5.4-1.6M9.9 9.9a3 3 0 0 0 4.2 4.2",
  note: "M6 3h9l4 4v14H6zM14 3v5h5M9 13h7M9 17h5",
  upload: "M12 21V9M7 14l5-5 5 5M5 3h14",
  download: "M12 3v12M7 10l5 5 5-5M5 21h14",
  tag: { d: "M3 3h8l10 10-8 8L3 11Z", dots: [[7.5, 7.5]] },
  dice: { d: "M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Z", dots: [[8, 8], [16, 8], [12, 12], [8, 16], [16, 16]] },
  lock: "M6 11h12v10H6zM8.5 11V7.5a3.5 3.5 0 0 1 7 0V11",
  users: "M16 20v-1a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v1M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8M22 20v-1a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8",
  books: "M4 4h4v16H4ZM10 4h4v16h-4ZM15.5 5.2l3.8-1 3.2 15.5-3.8 1Z",
  key: "M7.5 21a5.5 5.5 0 1 0 0-11 5.5 5.5 0 0 0 0 11ZM11.4 11.6 21 2M17.5 5.5l3 3M14.5 8.5l2.5 2.5",
  next: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM8 12h8M13 9l3 3-3 3",
  window: "M3 4h18v16H3ZM3 8h18M14 8v12",
  pointer: "M4.5 4.5 11 20.5l2.4-7.1 7.1-2.4ZM13.5 13.5 19 19",
  bolt: "M13 2 4 14h7l-1 8 9-12h-7Z",
  chip: "M7 7h10v10H7ZM10 3v4M14 3v4M10 17v4M14 17v4M3 10h4M3 14h4M17 10h4M17 14h4",
  drive: { d: "M3 13.5 5.5 6h13l2.5 7.5V19H3ZM3 13.5h18", dots: [[7, 16.3]] },
  truck: "M2 6h12v11H2ZM14 10h4l3 3.5V17h-7M6.5 20a2 2 0 1 0 0-4 2 2 0 0 0 0 4ZM17.5 20a2 2 0 1 0 0-4 2 2 0 0 0 0 4Z",
  chart: "M4 20h16M7 16v-5M12 16V6M17 16V9",
  broom: "M16.5 2.5 12.5 11M7.5 11h10l2 10H5.5ZM10.5 15v6M14.5 15v6",
  timer: "M12 21a8 8 0 1 0 0-16 8 8 0 0 0 0 16ZM12 9v4l2.5 2M10 2h4",
  queue: { d: "M9 6h12M9 12h12M9 18h12", dots: [[4.5, 6], [4.5, 12], [4.5, 18]] },
  trash: "M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14",
  save: "M4 4h12l4 4v12H4ZM8 4v4h7V4M8 20v-6h8v6",
  phone: "M8 2h8a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2ZM11 18.5h2",
  lifebuoy: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM5.6 5.6l3.6 3.6M14.8 14.8l3.6 3.6M18.4 5.6l-3.6 3.6M9.2 14.8l-3.6 3.6",
  clipboard: "M8 4.5H5.5V21h13V4.5H16M9 3h6v3H9ZM9 11.5h6M9 15.5h4",
  speaker: "M4 9h4l5-4v14l-5-4H4zM16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12",
  mic: "M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3ZM5 11a7 7 0 0 0 14 0M12 18v3",
  shirt: "M8.5 3 3.5 6l2 4.2 2-1V21h9V9.2l2 1L20.5 6l-5-3c0 1.7-1.6 3-3.5 3S8.5 4.7 8.5 3Z",
  hand: "M8 12.5V5a1.5 1.5 0 0 1 3 0v6M11 10.5V3.5a1.5 1.5 0 0 1 3 0v7M14 10.5V5a1.5 1.5 0 0 1 3 0v8.5a7.5 7.5 0 0 1-7.5 7.5c-2.6 0-4.2-1.3-5.6-3.4L2.6 14a1.6 1.6 0 0 1 2.6-1.8L8 15",
  brush: "M18.5 3 21 5.5l-9 9L9.5 12ZM9.5 12c-3 0-5 2-5 5 0 1.1-.6 2.3-2 3h5.5c3 0 5-2 5-5",
  sliders: "M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6",
  wand: "M15 4V2M15 10V8M11 6h2M17 6h2M3 21l12-12M13.5 7.5l3 3",
  search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14ZM21 21l-4.3-4.3",
  wrench: "M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.8-3.8a6 6 0 0 1-7.9 7.9l-6.9 6.9a2.1 2.1 0 0 1-3-3l6.9-6.9a6 6 0 0 1 7.9-7.9Z",
  cone: "M10 3h4l5 17H5ZM7.8 10.5h8.4M6.4 15.5h11.2M3 20.5h18",
  diagram: "M4 4h6v5H4ZM14 15h6v5h-6ZM4 15h6v5H4ZM7 9v6M10 17.5h4M7 12h10v3",
  code: "M8 7l-5 5 5 5M16 7l5 5-5 5M13.5 4l-3 16",
  page: "M6 3h9l4 4v14H6zM14 3v5h5",
  backspace: "M9 5h12v14H9l-6-7ZM12.5 9.5l5 5M17.5 9.5l-5 5",
  external: "M14 4h6v6M20 4l-9 9M18 14v6H4V6h6",
} satisfies Record<string, Def>;

export type GlyphName = keyof typeof G;
export const isGlyph = (v: string): v is GlyphName => Object.prototype.hasOwnProperty.call(G, v);

/** Emoji Burrow has saved (or an AI picked) → the drawn icon shown in its place. */
const EMOJI: Record<string, GlyphName> = {
  "🙂": "smile", "😊": "smile", "😀": "smile", "🧑": "smile", "👤": "smile", "👩": "smile", "👨": "smile",
  "🦊": "fox", "🐺": "wolf", "🐕": "wolf", "🐶": "wolf", "🐱": "cat", "🐈": "cat", "😺": "cat",
  "🧝": "elf", "🧚": "elf", "🧙": "wizard", "🔮": "wizard", "🐉": "dragon", "🐲": "dragon", "🦎": "dragon",
  "🤖": "robot", "👾": "robot", "👩‍🚀": "astronaut", "🧑‍🚀": "astronaut", "👨‍🚀": "astronaut",
  "🕵": "detective", "🕵️‍♀️": "detective", "🕵️‍♂️": "detective", "🎩": "detective",
  "🧛": "bat", "🦇": "bat", "🦄": "unicorn", "🐴": "unicorn", "🐎": "unicorn", "👻": "ghost", "💀": "skull", "☠": "skull",
  "🛡": "knight", "🤺": "knight", "🏹": "knight", "👑": "crown", "🤴": "crown", "👸": "crown",
  "⚔": "swords", "🗡": "swords", "🌙": "moon", "🌑": "moon", "🌕": "moon", "🔥": "flame",
  "❤": "heart", "💖": "heart", "💕": "heart", "💘": "heart", "⭐": "star", "🌟": "star", "★": "star",
  "🍃": "leaf", "🌿": "leaf", "🍀": "leaf", "🎵": "music", "🎶": "music", "🎸": "music",
  "📁": "folder", "📂": "folder", "📖": "book", "📕": "book", "📘": "book", "📚": "books", "🏰": "castle", "🏯": "castle",
  "🌊": "wave", "🌲": "tree", "🌳": "tree", "🚀": "rocket", "🛸": "rocket", "🌸": "flower", "🌷": "flower", "🌹": "flower",
  "🎭": "mask", "✨": "sparkles", "💫": "sparkles", "🌐": "globe", "🌍": "globe", "🗺": "globe",
  "💬": "chat", "📦": "box", "🎨": "palette", "🧑‍🎨": "palette", "🖼": "image", "📷": "camera", "📸": "camera",
  "💻": "laptop", "🖥": "laptop", "🎬": "clapper", "🎥": "clapper", "📝": "note", "📄": "page", "⌨": "keyboard",
  "🔀": "diagram", "🧩": "sparkles", "🔒": "lock", "🔑": "key", "🎲": "dice",
};
const clean = (e: string) => e.replace(/️/g, "").trim();

export function glyphFor(v?: string | null): GlyphName | null {
  if (!v) return null;
  const s = v.trim();
  if (isGlyph(s)) return s;
  return EMOJI[s] ?? EMOJI[clean(s)] ?? null;
}

/** The icons offered when picking a character's or project's icon. The saved value is the emoji (see top). */
export const CHARACTER_ICONS = ["🙂", "🦊", "🐺", "🐱", "🧝", "🧙", "🐉", "🦄", "🤖", "👩‍🚀", "🕵️", "🧛", "👻", "💀", "🛡️", "👑",
  "⚔️", "🌙", "🔥", "❤️", "⭐", "🍃", "🎵", "📖"];
export const PROJECT_ICONS = ["📁", "📖", "🐉", "🏰", "🌙", "🔥", "⚔️", "🌊", "🌲", "🚀", "🕵️", "💀", "🌸", "👑", "🎭", "✨",
  "🌐", "❤️", "👻", "🎵"];

export function GlyphSvg({ name, className }: { name: GlyphName; className?: string }) {
  const def: Def = G[name];
  const d = typeof def === "string" ? def : def.d;
  const dots = typeof def === "string" ? [] : def.dots ?? [];
  return (
    <svg className={className ?? "ico"} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={d} />
      {dots.map(([x, y]) => <circle key={`${x},${y}`} cx={x} cy={y} r="1.15" fill="currentColor" stroke="none" />)}
    </svg>
  );
}

/** Shows a saved icon (emoji or icon name) as a drawn icon. Unknown ones show `label`'s first letter, or `fallback`. */
export function Glyph({ v, label, fallback = "smile", className }: {
  v?: string | null; label?: string; fallback?: GlyphName; className?: string;
}) {
  const name = glyphFor(v);
  if (name) return <GlyphSvg name={name} className={className} />;
  const letter = (label || "").trim().charAt(0).toUpperCase();
  if (letter) return <span className={"glyph-letter " + (className ?? "ico")} aria-hidden="true">{letter}</span>;
  return <GlyphSvg name={fallback} className={className} />;
}

/** A grid of icon buttons for picking a character's or project's icon. */
export function GlyphPicker({ value, options, onPick }: { value: string; options: string[]; onPick: (v: string) => void }) {
  const seenNames = new Set<string>();
  const cur = glyphFor(value);
  // One button per drawn icon; the current value takes its icon's slot so it shows as picked.
  const list = [...options, value].map((o) => (glyphFor(o) === cur && cur ? value : o)).filter((o) => {
    const n = glyphFor(o);
    if (!n || seenNames.has(n)) return false;
    seenNames.add(n);
    return true;
  });
  return (
    <div className="glyph-picker" role="radiogroup" aria-label="Icon">
      {list.map((o) => (
        <button key={o} type="button" role="radio" aria-checked={glyphFor(o) === cur}
          className={"glyph-opt" + (glyphFor(o) === cur ? " on" : "")} title={glyphFor(o) ?? ""} onClick={() => onPick(o)}>
          <GlyphSvg name={glyphFor(o)!} />
        </button>
      ))}
    </div>
  );
}

/** Every icon, for the contact sheet in tests/screenshots. */
export const ALL_GLYPHS = Object.keys(G) as GlyphName[];
