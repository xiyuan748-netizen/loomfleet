"""Exercise the installed command boundary in a clean, offline profile."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from loomfleet.demo import ports

SRC = Path(__file__).resolve().parents[1]


@pytest.fixture
def fleet(tmp_path):
    port, ui = ports(2)
    profile = tmp_path / "controller"
    env = {k: v for k, v in os.environ.items() if not k.startswith("LOOM_")}
    env.update(
        LOOM_UI=str(ui),
        LOOM_PORT=str(port),
        LOOM_BIND="127.0.0.1",
        PYTHONUTF8="1",
        PYTHONPATH=os.pathsep.join(filter(None, [str(SRC), os.getenv("PYTHONPATH")])),
        PATH="",
    )

    def cmd(*args, home=profile):
        return [sys.executable, "-m", "loomfleet", "--home", str(home), *map(str, args)]

    children = []

    def execute(*args, home=profile, code=0, background=False):
        proc = subprocess.Popen(
            cmd(*args, home=home),
            cwd=tmp_path,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        children.append(proc)
        if background:
            return proc
        out, err = proc.communicate(timeout=30)
        assert proc.returncode == code, err
        assert "Traceback" not in err
        return out if not code else err

    def boot(*args):
        child = execute("hub", "--headless", *args, background=True)
        for _ in range(80):
            if child.poll() is not None:
                pytest.fail(child.communicate()[1])
            if (profile / "settings.json").is_file():
                try:
                    state = json.loads(execute("health"))
                    if state["online"] or "--no-worker" in args:
                        return child
                except AssertionError:
                    pass
            time.sleep(0.1)
        pytest.fail("Hub did not become healthy")

    try:
        yield execute, boot, profile, ui, port
    finally:
        for proc in reversed(children):
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.communicate(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.communicate()


def test_hub_lifecycle(fleet, tmp_path):
    cli, boot, profile, ui, port = fleet
    project = tmp_path / "业务 资料"
    project.mkdir()
    (project / "orders.csv").write_text("id,name\n1,夜班\n2,\n", encoding="utf-8")
    assert "initialized" in cli("invite", tmp_path / "new.json", code=2)
    assert not (tmp_path / "new.json").exists()
    boot("--project", project)
    assert json.loads(cli("doctor"))["ok"]
    assert "already" in cli(
        "hub", "--headless", "--project", tmp_path / "other", code=2
    )
    assert json.loads(cli("status"))["project"] == str(project.resolve())
    run = json.loads(
        cli(
            "run",
            "Review orders",
            "--recipe",
            "table-audit",
            "--files",
            "orders.csv",
            "--wait",
            "--timeout",
            15,
        )
    )
    assert run["status"] == "done"
    assert json.loads(cli("history", "--limit", "1"))["runs"][0]["id"] == run["id"]
    report = json.loads(cli("run", "Document", "--mode", "report"))
    status = json.loads(cli("inspect", report["id"]))
    assert status["jobs"][0]["reason"] == "missing_model"
    cli("cancel", report["id"])
    assert json.loads(cli("inspect", report["id"]))["status"] == "cancelled"


def test_invite_only_once(fleet, tmp_path):
    cli, boot, profile, ui, port = fleet
    boot("--no-worker")
    invite = tmp_path / "one.invite.json"
    cli("invite", invite)
    content = invite.read_bytes()
    assert "exists" in cli("invite", invite, code=2)
    assert invite.read_bytes() == content
    worker = tmp_path / "worker"
    cli("join", invite, "--once", home=worker)
    assert "ticket" not in json.loads(
        (worker / "local/node.json").read_text(encoding="utf-8")
    )
    assert cli("join", invite, "--once", home=tmp_path / "two", code=2)
    assert len(json.loads(cli("status"))["nodes"]) == 2


def test_invalid_invite_no_identity(fleet, tmp_path):
    cli, _, profile, *_ = fleet
    invitation = tmp_path / "example.json"
    invitation.write_text("{}", encoding="utf-8")
    assert "invite" in cli("join", invitation, "--once", code=2).lower()
    assert not (profile / "local/node.json").exists()


def test_wait_does_not_cancel(capsys):
    from loomfleet.__main__ import wait_for_run

    seen = []

    def request(params):
        seen.append(params)
        return {"status": "working"}

    assert wait_for_run(request, "abc", 0) == 124
    assert "inspect abc" in capsys.readouterr().err
    assert seen == [dict(op="inspect", id="abc")]


def test_control_boundaries(fleet):
    import http.client
    import ssl

    cli, boot, profile, ui, port = fleet
    boot("--no-worker")
    token = json.loads((profile / "settings.json").read_text())["admin"]
    auth = {"Authorization": "Bearer " + token}

    def query(path="/control", method="POST", headers=None, body=b'{"op":"health"}'):
        c = http.client.HTTPConnection("127.0.0.1", ui, timeout=5)
        try:
            c.request(method, path, body, headers or {})
            r = c.getresponse()
            b = r.read()
            assert r.getheader("Cache-Control") == "no-store"
            assert r.getheader("X-Content-Type-Options") == "nosniff"
            return r.status, b
        finally:
            c.close()

    assert query()[0] == 401
    assert query(headers=dict(auth, Origin="https://example.org"))[0] == 403
    assert query(headers=dict(auth, Host="example.org"))[0] == 403
    assert query(headers=auth, body=b'{"op":"health","num":NaN}')[0] == 400
    assert query(headers=auth)[0] == 200
    assert query("/v1", headers=auth)[0] == 404
    assert query("/?zh", "GET", body=None)[0] == 200
    assert query("/settings.json", "GET", body=None)[0] == 404
    ctx = ssl.create_default_context(cafile=str(profile / "hub.pem"))
    import socket

    c = http.client.HTTPSConnection("127.0.0.1", port, timeout=5, context=ctx)
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=4) as raw:
            c.sock = ctx.wrap_socket(raw, server_hostname="loomfleet.local")
            c.request("GET", "/")
            assert c.getresponse().status == 404
    finally:
        c.close()
