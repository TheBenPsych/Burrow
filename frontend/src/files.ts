// v0.28.0: real files in replies. The AI writes <file name="Plan.docx"> … </file>; the reply shows a card and
// Download turns the text into the real Word / Excel / PowerPoint / PDF file (made by Burrow, nothing stored).

export type FilePart = { kind: "text"; text: string } | { kind: "file"; name: string; content: string; complete: boolean };

export function splitFiles(input: string): FilePart[] {
  let text = input;
  const partial = /<\/?([a-z]*)$/i.exec(text);
  if (partial && partial[1] && "file".startsWith(partial[1].toLowerCase())) text = text.slice(0, partial.index);
  const out: FilePart[] = [];
  const re = /<file\b([^>]*)>\n?([\s\S]*?)(<\/file\s*>|$)/gi;
  let pos = 0;
  for (let m = re.exec(text); m; m = re.exec(text)) {
    if (!m[0].length) break;
    if (m.index > pos) out.push({ kind: "text", text: text.slice(pos, m.index) });
    const name = (/name\s*=\s*"([^"]*)"|name\s*=\s*'([^']*)'/i.exec(m[1]) || [])[1] || "Burrow file.txt";
    let content = m[2];
    const fence = /^\s*```[\w-]*\n([\s\S]*?)\n```\s*$/.exec(content);  // some models wrap it in a code block
    if (fence) content = fence[1];
    out.push({ kind: "file", name: name.trim(), content: content.replace(/\s+$/, ""), complete: !!m[3] });
    pos = m.index + m[0].length;
  }
  if (pos < text.length) out.push({ kind: "text", text: text.slice(pos) });
  return out;
}

export const FILE_LABEL: Record<string, string> = {
  docx: "Word document", xlsx: "Excel spreadsheet", pptx: "PowerPoint slides", pdf: "PDF", csv: "CSV spreadsheet",
  md: "Markdown file", txt: "Text file", json: "JSON file", html: "Web page",
};
export const extOf = (name: string) => (name.includes(".") ? name.split(".").pop()!.toLowerCase() : "txt");
