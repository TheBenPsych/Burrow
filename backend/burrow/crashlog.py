"""Crash log fixer (v0.43.0): paste or attach a Minecraft crash report or latest.log and get the cause in plain words.

Reading the log needs no AI: a few patterns find what crashed, which mod is most likely to blame (from the mods named
in the error and in the stack trace) and well-known fixes (a missing Fabric API, the wrong Java version, out of
memory, a mod built for another Minecraft version...). In a chat, that short digest goes to the AI next to the log,
so even a small model explains the right cause and gives numbered steps to fix it."""
from __future__ import annotations

import re
from collections import Counter
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

router = APIRouter()

LOOKS_RE = re.compile(
    r"---- Minecraft Crash Report ----|^\s*at [\w$./]+\([\w$]+\.java:\d+\)|^\s*at [\w$./]+\((?:Unknown Source|Native Method)\)|"
    r"class file version \d+|"
    r"Exception in thread \"|^Caused by: [\w.$]+(?:Exception|Error)|\[main/(?:ERROR|FATAL)\]|"
    r"Incompatible mods found!|Mixin apply.*failed|Missing or unsupported mandatory dependencies|"
    r"The game crashed whilst|Exit Code: -?\d+|FAILURE: Build failed with an exception", re.M)

JAVA_OF_CLASS = {52: 8, 55: 11, 60: 16, 61: 17, 65: 21, 66: 22, 67: 23, 68: 24, 69: 25}
NOT_MODS = ("java.", "javax.", "jdk.", "sun.", "com.sun.", "net.minecraft.", "com.mojang.", "org.spongepowered.",
            "net.fabricmc.", "net.neoforged.", "net.minecraftforge.", "cpw.mods.", "org.lwjgl.", "io.netty.",
            "com.google.", "org.apache.", "it.unimi.", "org.objectweb.", "kotlin.", "org.slf4j.", "com.llamalad7.",
            "org.quiltmc.", "MC-BOOTSTRAP", "knot//", "org.gradle.", "groovy.", "jdk.internal.", "oshi.",
            "com.electronwill.", "org.jetbrains.", "net.optifine.", "Main", "dev.architectury.injectables.")


def looks_like(text: str) -> bool:
    """A crash report, a log with an error and a stack trace, or a failed build."""
    t = text or ""
    if "---- Minecraft Crash Report ----" in t:
        return True
    return len(LOOKS_RE.findall(t[:200_000])) >= 3


def _first(rx: str, text: str, flags: int = re.M) -> str:
    m = re.search(rx, text, flags)
    return (m.group(1) if m and m.groups() else m.group(0) if m else "").strip()


def _owner(frame: str) -> str:
    """The likely mod of a stack frame: its package, three parts deep (com.example.mymod)."""
    name = frame.split("(")[0].strip()
    if name.startswith(NOT_MODS) or "." not in name:
        return ""
    parts = name.split(".")
    pkg = [p for p in parts[:-2] if p and not p[0].isupper()]
    if len(pkg) < 2:
        return ""
    return ".".join(pkg[:3])


def read(text: str) -> dict[str, Any]:
    """{kind, title, error, caused_by, mods: [likely culprits], fixes: [plain words], key_lines: [..]}."""
    t = (text or "")[:400_000]
    kind = "crash report" if "---- Minecraft Crash Report ----" in t else \
        "build" if re.search(r"FAILURE: Build failed|BUILD FAILED|> Task :", t) else "log"
    title = _first(r"^Description: (.+)$", t)
    error = _first(r"^((?:[a-z][\w$]*\.)+[A-Z][\w$]*(?:Exception|Error|Throwable)\b.*)$", t)
    causes = [c.strip() for c in re.findall(r"^Caused by: (.+)$", t, re.M)]
    caused_by = causes[-1] if causes else ""
    mods: Counter[str] = Counter()
    fixes: list[str] = []
    key: list[str] = [x for x in (title, error, caused_by) if x]

    for m in re.finditer(r"Mixin \[?([\w.\-]+\.json)?[^\n]*?from mod ([\w\-]+)", t):
        mods[m.group(2)] += 5
        key.append(m.group(0)[:300])
    for m in re.finditer(r"^\s*Suspected Mods?: (.+)$", t, re.M):
        for name in re.split(r",\s*", m.group(1)):
            if name.strip() and name.strip().lower() not in ("none", "unknown"):
                mods[re.sub(r"\s*\(.*$", "", name.strip())] += 6
    for m in re.finditer(r"^\s*(?:Mod File|Failure message): (.+)$", t, re.M):
        key.append(m.group(0).strip()[:300])
    for m in re.finditer(r"[Mm]od '?([^'\n(]+?)'? \(([\w\-]+)\)[^\n]* requires (?:any version|version [^\n]+?) of "
                         r"'?([^'\n,]+?)'?(?: \([\w\-]+\))?,? which is missing", t):
        need = m.group(3).strip()
        mods[m.group(2)] += 2
        fixes.append(f"Install {need}: the mod {m.group(1).strip()} needs it and it isn't in your mods folder.")
        key.append(m.group(0)[:300])
    for m in re.finditer(r"[Mm]od '?([^'\n(]+?)'? \(([\w\-]+)\)[^\n]* requires [^\n]*?of ([\w '\-]+?)(?: \(([\w\-]+)\))?,? "
                         r"but only the wrong version is present: ([^\n!]+)", t):
        fixes.append(f"{m.group(1).strip()} needs a different version of {m.group(3).strip()} "
                     f"(you have {m.group(5).strip()}). Update one of them so they match.")
        mods[m.group(2)] += 2
    if re.search(r"Missing or unsupported mandatory dependencies", t):
        for m in re.finditer(r"Mod ID: '([\w\-]+)', Requested by: '([\w\-]+)'[^\n]*", t):
            fixes.append(f"Install {m.group(1)} (the mod {m.group(2)} needs it), or the right version of it.")
            mods[m.group(2)] += 2
    cv = re.search(r"class file version (\d+)\.\d+\), this version of the Java Runtime only recognizes class file "
                   r"versions up to (\d+)", t)
    if cv:
        need, have = JAVA_OF_CLASS.get(int(cv.group(1)), 0), JAVA_OF_CLASS.get(int(cv.group(2)), 0)
        fixes.append(f"Wrong Java: something here needs Java {need or 'newer'} but Minecraft runs on Java "
                     f"{have or 'an older one'}. In your launcher, pick Java {need or 'newer'} for this profile.")
    if re.search(r"java\.lang\.OutOfMemoryError|Out of memory", t):
        fixes.append("Minecraft ran out of memory. Give it more in the launcher (for example -Xmx6G for a big modpack), "
                     "or remove some heavy mods.")
    if re.search(r"Found duplicate mods|Duplicate mods? found|DuplicateModsFoundException", t):
        fixes.append("The same mod is in the mods folder twice (often two versions). Delete the older file.")
    for m in re.finditer(r"java\.lang\.(NoSuchMethodError|NoSuchFieldError|NoClassDefFoundError|ClassNotFoundException)"
                         r":? ['\"]?([^\n'\"]+)", t):
        fixes.append(f"{m.group(1)} for {m.group(2).strip()[:120]}: a mod was made for a different Minecraft or "
                     "loader version, or one of its required mods is missing. Check each mod's download page for the "
                     "version that matches your Minecraft.")
        break
    if re.search(r"Could not find or load main class|Error: Unable to access jarfile", t):
        fixes.append("Java couldn't start the game: reinstall the loader (Fabric or NeoForge) for this Minecraft version.")
    if re.search(r"Exit Code: -1073740791|EXCEPTION_ACCESS_VIOLATION|nvoglv|atio6axx|ig\d+icd", t):
        fixes.append("A graphics driver crash. Update your graphics driver; with shaders, try turning them off once.")
    if re.search(r"Rendering overlay|Unexpected error while rendering|GuiGraphics|blit", t) and not mods:
        fixes.append("It crashed while drawing the screen: often a resource pack, shader or render mod.")

    frames = re.findall(r"^\s*at ([\w$./]+(?:\.[\w$<>]+)+)\(", t, re.M)
    for f in frames[:400]:
        o = _owner(f.split("//")[-1])
        if o:
            mods[o] += 1
    if kind == "build":
        from . import coding
        digest = coding.error_digest(t)
        if digest:
            key += [ln[2:] for ln in digest.splitlines()[1:6]]
    return {"kind": kind, "title": title, "error": error, "caused_by": caused_by,
            "mods": [name for name, _ in mods.most_common(4)], "fixes": list(dict.fromkeys(fixes))[:6],
            "key_lines": list(dict.fromkeys(k for k in key if k))[:12]}


def note(text: str) -> str:
    """The digest the chat AI gets next to the log (per-message notes)."""
    r = read(text)
    lines = [f"CRASH LOG CHECK (Burrow read the {r['kind']} the user gave you; use it):"]
    if r["title"]:
        lines.append(f"- What the game said: {r['title']}")
    if r["error"]:
        lines.append(f"- Error: {r['error'][:300]}")
    if r["caused_by"]:
        lines.append(f"- Deepest cause: {r['caused_by'][:300]}")
    if r["mods"]:
        lines.append("- Most likely involved (mod ids or code packages, most likely first): " + ", ".join(r["mods"]))
    for f in r["fixes"]:
        lines.append(f"- Known fix: {f}")
    for k in r["key_lines"][3:]:
        lines.append(f"- Line: {k[:300]}")
    lines.append("Answer in plain words for someone who doesn't code: first one sentence on what went wrong, then "
                 "which mod is to blame (if it's clear), then numbered steps to fix it. If the crash is in the user's "
                 "own mod code, show the exact code fix. Don't guess beyond the log; if it isn't clear, say what to "
                 "try first and what to send next (for example the full latest.log).")
    return "\n".join(lines)


def trim(text: str, limit: int = 14000) -> str:
    """The parts of a long log that matter: the head (description, error, stack) and the lines around errors."""
    t = text or ""
    if len(t) <= limit:
        return t
    head = t[:limit // 2]
    hits = [m.start() for m in re.finditer(r"ERROR|FATAL|Exception|Caused by|requires|Mixin", t[limit // 2:])]
    parts, used = [head], len(head)
    for h in hits:
        s = limit // 2 + max(0, h - 300)
        piece = t[s:s + 900]
        if used + len(piece) > limit:
            break
        parts.append(piece)
        used += len(piece)
    return "\n[...]\n".join(parts)


class LogIn(BaseModel):
    text: str = Field(max_length=2_000_000)


@router.post("/api/crashlog/read")
def read_log(body: LogIn) -> dict[str, Any]:
    r = read(body.text)
    r["looks_like"] = looks_like(body.text)
    r["trimmed"] = trim(body.text)
    return r
