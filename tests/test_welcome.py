"""Authenticated first run, local permissions, and cooperative shutdown."""

import asyncio
import json
import threading

import pytest


def test_browser_expiry(monkeypatch):
    from loomfleet import browser

    now = 123.0
    monkeypatch.setattr(browser.time, "monotonic", lambda: now)
    browser_keys = browser.Sessions("private")
    launch = browser_keys.link()
    now += 91
    assert browser_keys.exchange(launch) is None
    launch = browser_keys.link()
    key = browser_keys.exchange(launch)
    assert key and browser_keys.valid(key) and not browser_keys.operator(key)
    assert browser_keys.exchange(launch) is None
    now += 86401
    assert not browser_keys.valid(key)


def test_review_before_contact(hub, monkeypatch, tmp_path):
    from loomfleet import node, welcome

    invitation = json.loads(hub.pair())
    root = tmp_path / "worker"
    monkeypatch.setattr(hub, "ROOT", root)
    monkeypatch.setattr(hub, "CFG", root / "settings.json")
    monkeypatch.setenv("LOOM_NODE", str(root / "local"))
    controller = welcome.Launcher()
    received = []
    monkeypatch.setattr(controller.worker, "start", received.append)

    async def exercise():
        check = await controller.control(dict(op="inspect", invitation=invitation))
        assert check["hosts"] == invitation["hosts"]
        assert invitation["ticket"] not in hub.dump(check)
        assert not received and not node.folder().exists()
        with pytest.raises(ValueError):
            await controller.control(dict(op="join", ref="unknown"))
        with pytest.raises(ValueError):
            await controller.control(dict(op="inspect", invitation={}))
        with pytest.raises(ValueError):
            await controller.control(dict(op="join", ref=check["ref"]))
        assert not received
        check = await controller.control(dict(op="inspect", invitation=invitation))
        await controller.control(dict(op="join", ref=check["ref"]))
        assert received == [invitation]
        with pytest.raises(ValueError):
            await controller.control(dict(op="join", ref=check["ref"]))
        with pytest.raises(ValueError):
            await controller.control(dict(op="run", argv=["unknown"]))
        await controller.control(dict(op="save", recipes={"new": {}}, cache_mib=0))
        assert node.local_config() == dict(cache_mib=0)
        await controller.control(dict(op="quit"))
        assert controller.done.is_set()

    asyncio.run(exercise())


def test_no_background_initialization_when_browser_unavailable(
    hub, tmp_path, monkeypatch
):
    from loomfleet import welcome

    root = tmp_path / "new"
    monkeypatch.setattr(hub, "ROOT", root)
    monkeypatch.setattr(hub, "CFG", root / "settings.json")
    monkeypatch.setenv("LOOM_NODE", str(root / "local"))
    assert not asyncio.run(welcome.show(lambda url: False))
    assert not list(root.rglob("*.json"))


def test_stop_after_held_lease(hub, monkeypatch):
    from loomfleet import node

    shutdown = threading.Event()
    requests = []
    states = []

    def rpc(c, request):
        requests.append(request["op"])
        if request["op"] == "poll":
            shutdown.set()
            return dict(
                id="job", lease="only", kind="work", engine="builtin", prompt="a"
            )
        return {}

    monkeypatch.setattr(node, "rpc", rpc)
    node.run_loop({}, shutdown=shutdown, progress=states.append)
    assert requests == ["poll", "result"]
    assert states == ["connecting", "busy", "ready"]
    assert not (node.folder() / "pending.json").exists()
