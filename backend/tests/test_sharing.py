"""v0.54.0: one Burrow for every Windows account (shared app, engines and models; private chats and settings)."""
import asyncio
import json
import os
import sys
import time
from pathlib import Path

import pytest


@pytest.fixture
def homes(tmp_path, monkeypatch):
    from burrow import host
    mine, shared = tmp_path / "mine", tmp_path / "shared"
    monkeypatch.setenv("BURROW_HOME", str(mine))
    monkeypatch.setenv("BURROW_SHARED_HOME", str(shared))
    host.forget_shared()
    yield mine, shared
    host.forget_shared()


def _engine(folder: Path, sub: str, name: str, text: str = "x") -> None:
    from burrow import host
    f = folder / sub / host.exe(name)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text)


def _wait_gone(p: Path) -> None:
    end = time.time() + 10
    while p.exists() and time.time() < end:
        time.sleep(0.05)
    assert not p.exists()


def test_shared_home_and_where_engines_live(homes, monkeypatch):
    from burrow import host
    mine, shared = homes
    assert host.shared_home() == shared and shared.is_dir()
    assert host.engines_dir() == shared / "engines"
    _engine(mine / "engines", "llama", "llama-server")  # this account's engines didn't move (yet): keep using them
    assert host.engines_dir() == mine / "engines"
    _engine(shared / "engines", "llama", "llama-server")
    assert host.engines_dir() == shared / "engines"
    monkeypatch.setenv("BURROW_SHARED_HOME", "")
    host.forget_shared()
    assert host.shared_home() is None and host.engines_dir() == mine / "engines"


def test_installer_note_names_the_shared_folder(tmp_path):
    from burrow import host
    assert host.shared_note(tmp_path) is None
    (tmp_path / host.INSTALL_NOTE).write_text("[install]\nshared=C:\\ProgramData\\Burrow\n")
    assert str(host.shared_note(tmp_path)).endswith("Burrow")


def test_default_models_folder_is_shared_unless_picked(homes, monkeypatch):
    from burrow import host
    mine, shared = homes
    monkeypatch.setattr(host, "DESKTOP", True)
    monkeypatch.delenv("BURROW_MODELS_DIR", raising=False)
    assert host.default_dir("BURROW_MODELS_DIR", "models", "/models", "models") == str(shared / "models")
    assert host.default_dir("BURROW_DATA_DIR_X", "data", "/data", "data") == str(mine / "data")  # chats stay private
    host.save_folders({"models": str(mine / "my-models")})
    assert host.default_dir("BURROW_MODELS_DIR", "models", "/models", "models") == str(mine / "my-models")


def test_engines_move_in_or_are_tidied_as_duplicates(tmp_path):
    from burrow import sharing
    a, b, shared = tmp_path / "a", tmp_path / "b", tmp_path / "shared"
    _engine(a, "llama", "llama-server", "a")
    _engine(a, "comfy-portable", "python_embeded/python")
    (a / ".downloads").mkdir()
    got = sharing.merge_engines(a, shared)
    assert sorted(got["moved"]) == ["comfy-portable", "llama"]
    assert (shared / "llama").is_dir() and not (a / "llama").exists()
    # the second account already downloaded its own: the shared one wins, the copy goes (after Burrow opens)
    _engine(b, "llama", "llama-server", "b")
    got = sharing.merge_engines(b, shared)
    assert got["duplicates"] == ["llama"]
    _wait_gone(b / "llama")
    assert sharing.engine_ready(shared / "llama")


def test_models_merge_without_overwriting(tmp_path):
    from burrow import sharing
    mine, shared = tmp_path / "mine", tmp_path / "shared"
    for root, name, data in ((mine, "llm/a.gguf", "1234"), (mine, "llm/same.gguf", "abc"), (shared, "llm/same.gguf", "xyz"),
                             (mine, "llm/diff.gguf", "long one"), (shared, "llm/diff.gguf", "short"),
                             (mine, "image/loras/l.safetensors", "l"), (mine, "llm/b.gguf.part", "half")):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(data)
    (mine / ".burrow-models.json").write_text(json.dumps({"m1": {"id": "m1"}}))
    (shared / ".burrow-models.json").write_text(json.dumps({"m2": {"id": "m2"}}))
    got = sharing.merge_models(mine, shared)
    assert (shared / "llm/a.gguf").read_text() == "1234" and (shared / "image/loras/l.safetensors").exists()
    assert not (mine / "llm/same.gguf").exists() and (shared / "llm/same.gguf").read_text() == "xyz"
    assert (mine / "llm/diff.gguf").read_text() == "long one" and (shared / "llm/diff.gguf").read_text() == "short"
    assert (mine / "llm/b.gguf.part").exists() and not (shared / "llm/b.gguf.part").exists()
    assert got["moved"] == 2 and got["duplicates"] == 1 and got["left"] == 2
    assert set(json.loads((shared / ".burrow-models.json").read_text())) == {"m1", "m2"}


def test_prepare_moves_in_and_never_touches_chats(homes, monkeypatch):
    from burrow import sharing
    mine, shared = homes
    _engine(mine / "engines", "llama", "llama-server")
    (mine / "models" / "llm").mkdir(parents=True)
    (mine / "models" / "llm" / "x.gguf").write_text("m")
    (mine / "data").mkdir()
    (mine / "data" / "burrow.db").write_text("chats")
    removed = []
    monkeypatch.setattr(sharing, "remove_personal_copy", lambda: removed.append(1) or "C:/old")
    got = sharing.prepare()
    assert got["engines"]["moved"] == ["llama"] and got["models"]["moved"] == 1 and removed
    assert (mine / "data" / "burrow.db").read_text() == "chats"
    assert (shared / "models" / "llm" / "x.gguf").exists()
    assert json.loads((mine / "sharing.json").read_text())["old_copy"] == "C:/old"
    assert not (shared / ".moving-in").exists()
    sharing.leave()


def test_prepare_leaves_a_picked_models_folder_alone(homes, monkeypatch):
    from burrow import host, sharing
    mine, shared = homes
    picked = mine / "picked"
    (picked / "llm").mkdir(parents=True)
    (picked / "llm" / "y.gguf").write_text("m")
    host.save_folders({"models": str(picked)})
    monkeypatch.setattr(sharing, "remove_personal_copy", lambda: "")
    got = sharing.prepare()
    assert "models" not in got and (picked / "llm" / "y.gguf").exists()
    sharing.leave()


def test_who_else_has_burrow_open(homes, monkeypatch):
    from burrow import sharing
    mine, shared = homes
    sharing.register()
    d = shared / "running"
    (d / "Kid.json").write_text(json.dumps({"pid": 999999, "user": "Kid"}))
    (d / "Gone.json").write_text(json.dumps({"pid": 999998, "user": "Gone"}))
    monkeypatch.setattr(sharing, "_alive", lambda pid: pid == 999999)
    assert sharing.others_open() == ["Kid"]
    assert not (d / "Gone.json").exists()  # a crashed copy's note is cleaned up
    sharing.leave()
    assert not (d / f"{sharing._me()}.json").exists()


def test_old_copy_hands_over_and_is_uninstalled(homes, tmp_path, monkeypatch):
    from burrow import host, sharing
    pf = tmp_path / "Program Files" / "Burrow"
    pf.mkdir(parents=True)
    (pf / "Burrow.exe").write_text("exe")
    (pf / host.INSTALL_NOTE).write_text("[install]\nshared=C:\\ProgramData\\Burrow\n")
    keys = {("HKEY_LOCAL_MACHINE", "InstallLocation"): str(pf) + "\\"}
    monkeypatch.setattr(sharing, "_read_key", lambda hive, name: keys.get((hive, name), ""))
    monkeypatch.setattr(host, "WINDOWS", True)
    assert sharing.shared_copy_elsewhere() is None  # this copy is the shared one (BURROW_SHARED_HOME is set)
    monkeypatch.setenv("BURROW_SHARED_HOME", "")
    host.forget_shared()
    assert sharing.shared_copy_elsewhere() == pf / "Burrow.exe"
    # the shared copy removes this account's old "for me only" program, never anything else
    old = tmp_path / "Local" / "Programs" / "Burrow"
    old.mkdir(parents=True)
    (old / "unins000.exe").write_text("u")
    keys[("HKEY_CURRENT_USER", "InstallLocation")] = str(old)
    keys[("HKEY_CURRENT_USER", "UninstallString")] = f'"{old / "unins000.exe"}"'
    ran = []
    monkeypatch.setattr(sharing.subprocess, "Popen", lambda args, **kw: ran.append(args))
    assert sharing.remove_personal_copy() == str(old)
    assert ran[0][0].endswith("unins000.exe") and "/VERYSILENT" in ran[0]
    monkeypatch.setattr(host, "install_dir", lambda: old)  # it is the copy that's running: leave it
    assert sharing.remove_personal_copy() == ""


def test_stray_personal_copy_updates_the_shared_one_and_never_opens_an_older_one(homes, tmp_path, monkeypatch):
    # v0.78.1: updates went into a second copy; the older shared one kept opening instead of the new version
    from pathlib import PureWindowsPath as P

    from burrow import config, host, selfupdate, sharing
    pf = tmp_path / "Program Files" / "Burrow"
    pf.mkdir(parents=True)
    (pf / "Burrow.exe").write_text("exe")
    (pf / host.INSTALL_NOTE).write_text("[install]\nshared=C:\\ProgramData\\Burrow\n")
    keys = {("HKEY_LOCAL_MACHINE", "InstallLocation"): str(pf), ("HKEY_LOCAL_MACHINE", "DisplayVersion"): "0.1.0"}
    monkeypatch.setattr(sharing, "_read_key", lambda hive, name: keys.get((hive, name), ""))
    monkeypatch.setattr(host, "WINDOWS", True)
    monkeypatch.setenv("BURROW_SHARED_HOME", "")
    host.forget_shared()
    assert sharing.shared_copy_elsewhere() is None  # the shared copy is older: stay in this newer one
    keys[("HKEY_LOCAL_MACHINE", "DisplayVersion")] = config.VERSION
    assert sharing.shared_copy_elsewhere() == pf / "Burrow.exe"
    s = selfupdate.installer_script(7, P("C:/u/Setup.exe"), P("C:/b/Burrow.exe"), P("C:/l/u.log"))
    assert "/ALLUSERS" in s and "-Verb RunAs" in s  # the update goes to the shared copy, not a second one
    keys.clear()
    s = selfupdate.installer_script(7, P("C:/u/Setup.exe"), P("C:/b/Burrow.exe"), P("C:/l/u.log"))
    assert "/CURRENTUSER" in s


def test_installer_updates_the_copy_you_have():
    from pathlib import Path
    iss = (Path(__file__).resolve().parents[2] / "desktop" / "installer.iss").read_text(encoding="utf-8")
    assert "UsePreviousPrivileges=yes" in iss  # no question, no second copy, when Burrow is already installed
    assert "function InitializeSetup" in iss and "'/ALLUSERS'" in iss
    assert "{6B7E1A52-3C0B-4E7C-9C3E-8F1D2B5A9B11}_is1" in iss and "AppId={{6B7E1A52-3C0B-4E7C-9C3E-8F1D2B5A9B11}" in iss


def test_models_folder_list_brings_details_to_the_other_account():
    from burrow import catalog, config, db
    f = config.kind_dir("lora") / "shared-look.safetensors"
    f.write_bytes(b"x" * 10)
    m = {"id": "civitai:look-1", "kind": "lora", "repo": "civitai/1", "name": "Look", "files": [f.name],
         "size_bytes": 10, "meta": {"family": "sdxl", "trained_words": ["look"]}}
    db.upsert_model(m)
    assert catalog.read()["civitai:look-1"]["meta"]["trained_words"] == ["look"]
    with db.tx() as conn:  # the other account's database doesn't know it
        conn.execute("DELETE FROM models WHERE id = ?", (m["id"],))
    assert catalog.adopt() >= 1
    got = db.get_model("civitai:look-1")
    assert got["repo"] == "civitai/1" and got["meta"]["trained_words"] == ["look"]
    db.delete_model(m["id"])
    assert "civitai:look-1" not in catalog.read()
    f.unlink()


def test_update_flags_follow_how_burrow_is_installed():
    from pathlib import PureWindowsPath as P

    from burrow import selfupdate
    s = selfupdate.installer_script(7, P("C:/u/Setup.exe"), P("C:/b/Burrow.exe"), P("C:/l/u.log"), everyone=False)
    assert "/CURRENTUSER" in s and "RunAs" not in s
    s = selfupdate.installer_script(7, P("C:/u/Setup.exe"), P("C:/b/Burrow.exe"), P("C:/l/u.log"), everyone=True,
                                    then_open=P("C:/Program Files/Burrow/Burrow.exe"))
    assert "/ALLUSERS" in s and "-Verb RunAs" in s and "answered No" in s
    assert "Test-Path 'C:\\Program Files\\Burrow\\Burrow.exe'" in s
    assert "{{" not in s and "}}" not in s


def test_update_waits_while_another_account_has_it_open(monkeypatch):
    from burrow import host, selfupdate, sharing
    monkeypatch.setattr(host, "WINDOWS", True)
    monkeypatch.setattr(sys, "frozen", True, raising=False)

    async def rel():
        return {"version": "99.0.0", "name": "Burrow-Setup.exe", "url": "u", "size": 1, "sha256": ""}
    monkeypatch.setattr(selfupdate, "latest_release", rel)
    monkeypatch.setattr(sharing, "others_open", lambda: ["Kid"])
    with pytest.raises(RuntimeError, match="another Windows account"):
        asyncio.run(selfupdate.apply())


def test_status_reports_sharing(homes):
    from burrow import sharing
    st = sharing.status()
    assert st["on"] is True and st["folder"] == str(homes[1]) and st["can_share"] is False


def test_nothing_loads_while_another_account_has_burrow_open(monkeypatch):
    # v0.54.1: two Burrows on one graphics card made the screens go black
    from burrow import llm, sharing
    from burrow.vram import RoomError, swapper
    monkeypatch.setattr(sharing, "_other_account_processes", lambda: ["Work"])
    assert "Work" in sharing.card_guard()
    with pytest.raises(llm.LoadError) as e:
        asyncio.run(swapper.load_chat("nope", 4096, None, False))
    assert e.value.code == "other_account"
    with pytest.raises(RoomError) as e2:
        asyncio.run(swapper.make_room_for_image(1000, 1000, "picture"))
    assert e2.value.code == "other_account"
    monkeypatch.setattr(sharing, "_other_account_processes", lambda: [])
    assert sharing.card_guard() == ""


def test_same_chats_folder_is_used_by_one_account_at_a_time(tmp_path, monkeypatch):
    from burrow import sharing
    monkeypatch.setenv("BURROW_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("USERNAME", "Ben")
    sharing.claim_data()
    assert sharing.data_in_use_by() == ""  # it's us
    (tmp_path / "data" / sharing.IN_USE).write_text(json.dumps({"pid": 999999, "user": "Work"}))
    monkeypatch.setattr(sharing, "_alive", lambda pid: True)
    assert sharing.data_in_use_by() == "Work"
    monkeypatch.setattr(sharing, "_alive", lambda pid: False)  # it crashed: the note doesn't count
    assert sharing.data_in_use_by() == ""
    sharing.claim_data()
    sharing.release_data()
    assert not (tmp_path / "data" / sharing.IN_USE).exists()
