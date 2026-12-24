"""Operator-defined ceilings, explicit indefinite grants and lifecycle boundaries."""

import secrets
from pathlib import Path

import pytest

from loomfleet import limits
from loomfleet.mobile_access import Access


def change(m, **values):
    return m.admin(dict(op="limits", values=values))


def grant(m, **kwargs):
    return m.admin(
        dict(
            op="grant",
            node=m.conf()["local"],
            files=kwargs.pop("files", ["example.md"]),
            **kwargs,
        )
    )["grant"]


def test_limits_atomic_and_persisted(hub):
    m = hub
    old = m.admin(dict(op="limits"))
    assert old == limits.DEFAULTS and m.admin(dict(op="board"))["limits"] == old
    for args in [
        dict(files=True),
        dict(invite_hours=0),
        dict(files=-1),
        dict(files=None),
        dict(other=1),
        dict(total_bytes=9.5),
        dict(grant_hours=10**12),
    ]:
        with pytest.raises(ValueError):
            change(m, **args)
    new = change(m, files=99, parallel=1, queue_seconds=0, invite_hours=3)
    assert new["files"] == 99 and old["files"] == 50
    with pytest.raises(ValueError):
        m.admin(dict(op="limits", previous=old, values=dict(files=1)))
    m.save()
    m.DB.close()
    m.open_db()
    assert m.admin(dict(op="limits")) == new
    import json

    assert abs(json.loads(m.pair())["expires"] - m.now() - 10800) < 3


def test_permanent_only_by_explicit_consent(hub, monkeypatch):
    m = hub
    for data in [dict(permanent=True), dict(ttl=86401), dict(ttl=0), dict(ttl=True)]:
        with pytest.raises(ValueError):
            grant(m, **data)
    change(m, grant_hours=48)
    short = grant(m, ttl=172800)
    with pytest.raises(ValueError):
        grant(m, ttl=172801)
    change(m, grant_hours=0)
    for data in [
        dict(permanent=True, ttl=0),
        dict(permanent=1),
        dict(ttl=-1),
        dict(ttl=0),
    ]:
        with pytest.raises(ValueError):
            grant(m, **data)
    forever = grant(m, permanent=True)
    default = grant(m)
    assert m.S["grants"][default]["expires"] is not None
    m.save()
    m.DB.close()
    m.open_db()
    now = m.now()
    monkeypatch.setattr(m, "now", lambda: now + 200000)
    assert [g["id"] for g in m.admin(dict(op="grants"))] == [forever]

    def access(ref):
        return m.admin(dict(op="workspace", grant=ref, tool="remote_list_files"))

    assert access(forever) == ["example.md"]
    with pytest.raises(ValueError):
        access(short)
    m.admin(dict(op="drop", grant=forever))
    with pytest.raises(ValueError):
        access(forever)


def test_file_limits_search_and_scope(hub):
    m = hub
    root = Path(m.S["project"])
    files = [f"file{i}.md" for i in range(51)]
    for file in files:
        (root / file).write_text("x" * 24000)
    with pytest.raises(ValueError):
        grant(m, files=files)
    change(m, files=51)
    with pytest.raises(ValueError):
        grant(m, files=files)
    change(m, total_bytes=0, search_hits=2, search_chars=5)
    ref = grant(m, files=files)

    def search():
        return m.admin(
            dict(op="workspace", grant=ref, tool="remote_search_code", query="x")
        )

    rows = search()
    assert len(rows) == 2 and rows[0]["text"] == "xxxxx"
    change(m, file_bytes=0)
    (root / files[0]).write_text("x" * 260000)
    with pytest.raises(ValueError):
        search()
    grant(m, files=files)
    change(m, files=0)
    with pytest.raises(ValueError):
        grant(m, files=["../unapproved.md"])
    with pytest.raises(ValueError):
        grant(m, files=[files[0], files[0]])
    change(m, file_bytes=3)
    with pytest.raises(ValueError):
        grant(m, files=files[:1])


def test_session_does_not_become_an_indefinite_device_key(hub):
    m = hub
    access = Access()
    window = access.operator(dict(op="mobile_begin"))["window"]
    binding = secrets.token_hex(32)
    peer = "127.0.0.1"
    result, (token, _) = access.request(dict(op="pair", name="Test"), "", binding, peer)
    approval = dict(
        op="mobile_approve",
        window=window,
        workers=[m.conf()["local"]],
        code=result["code"],
    )
    for hours in (0, 25, True):
        with pytest.raises(ValueError):
            access.operator(dict(**approval, hours=hours))
    change(m, phone_hours=0, phones=1)
    with pytest.raises(ValueError):
        access.operator(dict(**approval, hours=0))
    access.operator(dict(**approval, hours=0, until_disconnect=True))
    result, (token, age) = access.request(dict(op="board"), token, binding, peer)
    assert result["paired"] and age is None and result["expires"] is None
    with pytest.raises(ValueError):
        access.begin()
    with pytest.raises(ValueError):
        access.request(dict(op="limits", values={"files": 0}), token, binding, peer)
    assert m.admin(dict(op="limits"))["files"] == 50
    access.close()
    with pytest.raises(ValueError):
        access.request(dict(op="board"), token, binding, peer)


def test_queue_no_deadline_and_dispatch_limit(hub, monkeypatch):
    m = hub
    change(m, queue_seconds=0, parallel=1)
    uid = m.conf()["local"]
    other = m.uid()
    for key in (uid, other):
        m.S["nodes"].setdefault(key, {}).update(
            name="Fixture", last=m.now(), engines=["builtin"]
        )
    first = m.start(dict(mode="probe", goal="A", target=uid))
    second = m.start(dict(mode="probe", goal="B", target=other))
    epoch = m.now()
    monkeypatch.setattr(m, "now", lambda: epoch + 999999)
    m.expire()
    assert all(m.S["runs"][key]["status"] == "working" for key in (first, second))
    assert m.claim(uid, m.S["nodes"][uid])
    assert not m.claim(other, m.S["nodes"][other])
    change(m, parallel=0)
    assert m.claim(other, m.S["nodes"][other])


def test_proposals_and_local_limits(hub):
    m = hub
    cfg = m.admin(dict(op="set_agents", agent_seconds=0, max_input_mib=256))
    assert cfg["agent_seconds"] == 0 and cfg["max_input_mib"] == 256
    with pytest.raises(ValueError):
        m.admin(dict(op="set_agents", agent_seconds=-1))
    edits = {f"file{i}.md": "hello" for i in range(31)}
    with pytest.raises(ValueError):
        m.validate(edits)
    change(m, proposal_files=0)
    m.validate(edits)
    change(m, proposal_bytes=10)
    with pytest.raises(ValueError):
        m.validate(edits)
    m.validate(edits, staged=True)
    with pytest.raises(SyntaxError):
        m.validate({"bad.py": "bad = "}, staged=True)


def test_worker_limit_keeps_unredeemed_ticket(hub):
    import json

    m = hub
    change(m, workers=1)
    ticket = json.loads(m.pair())["ticket"]
    join = dict(
        op="join", id=m.uid(), key=m.uid(), info=dict(name="Test", engines=["builtin"])
    )
    with pytest.raises(ValueError, match="Worker limit"):
        m.worker(join, ticket)
    change(m, workers=2)
    assert m.worker(join, ticket) == {}
    change(m, workers=1)
    assert m.worker(join, ticket) == {}


def test_model_schema_respects_policy():
    import json

    from loomfleet import localmodel

    data = json.dumps(
        {"files": [dict(path=f"{i}.md", content="ok") for i in range(31)]}
    )
    with pytest.raises(ValueError):
        localmodel.canonical(data)
    assert len(json.loads(localmodel.canonical(data, 0))["edits"]) == 31
    assert (
        "maxItems"
        not in localmodel.schema("work", proposal_files=0)["properties"]["files"]
    )
    assert (
        localmodel.schema("work", proposal_files=35)["properties"]["files"]["maxItems"]
        == 35
    )


def test_queue_timeout_inherits_exact_default_and_preserves_overrides(hub):
    m = hub

    def start(**options):
        rid = m.start(dict(mode="probe", goal="Check deadline", **options))
        return m.S["runs"][rid]

    change(m, queue_seconds=73)
    first = start()
    assert first["queue_timeout"] == 73
    assert start(queue_timeout=0)["queue_timeout"] == 0
    assert start(queue_timeout=21600)["queue_timeout"] == 21600
    change(m, queue_seconds=0)
    assert first["queue_timeout"] == 73
    assert start()["queue_timeout"] == 0
    for invalid in (-1, None, True, 2**31):
        with pytest.raises(ValueError):
            start(queue_timeout=invalid)
