"""Consent, isolation and delivery of OpenCode tasks. No CLI or login needed."""

import json
import os
import sys
import threading
from pathlib import Path

import pytest

from loomfleet import agents, node, opencode, scheduling


@pytest.fixture
def profile(tmp_path, monkeypatch):
    home = tmp_path / "owner"
    root = home / ".config/opencode"
    root.mkdir(parents=True)
    for name in list(os.environ):
        if name.startswith(("OPENCODE_", "XDG_")):
            monkeypatch.delenv(name)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("PATH", ".")
    monkeypatch.chdir(tmp_path)
    which = opencode.shutil.which
    monkeypatch.setattr(
        opencode.shutil,
        "which",
        lambda cmd: None if str(cmd).startswith("/Applications/") else which(cmd),
    )
    return home


def cli(directory):
    directory.mkdir(exist_ok=True, parents=True)
    path = directory / ("opencode.exe" if os.name == "nt" else "opencode")
    path.write_bytes(b"Do not execute during detection")
    path.chmod(0o700)
    return path


def events(*parts):
    return "\n".join(json.dumps(dict(type=kind, part=data)) for kind, data in parts)


def job(**changes):
    base = dict(engine="opencode", kind="work", prompt="task from the hub")
    return {**base, **changes}


def test_detection_does_not_grant_access(hub, profile, tmp_path, monkeypatch):
    cli(tmp_path)
    assert opencode.executable() is None
    with pytest.raises(ValueError, match="missing"):
        agents.update(node.folder(), {"allow": ["opencode"]})
    binary = cli(profile / ".opencode/bin")
    assert Path(opencode.executable()) == binary
    monkeypatch.setattr(
        opencode, "_worker_settings", lambda home: pytest.fail("Unexpected config read")
    )
    inventory = agents.inventory({})
    assert "opencode" in inventory["detected"] and not inventory["active"]
    assert "opencode" not in node.info()["engines"]
    agents.update(node.folder(), {"opencode_model": "local/alpha"})
    assert "opencode" not in node.info()["engines"]
    agents.update(node.folder(), {"allow": ["opencode"]})
    info = node.info()
    assert info["engines"] == ["builtin", "opencode"]
    assert "local/alpha" not in json.dumps(info)
    assert "opencode_model" not in info and "opencode_model" not in hub.dump(info)
    assert agents.update(node.folder(), {"opencode_model": ""})["opencode_model"] == ""
    assert "opencode_model" not in node.local_config()
    binary.unlink()
    assert "opencode" not in node.info()["engines"]
    cli(profile / ".opencode/bin")
    agents.update(node.folder(), {"allow": []})
    with pytest.raises(ValueError, match="disabled"):
        node.execute(job(), None, tmp_path, threading.Event())


def test_named_custom_adapter_keeps_owner_command(hub, profile, tmp_path, monkeypatch):
    cli(profile / ".opencode/bin")
    argv = [sys.executable, "adapter.py"]
    tools = {"agents": {"opencode": argv}}
    hub.atomic(node.folder() / "tools.json", hub.dump(tools))
    assert agents.inventory(node.local_config())["detected"] == ["opencode"]
    monkeypatch.setattr(node, "run_process", lambda args, *a: args)
    assert node.execute(job(), None, tmp_path, threading.Event()) == argv
    tools["agents"]["opencode"] = ["missing-command"]
    assert not agents.inventory(tools)["active"]
    tools["agents"]["opencode"] = []
    with pytest.raises(ValueError):
        agents.validate(tools)


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS application layout")
def test_desktop_cli_fallback_and_path_precedence(profile, monkeypatch):
    binary = cli(profile / "Applications/OpenCode.app/Contents/MacOS").rename(
        profile / "Applications/OpenCode.app/Contents/MacOS/opencode-cli"
    )
    assert Path(opencode.executable()) == binary
    selected = cli(profile / "tools")
    monkeypatch.setenv("PATH", str(selected.parent))
    assert Path(opencode.executable()) == selected


def test_worker_config_precedence(profile, monkeypatch):
    override = profile / "overrides.json"
    override.write_text('{"model":"worker/first","instructions":["file.md"]}')
    monkeypatch.setenv("OPENCODE_CONFIG", str(override))
    custom = profile / "overrides"
    custom.mkdir()
    (custom / "opencode.jsonc").write_text('{"model":"worker/second","mcp":{},}')
    monkeypatch.setenv("OPENCODE_CONFIG_DIR", str(custom))
    assert opencode._worker_settings(profile) == {"model": "worker/second"}
    monkeypatch.setenv("OPENCODE_CONFIG_CONTENT", '{"model":"worker/third"}')
    assert opencode._worker_settings(profile) == {"model": "worker/third"}
    override.unlink()
    with pytest.raises(ValueError):
        opencode._worker_settings(profile)


@pytest.mark.parametrize(
    "invalid", ["--help", "no-provider", "owner/", "a/b c", "/a", "a/b\n", ["bad"], 1]
)
def test_model_is_a_local_provider_and_name(invalid):
    with pytest.raises(ValueError, match="provider/model"):
        agents.validate({"opencode_model": invalid})


def test_worker_owns_model_command_and_session(hub, profile, tmp_path, monkeypatch):
    binary = cli(profile / ".opencode/bin")
    c = profile / ".config/opencode"
    (c / "opencode.json").write_text(
        json.dumps(
            dict(
                model="local/older",
                provider={
                    "local": {"options": {"baseURL": "http://localhost/test//abc"}}
                },
                permission={"*": "allow"},
                agent={"other": {}},
                mcp={"example": {"enabled": True}},
                plugin=["unrelated"],
                instructions=["daily.md"],
                share="auto",
            )
        )
    )
    (c / "opencode.jsonc").write_text(
        r"""{
            // This comment may contain "quotes"
            "model": "local/latest", /* ignore config, */
            "provider": {"local": {"options": {"apiKey":"token,]///*x*/",},},},
        }"""
    )
    monkeypatch.setenv("OPENCODE_CONFIG_CONTENT", '{"small_model":"local/mini"}')
    monkeypatch.setenv("OPENCODE_SERVER_PASSWORD", "unused")
    monkeypatch.setenv("LOOM_HOME", str(node.folder().parent))
    monkeypatch.setenv("OPENCODE_DB", "history.db")
    monkeypatch.setenv("OPENCODE_PERMISSION", '{"*":"allow"}')
    assert opencode._worker_settings(profile)["model"] == "local/latest"
    agents.update(
        node.folder(),
        {
            "allow": ["opencode"],
            "opencode_model": "local/alpha-v2:1",
            "agent_seconds": 0,
        },
    )
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    stop = threading.Event()
    prompt = "--continue --attach ignored\n新任务"
    text = '{"summary":"完成","edits":{}}'

    def run(argv, cwd, stdin, signal, timeout, *, env, read_limit):
        assert cwd == scratch and stdin == prompt and signal is stop and timeout == 0
        assert argv == [
            str(binary),
            "run",
            "--pure",
            "--agent",
            "loomfleet",
            "--format",
            "json",
            "--title",
            "Loomfleet",
        ]
        assert read_limit >= 1500000
        assert "LOOM_HOME" not in env and "OPENCODE_SERVER_PASSWORD" not in env
        assert Path(env["HOME"]).is_relative_to(scratch)
        assert Path(env["OPENCODE_DB"]).is_relative_to(scratch)
        assert Path(env["XDG_CONFIG_HOME"]).is_relative_to(scratch)
        assert Path(env["XDG_DATA_HOME"]) == profile / ".local/share"
        assert env["OPENCODE_DISABLE_PROJECT_CONFIG"] == "true"
        assert json.loads(env["OPENCODE_PERMISSION"]) == {"*": "deny"}
        cfg = json.loads(env["OPENCODE_CONFIG_CONTENT"])
        assert cfg["model"] == "local/alpha-v2:1" and cfg["small_model"] == "local/mini"
        assert cfg["provider"]["local"]["options"] == {
            "baseURL": "http://localhost/test//abc",
            "apiKey": "token,]///*x*/",
        }
        assert cfg["permission"] == {"*": "deny"}
        assert cfg["agent"]["loomfleet"]["permission"] == {"*": "deny"}
        assert cfg["share"] == "disabled" and not cfg["snapshot"]
        assert not {"mcp", "instructions", "plugin"}.intersection(cfg)
        assert set(cfg["agent"]) == {"loomfleet"}
        return events(
            ("step_start", {}),
            ("reasoning", {"text": "private"}),
            ("text", {"text": "```json\n" + text[:10]}),
            ("text", {"text": text[10:] + "\n```"}),
            ("step_finish", {"reason": "stop", "tokens": {"total": 5}}),
        )

    monkeypatch.setattr(node, "run_process", run)
    task = job(prompt=prompt, model="from/controller", argv=["other"], env={"X": "1"})
    assert node.execute(task, None, scratch, stop) == text
    assert os.environ["OPENCODE_DB"] == "history.db"


@pytest.mark.parametrize(
    "stream",
    [
        "",
        "not-json",
        "[]",
        events(("text", {"text": "{}"})),
        events(("reasoning", {"text": "{}"}), ("step_finish", {"reason": "stop"})),
        events(("text", {"text": "{}"}), ("step_finish", {"reason": "length"})),
        events(("text", {"text": "[]"}), ("step_finish", {"reason": "stop"})),
        events(
            ("tool_use", {}),
            ("text", {"text": "{}"}),
            ("step_finish", {"reason": "stop"}),
        ),
        events(
            ("text", {"text": "{}"}),
            ("step_finish", {"reason": "stop"}),
            ("error", {"message": "private"}),
        ),
        '{"type":"error","error":{"data":{"message":"private"}}}',
    ],
)
def test_reject_partial_or_private_events(stream):
    with pytest.raises(ValueError, match="OpenCode") as result:
        opencode.answer(stream)
    assert "private" not in str(result.value)


def test_worker_failure_is_redacted(hub, profile, tmp_path, monkeypatch):
    cli(profile / ".opencode/bin")
    agents.update(node.folder(), {"allow": ["opencode"]})

    def fail(*args, **kwargs):
        raise OSError("private local path and token")

    monkeypatch.setattr(node, "run_process", fail)
    with pytest.raises(ValueError, match="OpenCode") as result:
        node.execute(job(), None, tmp_path, threading.Event())
    assert "private" not in str(result.value)
    (profile / ".config/opencode/opencode.json").write_text('{"model":"private"')
    with pytest.raises(ValueError, match="settings") as result:
        node.execute(job(), None, tmp_path, threading.Event())
    assert "private" not in str(result.value)


def test_explicit_assignment_never_falls_back_to_codex():
    worker = {"engines": ["builtin", "codex", "opencode"]}
    task = job(attempt=1, used="opencode", target="")
    run = {"workers": ["chosen"]}
    assert scheduling.matches(task, run, "chosen", worker)
    assert not scheduling.matches(task, run, "other", worker)
    assert scheduling.eligible_engine(task, worker) == "opencode"
    assert scheduling.eligible_engine(task, {"engines": ["builtin", "codex"]}) is None
    assert scheduling.eligible_engine(task, worker, {"cap": 0}) is None
    assert scheduling.eligible_engine(task, worker, allowed=["codex"]) is None
