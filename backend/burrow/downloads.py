"""Background model downloads with progress, resume and cancel."""

from __future__ import annotations

import asyncio
import hashlib
import errno
import json
import re
import shutil
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from . import civitai, config, db, hf, safetensors_info

CHUNK = 1024 * 1024
_write_lock = threading.Lock()


def _write_at(f: Any, pos: int, data: bytes) -> None:
    """One piece of a split download, at its place in the file (pieces arrive from several connections at once)."""
    with _write_lock:
        f.seek(pos)
        f.write(data)
CONNECTIONS = 8                  # pieces downloaded at the same time
SEGMENT = 64 * 1024 * 1024       # size of each piece
PARALLEL_MIN = 32 * 1024 * 1024  # small files just download in one go
RETRIES = 6                      # tries per file / piece before giving up on a flaky connection
NO_COMPRESS = {"Accept-Encoding": "identity"}  # byte ranges and sizes must match the real file
DISK_FULL = ("Your disk is full, so the download stopped. Free up some space (delete models you don't use in "
             "Models), then press Try again: the part already downloaded is kept.")


class TransientError(hf.HubError):
    """A hiccup worth trying again (server busy, connection cut short)."""


class UnsafeFile(RuntimeError):
    """v0.64.0 the safety scanner refused it (deleted, never retried by itself)."""


class DamagedFile(ValueError):
    """The file that arrived isn't the one the website lists (damaged on the way)."""


AUTO_TRIES = 3


def backoff(attempt: int) -> float:
    return min(3.0 * 2 ** attempt, 30.0)


def _retryable(err: Exception) -> bool:
    return isinstance(err, (httpx.TransportError, TransientError))


def _status_error(code: int) -> hf.HubError:
    if code == 429 or code >= 500:
        return TransientError(f"The download server is busy (HTTP {code}).")
    if code == 404:
        return hf.HubError("The file isn't on the server any more (HTTP 404). The model may have been moved or removed.")
    return hf.HubError(f"Download failed (HTTP {code}).")


def _check(r: httpx.Response, source: str = "hf") -> None:
    if r.status_code in (401, 403):
        if source == "civitai":
            raise hf.HubError("Civitai refused the download. Many Civitai models need a free account: add your "
                              "Civitai API key in Settings and try again.")
        raise hf.HubError("Hugging Face refused the download. This model may be gated: accept its terms "
                          "on huggingface.co and add your token in Settings.")


def model_id_for(repo: str, key: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", f"{repo}__{key}").strip("_")[:180]


def repo_dir(repo: str) -> str:
    return repo.replace("/", "__")


class DownloadManager:
    def __init__(self) -> None:
        self.jobs: dict[str, dict[str, Any]] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._sem = asyncio.Semaphore(1)  # one at a time: kinder to your disk and connection

    def busy(self) -> bool:
        return any(not t.done() for t in self._tasks.values())

    def list(self) -> list[dict[str, Any]]:
        pos = self.positions()
        for j in self.jobs.values():
            j["position"] = pos.get(j["id"], 0)
        return sorted(self.jobs.values(), key=lambda j: j["created_at"], reverse=True)

    def start(self, repo: str, key: str, files: list[str], size_bytes: int, oids: dict[str, str],
              quant: str = "", extras: list[str] | None = None) -> dict[str, Any]:
        """Download a chat model. `extras` are helper files that go in the same folder but aren't the model (its
        picture reader). With no `files`, only the extras are fetched for a model that's already installed."""
        extras = [e for e in (extras or []) if e not in files]
        mid = model_id_for(repo, key) + ("" if files else ":extras")
        for j in self.jobs.values():
            if j["model_id"] == mid and j["state"] in ("queued", "downloading"):
                return j
            if j["model_id"] == mid and j["state"] == "paused":
                return self._add(j)  # asking again carries on a paused download
        self._check_space(size_bytes)
        items = [{"url": hf_url(repo, f), "dest": f"{repo_dir(repo)}/{f}"} for f in files + extras]
        name = f"{repo.split('/')[-1]} · {quant or key.rsplit('/', 1)[-1]}"
        return self._add({
            "id": mid, "model_id": mid, "repo": repo, "key": key, "quant": quant, "kind": "llm", "source": "hf",
            "name": name if files else f"{repo.split('/')[-1]} · picture reading",
            "files": files, "extras": extras, "items": items, "oids": oids, "total": size_bytes,
        })

    def start_image(self, *, model_id: str, source: str, repo: str, name: str, items: list[dict[str, str]],
                    size_bytes: int, meta: dict[str, Any], kind_hint: str = "",
                    oids: dict[str, str] | None = None) -> dict[str, Any]:
        """Download an image model, LoRA or helper. Its type is checked from the file itself afterwards."""
        for j in self.jobs.values():
            if j["model_id"] == model_id and j["state"] in ("queued", "downloading"):
                return j
            if j["model_id"] == model_id and j["state"] == "paused":
                return self._add(j)
        self._check_space(size_bytes)
        return self._add({
            "id": model_id, "model_id": model_id, "repo": repo, "key": "", "quant": "", "kind": "image",
            "source": source, "name": name, "files": [i["dest"] for i in items], "items": items, "oids": oids or {},
            "total": size_bytes, "meta": meta, "kind_hint": kind_hint,
        })

    def _check_space(self, size_bytes: int) -> None:
        """Refuse a download that can't fit, counting what the downloads already waiting still need."""
        if not size_bytes:
            return
        free = shutil.disk_usage(config.MODELS_DIR).free
        pending = sum(max(j["total"] - j["downloaded"], 0) for j in self.jobs.values()
                      if j["state"] in ("queued", "downloading", "paused"))
        if free - pending < size_bytes + 2 * 1024 ** 3:
            waiting = f" (downloads already waiting need {pending / 1024 ** 3:.1f} GB of it)" if pending else ""
            raise hf.HubError(
                f"Not enough disk space: this needs {size_bytes / 1024 ** 3:.1f} GB and only "
                f"{free / 1024 ** 3:.1f} GB is free{waiting}."
            )

    def _heal(self, job: dict[str, Any], note: str) -> None:
        """v0.43.0: downloads fix themselves. A dropped connection or a damaged file is tried again by itself, up to
        AUTO_TRIES times with a growing pause (whatever already arrived is kept); after that it waits for Try again."""
        from . import autolog, selfheal  # late import: selfheal imports llm
        tries = int(job.get("auto_tries") or 0)
        if tries >= AUTO_TRIES or not selfheal.setting_on():
            return
        job["auto_tries"] = tries + 1
        job["error"] += f" Burrow will try again by itself in {int(backoff(tries + 1))} seconds."

        async def later() -> None:
            await asyncio.sleep(backoff(tries + 1))
            if self.jobs.get(job["id"]) is job and job["state"] == "error":
                autolog.record("download", note + f" ({job.get('name') or job.get('repo') or 'download'})")
                self._add(job, keep_order=True)

        self._tasks[job["id"]] = asyncio.get_running_loop().create_task(later())

    def retry(self, job_id: str) -> dict[str, Any] | None:
        """Start a failed, cancelled or paused download again. Whatever was already downloaded is kept and reused."""
        job = self.jobs.get(job_id)
        if not job or job["state"] not in ("error", "cancelled", "paused"):
            return job
        return self._add(job)

    @config.on_loop
    def _add(self, job: dict[str, Any], keep_order: bool = False) -> dict[str, Any]:
        job.update(downloaded=0, speed=0.0, state="queued", error="",
                   created_at=job["created_at"] if keep_order and job.get("created_at") else time.time())
        mid = job["id"]
        self.jobs[mid] = job
        self._tasks[mid] = asyncio.create_task(self._run(job))
        return job

    @config.on_loop
    def cancel(self, job_id: str) -> bool:
        task = self._tasks.get(job_id)
        job = self.jobs.get(job_id)
        if not job:
            return False
        if task and not task.done():
            task.cancel()
        job["state"] = "cancelled"
        return True

    @config.on_loop
    def pause(self, job_id: str) -> dict[str, Any] | None:
        """Stop a download for now but keep everything it fetched, so Resume carries on from there."""
        job = self.jobs.get(job_id)
        if not job or job["state"] not in ("queued", "downloading"):
            return job
        job["state"] = "paused"
        job["speed"] = 0.0
        task = self._tasks.get(job_id)
        if task and not task.done():
            task.cancel()
        return job

    def pause_all(self) -> int:
        live = [j["id"] for j in self.jobs.values() if j["state"] in ("queued", "downloading")]
        for jid in live:
            self.pause(jid)
        return len(live)

    def resume_all(self) -> int:
        paused = sorted((j for j in self.jobs.values() if j["state"] == "paused"), key=lambda j: j["created_at"])
        for j in paused:
            self._add(j, keep_order=True)
        return len(paused)

    def positions(self) -> dict[str, int]:
        """Place in line for each waiting download (1 = next to start)."""
        waiting = sorted((j for j in self.jobs.values() if j["state"] == "queued"), key=lambda j: j["created_at"])
        return {j["id"]: i + 1 for i, j in enumerate(waiting)}

    def active_files(self) -> set[Path]:
        """Files that a queued, running or paused download still needs (their partial pieces must be kept)."""
        out: set[Path] = set()
        for j in self.jobs.values():
            if j["state"] in ("queued", "downloading", "paused"):
                root = config.LLM_DIR if j["kind"] == "llm" else INCOMING_DIR
                out.update((root / i["dest"]).resolve() for i in j["items"])
        return out

    def clear(self, job_id: str) -> None:
        job = self.jobs.get(job_id)
        if job and job["state"] not in ("queued", "downloading"):
            self.jobs.pop(job_id, None)
            self._tasks.pop(job_id, None)

    async def _run(self, job: dict[str, Any]) -> None:
        try:
            async with self._sem:
                if job["state"] in ("cancelled", "paused"):
                    return
                job["state"] = "downloading"
                root = config.LLM_DIR if job["kind"] == "llm" else INCOMING_DIR
                done_bytes = 0
                mk = civitai.client if job["source"] == "civitai" else hf.client
                async with mk(timeout=httpx.Timeout(60, connect=20)) as c:
                    for item in job["items"]:
                        done_bytes = await self._fetch(c, job, item["url"], root / item["dest"], done_bytes)
                job["status"] = "Checking the files…"
                for item, want in zip(job["items"], expected_hashes(job)):
                    if want and not await asyncio.to_thread(hash_ok, root / item["dest"], want):
                        (root / item["dest"]).unlink(missing_ok=True)
                        raise DamagedFile("The downloaded file didn't match the one on the website (it was damaged or "
                                         "changed on the way), so Burrow deleted it. Press Try again.")
                from . import scanner  # v0.64.0 download safety scanner
                refused = await asyncio.to_thread(scanner.check_download, [root / i["dest"] for i in job["items"]])
                if refused:
                    for i in job["items"]:
                        (root / i["dest"]).unlink(missing_ok=True)
                    raise UnsafeFile(refused)
                job.pop("status", None)
                if job["kind"] == "llm" and not job["files"]:  # only a helper file for an installed model
                    size = sum((config.LLM_DIR / i["dest"]).stat().st_size for i in job["items"])
                elif job["kind"] == "llm":
                    rel = [i["dest"] for i in job["items"]][:len(job["files"])]  # the model, not its helpers
                    size = sum((config.LLM_DIR / p).stat().st_size for p in rel)
                    db.upsert_model({
                        "id": job["model_id"], "kind": "llm", "repo": job["repo"], "name": job["name"],
                        "files": rel, "size_bytes": size, "file_oids": job["oids"],
                    })
                    from . import startup  # a first model loads by itself; the recommended helper is switched on
                    try:
                        startup.after_download(job["model_id"], bool(job.get("team_helper")))
                    except Exception:  # noqa: BLE001 - only a convenience
                        pass
                else:
                    size = settle_image(job)
                job["downloaded"] = job["total"] = size
                job["state"] = "done"
        except asyncio.CancelledError:
            # A paused download stays paused; one already resumed (a newer task) is left alone.
            if job["state"] != "paused" and self._tasks.get(job["id"]) is asyncio.current_task():
                job["state"] = "cancelled"
        except UnsafeFile as e:
            job["state"] = "error"
            job["error"] = str(e)
        except DamagedFile as e:
            job["state"] = "error"
            job["error"] = str(e)
            self._heal(job, "A download arrived damaged, so Burrow deleted it and downloaded it again.")
        except OSError as e:
            job["state"] = "error"
            job["error"] = DISK_FULL if e.errno in (errno.ENOSPC, errno.EDQUOT) else f"Couldn't save the file: {e}"
        except httpx.TransportError as e:
            job["state"] = "error"
            job["error"] = (f"The connection kept dropping ({e.__class__.__name__}), so the download paused. "
                            "Check your internet, then press Try again: it carries on where it stopped.")
            self._heal(job, "A download lost its connection, so Burrow picked it up again where it stopped.")
        except Exception as e:  # noqa: BLE001
            job["state"] = "error"
            job["error"] = str(e) or e.__class__.__name__

    async def _fetch(self, c: httpx.AsyncClient, job: dict[str, Any], url: str, dest: Path, base: int) -> int:
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            return base + dest.stat().st_size
        part = dest.with_name(dest.name + ".part")
        state = dest.with_name(dest.name + ".part.json")
        legacy_resume = part.exists() and not state.exists()
        if not legacy_resume:
            size, final = await self._probe(c, url, job["source"])
            if size and size >= PARALLEL_MIN:
                return await self._fetch_parallel(c, job, url, final, part, state, dest, base, size)
        return await self._fetch_single(c, job, url, part, dest, base)

    async def _probe(self, c: httpx.AsyncClient, url: str, source: str = "hf") -> tuple[int, str]:
        """Return (file size if the server supports byte ranges, else 0; the final URL after redirects)."""
        for attempt in range(RETRIES):
            try:
                async with c.stream("GET", url, headers={"Range": "bytes=0-0", **NO_COMPRESS}) as r:
                    _check(r, source)
                    final = str(r.url)
                    if r.status_code == 429 or r.status_code >= 500 or r.status_code == 404:
                        raise _status_error(r.status_code)
                    if r.status_code != 206:
                        return 0, final
                    total = r.headers.get("content-range", "").rsplit("/", 1)[-1]
                    return (int(total) if total.isdigit() else 0), final
            except (httpx.HTTPError, hf.HubError) as err:
                if not _retryable(err) or attempt == RETRIES - 1:
                    raise
                await asyncio.sleep(backoff(attempt))
        raise TransientError("Couldn't reach the download server.")  # pragma: no cover

    async def _fetch_parallel(self, c: httpx.AsyncClient, job: dict[str, Any], orig_url: str, final_url: str,
                              part: Path, state: Path, dest: Path, base: int, size: int) -> int:
        """Download several pieces of the file at once. Finished pieces are remembered so a cancel can resume."""
        # Civitai hands out a storage link; reuse it so every piece isn't a new API call. Those links expire after a
        # while, so if storage starts refusing, ask Civitai for a fresh one.
        civitai_src = job["source"] == "civitai"
        link = {"url": final_url if civitai_src else orig_url, "refreshes": 0}
        refresh_lock = asyncio.Lock()

        async def refresh(old: str) -> bool:
            async with refresh_lock:
                if link["url"] != old:
                    return True  # another piece already got a fresh link
                if link["refreshes"] >= 3:
                    return False
                link["refreshes"] += 1
                new_size, new_url = await self._probe(c, orig_url, job["source"])
                if new_size != size:
                    raise hf.HubError("The file changed on the server while downloading. Delete it and download again.")
                link["url"] = new_url
                return True

        segments = [(i, start, min(start + SEGMENT, size) - 1) for i, start in enumerate(range(0, size, SEGMENT))]
        done: set[int] = set()
        if part.exists() and state.exists():
            try:
                saved = json.loads(state.read_text())
                if saved.get("size") == size and saved.get("segment") == SEGMENT:
                    done = set(saved.get("done", []))
            except (OSError, ValueError):
                done = set()
        if not part.exists() or part.stat().st_size != size:
            with open(part, "wb") as f:
                f.truncate(size)
            done = set()
        progress = {i: (e - s + 1 if i in done else 0) for i, s, e in segments}
        t0 = time.monotonic()
        start_bytes = sum(progress.values())
        queue: asyncio.Queue[tuple[int, int, int]] = asyncio.Queue()
        for seg in segments:
            if seg[0] not in done:
                queue.put_nowait(seg)

        def save_state() -> None:
            state.write_text(json.dumps({"size": size, "segment": SEGMENT, "done": sorted(done)}))

        async def worker() -> None:
            with open(part, "r+b") as f:
                while True:
                    try:
                        i, s, e = queue.get_nowait()
                    except asyncio.QueueEmpty:
                        return
                    attempt = 0
                    while True:
                        progress[i] = 0
                        url = link["url"]
                        try:
                            async with c.stream("GET", url, headers={"Range": f"bytes={s}-{e}", **NO_COMPRESS}) as r:
                                if civitai_src and r.status_code in (401, 403) and await refresh(url):
                                    continue
                                _check(r, job["source"])
                                if r.status_code != 206:
                                    raise _status_error(r.status_code) if r.status_code != 200 else hf.HubError(
                                        "The server stopped allowing downloads in pieces. Press Try again.")
                                async for chunk in r.aiter_bytes(CHUNK):
                                    # written from a helper thread, so a fast download never holds up the rest of
                                    # Burrow (pages stayed slow to open while a model downloaded in the desktop app)
                                    await asyncio.to_thread(_write_at, f, s + progress[i], chunk)
                                    progress[i] += len(chunk)
                                    got = sum(progress.values())
                                    job["downloaded"] = base + got
                                    dt = time.monotonic() - t0
                                    if dt > 1:
                                        job["speed"] = (got - start_bytes) / dt
                            if progress[i] != e - s + 1:
                                raise TransientError("A download piece was cut short.")
                            done.add(i)
                            save_state()
                            break
                        except (httpx.HTTPError, hf.HubError) as err:
                            if not _retryable(err) or attempt >= RETRIES - 1:
                                raise
                            await asyncio.sleep(backoff(attempt))
                            attempt += 1

        tasks = [asyncio.create_task(worker()) for _ in range(min(CONNECTIONS, len(segments)))]
        try:
            await asyncio.gather(*tasks)
        except BaseException:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            raise
        part.rename(dest)
        state.unlink(missing_ok=True)
        return base + size

    async def _fetch_single(self, c: httpx.AsyncClient, job: dict[str, Any], url: str, part: Path,
                            dest: Path, base: int) -> int:
        """One connection, resuming where it stopped after a hiccup. Never keeps a file that was cut short."""
        attempt = 0
        while True:
            have = part.stat().st_size if part.exists() else 0
            headers = {"Range": f"bytes={have}-", **NO_COMPRESS} if have else dict(NO_COMPRESS)
            try:
                async with c.stream("GET", url, headers=headers) as r:
                    if r.status_code == 416 and have:  # already complete
                        break
                    _check(r, job["source"])
                    if r.status_code not in (200, 206):
                        raise _status_error(r.status_code)
                    if r.status_code == 200:
                        have = 0
                        expected = int(r.headers.get("content-length") or 0)
                    else:
                        total = r.headers.get("content-range", "").rsplit("/", 1)[-1]
                        expected = int(total) if total.isdigit() else 0
                    mode = "ab" if have else "wb"
                    t0, b0 = time.monotonic(), have
                    with open(part, mode) as f:
                        async for chunk in r.aiter_bytes(CHUNK):
                            await asyncio.to_thread(f.write, chunk)  # off the main loop (see _write_at)
                            have += len(chunk)
                            job["downloaded"] = base + have
                            dt = time.monotonic() - t0
                            if dt > 1:
                                job["speed"] = (have - b0) / dt
                if expected and have < expected:
                    raise TransientError("The download was cut short.")
                break
            except (httpx.HTTPError, hf.HubError) as err:
                if not _retryable(err) or attempt >= RETRIES - 1:
                    raise
                await asyncio.sleep(backoff(attempt))
                attempt += 1
        part.rename(dest)
        return base + dest.stat().st_size

    async def shutdown(self) -> None:
        for t in self._tasks.values():
            t.cancel()


manager = DownloadManager()

_SHA256 = re.compile(r"^[0-9a-f]{64}$")


def expected_hashes(job: dict[str, Any]) -> list[str]:
    """The SHA-256 the website lists for each file of a download ("" when it doesn't list one)."""
    oids = {k: str(v or "").lower() for k, v in (job.get("oids") or {}).items()}
    if job["kind"] == "llm":
        want = [oids.get(f, "") for f in job["files"] + (job.get("extras") or [])]
    else:
        want = [next(iter(oids.values()), "") or str((job.get("meta") or {}).get("sha256") or "").lower()]
        want += [""] * (len(job["items"]) - 1)
    return [w if _SHA256.match(w) else "" for w in want]


def hash_ok(path: Path, want: str) -> bool:
    """True when the file's SHA-256 is the one the website gave (proves it arrived complete and unchanged)."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(8 * 1024 * 1024):
            h.update(chunk)
    return h.hexdigest() == want

INCOMING_DIR = config.IMAGE_DIR / "incoming"


def hf_url(repo: str, path: str) -> str:
    return f"/{quote(repo, safe='/')}/resolve/main/{quote(path, safe='/')}"


def settle_image(job: dict[str, Any]) -> int:
    """Look inside a finished image download, move it to the right folder and remember it."""
    src = INCOMING_DIR / job["items"][0]["dest"]
    info = safetensors_info.inspect(src)
    kind = info["kind"] if info["kind"] != "unknown" else (job.get("kind_hint") or "checkpoint")
    if job.get("kind_hint") in ("vae", "text_encoder", "controlnet", "vae_approx", "background_removal") or ((job.get("meta") or {}).get("kit")
                                                                          and job.get("kind_hint")):
        kind = job["kind_hint"]
    meta = {**(job.get("meta") or {})}
    for k, v in info.items():
        if k != "kind" and v not in ("", None):
            meta[k] = v
    if kind == "lora" and not info.get("family"):
        meta["family"] = (job.get("meta") or {}).get("family", "")
    dest = config.kind_dir(kind) / Path(job["items"][0]["dest"]).name
    if dest.exists() and dest.resolve() != src.resolve():
        dest = dest.with_name(f"{dest.stem}-{job['model_id'][-8:]}{dest.suffix}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    src.rename(dest)
    size = dest.stat().st_size
    old = db.get_model(meta.pop("replaces", "") or "")
    if old and old["id"] != job["model_id"] and old["kind"] != "llm":
        delete_files(old)  # the newer version is safely in, so the old one can go
        db.delete_model(old["id"])
        meta["replaced"] = old["name"]
    db.upsert_model({
        "id": job["model_id"], "kind": kind, "repo": job["repo"], "name": job["name"],
        "files": [dest.name], "size_bytes": size, "file_oids": job.get("oids") or {}, "meta": meta,
    })
    return size


def delete_files(model: dict[str, Any]) -> None:
    root = config.kind_dir(model["kind"])
    for rel in model["files"]:
        p = root / rel
        for f in (p, p.with_name(p.name + ".part"), p.with_name(p.name + ".part.json")):
            try:
                f.unlink()
            except FileNotFoundError:
                pass
        # tidy up empty folders
        parent = p.parent
        while parent != root and parent.is_dir() and not any(parent.iterdir()):
            parent.rmdir()
            parent = parent.parent
