"""Consent, local adapters and model-free routing."""

import sys
import threading

import pytest


def test_detected_is_not_enabled(hub, monkeypatch, tmp_path):
    from loomfleet import agents, node

    monkeypatch.setattr(agents, "installed", lambda cmd: True)
    assert agents.inventory({})["detected"] == ["codex", "claude", "ollama", "opencode"]
    assert node.info()["engines"] == ["builtin"]
    task = dict(engine="codex", kind="work", prompt="private")
    with pytest.raises(ValueError, match="disabled"):
        node.execute(task, None, tmp_path, threading.Event())
    hub.admin(dict(op="set_agents", name="Accounting", allow=["claude"]))
    assert node.info()["engines"] == ["builtin", "claude"]
    assert node.info()["name"] == "Accounting"
    with pytest.raises(ValueError):
        hub.admin(dict(op="set_agents", allow=["ollama"]))
    assert hub.admin(dict(op="agents"))["active"] == ["claude"]
    hub.admin(dict(op="set_agents", allow=["ollama"], model="local-v1"))
    assert node.info()["engines"] == ["builtin", "ollama"]
    hub.admin(dict(op="set_agents", allow=[]))
    assert node.info()["engines"] == ["builtin"]


def test_named_adapters_and_auto(hub, monkeypatch):
    from loomfleet import agents, node, scheduling

    hub.atomic(
        node.folder() / "tools.json",
        hub.dump(dict(agents={"office": [sys.executable, "run.py"]})),
    )
    info = node.info()
    assert "office" in info["engines"]
    assert scheduling.eligible_engine(dict(engine="auto", attempt=0), info) == "office"
    for config in (
        dict(agents={"builtin": ["echo"]}),
        dict(agents={"office": "sh"}),
        dict(skills={"review": False}),
        dict(max_input_mib=0),
        dict(model="--help"),
        dict(recipes={"syntax": {"argv": ["tool"]}}),
    ):
        with pytest.raises(ValueError):
            agents.validate(config)
    monkeypatch.setattr(agents, "installed", lambda name: False)
    assert node.info()["engines"] == ["builtin"]
