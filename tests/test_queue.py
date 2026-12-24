"""Queue explanations are live projections, never a change of assignment."""

import json

import pytest


@pytest.fixture()
def pool(hub, monkeypatch):
    m = hub
    now = m.now()
    monkeypatch.setattr(m, "now", lambda: now)
    local = m.conf()["local"]
    other = m.uid()
    for uid in (local, other):
        m.S["nodes"].setdefault(uid, {}).update(
            name="Private worker",
            last=now,
            engines=["builtin", "codex"],
        )
    return m, local, other


def query(m, op="queue", **args):
    return m.admin({"op": op, **args})


def test_steps_tasks_and_scoped_offline_wait(pool):
    m, local, other = pool
    t = m.now()
    rid = m.start({"mode": "probe", "goal": "Private task", "queue_timeout": 73})
    second = m.start({"goal": "Other", "workers": [other], "queue_timeout": 0})
    m.S["nodes"][other]["last"] = t - 31
    m.save()
    before = m.DB.total_changes
    report = query(m)
    assert report == {
        "now": t,
        "queued_tasks": 2,
        "queued_steps": 3,
        "running_steps": 0,
        "parallel": 0,
        "reasons": {"offline": 2, "dispatching": 1},
        "oldest_since": t,
        "next_deadline": t + 73,
    }
    assert all(
        key not in json.dumps(report)
        for key in (rid, second, local, other, "Private", m.S["project"])
    )
    board = query(m, "board")
    assert board["queue"] == report and board["holds"] == report["reasons"]
    waiting = board["waiting"]
    assert waiting[rid]["steps"] == 2 and waiting[rid]["worker"] == other
    assert waiting[second]["worker"] == other and waiting[second]["deadline"] is None
    assert waiting[second]["reason"] == "offline"
    assert m.describe(second)["jobs"][0]["worker"] == other
    m.save()
    assert m.DB.total_changes == before
    assert m.claim(local, m.S["nodes"][local])
    assert not m.claim(local, m.S["nodes"][local])
    assert query(m)["reasons"] == {"offline": 2}
    latest = query(m, "board")["waiting"]
    assert latest[rid]["running"] == 1 and latest[rid]["steps"] == 1
    assert latest[second]["running"] == 0
    m.S["nodes"][other]["last"] = t
    assert query(m)["reasons"] == {"dispatching": 2}


@pytest.mark.parametrize("same_worker,why", [(True, "busy"), (False, "parallel_limit")])
def test_parallel_and_occupied_deadline_preserve_reason(
    pool, monkeypatch, same_worker, why
):
    m, local, other = pool
    query(m, "limits", values={"parallel": 1})
    t = m.now()
    m.start({"mode": "probe", "goal": "Active", "target": local})
    assert m.claim(local, m.S["nodes"][local])
    rid = m.start(
        {
            "mode": "probe",
            "goal": "Queued",
            "target": local if same_worker else other,
            "queue_timeout": 5,
        }
    )
    report = query(m)
    assert report["running_steps"] == report["parallel"] == 1
    assert report["reasons"] == {why: 1}
    assert not m.claim(other, m.S["nodes"][other])
    query(m, "limits", values={"parallel": 0})
    assert query(m)["reasons"] == {("busy" if same_worker else "dispatching"): 1}
    query(m, "limits", values={"parallel": 1})
    monkeypatch.setattr(m, "now", lambda: t + 5)
    m.expire()
    assert m.describe(rid)["error"] == "Queue deadline reached: " + why
    assert query(m)["queued_tasks"] == 0 and query(m)["running_steps"] == 1


def test_wait_priority_uses_oldest_step_after_retry(pool):
    m, _local, _other = pool
    rid = m.start({"mode": "probe", "goal": "Two"})
    first, second = m.jobs(m.S["runs"][rid])
    first.update(queued=m.now(), after=m.now() + 3)
    second.update(queued=m.now() - 10)
    wait = query(m, "board")["waiting"][rid]
    assert wait["reason"] == "dispatching" and wait["worker"] == second["target"]
    assert wait["since"] == m.now() - 10 and wait["steps"] == 2
    assert query(m)["reasons"] == {"retry_delay": 1, "dispatching": 1}
    assert query(m)["next_deadline"] == m.now() - 10 + 86400


def test_queued_filter_search_order_and_new_policy(pool, monkeypatch):
    m, _local, other = pool
    t = m.now()
    query(m, "limits", values={"queue_seconds": 0})
    unlimited = m.start({"goal": "Straße unlimited", "mode": "probe"})
    query(m, "limits", values={"queue_seconds": 73})
    deadline = m.start({"goal": "Straße default", "mode": "probe"})
    urgent = m.start({"goal": "Cutoff", "target": other, "queue_timeout": 11})
    closed = m.start({"goal": "Cutoff", "target": other})
    m.stop(m.S["runs"][closed], "")
    m.save()
    m.DB.close()
    m.open_db()

    def page(op="history", **args):
        return query(m, op, filter="queued", **args)

    all_tasks = page("browse_history")
    assert all_tasks == page()
    assert [r["id"] for r in all_tasks["runs"]] == [urgent, deadline, unlimited]
    assert [r["queue"]["steps"] for r in all_tasks["runs"]] == [1, 2, 2]
    assert page(limit=1, offset=1)["runs"][0]["id"] == deadline
    assert page(q="STRASSE", limit=1)["total"] == 2
    assert page(q="STRASSE", limit=1)["runs"][0]["id"] == deadline
    assert page(q=unlimited.upper())["runs"][0]["id"] == unlimited
    assert page(q="absent", offset=99) == {"offset": 0, "total": 0, "runs": []}
    monkeypatch.setattr(m, "now", lambda: t + 73)
    m.expire()
    last = page(limit=1, offset=2)
    assert last["offset"] == 0 and last["total"] == 1
    assert last["runs"][0]["id"] == unlimited
    assert query(m)["next_deadline"] is None
    m.stop(m.S["runs"][unlimited], "")
    assert query(m)["oldest_since"] is None
    assert not page()["runs"]


def test_pauses_and_model_budget_do_not_hide_local_tools(pool):
    m, local, other = pool
    query(m, "budget", cap=1)
    m.S["calls"] = 1
    rid = m.start({"goal": "Plan", "workers": [other]})
    m.start({"mode": "probe", "goal": "Check", "target": local})
    assert query(m)["reasons"] == {"daily_limit": 1, "dispatching": 1}
    m.S["paused"] = True
    m.S["runs"][rid]["held"] = True
    assert query(m)["reasons"] == {"fleet_paused": 1, "task_paused": 1}
    m.S["paused"] = False
    m.S["runs"][rid]["held"] = False
    m.S["nodes"][other]["paused"] = True
    assert query(m)["reasons"] == {"worker_paused": 1, "dispatching": 1}
    assert m.claim(local, m.S["nodes"][local])
    assert query(m)["reasons"] == {"worker_paused": 1}
    assert m.S["calls"] == 1


def test_order_does_not_change_a_mixed_worker_pool(pool):
    m, local, other = pool
    from loomfleet import scheduling

    rid = m.start({"goal": "Mixed", "workers": [local, other]})
    run = m.S["runs"][rid]
    job = m.jobs(run)[0]
    m.S["nodes"][other].update(engines=["builtin", "ollama"], local_ollama=True)
    m.S.update(calls=1, cap=1, unlimited_ollama=True)
    run["phone_engines"] = {local: ["codex"], other: ["ollama"]}

    def why(*busy):
        return scheduling.reason(job, run, m.S, m.now(), set(busy))

    for order in ([other, local], [local, other]):
        run["workers"] = order
        assert why() == "dispatching"
        assert why(other) == "busy"
        run["phone_engines"][other] = []
        assert why() == "daily_limit"
        run["phone_engines"][other] = ["ollama"]
    run["workers"] = [local]
    job["target"] = other
    assert why() == "no_workers"
    job["target"] = local
    m.S["nodes"][local]["revoked"] = True
    assert why() == "no_workers"


def test_queued_filter_does_not_disclose_prior_assignments(pool):
    m, local, other = pool
    rid = m.start({"goal": "Scoped retry", "workers": [local, other]})
    run = m.S["runs"][rid]
    assert m.claim(local, m.S["nodes"][local])
    job = m.jobs(run)[0]
    m.retry(job, "Temporary failure")
    entry = query(m, "history", filter="queued")["runs"][0]["queue"]
    assert entry["worker"] is None and entry["reason"] == "retry_delay"
    assert "lease" not in entry and "node" not in entry
    assert entry["deadline"] == job["queued"] + run["queue_timeout"]
