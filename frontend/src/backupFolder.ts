/** The backup folder: a folder on this PC (any drive, a USB stick) that you pick once. Burrow's page then writes
 * backups straight into it and can list and restore the ones that are there.
 *
 * This uses the browser's own "let this page use a folder" feature (Chrome and Edge, on the PC Burrow runs on), so
 * Burrow itself never gets wider access to your disks and nothing has to restart. Other browsers, and phones, keep
 * using the normal download. */

/* eslint-disable @typescript-eslint/no-explicit-any */
type DirHandle = any;

const DB = "burrow-backup-folder";
const STORE = "handles";
const KEY = "folder";

export type FolderBackup = { name: string; size: number; modified: number; file: File };

export const folderSupported = () =>
  typeof window !== "undefined" && "showDirectoryPicker" in window && window.isSecureContext && "indexedDB" in window;

function idb(): Promise<IDBDatabase> {
  return new Promise((res, rej) => {
    const r = indexedDB.open(DB, 1);
    r.onupgradeneeded = () => r.result.createObjectStore(STORE);
    r.onsuccess = () => res(r.result);
    r.onerror = () => rej(r.error);
  });
}

async function store(mode: IDBTransactionMode, run: (s: IDBObjectStore) => IDBRequest): Promise<any> {
  const d = await idb();
  try {
    return await new Promise((res, rej) => {
      const r = run(d.transaction(STORE, mode).objectStore(STORE));
      r.onsuccess = () => res(r.result);
      r.onerror = () => rej(r.error);
    });
  } finally { d.close(); }
}

/** The folder picked earlier, if any (the browser may still ask for permission again before it's used). */
export async function savedFolder(): Promise<DirHandle | null> {
  if (!folderSupported()) return null;
  try { return (await store("readonly", (s) => s.get(KEY))) || null; } catch { return null; }
}

/** Ask the user to pick the folder. Returns null when they close the window without picking. */
export async function chooseFolder(): Promise<DirHandle | null> {
  let h: DirHandle;
  try { h = await (window as any).showDirectoryPicker({ id: "burrow-backups", mode: "readwrite" }); }
  catch (e) { if ((e as Error).name === "AbortError") return null; throw e; }
  await store("readwrite", (s) => s.put(h, KEY));
  return h;
}

export async function forgetFolder(): Promise<void> {
  try { await store("readwrite", (s) => s.delete(KEY)); } catch { /* nothing saved */ }
}

/** True when the page may write to the folder. `ask` shows the browser's permission question (needs a click). */
export async function allowed(h: DirHandle, ask: boolean): Promise<boolean> {
  const opts = { mode: "readwrite" };
  try {
    if ((await h.queryPermission(opts)) === "granted") return true;
    return ask ? (await h.requestPermission(opts)) === "granted" : false;
  } catch { return false; }
}

/** Backups in the folder, newest first. */
export async function listBackups(h: DirHandle): Promise<FolderBackup[]> {
  const out: FolderBackup[] = [];
  for await (const [name, entry] of h.entries()) {
    if (entry.kind !== "file" || !/^Burrow backup .*\.zip$/i.test(name)) continue;
    try { const file: File = await entry.getFile(); out.push({ name, size: file.size, modified: file.lastModified, file }); }
    catch { /* unreadable: skip */ }
  }
  return out.sort((a, b) => b.modified - a.modified);
}

/** "Burrow backup 2026-11-29 1805.zip", by this PC's clock. */
export function backupName(): string {
  const d = new Date();
  const two = (n: number) => String(n).padStart(2, "0");
  return `Burrow backup ${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())} ${two(d.getHours())}${two(d.getMinutes())}.zip`;
}

/** Make a backup and write it into the folder. The file only appears in the folder once it is complete. */
export async function backupToFolder(h: DirHandle, url: string, onProgress: (bytes: number) => void): Promise<string> {
  const r = await fetch(url);
  if (!r.ok || !r.body) {
    const data = await r.json().catch(() => ({}));
    throw new Error(typeof data.detail === "string" ? data.detail : "Burrow couldn't make the backup.");
  }
  const name = backupName();
  const fh = await h.getFileHandle(name, { create: true });
  const w = await fh.createWritable();
  const reader = r.body.getReader();
  let n = 0;
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      await w.write(value);
      n += value.byteLength;
      onProgress(n);
    }
    await w.close();
  } catch (e) {
    try { await w.abort(); } catch { /* already closed */ }
    try { await h.removeEntry(name); } catch { /* never appeared */ }
    throw e;
  }
  return name;
}
