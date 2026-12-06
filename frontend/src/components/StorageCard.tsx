import { useEffect, useState } from "react";
import { StorageInfo, SpeedResult, api, fmtBytes } from "../api";

/** Settings → Storage: where Burrow keeps things, how fast each drive is, and how to move it all to a faster drive. */
export function StorageCard() {
  const [info, setInfo] = useState<StorageInfo | null>(null);
  const [speed, setSpeed] = useState<Record<string, SpeedResult | string>>({});
  const [testing, setTesting] = useState("");
  const [howto, setHowto] = useState(false);
  useEffect(() => { api.storage().then(setInfo).catch(() => {}); }, []);
  const test = async (key: string) => {
    setTesting(key);
    try { const r = await api.speedTest(key); setSpeed((s) => ({ ...s, [key]: r })); }
    catch (e) { setSpeed((s) => ({ ...s, [key]: e instanceof Error ? e.message : String(e) })); }
    finally { setTesting(""); }
  };
  const slow = info?.locations.some((l) => !l.fast);
  return (
    <div className="card">
      <h2>Storage</h2>
      <p className="hint" style={{ marginTop: 0 }}>Where Burrow keeps your things. Models load fastest from an NVMe SSD. Press
        <b> Test speed</b> to check a drive (it takes a few seconds and doesn't touch your files).</p>
      {!info ? <div className="muted">Checking…</div> : (
        <div className="storage-list">
          {info.locations.map((l) => {
            const r = speed[l.key];
            return (
              <div key={l.key} className="storage-row">
                <div className="grow">
                  <div><b>{l.name}</b> {!info.desktop && <span className={"badge " + (l.fast ? "fits" : "tight")}>{l.fast ? "Docker disk (fast)" : "Windows folder (slow)"}</span>}</div>
                  {info.desktop && <div className="faint small"><code>{l.path}</code></div>}
                  <div className="faint small">{l.what} · using {fmtBytes(l.used_bytes)}{l.size_complete ? "" : "+"} · {fmtBytes(l.free_bytes)} free of {fmtBytes(l.total_bytes)}</div>
                  {r && (typeof r === "string" ? <div className="small" style={{ color: "var(--bad)" }}>{r}</div>
                    : <div className="small">{r.rating}: reads {r.read_mb_s.toLocaleString()} MB/s, writes {r.write_mb_s.toLocaleString()} MB/s.
                      A 17 GB chat model would load from here in about {r.load_17gb_s} s.</div>)}
                </div>
                <button className="btn small" disabled={!!testing} onClick={() => test(l.key)}>{testing === l.key ? "Testing…" : "Test speed"}</button>
              </div>
            );
          })}
        </div>
      )}
      {info?.desktop && <p className="hint">To keep something on a different drive, use <b>Change folders</b> in
        <b> Desktop app folders and engines</b> below.</p>}
      {!info?.desktop && <>
      {slow && <div className="notice warn" style={{ marginTop: 10 }}>Something is stored in a Windows folder, which is slow for big
        model files. Ask Claude to move it back into Docker's disk.</div>}
      <p className="hint">All of these live together in <b>Docker's disk</b>, a single file Docker Desktop keeps on one of your drives
        (usually C:). The free space shown is Docker's own; your real drive may have less. To make everything faster, or to free up
        C:, move Docker's disk to your fastest drive.</p>
      <button className="btn small" onClick={() => setHowto(!howto)}>{howto ? "Hide the steps" : "How to move everything to a faster drive"}</button>
      {howto && <ol className="steps" style={{ marginTop: 10, paddingLeft: 20 }}>
        <li>Pick the drive. Use your fastest one: an <b>NVMe SSD</b> is best. Open <b>This PC</b> in File Explorer and check it has at
          least {info ? fmtBytes(info.locations.reduce((a, l) => a + l.used_bytes, 0) + 30 * 1024 ** 3) : "50 GB"} free (your Burrow
          files plus about 30 GB for Burrow itself).</li>
        <li>On that drive, make a new empty folder, for example <code>D:\Docker</code> (right-click in the drive → <b>New</b> → <b>Folder</b>).</li>
        <li>In Burrow, click your name at the bottom left, then <b>Shut down</b>, and wait for the goodbye screen.</li>
        <li>Open <b>Docker Desktop</b> (whale icon near the clock), click the <b>gear icon</b> (Settings) at the top right.</li>
        <li>Click <b>Resources</b>, then <b>Advanced</b>.</li>
        <li>Under <b>Disk image location</b>, click <b>Browse</b>, pick the folder from step 2, then click <b>Apply &amp; restart</b>{" "}
          (on some versions: <b>Apply</b>).</li>
        <li>Wait. Docker copies everything there, which can take 5 to 30 minutes for big models. Don't turn off the PC until Docker
          says <b>Engine running</b> again.</li>
        <li>Double-click <b>Start Burrow.bat</b>. Come back here and press <b>Test speed</b> to see the difference.</li>
      </ol>}
      {howto && <p className="hint" style={{ marginBottom: 0 }}>Where you put the Burrow folder itself (with Start Burrow.bat) doesn't
        change speed, so you can leave it where it is.</p>}
      </>}
    </div>
  );
}
