"""Portable launchers must keep the active profile and Python isolation."""

import json
import os
import subprocess
import sys

from loomfleet import engine


def test_engine_command_propagates_isolation(monkeypatch):
    class Flags:
        isolated = True
        utf8_mode = True

    with monkeypatch.context() as scoped:
        scoped.setattr(engine.sys, "flags", Flags())
        scoped.setattr(engine.sys, "dont_write_bytecode", True)
        cmd = engine.command()
    assert cmd == [sys.executable, "-I", "-B", "-X", "utf8", "-m", "loomfleet"]
    monkeypatch.setattr(engine.sys, "frozen", True, raising=False)
    assert engine.command() == [sys.executable]


def test_no_account_menu_does_not_pair(tmp_path):
    home = tmp_path / "private"
    env = {k: v for k, v in os.environ.items() if not k.startswith("LOOM_")}
    env.update(LOOM_HOME=str(home), PYTHONUTF8="1")
    entry = [sys.executable, "-m", "loomfleet"]
    result = subprocess.run(
        entry + ["menu"],
        env=env,
        input="5\n6\n\n0\n",
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        timeout=60,
    )
    assert "本机诊断" in result.stdout and "storage" in result.stdout
    assert "Enabled" in result.stdout
    assert not list(home.rglob("*.json"))
    identity = subprocess.check_output(entry + ["identity"], env=env, timeout=30)
    assert json.loads(identity)["role"] == "new"


def test_oversized_stdin_invitation_never_initializes_worker(tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith("LOOM_")}
    env["LOOM_HOME"] = str(tmp_path)
    result = subprocess.run(
        [sys.executable, "-m", "loomfleet", "join", "-", "--once"],
        input=b" " * 65537,
        capture_output=True,
        timeout=20,
        env=env,
    )
    assert result.returncode == 2 and b"small" in result.stderr
    assert not (tmp_path / "local/node.json").exists()
