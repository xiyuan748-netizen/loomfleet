"""Phone consent, access boundaries, idempotent requests and queue controls."""

import json
import secrets
from pathlib import Path

import pytest

from loomfleet import mobile_tasks as tasks
from loomfleet.mobile_access import Access, session_key
from loomfleet.recipes import BUILTINS


class Phone:
    def __init__(self, access, peer="192.168.1.7"):
        self.access = access
        self.binding = secrets.token_hex(32)
        self.token = ""
        self.peer = peer

    def call(self, op, **params):
        result, cookie = self.access.request(
            dict(op=op, **params), self.token, self.binding, self.peer
        )
        if cookie:
            self.token = cookie[0]
        return result

    def enroll(self, workers, **params):
        window = self.access.operator(dict(op="mobile_begin"))["window"]
        challenge = self.call("pair", name="My phone")
        self.access.operator(
            dict(
                op="mobile_approve",
                window=window,
                code=challenge["code"],
                workers=workers,
                **params,
            )
        )
        return self.call("board")

    def start(self, mode, workers, **params):
        return self.call(
            "start", mode=mode, workers=workers, nonce=secrets.token_hex(16), **params
        )["id"]


@pytest.fixture
def phones(hub):
    m = hub
    uid = m.conf()["local"]
    other = m.uid()
    m.S["nodes"][other] = dict(
        name="Second",
        last=m.now(),
        engines=["builtin", "codex"],
        recipes=list(BUILTINS),
        hash="hidden",
    )
    m.S["nodes"][uid].update(
        last=m.now(), engines=["builtin", "claude"], recipes=list(BUILTINS)
    )
    m.S.update(
        auto=True, memory="Local workspace instructions", endpoint="hidden.internal"
    )
    m.expire()
    m.save()
    return m, Access(), uid, other


def test_operator_must_approve_exact_request(phones):
    m, a, uid, other = phones
    one, two = Phone(a), Phone(a)
    with pytest.raises(tasks.Denied, match="closed"):
        one.call("pair", name="Phone")
    window = a.operator(dict(op="mobile_begin"))["window"]
    code = one.call("pair", name="Phone")["code"]
    assert one.call("board")["code"] == code
    assert len(code) == 8 and two.call("pair", name="Tablet")["code"] != code
    assert "code" not in a.operator(dict(op="mobile_status"))
    with pytest.raises(tasks.Denied):
        one.start("probe", [uid])
    params = dict(op="mobile_approve", code=code, window=window, workers=[uid])
    with pytest.raises(ValueError, match="expired"):
        a.operator(dict(params, window="expired"))
    wrong = "0" * 8 if code != "0" * 8 else "1" * 8
    while wrong in {v["code"] for v in a.pending.values()}:
        wrong = f"{int(wrong) + 1:08d}"
    with pytest.raises(ValueError, match="did not match"):
        a.operator(dict(params, code=wrong))
    a.operator(params)
    with pytest.raises(ValueError, match="expired"):
        a.operator(params)
    with pytest.raises(tasks.Denied):
        two.call("board")
    old = one.token
    board = one.call("board")
    assert one.token != old and board["paired"] and set(board["nodes"]) == {uid}
    assert board["project"] == "" and not board["models"] and board["budget"] is None
    assert "queue" not in board and "waiting" not in board and "holds" not in board
    with pytest.raises(tasks.Denied):
        one.call("queue")
    assert all(
        s not in m.dump(board)
        for s in (str(m.ROOT), m.S["memory"], m.S["endpoint"], other, "claude", "codex")
    )
    for token, binding in ((old, one.binding), (one.token, two.binding)):
        with pytest.raises(tasks.Denied):
            a.request(dict(op="board"), token, binding, one.peer)
    a.operator(dict(op="mobile_revoke", ref=board["ref"]))
    with pytest.raises(tasks.Denied):
        one.call("board")
    assert a.empty()


def test_lifetime_project_and_browser_logout(phones, tmp_path):
    m, a, uid, other = phones
    phone = Phone(a)
    phone.enroll([uid])
    phone.call("leave")
    assert a.empty()
    phone.enroll([uid], hours=1)
    a.active[session_key(phone.token, phone.binding)]["deadline"] = 0
    with pytest.raises(tasks.Denied):
        phone.call("board")
    phone.enroll([uid])
    original = m.S["project"]
    alternate = tmp_path / "new-project"
    alternate.mkdir()
    for p in (str(alternate), original):
        m.admin(dict(op="settings", project=p, auto=False, memory=""))
    with pytest.raises(tasks.Denied):
        phone.call("board")
    assert a.empty()


def test_pending_expires_and_cannot_be_reused(phones):
    m, a, uid, other = phones
    phone = Phone(a)
    window = a.operator(dict(op="mobile_begin"))["window"]
    code = phone.call("pair", name="Test")["code"]
    a.deadline = 0
    with pytest.raises(ValueError, match="expired"):
        a.operator(dict(op="mobile_approve", window=window, code=code, workers=[uid]))
    assert a.empty()
    phone.enroll([uid])
    with pytest.raises(tasks.Denied):
        phone.call("pair", name="Expired")


@pytest.mark.parametrize(
    "action",
    [
        dict(op="budget", cap=None),
        dict(op="settings", auto=True, project="/"),
        dict(op="mobile_begin"),
        dict(op="pair_batch", count=3),
        dict(op="workspace"),
        dict(op="grant"),
        dict(op="catalog"),
        dict(op="show"),
        dict(op="merge"),
        dict(op="again"),
        dict(op="state"),
        dict(op="set_agents"),
    ],
)
def test_phone_has_no_operator_api(phones, action):
    m, a, uid, other = phones
    phone = Phone(a)
    phone.enroll([uid], manage=True, models=True)
    with pytest.raises(tasks.Denied):
        phone.call(**action)
    assert m.S["cap"] == 60 and not m.S["runs"]


def test_selection_and_server_side_constraints(phones):
    m, a, uid, other = phones
    phone = Phone(a)
    phone.enroll([uid], files=["example.md"])
    for request in (
        dict(mode="report", goal="Paid model", confirm_cost=True),
        dict(mode="probe", files=["example.md"]),
        dict(mode="recipe", recipe="inventory", files=["other.md"]),
        dict(mode="recipe", recipe="inventory", files=["example.md"], clone=True),
        dict(mode="recipe", recipe="inventory", files=["example.md"], target=other),
        dict(mode="recipe", recipe="custom", files=["example.md"]),
        dict(mode="sample", auto=True),
    ):
        with pytest.raises(tasks.Denied):
            phone.start(workers=[uid], **request)
    for workers in ([], [other], [uid, uid]):
        with pytest.raises(tasks.Denied):
            phone.start("sample", workers)
    with pytest.raises(tasks.Denied):
        phone.call("columns", path="other.csv")
    assert len(m.S["runs"]) == 0 and m.S["calls"] == 0
    sample = m.S["runs"][phone.start("sample", [uid])]
    assert sample["sample"] and sample["workers"] == [uid] and not sample["auto"]
    assert not m.claim(other, m.S["nodes"][other])
    run = m.S["runs"][
        phone.start("recipe", [uid], recipe="inventory", files=["example.md"])
    ]
    assert run["files"] == ["example.md"] and not run["auto"] and run["memory"] == ""


def test_project_visibility_and_controls_are_separate(phones):
    m, a, uid, other = phones
    phone, second, manager = Phone(a), Phone(a), Phone(a)
    phone.enroll([uid])
    second.enroll([other])
    manager.enroll([uid], manage=True)
    local = m.start(dict(mode="probe", goal="Local task", workers=[uid]))
    m.save()
    rid = phone.start("probe", [uid])
    assert len(manager.call("board")["runs"]) == 2
    assert second.call("board")["runs"] == []
    assert [r["id"] for r in phone.call("board")["runs"]] == [rid]
    for op in ("cancel", "board", "preview", "hold"):
        with pytest.raises(tasks.Denied):
            phone.call(op, id=local)
        with pytest.raises(tasks.Denied):
            second.call(op, id=rid)
    manager.call("hold", id=local, held=True)
    phone.call("hold", id=rid, held=True)
    assert phone.call("board", id=rid)["detail"]["jobs"][0]["reason"] == "task_paused"
    assert not m.claim(uid, m.S["nodes"][uid])
    assert not m.S["paused"]
    phone.call("hold", id=rid, held=False)
    assert m.claim(uid, m.S["nodes"][uid])["kind"] == "probe"
    phone.call("cancel", id=rid)
    assert m.S["runs"][rid]["status"] == "cancelled"
    with pytest.raises(tasks.Denied):
        phone.call("cancel", id=rid)
    m.admin(dict(op="hold", id=local, held=False))
    assert m.claim(uid, m.S["nodes"][uid])["kind"] == "probe"


def test_duplicate_mobile_submission_and_approval_revoked_mid_snapshot(
    phones, monkeypatch
):
    m, a, uid, other = phones
    phone = Phone(a)
    ref = phone.enroll([uid], files=["example.md"])["ref"]
    request = dict(
        mode="recipe",
        recipe="inventory",
        workers=[uid],
        files=["example.md"],
        nonce=secrets.token_hex(16),
    )
    first = phone.call("start", **request)
    assert phone.call("start", **dict(reversed(list(request.items())))) == first
    with pytest.raises(tasks.Denied, match="duplicate"):
        phone.call("start", **dict(request, recipe="duplicates"))
    prepare = tasks.ws.prepare_data

    def revoke(*args):
        data = prepare(*args)
        a.operator(dict(op="mobile_revoke", ref=ref))
        return data

    monkeypatch.setattr(tasks.ws, "prepare_data", revoke)
    with pytest.raises(tasks.Denied):
        phone.call("start", **dict(request, nonce=secrets.token_hex(16)))
    assert len(m.S["runs"]) == 1
    assert m.S["runs"][first["id"]]["status"] == "working"


def test_agent_consent_does_not_include_memory_writes_or_new_engines(phones):
    m, a, uid, other = phones
    phone = Phone(a)
    phone.enroll([uid], models=True, files=["example.md"])
    with pytest.raises(tasks.Denied, match="cost"):
        phone.start("report", [uid], goal="Test")
    with pytest.raises(tasks.Denied, match="agent"):
        phone.start("single", [uid], goal="Test", engine="codex", confirm_cost=True)
    rid = phone.start(
        "single", [uid], goal="Test", files=["example.md"], confirm_cost=True
    )
    worker = m.S["nodes"][uid]
    worker.update(engines=["builtin", "codex"])
    assert not m.claim(uid, worker) and not m.claim(other, m.S["nodes"][other])
    worker["engines"].append("claude")
    job = m.claim(uid, worker)
    assert job["engine"] == "claude" and m.S["memory"] not in job["prompt"]
    run = m.S["runs"][rid]
    m.complete(
        m.jobs(run)[0],
        json.dumps(dict(summary="draft", edits={"new.md": "A proposal"})),
    )
    assert m.claim(uid, worker)["kind"] == "review"
    m.complete(m.jobs(run)[1], json.dumps(dict(summary="reviewed", ok=True)))
    m.save()
    assert not (Path(m.S["project"]) / "new.md").exists()
    assert phone.call("board", id=rid)["detail"]["status"] == "ready"
    assert (
        phone.call("preview", id=rid, path="new.md", proposal=True)["text"]
        == "A proposal"
    )
    assert m.S["calls"] == 2 and m.S["cap"] == 60 and m.S["auto"]
    rerun = m.S["runs"][m.admin(dict(op="again", id=rid))["id"]]
    assert rerun["memory"] == "" and not rerun["auto"]
