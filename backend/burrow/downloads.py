"""Background model downloads with progress, resume and cancel."""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from . import config, db, hf

CHUNK = 1024 * 1024
CONNECTIONS = 8                  # pieces downloaded at the same time
SEGMENT = 64 * 1024 * 1024       # size of each piece
PARALLEL_MIN = 32 * 1024 * 1024  # small files just download in one go


def _check(r: httpx.Response) -> None:
    if r.status_code in (401, 403):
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

    def list(self) -> list[dict[str, Any]]:
        return sorted(self.jobs.values(), key=lambda j: j["created_at"], reverse=True)

    def start(self, repo: str, key: str, files: list[str], size_bytes: int, oids: dict[str, str],
              quant: str = "") -> dict[str, Any]:
        mid = model_id_for(repo, key)
        for j in self.jobs.values():
            if j["model_id"] == mid and j["state"] in ("queued", "downloading"):
                return j
        free = shutil.disk_usage(config.MODELS_DIR).free
        if size_bytes and free < size_bytes + 2 * 1024 ** 3:
            raise hf.HubError(
                f"Not enough disk space: this needs {size_bytes / 1024 ** 3:.1f} GB and only "
                f"{free / 1024 ** 3:.1f} GB is free."
            )
        job = {
            "id": mid, "model_id": mid, "repo": repo, "key": key, "quant": quant,
            "name": f"{repo.split('/')[-1]} · {quant or key.rsplit('/', 1)[-1]}",
            "files": files, "oids": oids, "total": size_bytes, "downloaded": 0, "speed": 0.0,
            "state": "queued", "error": "", "created_at": time.time(),
        }
        self.jobs[mid] = job
        self._tasks[mid] = asyncio.create_task(self._run(job))
        return job

    def cancel(self, job_id: str) -> bool:
        task = self._tasks.get(job_id)
        job = self.jobs.get(job_id)
        if not job:
            return False
        if task and not task.done():
            task.cancel()
        job["state"] = "cancelled"
        return True

    def clear(self, job_id: str) -> None:
        job = self.jobs.get(job_id)
        if job and job["state"] not in ("queued", "downloading"):
            self.jobs.pop(job_id, None)
            self._tasks.pop(job_id, None)

    async def _run(self, job: dict[str, Any]) -> None:
        try:
            async with self._sem:
                if job["state"] == "cancelled":
                    return
                job["state"] = "downloading"
                dest_root = config.LLM_DIR / repo_dir(job["repo"])
                done_bytes = 0
                async with hf.client(timeout=httpx.Timeout(60, connect=20)) as c:
                    for path in job["files"]:
                        dest = dest_root / path
                        done_bytes = await self._fetch(c, job, path, dest, done_bytes)
                rel = [str((dest_root / p).relative_to(config.LLM_DIR)) for p in job["files"]]
                size = sum((config.LLM_DIR / p).stat().st_size for p in rel)
                db.upsert_model({
                    "id": job["model_id"], "kind": "llm", "repo": job["repo"], "name": job["name"],
                    "files": rel, "size_bytes": size, "file_oids": job["oids"],
                })
                job["downloaded"] = job["total"] = size
                job["state"] = "done"
        except asyncio.CancelledError:
            job["state"] = "cancelled"
        except Exception as e:  # noqa: BLE001
            job["state"] = "error"
            job["error"] = str(e) or e.__class__.__name__

    async def _fetch(self, c: httpx.AsyncClient, job: dict[str, Any], path: str, dest: Path, base: int) -> int:
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            return base + dest.stat().st_size
        part = dest.with_name(dest.name + ".part")
        state = dest.with_name(dest.name + ".part.json")
        url = f"/{quote(job['repo'], safe='/')}/resolve/main/{quote(path, safe='/')}"
        legacy_resume = part.exists() and not state.exists()
        if not legacy_resume:
            size = await self._probe(c, url)
            if size and size >= PARALLEL_MIN:
                return await self._fetch_parallel(c, job, url, part, state, dest, base, size)
        return await self._fetch_single(c, job, url, part, dest, base)

    async def _probe(self, c: httpx.AsyncClient, url: str) -> int:
        """Return the file size if the server supports byte ranges (Hugging Face does), else 0."""
        async with c.stream("GET", url, headers={"Range": "bytes=0-0"}) as r:
            _check(r)
            if r.status_code != 206:
                return 0
            total = r.headers.get("content-range", "").rsplit("/", 1)[-1]
            return int(total) if total.isdigit() else 0

    async def _fetch_parallel(self, c: httpx.AsyncClient, job: dict[str, Any], url: str, part: Path,
                              state: Path, dest: Path, base: int, size: int) -> int:
        """Download several pieces of the file at once. Finished pieces are remembered so a cancel can resume."""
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
                    for attempt in range(4):
                        progress[i] = 0
                        try:
                            async with c.stream("GET", url, headers={"Range": f"bytes={s}-{e}"}) as r:
                                _check(r)
                                if r.status_code != 206:
                                    raise hf.HubError(f"Download failed (HTTP {r.status_code}).")
                                f.seek(s)
                                async for chunk in r.aiter_bytes(CHUNK):
                                    f.write(chunk)
                                    progress[i] += len(chunk)
                                    got = sum(progress.values())
                                    job["downloaded"] = base + got
                                    dt = time.monotonic() - t0
                                    if dt > 1:
                                        job["speed"] = (got - start_bytes) / dt
                            if progress[i] != e - s + 1:
                                raise hf.HubError("A download piece was cut short.")
                            done.add(i)
                            save_state()
                            break
                        except (httpx.HTTPError, hf.HubError) as err:
                            if attempt == 3 or (isinstance(err, hf.HubError) and "refused" in str(err)):
                                raise
                            await asyncio.sleep(2 * (attempt + 1))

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
        have = part.stat().st_size if part.exists() else 0
        headers = {"Range": f"bytes={have}-"} if have else {}
        async with c.stream("GET", url, headers=headers) as r:
            if r.status_code == 416:  # already complete
                part.rename(dest)
                return base + dest.stat().st_size
            _check(r)
            if r.status_code not in (200, 206):
                raise hf.HubError(f"Download failed (HTTP {r.status_code}).")
            if r.status_code == 200:
                have = 0
            mode = "ab" if have else "wb"
            t0, b0 = time.monotonic(), have
            with open(part, mode) as f:
                async for chunk in r.aiter_bytes(CHUNK):
                    f.write(chunk)
                    have += len(chunk)
                    job["downloaded"] = base + have
                    dt = time.monotonic() - t0
                    if dt > 1:
                        job["speed"] = (have - b0) / dt
        part.rename(dest)
        return base + have

    async def shutdown(self) -> None:
        for t in self._tasks.values():
            t.cancel()


manager = DownloadManager()


def delete_files(model: dict[str, Any]) -> None:
    for rel in model["files"]:
        p = config.LLM_DIR / rel
        for f in (p, p.with_name(p.name + ".part"), p.with_name(p.name + ".part.json")):
            try:
                f.unlink()
            except FileNotFoundError:
                pass
        # tidy up empty folders
        parent = p.parent
        while parent != config.LLM_DIR and parent.is_dir() and not any(parent.iterdir()):
            parent.rmdir()
            parent = parent.parent
