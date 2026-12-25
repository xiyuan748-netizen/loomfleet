"""Offline tests for device trust, frozen permissions and durable receipts."""

import json
import os
import secrets
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from loomfleet import mobile_relay as relay
from loomfleet import mobile_trust as trust
from loomfleet.mobile_access import Access
from loomfleet.mobile_tasks import Denied

URL = "wss://loomfleet-test.example.workers.dev/v1"


class Handset:
    def __init__(self, hub):
        self.hub = hub
        self.id = hub.conf()["local"]
        self.binding = secrets.token_hex(32)
        self.token = ""
        self.api = Access()
        self.key = Ed25519PrivateKey.generate()
        self.pub = relay.encode(self.key.public_key().public_bytes_raw())
        hub.S["nodes"][self.id].update(engines=["builtin", "codex"], last=hub.now())

    def send(self, op, **kwargs):
        result, updated = self.api.request(
            dict(op=op, **kwargs), self.token, self.binding, relay.LABEL
        )
        if updated:
            self.token = updated[0]
        return result

    def prepare(self, trusted=True):
        self.api.begin()
        relay.provision(self.hub.ROOT / "phone-relay.json", URL)
        config = relay.load()
        self.api.enrollment = {
            "room": secrets.token_hex(16),
            "identity": {
                "seed": relay.encode(os.urandom(32)),
                "leaf": "private-test-leaf",
            },
            "peer": "pinned-phone",
            "provider": trust.provider(config),
        }
        challenge = self.send("pair", name="Test", device=self.pub)
        status = self.api.operator({"op": "mobile_status"})
        assert status["can_trust"] and self.pub not in json.dumps(status)
        return {
            "op": "mobile_approve",
            "window": status["window"],
            "code": challenge["code"],
            "trusted": trusted,
            "hours": 0 if trusted else 1,
            "workers": [self.id],
            "files": ["example.md"],
            "models": True,
            "manage": False,
        }

    def enroll(self, trusted=True):
        self.api.operator(self.prepare(trusted))
        assert not trust.restore()
        return self.send("board")

    def reopen(self):
        self.api.close()
        self.api = Access()
        self.binding = secrets.token_hex(32)
        self.token = secrets.token_urlsafe(32)
        self.api.resume(trust.restore(), self.token, self.binding)
        return self.send("board")


def test_only_local_approval_can_grant_trust(hub):
    phone = Handset(hub)
    phone.api.begin()
    with pytest.raises(Denied, match="invalid"):
        phone.send("pair", name="A", device=phone.pub)
    code = phone.send("pair", name="A")["code"]
    with pytest.raises(ValueError):
        phone.api.operator(
            {
                "op": "mobile_approve",
                "window": phone.api.window,
                "code": code,
                "workers": [phone.id],
                "trusted": True,
            }
        )
    assert not trust.restore()
    phone.api.close()
    assert not Handset(hub).enroll(False)["trusted"]
    assert not trust.restore()


def test_restore_after_restart_and_no_new_permissions(hub):
    phone = Handset(hub)
    hub.S.update(auto=True, autonomous=True)
    command = phone.prepare()
    for options in [{"hours": 2}, {"until_disconnect": True}, {"trusted": "yes"}]:
        with pytest.raises(ValueError):
            phone.api.operator(command | options)
    phone.api.operator(command)
    assert not trust.restore()
    first = phone.send("board")
    assert "autonomous" in first and not first["autonomous"]
    assert hub.S["autonomous"] and hub.S["auto"]
    assert first["paired"] and first["trusted"] and first["expires"] is None
    assert first["phone_grant"].startswith("lf2.") and phone.pub in first["phone_grant"]
    assert "phone_grant" not in phone.send("board")
    snapshot = trust.restore()
    assert snapshot["scope"]["ref"] == first["ref"]
    assert not any(
        k in snapshot["scope"]
        for k in ("token", "binding", "receipts", "device", "claim_by")
    )
    assert all(
        k not in json.dumps(phone.api.operator({"op": "mobile_status"}))
        for k in (
            snapshot["identity"]["seed"],
            phone.pub,
            first["phone_grant"],
            phone.token,
        )
    )
    assert all(
        k not in json.dumps(hub.admin({"op": "board"}))
        for k in (
            snapshot["identity"]["seed"],
            phone.pub,
            first["phone_grant"],
            phone.token,
        )
    )
    original = phone.token
    request = {"mode": "probe", "workers": [phone.id], "nonce": secrets.token_hex(16)}
    created = phone.send("start", **request)
    phone.api.close()
    hub.DB.close()
    hub.open_db()
    hub.S["nodes"][phone.id]["engines"].append("other")
    again = phone.reopen()
    assert again["ref"] == first["ref"] and again["trusted"] and original != phone.token
    assert again["nodes"][phone.id]["engines"] == ["codex"] and not again["manage"]
    assert again["files"] == first["files"] and "phone_grant" not in again
    assert phone.send("start", **request) == created and len(hub.S["runs"]) == 1
    with pytest.raises(Denied, match="duplicate"):
        phone.send("start", **dict(request, mode="sample"))
    with pytest.raises(Denied):
        phone.send("settings", auto=True)
    with pytest.raises(Denied):
        phone.send("merge", id=created["id"])
    with pytest.raises(Denied):
        phone.api.request({"op": "board"}, original, phone.binding, relay.LABEL)


@pytest.mark.parametrize("trusted", [True, False])
def test_phone_never_inherits_desktop_delivery(trusted, hub):
    hub.S.update(auto=True, autonomous=True)
    phone = Handset(hub)
    phone.enroll(trusted)
    if trusted:
        phone.reopen()
    request = {
        "mode": "single",
        "goal": "Mock request",
        "workers": [phone.id],
        "engine": "codex",
        "confirm_cost": True,
        "nonce": secrets.token_hex(16),
    }
    with pytest.raises(Denied):
        phone.send("start", **request, autonomous=True)
    task = phone.send("start", **request)
    run = hub.S["runs"][task["id"]]
    assert not run["auto"] and not run.get("autonomous")
    assert hub.S["auto"] and hub.S["autonomous"]
    with pytest.raises(Denied):
        phone.send("merge", id=task["id"])


@pytest.mark.parametrize("event", ["leave", "revoke", "change", "stop"])
def test_stop_or_change_removes_trust(hub, event, tmp_path):
    phone = Handset(hub)
    ref = phone.enroll()["ref"]
    record = trust.restore()
    assert not trust.forget("another-id")
    assert phone.reopen()["trusted"]
    if event == "leave":
        phone.send("leave")
    elif event == "revoke":
        phone.api.operator({"op": "mobile_revoke", "ref": ref})
    elif event == "stop":
        import asyncio

        from loomfleet.mobile import Service

        asyncio.run(Service().control({"op": "mobile_stop"}))
    else:
        root = hub.S["project"]
        other = tmp_path / "other"
        other.mkdir()
        for project in (str(other), root):
            hub.admin(
                {"op": "settings", "project": project, "auto": False, "memory": ""}
            )
    assert not trust.restore() and not (hub.ROOT / trust.FILE).exists()
    with pytest.raises(ValueError):
        Access().resume(record, phone.token, phone.binding)
    assert phone.api.empty()
    hub.DB.close()
    hub.open_db()
    assert not trust.restore()


def test_profile_pairing_file_must_be_private_and_bound_to_controller(hub, tmp_path):
    phone = Handset(hub)
    phone.enroll()
    profile = hub.ROOT / trust.FILE
    assert trust.restore()
    raw = profile.read_bytes()
    assert raw and "seed" in raw.decode()
    if os.name == "posix":
        assert profile.stat().st_mode & 0o077 == 0
        profile.chmod(0o644)
        assert trust.restore() is None
        profile.chmod(0o600)
    profile.write_bytes(raw + b" ")
    assert not trust.restore()
    profile.write_bytes(raw)
    if os.name == "posix":
        target = Path(tmp_path / "old")
        profile.rename(target)
        profile.symlink_to(target)
        assert not trust.restore()
        profile.unlink()
        target.rename(profile)
    assert trust.restore()
    (hub.ROOT / "phone-relay.json").unlink()
    relay.provision(hub.ROOT / "phone-relay.json", URL)
    assert not trust.restore()
    assert trust.forget()


def test_cli_project_change_discards_grant_before_listener_start(
    hub, tmp_path, monkeypatch
):
    import argparse
    import asyncio

    from loomfleet import lifecycle, server

    phone = Handset(hub)
    phone.enroll()
    assert trust.restore()
    next_project = tmp_path / "second"
    next_project.mkdir()

    async def start(on_ready, on_bound):
        on_bound()
        assert "trusted_phone" not in hub.S
        assert not (hub.ROOT / trust.FILE).exists()

    monkeypatch.setattr(server, "run", start)
    args = argparse.Namespace(
        project=str(next_project), host="", no_worker=True, headless=True
    )
    asyncio.run(lifecycle.serve_hub(args))
    assert Path(hub.S["project"]) == next_project.resolve()


@pytest.mark.parametrize("trusted", [True, False])
def test_explicit_phone_delivery_survives_only_approved_scope(trusted, hub):
    hub.S.update(auto=True, autonomous=True)
    phone = Handset(hub)
    approval = phone.prepare(trusted)
    for invalid in [{"models": False}, {"allow_delivery": "yes"}]:
        with pytest.raises(ValueError):
            phone.api.operator(approval | {"allow_delivery": True} | invalid)
    hub.S["autonomous"] = False
    with pytest.raises(ValueError):
        phone.api.operator(approval | {"allow_delivery": True})
    hub.S["autonomous"] = True
    phone.api.operator(approval | {"allow_delivery": True})
    board = phone.send("board")
    assert board["autonomous"] is True
    if trusted:
        assert phone.reopen()["autonomous"] is True
    hub.S["autonomous"] = False
    assert not phone.send("board")["autonomous"]
    hub.S["autonomous"] = True
    args = dict(
        mode="single", workers=[phone.id], goal="Prepare a note", confirm_cost=True
    )
    with pytest.raises(Denied):
        phone.send("start", nonce=secrets.token_hex(16), allow_delivery=True, **args)

    def stage(name):
        request = args | {"nonce": secrets.token_hex(16)}
        rid = phone.send("start", **request)["id"]
        assert phone.send("start", **request)["id"] == rid
        r = hub.S["runs"][rid]
        assert r["autonomous"] and r["auto"]
        hub.complete(
            hub.jobs(r)[-1], hub.dump({"summary": "made", "edits": {name: "approved"}})
        )
        assert r["status"] == "working" and hub.jobs(r)[-1]["kind"] == "review"
        return r

    root = Path(hub.S["project"])
    r = stage("phone-approved.md")
    assert not (root / "phone-approved.md").exists()
    hub.complete(hub.jobs(r)[-1], hub.dump({"summary": "reviewed", "ok": True}))
    assert r["status"] == "done" and r["merged"]
    assert (root / "phone-approved.md").read_text() == "approved"
    r = stage("revoked.md")
    phone.api.operator({"op": "mobile_revoke", "ref": board["ref"]})
    hub.complete(hub.jobs(r)[-1], hub.dump({"summary": "late review", "ok": True}))
    assert r["status"] == "failed" and not (root / "revoked.md").exists()


def test_expired_temporary_phone_cannot_deliver(hub):
    hub.S.update(auto=True, autonomous=True)
    phone = Handset(hub)
    phone.api.operator(phone.prepare(False) | {"allow_delivery": True})
    phone.send("board")
    rid = phone.send(
        "start",
        mode="team",
        goal="edit",
        workers=[phone.id],
        nonce=secrets.token_hex(16),
        confirm_cost=True,
    )["id"]
    r = hub.S["runs"][rid]
    from loomfleet import autodelivery

    assert r["auto"] and autodelivery.authorized(r)
    next(iter(phone.api.active.values()))["deadline"] = 0
    assert not autodelivery.authorized(r)
