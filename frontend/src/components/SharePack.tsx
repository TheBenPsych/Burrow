import { useState } from "react";
import { req } from "../api";
import { Modal } from "./Modal";
import { ErrorNote } from "./CopyForClaude";
import { IconDownload } from "./icons";

type Info = { loras: { id: string; name: string; role: string; mb: number }[]; voice: boolean; voice_clip: boolean; outfits: number; portrait: boolean; total_mb: number };

/** v0.45.0 character share pack: everything that makes a character themselves, in one .burrowchar file. */
export function SharePackButton({ characterId, name }: { characterId: string; name: string }) {
  const [info, setInfo] = useState<Info | null>(null);
  const [err, setErr] = useState("");
  const [loras, setLoras] = useState(true);
  const open = () => { setErr(""); req<Info>("GET", `/api/characters/${characterId}/pack`).then(setInfo).catch((e) => setErr(e.message)); };
  return <>
    <button className="btn ghost" onClick={open} title="Save this character with their look, trained look, voice and outfits in one file, to share or keep">Share pack</button>
    {err && <ErrorNote>{err}</ErrorNote>}
    {info && <Modal title={`Share ${name}`} onClose={() => setInfo(null)}>
      <p className="hint" style={{ marginTop: 0 }}>One file with everything that makes {name} themselves. Open it on another PC with Characters →
        Import, and they look, dress and sound the same there.</p>
      <ul style={{ marginTop: 0 }}>
        <li>Who they are: personality, greeting and look</li>
        {info.portrait && <li>Their portrait and locked look</li>}
        {info.outfits > 0 && <li>{info.outfits} saved outfit{info.outfits === 1 ? "" : "s"} and expressions</li>}
        {info.voice && <li>Their voice{info.voice_clip ? ", with the voice clip it was copied from" : ""}</li>}
        {info.loras.map((l) => <li key={l.id}>{l.role === "trained" ? "Trained look" : "Look LoRA"}: {l.name} ({l.mb} MB)</li>)}
      </ul>
      {info.loras.length > 0 && <label className="row" style={{ gap: 8 }}><input type="checkbox" checked={loras} onChange={(e) => setLoras(e.target.checked)} />
        Include the LoRA files (about {info.total_mb} MB). Without them the file is tiny, but the look needs the same LoRAs on the other PC.</label>}
      <p className="hint">The big picture model itself isn't included; the other PC needs the same one for the locked look.</p>
      <a className="btn primary" href={`/api/characters/${characterId}/pack/file?loras=${loras}`} onClick={() => setTimeout(() => setInfo(null), 300)}>
        <IconDownload className="ico" /> Download {name}.burrowchar</a>
    </Modal>}
  </>;
}
