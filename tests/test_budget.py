"""The dispatch counter never replaces provider-side rate or spending controls."""

import json
import time

import pytest


def worker(m, engines, local=True):
    uid = m.uid()
    secret = m.uid()
    ticket = json.loads(m.pair())["ticket"]
    m.worker(
        dict(
            op="join",
            id=uid,
            key=secret,
            info=dict(
                engines=["builtin", *engines],
                name="Desk",
                local_ollama=local,
                recipes=["inventory"],
            ),
        ),
        ticket,
    )
    return uid, m.S["nodes"][uid]


def test_persist_unlimited_without_clearing_counts(hub):
    m = hub
    m.expire()
    uid, n = worker(m, ["codex"])
    m.S["calls"] = 500
    rid = m.start(dict(mode="report", goal="status"))
    assert not m.claim(uid, n)
    assert m.describe(rid)["jobs"][0]["reason"] == "daily_limit"
    info = m.admin(dict(op="budget", cap=None))
    assert info["total"] == 500 and info["remaining"] is None
    m.save()
    m.DB.close()
    m.open_db()
    m.expire()
    assert m.admin(dict(op="board"))["budget"]["mode"] == "unlimited"
    assert m.claim(uid, m.S["nodes"][uid])["engine"] == "codex"
    assert m.S["calls"] == 501 and m.S["cap"] is None
    view = m.admin(dict(op="budget", cap=3000, unlimited_ollama=False))
    assert view["remaining"] == 2499
    assert view["by_engine"] == {"codex": 1}
    assert m.admin(dict(op="budget", cap=400))["remaining"] == 0


def test_only_compatible_local_models_exempt(hub):
    m = hub
    m.expire()
    assert m.admin(dict(op="budget"))["mode"] == "except_local"
    mixed, n = worker(m, ["codex", "ollama"])
    old, compat = worker(m, ["ollama"], local=False)
    m.S["calls"] = 60
    rid = m.start(dict(mode="single", goal="text", workers=[old]))
    assert not m.claim(old, compat)
    assert m.describe(rid)["jobs"][0]["reason"] == "daily_limit"
    m.start(dict(mode="single", goal="text", workers=[mixed]))
    assert m.claim(mixed, n)["engine"] == "ollama"
    counts = m.admin(dict(op="budget"))
    assert (
        counts["counted"] == 60
        and counts["total"] == 61
        and counts["local_ollama"] == 1
    )
    counts = m.admin(dict(op="budget", cap=61, unlimited_ollama=False))
    assert counts["counted"] == 61 and not m.claim(old, compat)
    m.admin(dict(op="budget", cap=62))
    assert m.claim(old, compat)["engine"] == "ollama"
    final = m.admin(dict(op="budget"))
    assert final["local_ollama"] == 1 and final["by_engine"] == {"ollama": 2}


def test_pause_keeps_file_work_and_rollover(hub, monkeypatch):
    m = hub
    m.expire()
    uid, n = worker(m, ["ollama"])
    m.S.update(calls=44, local_calls=42, model_dispatches={"ollama": 42})
    m.admin(dict(op="budget", cap=0))
    m.start(dict(mode="single", goal="private", engine="ollama"))
    m.start(dict(mode="recipe", recipe="inventory", files=["example.md"], goal="index"))
    assert m.claim(uid, n)["engine"] == "builtin"
    assert m.admin(dict(op="budget"))["total"] == 44
    monkeypatch.setattr(time, "strftime", lambda *_: "20991231")
    m.expire()
    info = m.admin(dict(op="budget"))
    assert info["mode"] == "paused"
    assert info["total"] == info["local_ollama"] == 0 and not info["by_engine"]


def test_no_implicit_unlimited_and_no_stale_overwrite(hub):
    m = hub
    for invalid in (-1, True, "unlimited", 1.25, 2**53):
        with pytest.raises(ValueError):
            m.admin(dict(op="budget", cap=invalid))
    assert m.admin(dict(op="budget"))["limit"] == 60
    m.admin(dict(op="budget", cap=1500))
    with pytest.raises(ValueError, match="another tab"):
        m.admin(dict(op="budget", cap=None, previous=["except_local", 60]))
    m.admin(dict(op="settings", project=m.S["project"], auto=False, memory="notes"))
    assert m.S["cap"] == 1500
    assert m.admin(dict(op="preferences"))["cap"] == 1500
