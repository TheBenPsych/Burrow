"""Coding mode (v0.41.0): code that works, not code that only looks right.

A local model writing a Minecraft mod from memory mixes up versions, misspells its own names and puts files in the
wrong folders. Four things help, and all four live here:

1. Coding mode. A message that asks for code is spotted by its words (`wants`). That reply skips the story
   character (the Storyteller never answers a coding question), uses calm settings (`tune`: low temperature, "stop
   repeating phrases" off, because it misspells names that have to repeat exactly) and the coding model if one is
   installed (jobswitch, through the same swapper and fit checks as always).
2. Starter templates. For Minecraft mods, Burrow reads the official starter (Fabric's example mod and the Fabric
   docs' reference mod, or NeoForge's newest starter kit) fresh from GitHub, at most once a day, and hands the model
   the current versions and real, compiling registration code to copy (`starter_note`).
3. Self-check. Before the reply is final, a quick checker (`lint`, no AI) and then the model itself re-read the code
   for mismatched names, wrong folders, old APIs and things that are never registered (`review`). The fixes are
   small find-and-replace edits, so the check is much quicker than writing the answer again.
4. Build and fix. The coding helper (coder.py) uses `is_build`, `error_digest` and the "build before finish" rule
   below: it runs the build, reads the errors and fixes them until it compiles.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from difflib import SequenceMatcher
from typing import Any, AsyncIterator, Awaitable, Callable

import httpx

from . import config, db

# ---------------------------------------------------------------- settings

def enabled() -> bool:
    """Settings → Coding helper → "Coding mode in chats" (on by default)."""
    return bool(db.get_setting("coding_mode", True))


def self_check_on() -> bool:
    return bool(db.get_setting("code_self_check", True))


# ---------------------------------------------------------------- 1. spotting a coding request

_LANG = (r"python|java|javascript|typescript|kotlin|rust|golang|c\+\+|c#|csharp|lua|php|ruby|swift|bash|powershell|"
         r"html|css|sql|json|yaml|toml|regex|svg|xml|gdscript|glsl|hlsl")
_STRONG = re.compile(
    r"```|Traceback \(most recent|\bException\b|\berror: |\bstack ?trace\b|"
    r"\b(" + _LANG + r")\b|"
    r"\b(minecraft|fabric|neoforge|forge|spigot|paper|bukkit) ?(1\.\d+|2\d\.\d+|mods?|plugins?|api|loader|mdk)\b|"
    r"\bmod ?(id|loader|pack)\b|\b(gradle|gradlew|maven|npm|pip|cargo|webpack|vite|docker ?file|dockerfile)\b|"
    r"\b(datapack|data pack|resource ?pack|texture ?pack|loot ?tables?|block ?states?|item models?|recipe json)\b|"
    r"\b[\w-]+\.(py|js|ts|tsx|jsx|java|kt|json|toml|gradle|cs|cpp|rs|go|lua|sh|ps1|html|css|yml|yaml|mcmeta)\b|"
    # v0.45.1: pages, 3D scenes and little games are code too ("HTML document to 3D model a cave")
    r"\bthree\.?js\b|\bwebgl\b|\bp5\.?js\b|\b(web ?page|website|web app|html (page|document|file))\b|"
    r"\b(3d|interactive|playable) (model|scene|page|map|viewer|game|demo|simulation|visuali[sz]ation)\b|"
    # v0.83.1 (everyday-questions bank): a pasted error, a script file, a line of code
    r"\b\w+(Error|Exception)\b|\bnot subscriptable\b|\bis not defined\b|\bundefined is not\b|"
    r"\b(batch|bat|powershell|bash|shell|cmd|autohotkey) (file|script)s?\b|"
    r"\b(for \w+ in \w+\(|def \w+\(|print\(|console\.log\(|function \w*\(|if __name__)",
    re.I)
_BUILD_ASK = (r"(make|build|create|write|code|fix|program|add)( me)? (an? |the |my |this |some )?([\w-]+ ){0,3}?"
              r"(mods?|apps?|plugins?|bots?|extensions?|websites?|programs?|add-?ons?|scripts?|functions?)\b")
_ASK = re.compile(r"\b(code|coding|script|compiles?|compiled|compiler|syntax|debug|debugging|refactor|api|sdk|"
                  r"algorithm|unit tests?|source code|" + _BUILD_ASK + r")", re.I)
# in a story chat, "script" may be a play and "add a function" a party: only clear asks count there
_ASK_STORY = re.compile(r"\b(source code|compiles?|compiler|syntax error|debug|refactor|api|sdk|"
                        r"(make|build|create|code|program)( me)? (an? |the |my |this )?([\w-]+ ){0,3}?"
                        r"(mods?|apps?|plugins?|bots?|websites?|programs?|add-?ons?)\b)", re.I)
_STORYISH = re.compile(r"\b(story|scene|chapter|poem|novel|roleplay|role-play|character|narrat\w*|continue|"
                       r"what happens|she|he|they said)\b", re.I)


def wants(text: str, last_reply: str = "", story: bool = False) -> bool:
    """Is this message asking for code (or about code)? A quick word check, no model call.

    "Write a story about a hacker" is not; "write a Python script", a pasted error, "add a ruby block to my Fabric
    mod" and "now add a recipe for it" (right after a reply with code in it) are."""
    t = (text or "").strip()
    if not t:
        return False
    if _STRONG.search(t):
        return True
    if (_ASK_STORY if story else _ASK).search(t) and not _STORYISH.search(t):
        return True
    # a short follow-up to a reply that had code in it ("now make it glow", "it says cannot find symbol")
    if "```" in (last_reply or "") and len(t) < 400 and not _STORYISH.search(t):
        return True
    return False


def wants_in(conv: dict[str, Any], text: str, last_reply: str = "") -> bool:
    """wants(), stricter in story, character and project chats (the same test as the chat's own "is this a story")."""
    from . import modes  # (modes imports this module lazily too)
    story = modes.is_story_chat(conv)
    return enabled() and wants(text, last_reply, story)


_TEXTURE = re.compile(r"\b(texture|textures|sprite|pixel ?art|block art|item icon)\b", re.I)
_GAME = re.compile(r"\b(minecraft|16 ?x ?16|32 ?x ?32|mod|block|item|ore|pixel)\b", re.I)
_NOT_ART = re.compile(r"\b(java|code|json|model file|blockstate|register|registry|class|script|load|loading|"
                      r"pack\.mcmeta|resource ?pack format|how (do|to|can)|why|error|crash|fix)\b", re.I)


_WHOLE_MOD = re.compile(r"\b(a|my|the|this|new)\s+(\w+\s+){0,3}(mod|modpack|datapack|data pack|resource ?pack|"
                        r"addon)\b|\bmod (for|that|which|to)\b|\b(recipes?|crafting|fabric|forge|neoforge)\b", re.I)


def texture_request(text: str) -> dict[str, str] | None:
    """v0.52.0: "make a Minecraft texture for a grass block" → {"what": "grass block", "kind": "block"}. Such a picture
    is drawn by the Game art texture maker (a real picture made into pixel art), not typed out as a grid of letters by
    the chat model. Questions about textures, and code that uses them, stay with the chat model."""
    t = (text or "").strip()
    if len(t) > 400 or not _TEXTURE.search(t) or not _GAME.search(t) or _NOT_ART.search(t):
        return None
    if _WHOLE_MOD.search(t):  # v0.81.2 a whole mod (with textures in it) is a coding job, not one texture
        return None
    if not re.search(r"\b(make|create|draw|design|paint|generate|give me|i need|i want|can you)\b", t, re.I):
        return None
    what = re.sub(r"(?i)\b(please|can you|could you|make|create|draw|design|paint|generate|give me|i need|i want|me|"
                  r"an?|the|some|new|custom|minecraft|mod|16 ?x ?16|32 ?x ?32|pixel ?art|textures?|sprites?|"
                  r"for|of|in|with|and|style|variants?|versions?|kinds?|types?|one|two|three|four|five|six|\d+)\b",
                  " ", t)
    what = re.sub(r"[^\w' -]+", " ", what)
    what = re.sub(r"\s+", " ", what).strip(" -") or "a block"
    kind = "block" if re.search(r"\b(block|ore|grass|stone|dirt|planks?|log|wood|brick|tile|glass|wall|floor|leaves|"
                                r"sand|gravel|wool|bricks)\b", t, re.I) else "item"
    return {"what": what[:120], "kind": kind}


def minecraft(text: str) -> str:
    """"fabric" / "neoforge" when the message is about a Minecraft mod (Fabric when it doesn't say)."""
    t = text or ""
    if re.search(r"\bneo ?forge\b|\bforge\b|mods\.toml", t, re.I):
        return "neoforge"
    if re.search(r"\bfabric\b|fabric\.mod\.json", t, re.I):
        return "fabric"
    if re.search(r"\bminecraft\b", t, re.I) and re.search(r"\bmods?\b|\bmodding\b|\bblock\b|\bitem\b", t, re.I):
        return "fabric"
    return ""


RULES = """CODING MODE: this message asks for code. Answer like a careful senior programmer, not a storyteller:
- Cover EVERY item the user listed (all five tools, every block, every recipe), not a sample or "the rest is similar".
  Before writing, list the parts to yourself; at the end, check each one is there.
- Write complete, working code. Every name must match everywhere it is used: package names, class names, file
  names, ids, keys and paths. Spell them the same way every time.
- Put every file in the folder it really belongs in, and show each file's full path above its code block.
- The version the user names (Minecraft, a loader, a library) is real and is the one to target, even if it's newer
  than anything you know: never ask whether they meant an older one. Choose small details yourself (mod id, package,
  class and file names) from what they said, say what you picked in one line, and write the code now. Ask at most
  one question, only when you truly can't go on without it (and still write what you can).
- Use the APIs of the version you target. When STARTER TEMPLATE notes are given, they are fresh from the official
  source: copy their versions, import names and registration code exactly, and trust them over your memory.
- Never mix ecosystems (for example Forge/NeoForge files such as mods.toml in a Fabric mod, or Fabric files in a
  NeoForge mod).
- Everything you declare must be registered or used (items, blocks, sounds, entrypoints).
- Don't invent methods. If you are not sure an API exists in that version, say so in one line.
- Before you finish, read your code once more: every class you use is defined in one of your files or imported,
  every { ( [ is closed exactly once, and each name is the same everywhere.
- Don't leave work for the user that Burrow can do: for pictures a mod needs (textures, icons) list their paths and
  say "Build and check" makes simple ones; don't tell the user to draw them.
- If the user wants a whole project that has to build, say in one line at the end that the "Build and check" card
  under the reply makes Burrow write the files, run the real build and fix the errors until it compiles. Never
  say you built or ran anything yourself."""


def system_for_story(today: str, about: str = "") -> str:
    """The instructions for a coding message in a story or character chat: the character steps aside. `about` is the
    project's name, purpose and instructions (v0.78.4), kept so the code still fits the project."""
    return ("You are Burrow's coding assistant. The user asked a real programming question in the middle of a story "
            "chat: answer it directly and fully, with no story, scene or character voice.\n\n" + RULES
            + (f"\n\n{about}" if about else "") + (f"\n\n{today}" if today else ""))


STORY_KEEP = 10  # a coding question in a story chat sees only this many recent messages (the code talk, not the story)

# v0.45.1: room for a whole page or several files in one go (main.py keeps it under a third of the memory)
CODE_MAX_TOKENS = 8000

# temperature for code: low but not zero (Qwen's makers warn that greedy decoding makes thinking models loop)
CODE_TEMP = 0.3


def tune(gen: dict[str, Any], chat_gen: dict[str, Any] | None = None) -> dict[str, Any]:
    """Sampling for a coding reply: calm, exact, no "stop repeating phrases" (code repeats names on purpose)."""
    out = dict(gen)
    out.pop("extra", None)  # DRY would push the model to change a name it has to repeat exactly
    if out.get("repeat_penalty") and float(out["repeat_penalty"]) > 1.0:
        out["repeat_penalty"] = 1.0
    custom = (chat_gen or {}).get("custom") and (chat_gen or {}).get("temperature") is not None
    if not custom:
        out["temperature"] = min(float(out.get("temperature") or CODE_TEMP), CODE_TEMP)
        out["top_p"] = min(float(out.get("top_p") or 0.95), 0.95)
        out["min_p"] = 0.0
        out["label"] = "coding mode (calm settings for exact code)"
    out["max_tokens"] = max(int(out.get("max_tokens") or 1024), CODE_MAX_TOKENS)  # a mod is several files
    return out


# ---------------------------------------------------------------- 2. starter templates

RAW = "https://raw.githubusercontent.com"
FABRIC_EXAMPLE = "FabricMC/fabric-example-mod"
FABRIC_DOCS = "FabricMC/fabric-docs"
DOCS_REF = "reference/latest/src/main/java/com/example/docs"
CACHE_HOURS = 24
_cache: dict[str, dict[str, Any]] = {}
_locks: dict[str, asyncio.Lock] = {}


def _cache_file():
    return config.DATA_DIR / "code-meta" / "starters.json"


def _load_cache() -> dict[str, Any]:
    if not _cache:
        try:
            _cache.update(json.loads(_cache_file().read_text()))
        except (OSError, ValueError):
            pass
    return _cache


def _save_cache() -> None:
    try:
        p = _cache_file()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(_cache))
    except OSError:
        pass


def _props(text: str) -> dict[str, str]:
    out = {}
    for line in (text or "").splitlines():
        if "=" in line and not line.strip().startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def _regions(java: str, names: tuple[str, ...]) -> str:
    """The parts of a Fabric docs file between `// #region name` and `// #endregion name` (the docs' own snippets)."""
    out = []
    for name in names:
        m = re.search(r"//\s*#region " + re.escape(name) + r"\s*\n(.*?)//\s*#endregion " + re.escape(name), java, re.S)
        if m:
            body = re.sub(r"(?m)^\s*//\s*#(end)?region .*\n", "", m.group(1))
            out.append(body.rstrip())
    return "\n".join(x for x in out if x.strip())


def _imports(java: str, used: str) -> str:
    """The import lines of `java` that the snippet `used` needs (so the model sees the exact package names)."""
    keep = []
    for line in re.findall(r"(?m)^import [\w.]+;", java):
        name = line[:-1].rsplit(".", 1)[-1]
        if re.search(r"\b" + re.escape(name) + r"\b", used):
            keep.append(line)
    return "\n".join(keep)


async def _get(client: httpx.AsyncClient, repo: str, path: str) -> str:
    r = await client.get(f"{RAW}/{repo}/HEAD/{path}")
    if r.status_code != 200:
        raise httpx.HTTPError(f"{path}: {r.status_code}")
    return r.text


async def _fetch_fabric(client: httpx.AsyncClient) -> dict[str, Any]:
    props_txt, modjson, main = await asyncio.gather(
        _get(client, FABRIC_EXAMPLE, "gradle.properties"),
        _get(client, FABRIC_EXAMPLE, "src/main/resources/fabric.mod.json"),
        _get(client, FABRIC_EXAMPLE, "src/main/java/com/example/ExampleMod.java"))
    props = _props(props_txt)
    snippets = []
    try:  # the Fabric docs' reference mod: real, compiling code for blocks and items in the current version
        names = {"item/ModItemIds.java": ("mod_item_ids_class",), "item/ModItems.java": ("mod_items_class", "add_to_creative_tab"),
                 "block/ModBlockItemIds.java": ("first_block",), "block/ModBlocks.java": ("first_block", "first_block_item", "condensed_dirt", "prismarine_lamp")}
        files = await asyncio.gather(*(_get(client, FABRIC_DOCS, f"{DOCS_REF}/{f}") for f in names))
        for (f, regs), java in zip(names.items(), files):
            body = _regions(java, regs)
            if body:
                snippets.append(f"// {f.split('/')[-1]} (Fabric docs reference mod)\n{_imports(java, body)}\n\n{body}")
    except httpx.HTTPError:
        pass
    mojang = "yarn_mappings" not in props
    return {"loader": "fabric", "label": f"Fabric for Minecraft {props.get('minecraft_version', '?')}",
            "minecraft": props.get("minecraft_version", ""), "props": props, "mojang_names": mojang,
            "files": {"gradle.properties": props_txt.strip(), "src/main/resources/fabric.mod.json": modjson.strip(),
                      "src/main/java/com/example/ExampleMod.java": main.strip()},
            "snippets": "\n\n".join(snippets)[:6000], "at": time.time()}


def named_mc(text: str) -> str:
    """v0.84.1 the Minecraft version the user typed ("Minecraft 26.1.2", "MC 1.21.4", "for 26.1"), or ""."""
    m = re.search(r"\b(?:minecraft|mc|neo ?forge|fabric|forge)(?: java)?(?: edition)?(?: version)?\s*(?:for\s*)?v?"
                  r"((?:1\.\d{1,2}|2\d\.\d{1,2})(?:\.\d{1,2})?)\b", text or "", re.I)
    if not m:
        m = re.search(r"\b(?:for|on|in|version)\s+((?:1\.\d{1,2}|2\d\.\d{1,2})(?:\.\d{1,2})?)\b(?=.{0,40}"
                      r"\b(minecraft|mod|neo ?forge|fabric)\b)", text or "", re.I)
    return m.group(1) if m else ""


async def _fetch_neoforge(client: httpx.AsyncClient, version: str = "") -> dict[str, Any]:
    from .coder import _newest_neoforge  # the same lookup the Code page's starter button uses
    url = await _newest_neoforge(version)
    repo = url.removeprefix("https://github.com/").removesuffix(".git")
    props_txt = await _get(client, repo, "gradle.properties")
    props = _props(props_txt)
    files = {"gradle.properties": props_txt.strip()}
    for path in ("src/main/java/com/example/examplemod/ExampleMod.java",
                 "src/main/templates/META-INF/neoforge.mods.toml"):
        try:
            files[path] = (await _get(client, repo, path)).strip()[:5000]
        except httpx.HTTPError:
            pass
    return {"loader": "neoforge", "label": f"NeoForge for Minecraft {props.get('minecraft_version', '?')}",
            "minecraft": props.get("minecraft_version", ""), "props": props, "mojang_names": True,
            "files": files, "snippets": "", "repo": repo, "at": time.time()}


def online_ok() -> bool:
    from . import modes
    return modes.online_allowed()


async def starter(loader: str, fresh: bool = False, version: str = "") -> dict[str, Any] | None:
    """The official starter for `loader`, from the cache when it's less than a day old. None when offline (or
    going online is off in Settings → Privacy) and nothing is cached. v0.84.1: NeoForge has one starter per
    Minecraft version, so a version the user named gets that one (cached under its own key)."""
    if loader == "neoforge" and version:
        loader_key = f"neoforge@{version}"
    else:
        loader_key, version = loader, ""
    cache = _load_cache()
    have = cache.get(loader_key)
    if have and not fresh and time.time() - float(have.get("at", 0)) < CACHE_HOURS * 3600:
        return have
    if not online_ok():
        return have
    lock = _locks.setdefault(loader_key, asyncio.Lock())
    async with lock:
        have = _load_cache().get(loader_key)
        if have and not fresh and time.time() - float(have.get("at", 0)) < CACHE_HOURS * 3600:
            return have
        try:
            async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
                got = await (_fetch_fabric(client) if loader == "fabric" else _fetch_neoforge(client, version))
        except Exception:  # noqa: BLE001 - offline, GitHub down, a file moved: use what we had
            return have or (await starter(loader, fresh) if version else None)
        _cache[loader_key] = got
        _save_cache()
        return got


def cached(loader: str) -> dict[str, Any] | None:
    """The starter as last fetched (no network): for places that can't wait, like each coding helper step."""
    return _load_cache().get(loader)


LAYOUT = {
    "fabric": """Where the files go in a current Fabric mod (<modid> = the mod id, lowercase):
  src/main/java/<package path>/...                Java code; each file's `package` line matches its folder
  src/main/resources/fabric.mod.json             entrypoints must name real classes (package + class)
  src/main/resources/assets/<modid>/blockstates/<block>.json
  src/main/resources/assets/<modid>/models/block/<block>.json     (block models go under models/)
  src/main/resources/assets/<modid>/models/item/<item>.json
  src/main/resources/assets/<modid>/items/<item>.json             (item model definition, one per item)
  src/main/resources/assets/<modid>/textures/block/<name>.png   and  textures/item/<name>.png  (16x16)
  src/main/resources/assets/<modid>/lang/en_us.json
  src/main/resources/assets/<modid>/sounds.json  (ONE file for all sounds) + sounds/<name>.ogg
  src/main/resources/data/<modid>/loot_table/blocks/<block>.json
  src/main/resources/data/<modid>/recipe/<name>.json
  src/main/resources/data/minecraft/tags/block/mineable/<tool>.json
Fabric mods have NO META-INF/mods.toml (that is Forge/NeoForge).""",
    "neoforge": """Where the files go in a current NeoForge mod (<modid> = the mod id, lowercase):
  src/main/java/<package path>/...                Java code; each file's `package` line matches its folder
  src/main/templates/META-INF/neoforge.mods.toml  (filled in from gradle.properties)
  src/main/resources/assets/<modid>/blockstates/, models/block/, models/item/, items/, textures/block/,
  textures/item/, lang/en_us.json, sounds.json (+ sounds/<name>.ogg)
  src/main/resources/data/<modid>/loot_table/blocks/, recipe/, and data/minecraft/tags/block/mineable/
Register things with DeferredRegister on the mod event bus. NeoForge mods have no fabric.mod.json.""",
}


def note_from(s: dict[str, Any]) -> str:
    """The STARTER TEMPLATE notes for the model."""
    props = s.get("props") or {}
    keep = ("minecraft_version", "loader_version", "fabric_api_version", "fabric_version", "loom_version",
            "neo_version", "neo_version_range", "minecraft_version_range", "parchment_mappings_version", "yarn_mappings")
    versions = ", ".join(f"{k}={props[k]}" for k in keep if props.get(k))
    java = ""
    m = re.search(r'"java"\s*:\s*">=\s*(\d+)"', (s.get("files") or {}).get("src/main/resources/fabric.mod.json", ""))
    if m:
        java = f"Java {m.group(1)}"
    parts = [f"STARTER TEMPLATE ({s.get('label', '')}, read today from the official source; trust it over memory)",
             f"Current versions: {versions}" + (f"; {java}" if java else "")]
    if s.get("mojang_names"):
        parts.append("This version uses Mojang's official names, NOT Yarn names: for example net.minecraft.world.level.block.Block, "
                     "net.minecraft.world.item.Item, net.minecraft.core.registries.BuiltInRegistries, "
                     "net.minecraft.resources.Identifier, BlockBehaviour.Properties, Item.Properties. Old Yarn names such as "
                     "net.minecraft.block.Block, net.minecraft.util.Identifier, net.minecraft.registry.Registries, "
                     "Item.Settings or ItemGroup do not exist here.")
    for path, body in (s.get("files") or {}).items():
        parts.append(f"--- {path} (official starter)\n{body[:3000]}")
    if s.get("snippets"):
        parts.append("--- How blocks and items are registered in this version (copy this pattern):\n" + s["snippets"])
    parts.append(LAYOUT.get(s.get("loader", ""), ""))
    return "\n\n".join(p for p in parts if p)


async def starter_note(text: str) -> tuple[str, str]:
    """(step text, notes) for a coding message about a Minecraft mod; ("", "") otherwise."""
    loader = minecraft(text)
    if not loader:
        return "", ""
    named = named_mc(text)
    s = await starter(loader, version=named)
    said = (f"The user's Minecraft version is {named}: it is real (newer than your memory), so target it and never "
            "ask whether they meant an older one." if named else "")
    if not s:
        return ("Couldn't read the official starter (offline?), so the AI works from memory",
                "\n\n".join(p for p in (said, LAYOUT[loader]) if p))
    said += (" The STARTER TEMPLATE below is Burrow's own reference copy, read from NeoForge/Fabric, NOT the user's "
             "project: never call it theirs, and never ask the user about its versions.")
    note = note_from(s)
    if named and s.get("minecraft") and s["minecraft"] != named:
        said += (f" The closest official starter found is for Minecraft {s['minecraft']}; follow its patterns, but "
                 f"write everything for {named}. Don't mention the difference unless an API really changed.")
    return f"Read the official {s.get('label', loader)} starter", "\n\n".join(p for p in (said, note) if p)


# ---------------------------------------------------------------- 3. self-check

_FENCE = re.compile(r"(?ms)^[ \t]*```([\w+#.-]*)[^\n]*\n(.*?)^[ \t]*```")
_PATHLIKE = re.compile(r"[\w./<>{}-]*[\w}>]\.(java|json|toml|gradle|properties|kt|py|js|ts|mcmeta|ogg|png)\b")


_ART = re.compile(r"<artifact\b([^>]*)>(.*?)(?:</artifact\s*>|$)", re.I | re.S)


def code_blocks(text: str) -> list[dict[str, Any]]:
    """Fenced code blocks with their language and the file name written just above them (if any), and (v0.45.1) the
    pages and code inside <artifact> tags."""
    out = []
    for m in _ART.finditer(text or ""):
        attrs = m.group(1)
        kind = (re.search(r'type\s*=\s*["\']?([\w-]+)', attrs) or [None, ""])[1].lower()
        lang = (re.search(r'language\s*=\s*["\']?([\w+#-]+)', attrs) or [None, ""])[1].lower()
        body = re.sub(r"^\s*```[\w-]*\n|\n```\s*$", "", m.group(2))
        if kind in ("html", "svg", "code"):
            out.append({"lang": lang or kind, "body": body, "name": "", "start": m.start(), "artifact": True})
    text = _ART.sub("", text or "")
    for m in _FENCE.finditer(text or ""):
        lang, body = m.group(1).lower(), m.group(2)
        before = (text[:m.start()].rstrip().split("\n") or [""])[-3:]
        name = ""
        for line in reversed(before):
            hits = _PATHLIKE.findall(line) and [x.group(0) for x in _PATHLIKE.finditer(line)]
            if hits:
                name = hits[-1]
                break
        first = body.split("\n", 1)[0]
        c = re.match(r"\s*(?://|#)\s*(\S+\.\w+)\s*$", first)
        if c and not name:
            name = c.group(1)
        out.append({"lang": lang, "body": body, "name": name, "start": m.start()})
    return out


def has_code(text: str, min_lines: int = 6) -> bool:
    return sum(b["body"].count("\n") for b in code_blocks(text)) >= min_lines


_WORD = re.compile(r"[A-Za-z][A-Za-z0-9]{4,}")


def _typos(text: str) -> list[str]:
    """Names that appear once or twice and are one or two letters away from a name used many times: glowcat next to
    glowcap, GowlcapMod next to GlowcapMod."""
    # other people's names (imports from net.minecraft, java., org.) are not the answer's own: leave them out
    own = re.sub(r"(?m)^\s*import\s+(?:static\s+)?(net|java|javax|org|com\.mojang|io|kotlin)\.[\w.*]+\s*;", "", text)
    # v0.91.3 (Ben's chat check: a party checklist page flagged "Balloon" next to "balloons"): the words people read
    # on a page (text between HTML tags) are prose, not names in the code
    if re.search(r"<(html|body|div|p|li|span|h\d)\b", own, re.I):
        own = re.sub(r">[^<>]*<", "><", own)
    words = _WORD.findall(own)
    counts: dict[str, int] = {}
    for w in words:
        counts[w] = counts.get(w, 0) + 1
    common = [w for w, n in counts.items() if n >= 3 and len(w) >= 6]
    out = []
    for w, n in counts.items():
        if n > 2 or len(w) < 6:
            continue
        for c in common:
            if c == w or abs(len(c) - len(w)) > 1 or c.lower() == w.lower():
                continue
            cl, wl = c.lower(), w.lower()
            if cl.rstrip("s") == wl.rstrip("s") or cl + "s" == wl or wl + "s" == cl or cl + "es" == wl or wl + "es" == cl:
                continue
            if c[0].lower() != w[0].lower():
                continue
            if SequenceMatcher(None, c.lower(), w.lower()).ratio() >= 0.8 and _edits(c.lower(), w.lower()) <= 2:
                out.append(f"“{w}” looks like a misspelling of “{c}” (used {counts[c]} times)")
                break
    return out


def _edits(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


_OLD_MC = [  # (pattern, problem) for Minecraft code that uses removed APIs
    (r"\.group\(\s*ItemGroup", "Item.Settings().group(...) was removed in Minecraft 1.19.3 (items go into creative tabs with an event)"),
    (r"new SoundEvent\(", "new SoundEvent(...) no longer works (SoundEvent.of / createVariableRangeEvent since 1.19.3)"),
    (r"public int getLuminance\(", "blocks no longer override getLuminance: set the light level in the block's settings/properties"),
    (r"\bItemGroup\.(DECORATION|MISC|BUILDING_BLOCKS|REDSTONE|FOOD|TOOLS|COMBAT|BREWING|MATERIALS)\b",
     "ItemGroup.DECORATION and friends were removed in 1.19.3"),
]
_YARN = re.compile(r"\bimport net\.minecraft\.(block\.Block|item\.Item|util\.Identifier|registry\.Registr\w+|"
                   r"util\.math\.BlockPos|world\.World|item\.ItemGroup|sound\.SoundEvent)\s*;")


_JAVA_LANG = set("""String Math StrictMath Integer Long Double Float Boolean Character Byte Short Number System Object
Thread Runtime StringBuilder StringBuffer Class Enum Record Override Deprecated SuppressWarnings FunctionalInterface
SafeVarargs Exception RuntimeException IllegalArgumentException IllegalStateException Throwable Error Iterable
Comparable Void CharSequence Process ProcessBuilder ThreadLocal Runnable AutoCloseable Cloneable InterruptedException
NullPointerException UnsupportedOperationException IndexOutOfBoundsException ArrayIndexOutOfBoundsException
ClassCastException NumberFormatException ArithmeticException SecurityException Module Package""".split())


def _unknown_classes(java: list[dict[str, Any]]) -> list[str]:
    """v0.52.0: `ModBlocks.GLOWCAP` in a file where ModBlocks is never imported, and no file in the answer declares
    it: the build fails with "cannot find symbol". Says where the member really is when another class has it.
    Only for answers with several Java files (a whole project): one file on its own may lean on the user's others."""
    if len(java) < 2:
        return []
    declared: dict[str, str] = {}  # simple class name -> its package
    members: dict[str, list[str]] = {}  # FIELD/method name -> classes that declare it
    for b in java:
        pkg = (re.search(r"(?m)^\s*package\s+([\w.]+)\s*;", b["body"]) or [None, ""])[1]
        for c in re.findall(r"\b(?:class|interface|record|enum)\s+([A-Z]\w*)", b["body"]):
            declared.setdefault(c, pkg)
        owner = (re.search(r"\b(?:class|interface|record|enum)\s+([A-Z]\w*)", b["body"]) or [None, ""])[1]
        for f in re.findall(r"\bstatic\s+(?:final\s+)?[\w<>,.? \[\]]+?\s+([A-Z_][A-Z0-9_]*)\s*=", b["body"]):
            members.setdefault(f, []).append(owner)
    out: list[str] = []
    for b in java:
        body = re.sub(r"//[^\n]*|/\*.*?\*/|\"(?:\\.|[^\"\\\n])*\"", " ", b["body"], flags=re.S)
        if re.search(r"(?m)^\s*import\s+[\w.]+\.\*\s*;", body):
            continue  # a wildcard import could bring in anything
        pkg = (re.search(r"(?m)^\s*package\s+([\w.]+)\s*;", body) or [None, ""])[1]
        imported = set(re.findall(r"(?m)^\s*import\s+(?:static\s+)?[\w.]*?\.([A-Z]\w*)(?:\.\w+)?\s*;", body))
        local = set(re.findall(r"\b(?:class|interface|record|enum)\s+([A-Z]\w*)", body))
        local |= set(re.findall(r"<\s*([A-Z])\s*(?:extends\b[^>]*)?>", body))  # type parameters
        code = re.sub(r"(?m)^\s*(?:package|import)\b[^;]*;", "", body)
        extends = bool(re.search(r"\b(extends|implements)\b", code))
        for m in re.finditer(r"(?<![\w.@])([A-Z][A-Za-z0-9]+)\s*\.\s*([A-Za-z_]\w*)", code):
            cls, member = m.group(1), m.group(2)
            if not re.search(r"[a-z]", cls) or re.search(r"\b" + cls + r"\s*[=;,)]", code):
                continue  # CONSTANTS and local variables
            if extends and len(re.findall(r"[A-Z]", cls)) < 2:
                continue  # Properties, Settings…: a nested class the file may get from the class it extends
            if cls in imported or cls in local or cls in _JAVA_LANG or (cls in declared and declared[cls] == pkg):
                continue
            if cls in declared:
                where = f"{cls} is in package {declared[cls] or '(none)'}: import it"
            elif member in members and members[member]:
                where = f"no class {cls} exists in the answer; {member} is declared in {members[member][0]}"
            else:
                where = f"{cls} is never imported and no file in the answer declares it"
            out.append(f"{b['name'] or 'a Java file'} uses `{cls}.{member}`, but {where} (cannot find symbol)")
            break  # one per file is enough to point the reviewer at it
    return out


def lint(text: str, starter_info: dict[str, Any] | None = None) -> list[str]:
    """Problems a quick read can prove, without any AI. Each is one plain sentence for the reviewing model."""
    blocks = code_blocks(text)
    if not blocks:
        return []
    probs: list[str] = []
    java = [b for b in blocks if b["lang"] in ("java", "") and re.search(r"\b(class|interface|record|enum)\s+\w+", b["body"])]
    declared: dict[str, str] = {}  # full name -> block
    packages = set()
    for b in java:
        pm = re.search(r"(?m)^\s*package\s+([\w.]+)\s*;", b["body"])
        cm = re.search(r"\bpublic\s+(?:final\s+|abstract\s+)*(?:class|interface|record|enum)\s+(\w+)", b["body"])
        pkg = pm.group(1) if pm else ""
        if pkg:
            packages.add(pkg)
        if cm:
            declared[(pkg + "." if pkg else "") + cm.group(1)] = b["name"]
            fname = b["name"].rsplit("/", 1)[-1]
            if fname.endswith(".java") and fname[:-5] != cm.group(1):
                probs.append(f"the file {fname} declares class {cm.group(1)}; a Java file's name must match its public class")
        if pkg and "/" in b["name"] and b["name"].endswith(".java"):
            folder = b["name"].rsplit("/", 1)[0].replace("/", ".")
            if not folder.endswith(pkg) and pkg.replace(".", "/") not in b["name"]:
                probs.append(f"{b['name']} says `package {pkg};` but sits in a different folder")
    roots = {".".join(p.split(".")[:2]) for p in packages}
    for b in java:
        for imp in re.findall(r"(?m)^\s*import\s+(?:static\s+)?([\w.]+)\s*;", b["body"]):
            if ".".join(imp.split(".")[:2]) not in roots:
                continue
            pkg_of = imp.rsplit(".", 1)[0]
            if imp not in declared and pkg_of not in packages and imp.rstrip(".*") not in packages:
                probs.append(f"`import {imp};` points at a package that no file in the answer declares "
                             f"(declared: {', '.join(sorted(packages)) or 'none'})")
    for b in blocks:
        if b["lang"] == "json" or b["name"].endswith(".json"):
            body = b["body"].strip()
            if not body or "..." in body or "…" in body:
                continue
            try:
                data = json.loads(body)
            except ValueError as e:
                probs.append(f"{b['name'] or 'a JSON block'} is not valid JSON ({str(e)[:80]})")
                continue
            if b["name"].endswith("fabric.mod.json") or (isinstance(data, dict) and "schemaVersion" in data):
                for group in (data.get("entrypoints") or {}).values():
                    for ep in group if isinstance(group, list) else []:
                        ep = ep if isinstance(ep, str) else (ep or {}).get("value", "")
                        if java and ep and ep.split("::")[0] not in declared:
                            probs.append(f"fabric.mod.json names the entrypoint {ep}, but no class with that full name "
                                         f"is in the answer (declared: {', '.join(sorted(declared)) or 'none'})")
                want_java = _java_for(starter_info)
                dep = str((data.get("depends") or {}).get("java", ""))
                m = re.search(r"(\d+)", dep)
                if want_java and m and int(m.group(1)) < want_java:
                    probs.append(f"fabric.mod.json asks for Java {m.group(1)}, but this Minecraft version needs Java {want_java}")
    whole = text
    fabric = bool(re.search(r"fabric\.mod\.json|\bfabric\b", whole, re.I))
    if fabric and re.search(r"META-INF/(neoforge\.)?mods\.toml|\bmods\.toml\b", whole) and not re.search(r"neoforge", whole, re.I):
        probs.append("it is a Fabric mod but lists META-INF/mods.toml, which is a Forge/NeoForge file (Fabric uses only fabric.mod.json)")
    for b in java:
        for pat, why in _OLD_MC:
            if re.search(pat, b["body"]):
                probs.append(why)
        if starter_info and starter_info.get("mojang_names") and _YARN.search(b["body"]):
            probs.append("the Java code imports old Yarn names (net.minecraft.block.Block, net.minecraft.util.Identifier, "
                         "net.minecraft.registry…); this version uses Mojang names (see STARTER TEMPLATE)")
        for name in re.findall(r"static\s+final\s+(?:Item|Block)\s+(\w+)\s*=\s*new\s", b["body"]):
            if not re.search(r"register\([^;]*\b" + name + r"\b", whole, re.S):
                probs.append(f"{name} is created but never registered, so it won't exist in the game")
    paths = set(m.group(0) for m in _PATHLIKE.finditer(whole))
    for p in sorted(paths):
        if re.search(r"assets/[\w-]+/(block|item)/[\w-]+\.json", p):
            probs.append(f"{p}: models go in assets/<modid>/models/block or models/item, not straight under assets/<modid>/")
        if re.search(r"assets/[\w-]+/sounds?/[\w-]+\.json", p):
            probs.append(f"{p}: sounds are listed in ONE assets/<modid>/sounds.json file")
        if re.search(r"/loottable/|/loot_tables/", p):
            probs.append(f"{p}: since Minecraft 1.21 the folder is data/<modid>/loot_table/blocks/")
        if re.search(r"/tags/blocks/", p):
            probs.append(f"{p}: since Minecraft 1.21 the folder is tags/block/ (singular)")
    for b in java:  # v0.52.0: a stray or missing } breaks the whole file
        if '"""' not in b["body"]:
            why = js_balance(b["body"], adjacent=False)  # (Java has `String name` inside ( ))
            if why:
                probs.append(f"{b['name'] or 'a Java file'}: " + why.replace(" of the script", "").replace(
                    "the script is cut off", "the file is cut off"))
    probs += _unknown_classes(java)
    for b in blocks:  # v0.45.1: pages and scripts
        if b["lang"] in ("html", "javascript", "js", "svg") or b.get("artifact"):
            probs += js_problems(b["body"], b["lang"])
    probs = _typos(whole) + probs  # misspelt names first: they are the surest to break the build
    return list(dict.fromkeys(probs))[:20]


_CDN = re.compile(r"https?://(?:unpkg\.com|cdn\.jsdelivr\.net|cdnjs\.cloudflare\.com|cdn\.skypack\.dev|esm\.sh|"
                  r"code\.jquery\.com|cdn\.tailwindcss\.com|fonts\.googleapis\.com)/[^\s\"')]*", re.I)


def _scripts(body: str, lang: str) -> list[tuple[str, int]]:
    """(JavaScript, line where it starts) for each inline script of a page, or the whole block for plain JS."""
    if lang in ("javascript", "js", "typescript", "ts"):
        return [(body, 1)]
    out = []
    for m in re.finditer(r"<script\b([^>]*)>(.*?)</script\s*>", body, re.I | re.S):
        if re.search(r"type\s*=\s*[\"']?(importmap|application/json|text/template|x-shader)", m.group(1), re.I):
            continue
        out.append((m.group(2), body[:m.start(2)].count("\n") + 1))
    return out


_JS_KEYWORDS = set("""break case catch class const continue debugger default delete do else export extends finally for
function if import in instanceof let new return super switch this throw try typeof var void while with yield async
await of static get set true false null undefined from as""".split())


def js_balance(code: str, adjacent: bool = True) -> str:
    """The first bracket that doesn't match in some JavaScript, as one sentence, or "". Strings, template text,
    comments and regex literals are skipped, so only real code counts. Catches `Math.PI * 2),` style slips that
    turn a whole page black."""
    pairs = {")": "(", "]": "[", "}": "{"}
    stack: list[tuple[str, int]] = []
    i, n, line = 0, len(code), 1
    prev = ""  # last significant character, to tell a regex from a division
    prev_value, prev_word = False, ""  # v0.52.0: did a whole value just end (a string, a name, a number, a ) ] })
    tmpl: list[int] = []  # stack depths where a template literal's ${ } started
    while i < n:
        c = code[i]
        if c == "\n":
            line += 1
        if c in " \t\r\n":
            i += 1
            continue
        if code.startswith("//", i):
            j = code.find("\n", i)
            i = n if j < 0 else j
            continue
        if code.startswith("/*", i):
            j = code.find("*/", i + 2)
            line += code[i:(n if j < 0 else j)].count("\n")
            i = n if j < 0 else j + 2
            continue
        if adjacent and c in "'\"" and stack and stack[-1][0] in "([" and prev_value:  # v0.52.0: "a" "b" with no comma
            return (f"a missing comma (or a value without quotes) before line {line} of the script: two values "
                    "follow each other inside ( ) or [ ]")
        if c.isalnum() or c in "_$":  # v0.52.0: a whole word or number at once
            j = i
            while j < n and (code[j].isalnum() or code[j] in "_$" or (code[j] == "." and code[j - 1].isdigit())):
                j += 1
            word = code[i:j]
            kw = word in _JS_KEYWORDS
            if (adjacent and not kw and stack and stack[-1][0] in "([" and prev_value
                    and not (prev_word in _JS_KEYWORDS)):
                return (f"`{word[:40]}` on line {line} of the script follows another value with no comma or "
                        "operator between them (a missing comma, or text that should be in quotes)")
            prev_value = not kw or word in ("this", "true", "false", "null", "undefined", "super")
            prev_word = word
            prev = "a" if prev_value else ";"
            i = j
            continue
        if c in "'\"" or c == "`" or (c == "/" and (not prev or prev in "(,=:[!&|?{};+-*%<>~^")):
            quote = c
            i += 1
            in_class = False
            while i < n:
                d = code[i]
                if d == "\\":
                    i += 2
                    continue
                if d == "\n":
                    line += 1
                    if quote in "'\"/":
                        break  # an unclosed string: stop here, don't guess further
                if quote == "/" and d == "[":
                    in_class = True
                elif quote == "/" and d == "]":
                    in_class = False
                elif quote == "`" and code.startswith("${", i):
                    tmpl.append(len(stack))
                    stack.append(("{", line))
                    i += 2
                    break
                elif d == quote and not in_class:
                    break
                i += 1
            i += 1
            if quote == "/":  # a regex's flags (/x/gi) belong to it
                while i < n and code[i].isalpha():
                    i += 1
            prev = "a"
            prev_value, prev_word = quote != "`", ""
            if quote == "`" and code[i - 2:i] == "${":
                prev = "{"
                prev_value = False
            continue
        prev_value = c in ")]}"
        prev_word = ""
        if c in "([{":
            stack.append((c, line))
        elif c in ")]}":
            if not stack or stack[-1][0] != pairs[c]:
                return f"an extra or wrong `{c}` on line {line} of the script (it doesn't close anything)"
            stack.pop()
            if c == "}" and tmpl and tmpl[-1] == len(stack):
                tmpl.pop()  # back inside the template text: skip to its closing backtick or next ${
                while i + 1 < n:
                    i += 1
                    if code[i] == "\\":
                        i += 1
                        continue
                    if code[i] == "\n":
                        line += 1
                    if code[i] == "`":
                        break
                    if code.startswith("${", i):
                        tmpl.append(len(stack))
                        stack.append(("{", line))
                        i += 1
                        break
        prev = c
        i += 1
    if stack:
        c, at = stack[-1]
        return f"a `{c}` opened on line {at} of the script is never closed (the script is cut off or a bracket is missing)"
    return ""


def js_problems(body: str, lang: str) -> list[str]:
    out = []
    for code, start in _scripts(body, lang):
        why = js_balance(code)
        if why:
            out.append("JavaScript syntax error, the page would stay blank: " + why.replace(
                "on line ", "on page line ").replace(" of the script", "") if lang not in ("javascript", "js") else
                "JavaScript syntax error: " + why)
            if lang not in ("javascript", "js") and start > 1:
                out[-1] = re.sub(r"page line (\d+)", lambda m: f"page line {int(m.group(1)) + start - 1}", out[-1])
    if lang in ("html", "svg"):
        for url in sorted(set(_CDN.findall(body)))[:3]:
            if "three" in url:
                continue  # Burrow serves Three.js itself (the preview swaps these links for its own copy)
            out.append(f"the page loads {url} from the internet, but previews have no internet: put that code in "
                       "the page itself or do without it")
        if re.search(r"<html\b", body, re.I) and not re.search(r"</html\s*>", body, re.I):
            out.append("the page is cut off before </html>: finish it")
    return out


def _java_for(s: dict[str, Any] | None) -> int:
    if not s:
        return 0
    m = re.search(r'"java"\s*:\s*">=\s*(\d+)"', (s.get("files") or {}).get("src/main/resources/fabric.mod.json", ""))
    return int(m.group(1)) if m else 0


REVIEW = """You are a strict code reviewer. An answer is about to be shown to the user. Check its code for:
- names that don't match: package names, class names, file names, mod ids, ids in JSON vs ids in code, misspellings
- files in the wrong folder, or files from the wrong ecosystem (Forge files in a Fabric mod and the other way round)
- APIs older than the version the answer targets (compare with the STARTER TEMPLATE notes when given)
- things created but never registered or used; imports of classes that don't exist; JSON that isn't valid
- anything else that would stop it compiling or loading
Fix only real mistakes. Keep everything that is right, and keep the answer's wording.

Reply with your fixes as find-and-replace edits in exactly this format (as many as needed):
<<<<<<< FIND
exact text copied from the answer
=======
the corrected text
>>>>>>> END
After the edits, write one last line: SUMMARY: <one short sentence about what you fixed>
If nothing needs fixing, reply with exactly: NO_CHANGES"""

_EDIT = re.compile(r"<{5,}\s*FIND[^\n]*\n(.*?)\n={5,}[^\n]*\n(.*?)\n?>{5,}\s*END", re.S)


def apply_edits(text: str, reply: str) -> tuple[str, int]:
    """Apply the reviewer's FIND / replace edits. A FIND that isn't in the answer is skipped (never guessed)."""
    n = 0
    for find, new in _EDIT.findall(reply or ""):
        if not find.strip() or find == new:
            continue
        if find in text:
            text = text.replace(find, new, 1)
            n += 1
            continue
        # same text with different spaces or tabs (models often re-indent)
        pat = r"[ \t]*".join(re.escape(part) for part in re.split(r"[ \t]+", find.strip()))
        m = re.search(pat, text)
        if m:
            text = text[:m.start()] + new.strip("\n") + text[m.end():]
            n += 1
    return text, n


def summary_of(reply: str) -> str:
    m = re.search(r"(?mi)^\s*SUMMARY:\s*(.+)$", reply or "")
    return m.group(1).strip()[:300] if m else ""


Stream = Callable[[list[dict[str, Any]], dict[str, Any]], AsyncIterator[dict[str, Any]]]


async def review(answer: str, problems: list[str], notes: str, stream: Stream,
                 gen: dict[str, Any]) -> tuple[str, int, str]:
    """The model re-reads its own answer. Returns (fixed answer, number of fixes, one-line summary)."""
    user = ""
    if notes:
        user += notes[:9000] + "\n\n"
    if problems:
        user += "An automatic checker found these problems (fix each one):\n" + "\n".join(f"- {p}" for p in problems) + "\n\n"
    user += "THE ANSWER TO CHECK:\n" + answer
    params = {k: gen[k] for k in ("top_k",) if gen.get(k) is not None}
    params.update(temperature=0.2, top_p=0.9, min_p=0.0, max_tokens=min(4000, max(1200, len(answer) // 3)),
                  think=bool(gen.get("think")) and len(answer) < 6000)
    out: list[str] = []
    agen = stream([{"role": "system", "content": REVIEW}, {"role": "user", "content": user}], params)
    try:
        async for ev in agen:
            if ev.get("type") == "content":
                out.append(ev["text"])
    finally:
        await agen.aclose()
    reply = "".join(out)
    if "NO_CHANGES" in reply and "FIND" not in reply:
        return answer, 0, ""
    fixed, n = apply_edits(answer, reply)
    return fixed, n, summary_of(reply)


# ---------------------------------------------------------------- 4. build and fix (used by coder.py)

_SAFE = re.compile(
    r"^(JAVA_HOME=/opt/jdk21 )?\./gradlew (build|compileJava|test|check|assemble|runDatagen)( --?[\w=-]+)*$|"
    r"^(gradle|mvn) (build|compile|test|package)( --?[\w=-]+)*$|"
    r"^npm (run (build|test|lint|typecheck)|test)$|^npx tsc( --noEmit)?$|^tsc( --noEmit)?$|"
    r"^python3? -m (py_compile|compileall|pytest)( [\w./-]+)*$|^pytest( [\w./-]+)*$|"
    r"^cargo (build|check|test)( --?[\w=-]+)*$|^go (build|vet|test) [\w./-]+$")
_BUILD = re.compile(r"gradlew? [\w: -]*\b(build|compileJava|assemble|check|test)\b|\bmvn\b.*\b(compile|package|test)\b|"
                    r"npm (run )?(build|test)|\btsc\b|py_compile|compileall|\bpytest\b|cargo (build|check|test)|"
                    r"go (build|test)|\bjavac\b|\bmake\b")


def is_build(command: str) -> bool:
    """Does this command build or test the project (so a pass means "it compiles")?"""
    return bool(_BUILD.search(command or ""))


def safe_build(command: str) -> bool:
    """A plain build or test command with nothing else chained on, safe to run without asking (offline, locked
    sandbox). Anything with ; && | > $ or backticks still asks."""
    c = (command or "").strip()
    return bool(_SAFE.match(c)) and not re.search(r"[;&|<>`$]", c.replace("JAVA_HOME=/opt/jdk21 ", ""))


_JAVA_ERR = re.compile(r"(?m)^(?:.*/)?([\w/.-]+\.(?:java|kt)):(\d+): error: (.+)$")
_TS_ERR = re.compile(r"(?m)^([\w/.-]+\.tsx?)\((\d+),\d+\): error (TS\d+: .+)$")
_PY_ERR = re.compile(r'(?m)^\s*File "([^"]+)", line (\d+).*\n(?:.*\n)*?(\w+(?:Error|Exception): .+)$')


def error_digest(output: str, limit: int = 12) -> str:
    """The build's real errors, one per line, so a small model fixes the cause instead of reading 300 lines."""
    errs: list[str] = []
    for m in _JAVA_ERR.finditer(output or ""):
        errs.append(f"{m.group(1)} line {m.group(2)}: {m.group(3).strip()}")
    for m in _TS_ERR.finditer(output or ""):
        errs.append(f"{m.group(1)} line {m.group(2)}: {m.group(3).strip()}")
    if not errs:
        for m in _PY_ERR.finditer(output or ""):
            errs.append(f"{m.group(1)} line {m.group(2)}: {m.group(3).strip()}")
    wrong = re.search(r"\* What went wrong:\n(.+?)(?:\n\* Try:|\n\n)", output or "", re.S)
    if wrong:
        errs.append("Gradle: " + " ".join(wrong.group(1).split())[:400])
    errs = list(dict.fromkeys(errs))
    if not errs:
        return ""
    more = f"\n(and {len(errs) - limit} more)" if len(errs) > limit else ""
    return "MAIN ERRORS (fix these first, top to bottom):\n" + "\n".join(f"- {e}" for e in errs[:limit]) + more


BUILD_FIRST = ("You changed files after the last successful build, so it isn't checked yet. Run the build now "
               "(for a Gradle project: ./gradlew build --console=plain, add --offline after the first build), read "
               "the errors, fix them, and only call finish once the build passes. If the build truly can't run here, "
               "say why in finish.")


# ---------------------------------------------------------------- long answers (v0.45.1)

def open_block(text: str) -> str:
    """"artifact" when the answer stops inside an <artifact> tag, "fence" inside a ``` block, else ""."""
    t = text or ""
    last_open = max((m.start() for m in re.finditer(r"<artifact\b", t, re.I)), default=-1)
    if last_open >= 0 and not re.search(r"</artifact\s*>", t[last_open:], re.I):
        return "artifact"
    if len(re.findall(r"(?m)^[ \t]*```", t)) % 2 == 1:
        return "fence"
    return ""


def continue_prompt(text: str, plain: str) -> str:
    """What to ask for when a long answer stopped. Inside a page or code block, the model gets the exact last
    lines and is told to carry on from the very next character, so the page isn't restarted or left cut off."""
    where = open_block(text)
    if not where:
        return plain
    tail = text[-500:]
    end = "then close it with </artifact>" if where == "artifact" else "then close the code block with ```"
    return ("[Your last reply stopped in the middle of " + ("a page/file inside an <artifact> tag" if where == "artifact"
            else "a code block") + ". It ends with exactly this:\n" + tail + "\n[Continue from the very next "
            "character, inside the same file: do NOT repeat those lines, do NOT start a new <artifact> tag or code "
            "block, and add no words before the code. Write the rest of the file, " + end + ", then one short sentence.]")


def join_continuation(old: str, new: str) -> str:
    """Glue a continuation onto a cut-off answer. Inside code: no added space, a repeated <artifact>/``` opener
    dropped, and lines the model wrote again (the overlap) taken out."""
    if not new:
        return old
    where = open_block(old)
    if not where:
        joiner = "" if (not old or old[-1].isspace() or new[0].isspace() or new[0] in ".,;:!?'\")") else " "
        return old + joiner + new
    n = new.lstrip("\n") if old.endswith("\n") else new
    n = re.sub(r"^\s*<artifact\b[^>]*>\s*\n?", "", n, flags=re.I)
    n = re.sub(r"^\s*```[\w-]*[ \t]*\n", "", n)
    # the model often repeats the last line or two: find the longest start of `n` that the old text already ends with
    best = 0
    for k in range(min(len(n), 800), 7, -1):
        if old.endswith(n[:k]):
            best = k
            break
    if not best:  # or it repeats the whole last (partial) line
        last = old.rsplit("\n", 1)[-1]
        if last.strip() and n.lstrip().startswith(last.strip()) and len(last.strip()) >= 6:
            n = n.lstrip()[len(last.strip()):]
    return old + n[best:]
