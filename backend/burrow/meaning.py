"""Meaning search (v0.28.0): find things by what they mean, not only by matching words.

A tiny "embedding" model (about 35 MB, BGE small) turns a piece of text into a list of numbers that describes its
meaning, so "my sister's party" can find a chat about "a birthday for Emma". It runs on the processor with
onnxruntime, never on the graphics card, and it only starts once you turn it on in Settings (one small download).

Burrow uses it for
- past chats: when you say "remember what we talked about…", the AI looks through your earlier chats,
- project knowledge: when a project's knowledge is too big for the AI's memory, only the parts that match the
  message go in,
- memories: when there are more memories than fit, the ones that matter for this message go in.
Without the model the same three things still work, with a simpler word match.

The numbers are kept in their own small file (meaning.db). It can always be rebuilt, so backups leave it out."""
from __future__ import annotations

import hashlib
import math
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException

from . import config, db, hf

router = APIRouter()

REPO = "Xenova/bge-small-en-v1.5"
FILES = {"model.onnx": ("onnx/model_quantized.onnx", "onnx/model.onnx"), "tokenizer.json": ("tokenizer.json",)}
SIZE_MB = 35
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
DIR = config.DATA_DIR / "meaning"
MIN_COSINE = 0.62  # below this a past chat is only loosely related
EMBED_CAP = 300    # most new pieces embedded during one search (the rest wait for the next one)

_STOP = set("""a an and are as at be but by can do does for from have how i if in into is it its me my of on or our so
that the their them then there these they this to too us use used using was we what when where which who why will with
you your about just like make made want need help please some any all more most very did said told talk talked
remember chat chats earlier before last time previous again know""".split())


def words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9][a-z0-9'+#-]{1,}", (text or "").lower()) if w not in _STOP]


# ---------- the model ----------

class Embedder:
    def __init__(self) -> None:
        self._sess: Any = None
        self._tok: Any = None
        self._lock = threading.Lock()
        self.last_used = 0.0
        self.error = ""
        self.job: dict[str, Any] = {"state": "idle", "done_mb": 0.0, "error": ""}

    def installed(self) -> bool:
        return all((DIR / name).is_file() for name in FILES)

    def on(self) -> bool:
        return self.installed() and bool(db.get_setting("meaning_on", True))

    def _load(self) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer

        from . import helper
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = helper.threads()
        opts.inter_op_num_threads = 1
        self._sess = ort.InferenceSession(str(DIR / "model.onnx"), opts, providers=["CPUExecutionProvider"])
        tok = Tokenizer.from_file(str(DIR / "tokenizer.json"))
        tok.enable_truncation(max_length=512)
        tok.enable_padding()
        self._tok = tok

    def unload(self) -> None:
        with self._lock:
            self._sess = self._tok = None

    def embed(self, texts: list[str], query: bool = False) -> list[list[float]]:
        """Unit-length meaning vectors, one per text."""
        import numpy as np
        with self._lock:
            if self._sess is None:
                self._load()
            self.last_used = time.monotonic()
            out: list[list[float]] = []
            names = {i.name for i in self._sess.get_inputs()}
            for i in range(0, len(texts), 16):
                batch = [(QUERY_PREFIX + t if query else t)[:4000] for t in texts[i:i + 16]]
                enc = self._tok.encode_batch(batch)
                feed = {"input_ids": np.array([e.ids for e in enc], dtype=np.int64),
                        "attention_mask": np.array([e.attention_mask for e in enc], dtype=np.int64)}
                if "token_type_ids" in names:
                    feed["token_type_ids"] = np.array([e.type_ids for e in enc], dtype=np.int64)
                hidden = self._sess.run(None, feed)[0]
                cls = hidden[:, 0, :]  # BGE uses the first token as the meaning of the whole text
                cls = cls / np.maximum(np.linalg.norm(cls, axis=1, keepdims=True), 1e-9)
                out.extend(cls.astype("float32").tolist())
            return out


embedder = Embedder()


async def download() -> None:
    job = embedder.job
    job.update(state="downloading", done_mb=0.0, error="")
    DIR.mkdir(parents=True, exist_ok=True)
    try:
        async with hf.client(auth=False, timeout=60) as c:
            for name, choices in FILES.items():
                last = ""
                for path in choices:
                    tmp = DIR / (name + ".part")
                    async with c.stream("GET", f"/{REPO}/resolve/main/{path}") as r:
                        if r.status_code == 404:
                            last = f"{path} wasn't found"
                            continue
                        if r.status_code != 200:
                            raise RuntimeError(f"Hugging Face answered {r.status_code}")
                        with open(tmp, "wb") as f:
                            async for chunk in r.aiter_bytes(1024 * 256):
                                f.write(chunk)
                                job["done_mb"] = round(job["done_mb"] + len(chunk) / 1048576, 1)
                    tmp.replace(DIR / name)
                    last = ""
                    break
                if last:
                    raise RuntimeError(last)
        embedder.unload()
        embedder.embed(["test"])  # make sure it really runs before saying it's ready
        db.set_setting("meaning_on", True)
        job["state"] = "ready"
        import asyncio
        asyncio.get_running_loop().run_in_executor(None, index_all)
    except Exception as e:  # noqa: BLE001 - shown on the Settings card
        for name in FILES:
            (DIR / (name + ".part")).unlink(missing_ok=True)
        job.update(state="error", error=f"Couldn't get the meaning search model: {str(e).splitlines()[0][:200]}")


# ---------- the store (meaning.db, rebuildable) ----------

_store: sqlite3.Connection | None = None
_store_lock = threading.Lock()


def _db() -> sqlite3.Connection:
    global _store
    if _store is None:
        DIR.mkdir(parents=True, exist_ok=True)
        _store = sqlite3.connect(str(DIR / "meaning.db"), check_same_thread=False)
        _store.execute("CREATE TABLE IF NOT EXISTS vec (key TEXT PRIMARY KEY, hash TEXT NOT NULL, v BLOB NOT NULL)")
    return _store


def _hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()[:16]


def _pack(v: list[float]) -> bytes:
    import array
    return array.array("f", v).tobytes()


def _unpack(b: bytes) -> list[float]:
    import array
    a = array.array("f")
    a.frombytes(b)
    return a.tolist()


def vectors(items: list[tuple[str, str]]) -> dict[str, list[float]]:
    """Meaning vectors for (key, text) pairs: stored ones are reused, new or changed ones are made (up to a cap)."""
    if not items:
        return {}
    with _store_lock:
        conn = _db()
        have: dict[str, tuple[str, bytes]] = {}
        keys = [k for k, _ in items]
        for i in range(0, len(keys), 500):
            part = keys[i:i + 500]
            for k, h, v in conn.execute(f"SELECT key, hash, v FROM vec WHERE key IN ({','.join('?' * len(part))})", part):
                have[k] = (h, v)
    out: dict[str, list[float]] = {}
    todo: list[tuple[str, str, str]] = []
    for k, t in items:
        h = _hash(t)
        if k in have and have[k][0] == h:
            out[k] = _unpack(have[k][1])
        elif len(todo) < EMBED_CAP:
            todo.append((k, t, h))
    if todo:
        made = embedder.embed([t for _, t, _ in todo])
        with _store_lock:
            conn = _db()
            conn.executemany("INSERT OR REPLACE INTO vec (key, hash, v) VALUES (?, ?, ?)",
                             [(k, h, _pack(v)) for (k, _, h), v in zip(todo, made)])
            conn.commit()
        for (k, _, _), v in zip(todo, made):
            out[k] = v
    return out


def forget_all() -> None:
    with _store_lock:
        conn = _db()
        conn.execute("DELETE FROM vec")
        conn.commit()


# ---------- ranking ----------

def _dot(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def rank(query: str, items: list[tuple[str, str]]) -> list[tuple[float, str, bool]]:
    """(score, key, by_meaning) for each item, best first. By meaning when the model is on, else by shared words."""
    if not items or not query.strip():
        return []
    if embedder.on():
        try:
            q = embedder.embed([query], query=True)[0]
            vecs = vectors(items)
            scored = [(_dot(q, vecs[k]), k, True) for k, _ in items if k in vecs]
            return sorted(scored, key=lambda x: -x[0])
        except Exception as e:  # noqa: BLE001 - fall back to words
            embedder.error = str(e)[:200]
    qw = set(words(query))
    if not qw:
        return []
    out = []
    for k, t in items:
        tw = words(t)
        if not tw:
            continue
        hits = len(qw & set(tw))
        if hits:
            out.append((hits / math.sqrt(len(qw)) + hits / (10 + math.sqrt(len(tw))), k, False))
    return sorted(out, key=lambda x: -x[0])


def _good(score: float, by_meaning: bool, query: str) -> bool:
    if by_meaning:
        return score >= MIN_COSINE
    return score >= min(1.2, 0.6 * math.sqrt(max(1, len(set(words(query))))))


# ---------- past chats ----------

RECALL_RE = re.compile(
    r"\b(we (talked|spoke|chatted|discussed|were talking)|you (said|told me|mentioned|suggested|wrote|recommended)|"
    r"i (told|asked|mentioned|said to) you|remember (when|what|that|the|my|our|how)|do you remember|"
    r"(last|other|previous|earlier|past|old|another|our) (chat|conversation|time)s?|last time|the other day|"
    r"did (i|we) (ever )?(mention|talk|tell|say|discuss)|what did (i|we|you) (say|decide|pick|choose)|"
    r"(pick|carry|continue) (up )?(on |where|from where) (we|i) (left|stopped))", re.I)


def wants_recall(text: str) -> bool:
    return bool(RECALL_RE.search(text or ""))


def recall_on(conv: dict[str, Any]) -> bool:
    s = conv.get("settings") or {}
    return bool(db.get_setting("recall_chats", True)) and not s.get("incognito") and s.get("recall") is not False


def chat_pieces(conv: dict[str, Any] | None, max_chats: int = 400) -> tuple[list[tuple[str, str]], dict[str, dict[str, Any]]]:
    """(key, text) pieces from the chats this chat may look at, newest chats first: the same project's chats inside a
    project, else chats outside projects (conv None: every chat). Never incognito chats, never this chat."""
    pid = (conv or {}).get("project_id")
    where = ("COALESCE(json_extract(settings, '$.incognito'), 0) = 0"
             " AND COALESCE(json_extract(settings, '$.trashed'), 0) = 0")  # v0.89.2 not chats in the Trash
    args: list[Any] = []
    if conv is not None:
        where += " AND id != ? AND " + ("project_id = ?" if pid else "(project_id IS NULL OR project_id = '')")
        args += [conv["id"], pid] if pid else [conv["id"]]
    with db.tx() as conn:
        rows = conn.execute(f"SELECT id, title, updated_at, project_id FROM conversations WHERE {where} "
                            "ORDER BY updated_at DESC LIMIT ?", (*args, max_chats)).fetchall()
        chats = {r["id"]: {"id": r["id"], "title": r["title"], "updated_at": r["updated_at"]} for r in rows}
        pieces: list[tuple[str, str]] = []
        ids = list(chats)
        for i in range(0, len(ids), 200):
            part = ids[i:i + 200]
            msgs = conn.execute(
                f"SELECT id, conversation_id, role, content FROM messages WHERE conversation_id IN "
                f"({','.join('?' * len(part))}) ORDER BY conversation_id, created_at", part).fetchall()
            last_user: dict[str, Any] = {}
            for m in msgs:
                cid = m["conversation_id"]
                if m["role"] == "user":
                    if cid in last_user:  # a question with no answer still counts
                        u = last_user[cid]
                        pieces.append((f"c:{cid}:{u['id']}", f"{chats[cid]['title']}\nUser: {u['content'][:700]}"))
                    last_user[cid] = m
                elif m["role"] == "assistant" and cid in last_user:
                    u = last_user.pop(cid)
                    pieces.append((f"c:{cid}:{u['id']}",
                                   f"{chats[cid]['title']}\nUser: {u['content'][:700]}\nAI: {(m['content'] or '')[:900]}"))
            for cid, u in last_user.items():
                pieces.append((f"c:{cid}:{u['id']}", f"{chats[cid]['title']}\nUser: {u['content'][:700]}"))
    rank_of = {cid: i for i, cid in enumerate(chats)}
    pieces.sort(key=lambda p: rank_of[p[0].split(":", 2)[1]])
    return pieces, chats


def index_some(conv: dict[str, Any] | None = None) -> int:
    """Make meaning vectors for up to EMBED_CAP new pieces of past chats (run in a thread). Returns how many."""
    if not embedder.on():
        return 0
    pieces, _ = chat_pieces(conv, max_chats=2000)
    with _store_lock:
        conn = _db()
        have = {k for (k,) in conn.execute("SELECT key FROM vec WHERE key LIKE 'c:%'")}
    todo = [p for p in pieces if p[0] not in have][:EMBED_CAP]
    if todo:
        vectors(todo)
    return len(todo)


def index_all() -> None:
    """Catch up on every past chat, a batch at a time (after turning meaning search on, and at start)."""
    try:
        while index_some() >= EMBED_CAP:
            time.sleep(0.5)
    except Exception as e:  # noqa: BLE001
        embedder.error = str(e)[:200]


def warm_memories(mems: list[dict[str, Any]]) -> None:
    if embedder.on():
        vectors([(f"m:{m['id']}", m["text"]) for m in mems])


def search_chats(query: str, conv: dict[str, Any], k: int = 4) -> list[dict[str, Any]]:
    """The best matching bits of past chats: [{conversation_id, title, updated_at, message_id, text, score}]."""
    pieces, chats = chat_pieces(conv)
    if not pieces:
        return []
    text_of = dict(pieces)
    out: list[dict[str, Any]] = []
    per_chat: dict[str, int] = {}
    for score, key, by_meaning in rank(query, pieces):
        if not _good(score, by_meaning, query) or len(out) >= k:
            break
        _, cid, mid = key.split(":", 2)
        if per_chat.get(cid, 0) >= 2:
            continue
        per_chat[cid] = per_chat.get(cid, 0) + 1
        c = chats[cid]
        out.append({"conversation_id": cid, "title": c["title"], "updated_at": c["updated_at"], "message_id": mid,
                    "text": text_of[key].split("\n", 1)[-1], "score": round(score, 3)})
    return out


AUTO_MIN = 0.74  # v0.42.0: a lookup nobody asked for only counts when it is a close match
AUTO_SKIP = re.compile(r"^\s*(hi|hey|hello|thanks|thank you|ok|okay|yes|no|cool|nice|lol)\b[\s!.?]*$", re.I)


def auto_recall_on(conv: dict[str, Any]) -> bool:
    """v0.42.0: the AI looks through past chats by itself, without being asked, when the meaning model is on."""
    return recall_on(conv) and bool(db.get_setting("recall_auto", True)) and embedder.on()


def auto_search(query: str, conv: dict[str, Any]) -> list[dict[str, Any]]:
    """Past-chat bits that clearly match this message, or nothing. Short or chatty messages are skipped."""
    if len(words(query)) < 4 or AUTO_SKIP.match(query or ""):
        return []
    return [h for h in search_chats(query, conv, k=2) if h["score"] >= AUTO_MIN]


def recall_block(hits: list[dict[str, Any]], quiet: bool = False) -> str:
    if not hits:
        return ""
    parts = []
    for h in hits:
        day = time.strftime("%d %b %Y", time.localtime(h["updated_at"]))
        parts.append(f"[Past chat: \"{h['title']}\", {day}]\n{h['text']}")
    return ("FROM THE USER'S PAST CHATS (found by searching them for this message). Use these when they answer what the "
            "user is asking about, and say which chat it was from. If none of them fit, say you couldn't find it:\n\n"
            + "\n\n".join(parts)) if not quiet else (
        "POSSIBLY RELATED, FROM THE USER'S PAST CHATS (you looked these up yourself; the user didn't ask). Use them only "
        "if they really help with this message, and then mention briefly which past chat it was from. Otherwise "
        "ignore them and don't mention them:\n\n" + "\n\n".join(parts))


# ---------- project knowledge and memories ----------

def _pieces_of(text: str, size: int = 900) -> list[str]:
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    out: list[str] = []
    cur = ""
    for p in paras:
        while len(p) > size * 1.5:
            cut = p.rfind(". ", 0, size)
            cut = cut + 1 if cut > size // 3 else size
            if cur:
                out.append(cur)
                cur = ""
            out.append(p[:cut].strip())
            p = p[cut:].strip()
        if cur and len(cur) + len(p) > size:
            out.append(cur)
            cur = ""
        cur = (cur + "\n\n" + p).strip()
    if cur:
        out.append(cur)
    return out


def _tokens(text: str) -> int:
    return len(text) // 3 + 1


def fit_project(project: dict[str, Any] | None, query: str, budget_tokens: int) -> tuple[dict[str, Any] | None, int]:
    """A copy of the project whose always-on knowledge fits `budget_tokens`, keeping the parts that best match the
    message (lore entries with keywords are left alone). Returns (project, pieces left out)."""
    if not project:
        return project, 0
    notes = project.get("notes") or []
    plain = [n for n in notes if n.get("enabled") and (n.get("content") or "").strip() and not (n.get("keys") or "").strip()]
    total = sum(_tokens(n["content"]) for n in plain)
    if total <= budget_tokens or not plain:
        return project, 0
    pieces: list[tuple[str, str]] = []
    title: dict[str, str] = {}
    for n in plain:
        for i, p in enumerate(_pieces_of(n["content"])):
            key = f"n:{n['id']}:{i}"
            pieces.append((key, p))
            title[key] = (n.get("title") or "").strip()
    order = {k: i for i, (k, _) in enumerate(pieces)}
    text_of = dict(pieces)
    ranked = [k for _, k, _ in rank(query, pieces)] if query.strip() else []
    ranked += [k for k, _ in pieces if k not in set(ranked)]
    keep, used = [], 0
    for k in ranked:
        t = _tokens(text_of[k]) + 4
        if used + t > budget_tokens:
            continue
        keep.append(k)
        used += t
    keep.sort(key=lambda k: order[k])
    picked = [{"id": k, "title": title[k], "content": text_of[k], "enabled": True, "keys": ""} for k in keep]
    others = [n for n in notes if n not in plain]
    return {**project, "notes": [*others, *picked]}, len(pieces) - len(keep)


def pick_memories(mems: list[dict[str, Any]], query: str, budget_tokens: int) -> list[dict[str, Any]]:
    """Memories that fit, those that match the message first, then the newest. Kept in their saved order."""
    if not query.strip():
        return []
    ranked = rank(query, [(f"m:{m['id']}", m["text"]) for m in mems])
    ids = [k[2:] for s, k, by in ranked if (s >= 0.5 if by else s > 0)]
    order = {m["id"]: i for i, m in enumerate(mems)}
    seen = set(ids)
    ids += [m["id"] for m in reversed(mems) if m["id"] not in seen]
    by_id = {m["id"]: m for m in mems}
    keep, used = [], 0
    for i in ids:
        t = _tokens(by_id[i]["text"]) + 2
        if used + t > budget_tokens:
            continue
        keep.append(by_id[i])
        used += t
    return sorted(keep, key=lambda m: order[m["id"]])


# ---------- API ----------

def _status() -> dict[str, Any]:
    return {"installed": embedder.installed(), "on": embedder.on(), "size_mb": SIZE_MB, "job": embedder.job,
            "recall": bool(db.get_setting("recall_chats", True)),
            "auto": bool(db.get_setting("recall_auto", True)), "error": embedder.error}


@router.get("/api/meaning")
def get_meaning() -> dict[str, Any]:
    return _status()


@router.post("/api/meaning/download")
async def start_download() -> dict[str, Any]:
    import asyncio

    from . import modes
    if not modes.online_allowed():
        raise HTTPException(400, "Going online is off in Settings → Privacy, so the model can't be downloaded.")
    if embedder.job["state"] != "downloading":
        config.background(download())
        await asyncio.sleep(0)
    return _status()


@router.put("/api/meaning")
def put_meaning(body: dict[str, Any]) -> dict[str, Any]:
    if "on" in body:
        db.set_setting("meaning_on", bool(body["on"]))
        if not body["on"]:
            embedder.unload()
    if "recall" in body:
        db.set_setting("recall_chats", bool(body["recall"]))
    if "auto" in body:
        db.set_setting("recall_auto", bool(body["auto"]))
    return _status()


@router.delete("/api/meaning")
def remove_meaning() -> dict[str, Any]:
    embedder.unload()
    for name in FILES:
        (DIR / name).unlink(missing_ok=True)
    forget_all()
    embedder.job = {"state": "idle", "done_mb": 0.0, "error": ""}
    return _status()


def model_path() -> Path:
    return DIR / "model.onnx"
