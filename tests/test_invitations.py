"""Single-use invitations, partial handoff and selective expiry on a local hub."""

import io
import json
import zipfile

import pytest

from loomfleet import node


def make(m, count=2):
    raw = m.admin(dict(op="pair_batch", count=count))
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        assert archive.testzip() is None
        names = archive.namelist()
        assert len(set(names)) == len(names) == count
        items = [json.loads(archive.read(path)) for path in names]
        for i, (name, item) in enumerate(zip(names, items, strict=True), 1):
            assert name == "loomfleet-" + item["reference"] + ".invite.json"
            assert item["reference"].endswith(f"-{i:02d}")
            node.validate_invite(item)
        return items


def join(m, item):
    name = m.uid()
    m.worker(
        dict(
            op="join", id=name, key=m.uid(), info=dict(name="Desk", engines=["builtin"])
        ),
        item["ticket"],
    )
    return name


def test_bulk_numbering_and_private_inventory(hub, monkeypatch):
    m = hub
    monkeypatch.setenv("LOOM_BIND", "127.0.0.1")
    monkeypatch.delenv("LOOM_SIGNAL", raising=False)
    items = make(m, 64)
    assert len({x["ticket"] for x in items}) == 64
    assert len({x["reference"] for x in items}) == 64
    assert all(item["hosts"] == ["127.0.0.1"] for item in items)
    m.DB.close()
    m.open_db()
    pending = m.admin(dict(op="invitations"))
    assert pending["legacy"] == 0
    assert pending["items"] == [
        dict(reference=i["reference"], expires=i["expires"]) for i in items
    ]
    public = m.dump([pending, m.state(), m.admin(dict(op="board"))])
    assert all(
        item["ticket"] not in public and m.sha(item["ticket"].encode()) not in public
        for item in items
    )
    assert m.state()["invitation_count"] == 64
    assert not m.S["calls"]
    default = json.loads(m.pair())
    assert node.invitation_summary(default)["reference"] == default["reference"]
    assert m.state()["invitation_count"] == 65


def test_individual_expiry_after_join_and_rtc_cleanup(hub, monkeypatch):
    m = hub
    monkeypatch.setenv("LOOM_SIGNAL", "ws://127.0.0.1:12345")
    first, second, third = make(m, 3)
    assert len({i["rtc_key"] for i in [first, second, third]}) == 3
    worker = join(m, first)
    assert m.state()["nodes"][worker]["invitation"] == first["reference"]
    for item, ok in [(first, False), (second, True), (second, False)]:
        assert m.admin(dict(op="expire_invite", reference=item["reference"])) == dict(
            expired=ok
        )
    assert set(m.S["rtc_keys"]) == {first["rtc_id"], third["rtc_id"]}
    for item in [first, second]:
        with pytest.raises(ValueError):
            join(m, item)
    assert m.state()["invitation_count"] == 1
    m.admin(dict(op="invalidate"))
    assert m.admin(dict(op="invitations")) == dict(items=[], legacy=0)
    assert set(m.S["rtc_keys"]) == {first["rtc_id"]}
    assert m.S["rtc_keys"][first["rtc_id"]]["node"] == worker
    assert not m.S["nodes"][worker].get("revoked")
    with pytest.raises(ValueError):
        join(m, third)


def test_timeout_and_legacy_ticket(hub, monkeypatch):
    m = hub
    monkeypatch.setenv("LOOM_SIGNAL", "ws://127.0.0.1:12345")
    a, b = make(m)
    m.S["tickets"][m.sha(b"legacy")] = a["expires"] + 10
    assert m.admin(dict(op="invitations"))["legacy"] == 1
    monkeypatch.setattr(m, "now", lambda: a["expires"])
    assert m.admin(dict(op="invitations")) == dict(items=[], legacy=1)
    with pytest.raises(ValueError):
        join(m, b)
    assert m.admin(dict(op="expire_invite", reference=a["reference"])) == dict(
        expired=False
    )
    assert not m.S["rtc_keys"] and not m.S["invite_labels"]
    assert m.state()["invitation_count"] == 1
    m.admin(dict(op="invalidate"))
    assert not m.S["tickets"]


@pytest.mark.parametrize("value", [0, 1, -1, 65, True, 2.0, None, "4"])
def test_batch_rejects_invalid_sizes_without_creating_tickets(hub, value):
    with pytest.raises(ValueError):
        hub.admin(dict(op="pair_batch", count=value))
    assert not hub.S["tickets"]


def test_failed_archive_and_missing_reference_do_not_change_other_invites(
    hub, monkeypatch
):
    m = hub
    existing = json.loads(m.pair())

    def broken(*args, **kwargs):
        raise OSError("Test error")

    monkeypatch.setattr(zipfile.ZipFile, "writestr", broken)
    with pytest.raises(OSError):
        make(m)
    with pytest.raises(ValueError):
        m.admin(dict(op="expire_invite"))
    assert m.state()["invitation_count"] == 1
    join(m, existing)


def test_batch_expiry_conflict_preserves_new_invitation(hub):
    m = hub
    make(m)
    first = m.admin(dict(op="invitations"))
    m.pair()
    assert m.admin(dict(op="invalidate", expected=first)) == {"changed": True}
    current = m.admin(dict(op="invitations"))
    assert len(current["items"]) == 3
    assert m.admin(dict(op="invalidate", expected=current)) == {"ok": True}
    assert not m.S["tickets"] and not m.S["invite_labels"]
