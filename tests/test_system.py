import json
import sys
from pathlib import Path

import pytest


@pytest.fixture()
def hub(tmp_path, monkeypatch):
    root = (tmp_path / "hub").resolve()
    monkeypatch.setenv("LOOM_HOME", str(root))
    monkeypatch.setenv("LOOM_NODE", str(root / "local"))
    from loomfleet import mesh as m

    root.mkdir(exist_ok=True)
    monkeypatch.setattr(m, "ROOT", root)
    monkeypatch.setattr(m, "CFG", root / "settings.json")
    m.setup()
    yield m
    m.DB.close()


def test_owner_only(hub):
    m = hub
    node = m.conf()["local"]
    root = Path(m.S["project"])
    name = "example.md"
    grant = m.ws.grant(dict(node=node, files=[name], write=[name, "a.py"]))["grant"]

    def call(tool, **args):
        return m.ws.access(dict(grant=grant, tool="remote_" + tool, **args), node)

    assert call("list_files") == [name]
    assert call("get_structure")[name] > 0
    assert call("search_code", query="one workspace")
    with pytest.raises(ValueError):
        call("read_file", path="../hub.key")
    with pytest.raises(ValueError):
        m.ws.access(dict(grant=grant, tool="remote_list_files"), "other")
    old = call("read_file", path=name)
    with pytest.raises(ValueError):
        call("apply_patch", edits={name: "a"}, base={name: "stale"})
    rid = call(
        "apply_patch",
        edits={name: "changed", "a.py": "x=5"},
        base={name: old["sha256"], "a.py": "new"},
    )["run"]
    assert "changed" in call("get_diff", run=rid)["diff"]
    assert call("run_tests", run=rid)["checked"] == ["a.py"]
    assert call("get_logs", run=rid)["status"] == "ready"
    assert not (root / "a.py").exists()
    (root / name).write_text("manual")
    with pytest.raises(ValueError):
        m.merge(m.S["runs"][rid])
    assert (root / name).read_text() == "manual" and not (root / "a.py").exists()
    m.S["grants"][grant]["expires"] = 0
    with pytest.raises(ValueError):
        call("list_files")


def test_paths(hub):
    for bad in (
        "../a.txt",
        "/a.txt",
        "x/../b.py",
        "a/.git/config",
        "hello:there",
        "CON.md",
        "auth.json",
        "key.pem",
        "a\\b.py",
        "a/secret.env",
    ):
        with pytest.raises(ValueError):
            hub.ws.relative(bad)
    if sys.platform != "win32":
        f = Path(hub.S["project"]) / "f.txt"
        f.symlink_to(hub.CFG)
        with pytest.raises(ValueError):
            hub.safe(hub.S["project"], "f.txt")


def test_enroll(hub):
    m = hub
    ticket = json.loads(m.pair())["ticket"]
    req = dict(
        id=m.uid(),
        key=m.uid(),
        op="join",
        info=dict(name="worker", engines=["builtin"]),
    )
    m.worker(req, ticket)
    m.worker(req, ticket)
    with pytest.raises(ValueError):
        m.worker(dict(req, id=m.uid()), ticket)
    with pytest.raises(ValueError):
        m.worker(dict(req, op="poll"), "invalid")
    m.admin(dict(op="revoke", id=req["id"]))
    with pytest.raises(ValueError):
        m.worker(dict(req, op="poll"), req["key"])


def test_retry_review(hub):
    m = hub
    r = m.S["runs"][m.start(dict(goal="example", mode="team"))]
    m.complete(m.jobs(r)[0], '{"tasks":["one"]}')
    job = m.jobs(r)[1]
    job.update(status="busy", attempt=1, until=0)
    m.expire()
    assert job["status"] == "queue"
    m.complete(job, '{"ask":"review?"}')
    m.complete(m.jobs(r)[-1], '{"summary":"yes"}')
    assert "teammate_reply" in m.prompt(r, job)
    m.complete(job, '{"summary":"draft","edits":{"out.md":"alpha"}}')
    m.complete(m.jobs(r)[-1], '{"ok":false,"summary":"capitalize"}')
    m.complete(m.jobs(r)[-1], '{"summary":"fixed","edits":{"out.md":"Alpha"}}')
    m.complete(m.jobs(r)[-1], '{"ok":true,"summary":"done"}')
    assert r["status"] == "ready"
    m.merge(r)
    assert (Path(r["root"]) / "out.md").read_text() == "Alpha"


def test_blocks(hub, tmp_path):
    m = hub
    root = Path(m.S["project"])
    f = root / "sample.fbx"
    f.write_bytes(b"x" * m.ws.CHUNK + b"1")
    a = m.ws.pack(root, [f.name])
    f.write_bytes(b"x" * m.ws.CHUNK + b"2")
    b = m.ws.pack(root, [f.name])
    assert a[f.name][0] == b[f.name][0] and a[f.name][1] != b[f.name][1]
    m.ws.materialize(tmp_path / "copy", b, lambda d: m.ws.block(d).read_bytes())
    assert f.read_bytes() == (tmp_path / "copy" / f.name).read_bytes()
    with pytest.raises(ValueError):
        m.ws.materialize(tmp_path / "bad", b, lambda d: b"broken")
    r = m.S["runs"][
        m.start(dict(goal="check", mode="recipe", recipe="inventory", files=[f.name]))
    ]
    with pytest.raises(ValueError):
        m.ws.transfer(r, {}, dict(op="download", digest=a[f.name][1]))


def test_backup(hub, tmp_path, monkeypatch):
    from loomfleet import replica

    m = hub
    backup = tmp_path / "backup"
    key = tmp_path / "key"
    replica.snapshot(backup, key)
    new = (tmp_path / "restored").resolve()
    new.mkdir()
    m.DB.close()
    monkeypatch.setattr(m, "ROOT", new)
    monkeypatch.setattr(m, "CFG", new / "settings.json")
    replica.restore(backup, key)
    assert (new / "Project/example.md").exists()
    m.open_db()
    assert not m.S["auto"]
    assert m.S["project"] == str(new / "Project")


def test_verification_gate(hub):
    m = hub
    m.S["auto"] = True
    r = m.S["runs"][m.start(dict(mode="single", goal="generate", verify="syntax"))]
    m.complete(m.jobs(r)[0], '{"summary":"draft","edits":{"ok.json":"{}"}}')
    m.complete(m.jobs(r)[-1], '{"ok":true,"summary":"approved"}')
    f = Path(r["root"]) / "ok.json"
    assert not f.exists() and r["status"] == "working"
    j = m.jobs(r)[-1]
    assert j["kind"] == "recipe" and "ok.json" in m.loadfiles(r, "manifest")
    j.update(lease=m.uid(), attempt=1)
    m.complete(j, '{"manifest":{},"summary":"passed"}')
    assert f.read_text() == "{}" and r["status"] == "done"
