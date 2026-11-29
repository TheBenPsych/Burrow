"""The app draws its own icons instead of showing emoji (frontend/src/components/glyphs.tsx).

Characters, projects and recommended setups still save an emoji, so these checks make sure every emoji Burrow
itself hands out (or asks the AI to pick from) has a drawing, and that the AI's list matches the picker."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GLYPHS = (ROOT / "frontend" / "src" / "components" / "glyphs.tsx").read_text(encoding="utf-8")


def _list(name: str) -> list[str]:
    m = re.search(rf"export const {name} = \[(.*?)\];", GLYPHS, re.S)
    assert m, name
    return re.findall(r'"([^"]+)"', m.group(1))


def _mapped() -> set[str]:
    block = GLYPHS.split("const EMOJI: Record<string, GlyphName> = {")[1].split("};")[0]
    return {k.replace("️", "") for k in re.findall(r'"([^"]+)":', block)}


def _names() -> set[str]:
    block = GLYPHS.split("const G = {")[1].split("} satisfies")[0]
    return set(re.findall(r"^\s*(\w+):", block, re.M))


def _has_drawing(e: str) -> bool:
    return e.replace("️", "") in _mapped()


def test_every_picker_icon_has_a_drawing():
    for e in _list("CHARACTER_ICONS") + _list("PROJECT_ICONS"):
        assert _has_drawing(e), e


def test_ai_avatar_list_matches_the_picker():
    from burrow import cards
    assert cards.AVATARS == _list("CHARACTER_ICONS")
    assert all(a in cards.MAKER_SYSTEM for a in cards.AVATARS)


def test_built_in_defaults_have_drawings():
    # The default characters / project icon in db.py, and the fallback avatar for imported cards.
    for f in ("db.py", "cards.py", "main.py"):
        src = (ROOT / "backend" / "burrow" / f).read_text(encoding="utf-8")
        for e in re.findall(r"""(?:"avatar": |avatar: str = |DEFAULT |or )['"]([^'"\w{}\s,.]+)['"]""", src):
            assert _has_drawing(e), (f, e)


def test_recommended_setup_icons_have_drawings():
    data = json.loads((ROOT / "backend" / "burrow" / "recommendations.json").read_text(encoding="utf-8"))
    icons = [p["icon"] for p in data["projects"]]
    assert icons
    for e in icons:
        assert _has_drawing(e), e


def test_emoji_map_points_at_real_drawings():
    names = _names()
    block = GLYPHS.split("const EMOJI: Record<string, GlyphName> = {")[1].split("};")[0]
    for target in re.findall(r':\s*"(\w+)"', block):
        assert target in names, target
