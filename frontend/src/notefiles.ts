// Text files that can become project notes (shared by the Projects page and the project Context tab).
export const TEXT_FILES = ".txt,.md,.markdown,.text,.html,.htm";

export async function readNoteFile(f: File): Promise<string> {
  let text = await f.text();
  if (/\.html?$/i.test(f.name)) {
    const doc = new DOMParser().parseFromString(text, "text/html");
    text = (doc.body?.innerText || doc.body?.textContent || "");
  }
  return text.replace(/\r\n/g, "\n").trim();
}
