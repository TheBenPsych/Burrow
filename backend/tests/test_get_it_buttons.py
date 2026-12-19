"""v0.98.0 (batch 20, 9): every "Get it" button really starts.

In v0.90.2 six Get it buttons had been broken for weeks: their routes ran in a worker thread and starting a download
there crashed ("no running event loop"), but every test replaced the download start, so none noticed. Here only the
network part of a download (`DownloadManager._run`) and the slow installers are replaced. Everything a button really
runs, through the real web route, still runs, and the test checks a download was queued.

It also reads the app's source for every install/get address a button calls, so a new button without a check here
fails this test until it's added.
"""
import asyncio
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

FRONTEND = Path(__file__).resolve().parents[2] / "frontend" / "src"

# every install/get address the app's buttons call (placeholders as in the source), and how this file checks it
COVERED = {
    "/api/3d/scan/install", "/api/editor/install", "/api/figures/install", "/api/music/install/{}",
    "/api/talk/install/{}", "/api/colorizer/install", "/api/video/engines/{}/install", "/api/voice/install",
    "/api/voice/feeling/install", "/api/speed/install", "/api/video/long/install", "/api/training/zimage/install",
    "/api/training/sdxl/install",
    "/api/video/sound/install", "/api/anima/install",
    "/api/models/extras/{}/install",  # v1.2.0 Models → Video, voice & more (test_tool_models_get_it below)
    # these go through recommend.get_model / recommend.install, checked in test_recommend*.py with a fake Hub
    "/api/designer/get/{}", "/api/recommendations/{}/install", "/api/recommendations/models/{}/get",
}


def _addresses() -> set[str]:
    out = set()
    for f in FRONTEND.rglob("*.ts*"):
        for m in re.finditer(r'["`](/api/[^"`?]*(?:install|/get)[^"`?]*)', f.read_text("utf-8")):
            out.add(re.sub(r"\$\{[^}]*\}", "{}", m.group(1)))
    return out


def test_every_button_address_is_checked():
    found = _addresses()
    assert found, "no install buttons found: did the frontend move?"
    # a fixed kind in the address (music/install/music) is covered by its {} form
    missing = {a for a in found if a not in COVERED and re.sub(r"/install/[a-z_]+$", "/install/{}", a) not in COVERED}
    assert not missing, f"New Get it buttons without a real-start check: {sorted(missing)}"


@pytest.fixture
def client(monkeypatch):
    import shutil
    from burrow import config, downloads, main
    ran = []
    # earlier tests leave pretend model files behind, which would make a kit look already installed: start empty
    kept = config.MODELS_DIR.with_name(config.MODELS_DIR.name + "-kept")
    if config.MODELS_DIR.exists():
        shutil.rmtree(kept, ignore_errors=True)
        config.MODELS_DIR.rename(kept)
    config.MODELS_DIR.mkdir(parents=True, exist_ok=True)

    async def fake_run(self, job):  # only the network part is pretend
        ran.append(job)

    monkeypatch.setattr(downloads.DownloadManager, "_run", fake_run)
    monkeypatch.setattr(downloads.DownloadManager, "_check_space", lambda self, n: None)
    with TestClient(main.app, raise_server_exceptions=False) as c:
        c.ran = ran
        yield c
    for j in list(downloads.manager.jobs):
        downloads.manager.jobs.pop(j, None)
    shutil.rmtree(config.MODELS_DIR, ignore_errors=True)
    if kept.exists():
        kept.rename(config.MODELS_DIR)


def _kit_routes():
    from burrow import music, talk, video
    routes = [("/api/3d/scan/install", "SCAN"), ("/api/editor/install", "editor"),
              ("/api/editor/install?engine=ideogram", "ideogram"), ("/api/video/long/install", "fastpan2"),
              ("/api/figures/install?model=trellis2", "trellis2"), ("/api/figures/install", "figure"),
              ("/api/colorizer/install", "colorizer"),
              ("/api/video/sound/install", "ltx25"), ("/api/anima/install", "anima")]
    routes += [(f"/api/music/install/{k}", k) for k in music.KITS]
    routes += [(f"/api/talk/install/{k}", k) for k in talk.KITS]
    routes += [(f"/api/video/engines/{k}/install", k) for k in video.ENGINES]
    return routes


def test_every_model_get_it_queues_a_download(client):
    from burrow import downloads
    bad = []
    for path, name in _kit_routes():
        before = set(downloads.manager.jobs)
        r = client.post(path)
        new = set(downloads.manager.jobs) - before
        if r.status_code >= 400 or not new:
            bad.append(f"{path}: {r.status_code} {r.text[:160]} (new downloads: {len(new)})")
        for j in new:  # cancel, so the next one isn't "already downloading"
            downloads.manager.jobs.pop(j, None)
    assert not bad, "\n".join(bad)
    asyncio.run(asyncio.sleep(0))
    assert client.ran, "no download ever reached the download step"


def test_engine_installers_start(client, monkeypatch):
    """Talk to type, feelings and the speed kit install with their own steps: the route must start them."""
    from burrow import config, sdxltrain, speedup, voice, voice_plus, zimagetrain
    started = []

    async def fake(*a, **k):
        started.append(a)

    monkeypatch.setattr(voice, "_install", fake)
    monkeypatch.setattr(voice, "installed", lambda part: False)
    monkeypatch.setattr(voice_plus, "_do_install", fake)
    monkeypatch.setattr(voice_plus, "installed", lambda: False)
    monkeypatch.setattr(speedup, "_install_task", fake)
    monkeypatch.setattr(zimagetrain, "_do_install", fake)
    monkeypatch.setattr(sdxltrain, "_do_install", fake)
    monkeypatch.setattr(config, "_NATIVE", True)  # the Windows app sets the SDXL trainer up itself
    part = next(iter(voice._state))
    for path, body in (("/api/voice/install", {"part": part}), ("/api/voice/feeling/install", None),
                       ("/api/speed/install", None), ("/api/training/zimage/install", None),
                       ("/api/training/sdxl/install", None)):
        r = client.post(path, json=body)
        assert r.status_code < 400, (path, r.status_code, r.text[:200])
    for _ in range(20):
        if len(started) >= 5:
            break
        asyncio.run(asyncio.sleep(0.05))
    voice._state[part].update(state="idle")
    voice_plus._install.update(state="idle")
    speedup.install.update(state="idle")
    assert len(started) >= 5, started


def test_tool_models_get_it_queues_a_download(client):
    """v1.1.0: every Get it on Models → Video, voice & more goes through one route; each model kind must really start."""
    from burrow import downloads
    items = client.get("/api/models/extras").json()["items"]
    bad = []
    for i in items:
        if i["auto"] if "auto" in i else False:
            continue
        if not i["id"].startswith(("kit:", "video:", "editor:")) or i["id"] == "kit:direct3d":
            continue
        before = set(downloads.manager.jobs)
        r = client.post(f"/api/models/extras/{i['id']}/install")
        new = set(downloads.manager.jobs) - before
        if r.status_code >= 400 or not new:
            bad.append(f"{i['id']}: {r.status_code} {r.text[:160]} (new downloads: {len(new)})")
        for j in new:
            downloads.manager.jobs.pop(j, None)
    assert not bad, "\n".join(bad)
