"""Regression tests for long-lived hubs and constrained delegation."""

import json
import sqlite3

import pytest


def join(m, engines=("codex", "builtin"), recipes=("inventory",)):
    uid = m.uid()
    secret = m.uid()
    ticket = json.loads(m.pair())["ticket"]
    m.worker(
        dict(
            id=uid,
            op="join",
            key=secret,
            info=dict(name="Worker", engines=list(engines), recipes=list(recipes)),
        ),
        ticket,
    )
    return uid, secret


def restart(m):
    m.save()
    m.DB.close()
    m.open_db()


def test_upgrade_and_reopen(hub, tmp_path):
    m = hub
    from loomfleet import storage

    path = tmp_path / "legacy.db"
    runs = {"42": dict(id="42", status="working", goal="Old")}
    jobs = {"1": dict(id="1", run="42", status="queue")}
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE mesh(id integer primary key,data text)")
    db.execute(
        "INSERT INTO mesh VALUES(1,?)",
        (json.dumps(dict(runs=runs, jobs=jobs, project="Old project")),),
    )
    db.commit()
    db.close()
    db, s = storage.open_store(path, m.default_state())
    assert s["project"] == "Old project"
    assert s["runs"]["42"]["goal"] == "Old"
    assert s["jobs"].children("42") == list(jobs.values())
    assert (tmp_path / "pre-v3.sqlite").exists()
    s["runs"]["42"].update(status="done", summary="New")
    s["jobs"]["1"]["status"] = "done"
    storage.commit(db, s)
    old = db.total_changes
    storage.commit(db, s)
    assert db.total_changes == old
    db.close()
    db, s = storage.open_store(path, m.default_state())
    assert not s["runs"].active()
    assert s["runs"].recent()[0]["summary"] == "New"
    db.close()


def test_history_is_paginated_and_older_results_are_addressable(hub):
    m = hub
    for i in range(233):
        k = str(i)
        m.S["runs"][k] = dict(id=k, status="done", goal="case " + k)
    restart(m)
    assert len(m.state()["runs"]) == 100
    assert m.state()["run_count"] == 233
    assert m.admin(dict(op="inspect", id="1"))["goal"] == "case 1"
    assert [
        r["id"] for r in m.admin(dict(op="history", limit=2, offset=100))["runs"]
    ] == ["132", "131"]
    assert not m.S["runs"]._cache


def test_private_pool_covers_every_job_even_after_reload(hub):
    m = hub
    allowed, secret = join(m)
    other, _ = join(m)
    rid = m.start(dict(mode="team", goal="private", workers=[allowed]))
    restart(m)
    for output in (
        '{"tasks":["edit"]}',
        '{"ask":"help"}',
        '{"summary":"advice"}',
        '{"summary":"done","edits":{}}',
        '{"summary":"approved","ok":true}',
    ):
        assert m.claim(other, m.S["nodes"][other]) == {}
        response = m.claim(allowed, m.S["nodes"][allowed])
        m.worker(
            dict(
                id=allowed,
                op="result",
                job=response["id"],
                lease=response["lease"],
                out=output,
            ),
            secret,
        )
        restart(m)
    result = m.describe(rid)
    assert result["status"] == "done" and len(result["jobs"]) == 4
    assert all("lease" not in j and j["node"] == allowed for j in result["jobs"])


def test_queue_conditions_and_expiry(hub, monkeypatch):
    m = hub
    t = m.now()
    machine, _ = join(m, engines=["builtin"])
    rid = m.start(dict(goal="brief", queue_timeout=120, workers=[machine]))

    def why():
        return m.describe(rid)["jobs"][0]["reason"]

    assert why() == "missing_model"
    m.S["paused"] = True
    assert why() == "fleet_paused"
    m.S["paused"] = False
    m.S["nodes"][machine]["paused"] = True
    assert why() == "worker_paused"
    m.S["nodes"][machine]["paused"] = False
    m.S["cap"] = 0
    assert why() == "daily_limit"
    m.S["cap"] = 20
    monkeypatch.setattr(m, "now", lambda: t + 41)
    assert why() == "offline"
    monkeypatch.setattr(m, "now", lambda: t + 125)
    m.expire()
    restart(m)
    assert m.describe(rid)["status"] == "failed"
    assert "offline" in m.describe(rid)["error"]
    with pytest.raises(ValueError):
        m.start(dict(goal="oops", workers=["unknown"]))


def test_worker_pause_keeps_the_lease_and_waits_for_the_same_machine(hub):
    m = hub
    uid, key = join(m, engines=["builtin"])
    other, _ = join(m, engines=["builtin"])
    create = dict(goal="Check worker", mode="probe", target=uid)
    first = m.start(create)
    second = m.start(create)
    current = m.claim(uid, m.S["nodes"][uid])

    def board():
        return m.admin({"op": "board"})["nodes"][uid]

    # Two consoles observed an accepting worker before either operator paused.
    for _ in range(2):
        m.admin(dict(op="disable", id=uid, paused=True))
        node = board()
        assert node["paused"] and node["busy"] and node["online"]
        assert m.describe(second)["jobs"][0]["reason"] == "worker_paused"
    m.worker(
        dict(
            op="result",
            id=uid,
            job=current["id"],
            lease=current["lease"],
            out=json.dumps(dict(digest=m.sha(current["prompt"].encode()))),
        ),
        key,
    )
    assert m.describe(first)["status"] == "done"
    assert board()["paused"] and not board()["busy"]
    restart(m)
    for worker in (uid, other):
        assert not m.claim(worker, m.S["nodes"][worker])
    for _ in range(2):
        m.admin(dict(op="disable", id=uid, paused=False))
        assert not board()["paused"]
    assert m.claim(uid, m.S["nodes"][uid])["id"] == m.describe(second)["jobs"][0]["id"]
    assert board()["busy"] and not board()["paused"]


def test_worker_pause_validates_explicit_requests_and_accepts_legacy_toggles(hub):
    m = hub
    uid, _ = join(m)
    command = dict(op="disable", id=uid)
    node = m.S["nodes"][uid]
    for value in (None, "false", "true", 1, 0, [], {}):
        with pytest.raises(ValueError, match="boolean"):
            m.admin(dict(command, paused=value))
        assert not node["paused"]
    m.admin(command)
    assert node["paused"]
    m.admin(command)
    assert not node["paused"]
    m.admin(dict(op="revoke", id=uid))
    with pytest.raises(ValueError, match="revoked"):
        m.admin(dict(command, paused=False))


def test_old_result_cannot_complete_reassigned_job(hub, monkeypatch):
    m = hub
    a, secret = join(m)
    b, key = join(m)
    rid = m.start(dict(mode="report", goal="brief"))
    j = m.claim(a, m.S["nodes"][a])
    t = m.now()
    monkeypatch.setattr(m, "now", lambda: t + 65)
    m.expire()
    monkeypatch.setattr(m, "now", lambda: t + 74)
    new = m.claim(b, m.S["nodes"][b])
    assert new["id"] == j["id"] and new["lease"] != j["lease"]
    stale = m.worker(
        dict(op="result", id=a, job=j["id"], lease=j["lease"], out="{}"), secret
    )
    assert stale == {"stop": True}
    assert m.describe(rid)["jobs"][0]["node"] == b
    m.worker(
        dict(
            op="result",
            id=b,
            job=j["id"],
            lease=new["lease"],
            out='{"edits":{},"summary":"ok"}',
        ),
        key,
    )
    m.admin(dict(op="cancel", id=rid))
    assert not m.S["jobs"].active()


def test_disable_merge_before_review_respected(hub):
    m = hub
    m.S["auto"] = True
    rid = m.start(dict(mode="single", goal="write"))
    r = m.S["runs"][rid]
    m.complete(m.jobs(r)[0], '{"summary":"draft","edits":{"ok.json":"{}"}}')
    m.S["auto"] = False
    m.complete(m.jobs(r)[1], '{"ok":true,"summary":"approved"}')
    assert r["status"] == "ready" and not (m.ROOT / "Project" / "ok.json").exists()
