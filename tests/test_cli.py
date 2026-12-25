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
    result = json.loads(cli("preview", run["id"]))
    assert result["orders.csv"]["data"]["headers"] == ["id", "name"]
    output = tmp_path / "saved-report.json"
    cli("export", run["id"], output)
    assert json.loads(output.read_text(encoding="utf-8")) == result
    assert cli("export", run["id"], output, code=2)
    assert cli("preview", run["id"], "--path", "../settings.json", code=2)
    report = json.loads(cli("run", "Document", "--mode", "report"))
    status = json.loads(cli("inspect", report["id"]))
    assert status["jobs"][0]["reason"] == "missing_model"
    queue = json.loads(cli("queue"))
    assert queue["reasons"] == {"missing_model": 1}
    assert queue["queued_tasks"] == queue["queued_steps"] == 1
    matches = json.loads(cli("history", "--filter", "queued", "--q", "doc"))
    assert matches["total"] == 1 and matches["runs"][0]["id"] == report["id"]
    assert matches["runs"][0]["queue"]["deadline"] == queue["next_deadline"]
    cli("cancel", report["id"])
    assert json.loads(cli("queue"))["queued_steps"] == 0
    assert json.loads(cli("inspect", report["id"]))["status"] == "cancelled"


def test_invite_only_once(fleet, tmp_path):
    cli, boot, profile, ui, port = fleet
    boot("--no-worker")
    invite = tmp_path / "one.invite.json"
    issued = cli("invite", invite)
    content = invite.read_bytes()
    details = json.loads(cli("inspect-invite", invite))
    assert details["code"] in issued and len(details["code"]) == 19
    assert not ({"ticket", "cert", "rtc_key", "channel"} & details.keys())
    assert len(json.loads(cli("status"))["nodes"]) == 1
    assert "exists" in cli("invite", invite, code=2)
    assert invite.read_bytes() == content
    worker = tmp_path / "worker"
    cli("join", invite, "--once", home=worker)
    assert "ticket" not in json.loads(
        (worker / "local/node.json").read_text(encoding="utf-8")
    )
    assert cli("join", invite, "--once", home=tmp_path / "two", code=2)
    assert len(json.loads(cli("status"))["nodes"]) == 2
    second = tmp_path / "two"
    assert json.loads(cli("identity", home=second))["role"] == "pending"
    fresh = tmp_path / "retry.invite.json"
    cli("invite", fresh)
    cli("join", fresh, "--once", home=second)
    assert json.loads(cli("identity", home=second))["role"] == "worker"
    assert "paired" in cli("join", fresh, "--once", home=second, code=2)
    identity = json.loads(cli("identity"))
    assert identity["role"] == "hub" and identity["running"]
    assert not json.loads(cli("identity", home=second))["running"]
    proc = cli("worker", home=second, background=True)
    for _ in range(20):
        if json.loads(cli("identity", home=second))["running"]:
            break
        time.sleep(0.1)
    else:
        pytest.fail("Worker never acquired its profile lock")
    assert "already" in cli("worker", home=second, code=2)
    proc.terminate()
    proc.communicate(timeout=10)
    assert not json.loads(cli("identity", home=second))["running"]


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
    assert query(headers=dict(auth, Origin=f"http://127.0.0.1:{ui}"))[0] == 401
    link = json.loads(query(headers=auth, body=b'{"op":"browser"}')[1])["link"]
    assert token != link
    one_time = {"Authorization": "Bearer " + link}
    assert query(headers=one_time)[0] == 401
    access = json.loads(query("/session", headers=one_time)[1])["access"]
    assert access != link and access != token
    assert query("/session", headers=one_time)[0] == 401
    window = {"Authorization": "Bearer " + access}
    assert query(headers=window)[0] == 200
    assert query(headers=window, body=b'{"op":"browser"}')[0] == 403
    assert query(headers=window, body=b'{"op":"lock"}')[0] == 200
    assert query(headers=window)[0] == 401
    status, markup = query("/?zh", "GET", body=None)
    assert status == 200 and b"/app.js" in markup
    for asset in (
        "app.css",
        "app.js",
        "queue.js",
        "limits.js",
        "common.js",
        "reports.js",
        "forms.js",
        "workers.js",
        "invitations.js",
        "mark.svg",
    ):
        status, body = query("/" + asset, "GET", body=None)
        assert status == 200 and body
    assert b"onclick=" not in markup
    from loomfleet.server import HEADERS

    assert "unsafe-" not in HEADERS["Content-Security-Policy"]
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


def test_two_offline_adapters_plan_ask_verify_and_deliver(fleet, tmp_path):
    """Scripted protocol fixtures, no network model requests or vendor accounts."""
    cli, boot, profile, *_ = fleet
    project = tmp_path / "studio"
    project.mkdir()
    (project / "input.txt").write_text("Factual note", encoding="utf-8")
    script = tmp_path / "adapter.py"
    script.write_text(
        "import json,sys\n"
        'body=sys.stdin.buffer.read().decode("utf-8")\n'
        'data=json.loads(body.rsplit("\\n",1)[1])\n'
        'assert data["files"]=={"input.txt":"Factual note"}\n'
        'if "executed_tasks" in data:\n'
        '    answer={"ok":len(data["proposed_files"])==2,"summary":"Validated both files"}\n'
        'elif data["task"]=="Business report":\n'
        '    answer={"tasks":["@numbers totals","@copy narrative"]}\n'
        'elif data["task"]=="@numbers totals":\n'
        '    assert sys.argv[1]=="analyst"\n'
        '    answer={"edits":{"result.json":"{\\"total\\":12}"},"summary":"Total ready"}\n'
        'elif data["task"]=="@copy narrative":\n'
        '    assert sys.argv[1]=="writer"\n'
        '    if data.get("teammate_reply")=="12":\n'
        '        answer={"edits":{"summary.md":"Total 12"},"summary":"Draft ready"}\n'
        '    else:answer={"ask":"What is the total?"}\n'
        "else:\n"
        '    assert data["task"]=="What is the total?"\n'
        '    answer={"summary":"12"}\n'
        "print(json.dumps(answer))\n",
        encoding="utf-8",
    )
    boot("--no-worker", "--project", project)
    ids = []
    for engine, skill in (("analyst", "numbers"), ("writer", "copy")):
        node = tmp_path / engine
        folder = node / "local"
        folder.mkdir(parents=True)
        config = dict(
            agents={engine: [sys.executable, str(script), engine]},
            skills={skill: "Finish your assignment"},
        )
        (folder / "tools.json").write_text(json.dumps(config), encoding="utf-8")
        invite = tmp_path / (engine + ".invite.json")
        cli("invite", invite)
        cli("join", invite, "--once", home=node)
        cli("worker", home=node, background=True)
        ids.append(json.loads((folder / "node.json").read_text(encoding="utf-8"))["id"])
    run = json.loads(
        cli(
            "run",
            "Business report",
            "--workers",
            *ids,
            "--files",
            "input.txt",
            "--verify",
            "syntax",
            "--wait",
            "--timeout",
            25,
        )
    )
    assert run["status"] == "ready"
    assert set(j["used"] for j in run["jobs"] if j["kind"] == "work") == {
        "writer",
        "analyst",
    }
    assert {j["kind"] for j in run["jobs"]} == {
        "plan",
        "work",
        "help",
        "review",
        "recipe",
    }
    assert not (project / "summary.md").exists()
    cli("merge", run["id"])
    assert (project / "summary.md").read_text() == "Total 12"
    assert json.loads((project / "result.json").read_text())["total"] == 12
    cli("undo", run["id"], "--confirm")
    assert not (project / "summary.md").exists()
    assert (project / "input.txt").read_text() == "Factual note"


def test_lookup_over_worker_protocol(fleet, tmp_path):
    cli, boot, profile, *_ = fleet
    project = tmp_path / "orders"
    project.mkdir()
    (project / "input.csv").write_text(
        "id,city,amount\nAB-10,Shanghai,0.1\nCN-42,,5.5\nAB-95,Shenzhen,0.2\n"
    )
    boot("--project", project)
    result = json.loads(
        cli(
            "run",
            "Missing city",
            "--files",
            "input.csv",
            "--lookup",
            "city",
            "",
            "id",
            "--wait",
        )
    )
    assert result["status"] == "done"
    assert result["recipe"] == "lookup"
    assert {"lookup.json", "matches.jsonl"} == set(result["artifacts"])
    preview = json.loads(cli("preview", result["id"], "--path", "lookup.json"))
    assert preview["rows"] == 3 and preview["matches"] == 1
    assert preview["preview"] == [{"line": 3, "value": "CN-42", "shortened": False}]
    output = tmp_path / "details.jsonl"
    cli("export", result["id"], output, "--path", "matches.jsonl")
    assert json.loads(output.read_text()) == {"line": 3, "value": "CN-42"}
    replay = json.loads(cli("again", result["id"]))["id"]
    assert json.loads(cli("inspect", replay))["lookup"] == ["city", "", "id"]


def test_budget_cli(fleet):
    cli, boot, *_ = fleet
    boot()
    assert json.loads(cli("budget", "--unlimited"))["mode"] == "unlimited"
    assert json.loads(cli("budget"))["limit"] is None
    assert json.loads(cli("budget", "--limit", "10000"))["remaining"] == 10000
    assert (
        json.loads(cli("budget", "--limit", "60", "--except-local"))["mode"]
        == "except_local"
    )
    assert json.loads(cli("budget", "--pause"))["mode"] == "paused"
    assert cli("budget", "--unlimited", "--limit", "10", code=2)
    assert json.loads(cli("budget"))["mode"] == "paused"


def test_invitation_zip_and_selective_revoke(fleet, tmp_path):
    import zipfile

    cli, boot, profile, _, _ = fleet
    process = boot("--no-worker")
    pack = tmp_path / "团队 2.invites.zip"
    assert "1–64" in cli("invite", pack, "--count", 65, code=2)
    assert ".invites.zip" in cli(
        "invite", tmp_path / "worker.json", "--count", 2, code=2
    )
    assert "outside" in cli(
        "invite", profile / "Project" / pack.name, "--count", 2, code=2
    )
    assert json.loads(cli("invitations")) == dict(items=[], legacy=0)
    assert "outside" in cli("invite", profile / "Project" / "shortcut.json", code=2)
    response = cli("invite", pack, "--count", 3)
    assert "3 single-use" in response and "Never share the ZIP" in response
    assert "Extract" in cli("inspect-invite", pack, code=2)
    with zipfile.ZipFile(pack) as archive:
        items = [tmp_path / name for name in archive.namelist()]
        for item in items:
            item.write_bytes(archive.read(item.name))
    assert len(items) == 3
    process.terminate()
    process.wait(10)
    boot("--no-worker")
    details = [json.loads(cli("inspect-invite", item)) for item in items]
    assert len({item["code"] for item in details}) == 1
    assert details[0]["code"] in response

    def cancel(i):
        return json.loads(cli("expire-invite", details[i]["reference"]))["expired"]

    assert cancel(1) and not cancel(1)
    assert cli("join", items[1], "--once", home=tmp_path / "rejected", code=2)
    cli("join", items[0], "--once", home=tmp_path / "a")
    assert not cancel(0)
    assert [item["reference"] for item in json.loads(cli("invitations"))["items"]] == [
        details[2]["reference"]
    ]
    cli("join", items[2], "--once", home=tmp_path / "b")
    assert json.loads(cli("invitations"))["items"] == []
    assert len(json.loads(cli("status"))["nodes"]) == 3
    assert json.loads(cli("budget"))["total"] == 0
