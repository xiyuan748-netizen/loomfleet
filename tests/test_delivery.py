"""Failure injection uses a temporary project owned by the fixture."""

from pathlib import Path

import pytest


def proposal(m):
    root = Path(m.S["project"])
    (root / "a.md").write_text("first")
    (root / "b.md").write_text("second")
    rid = m.uid()
    r = dict(
        id=rid,
        root=str(root),
        created=m.now(),
        goal="Proposal",
        status="ready",
        mode="proposal",
        error="",
    )
    m.S["runs"][rid] = r
    m.storefiles(r, "base", m.readset(root, ["a.md", "b.md"]))
    m.deliver(r, {"a.md": "new-a", "b.md": "new-b", "extra.md": "created"})
    m.save()
    return root, rid


def test_reviewed_undo_checks_all_files(hub):
    m = hub
    root, rid = proposal(m)
    m.admin(dict(op="merge", id=rid))
    assert (root / "a.md").read_text() == "new-a"
    assert (root / "extra.md").read_text() == "created"
    with pytest.raises(ValueError):
        m.admin(dict(op="undo", id=rid))
    cmd = dict(op="undo", id=rid, confirm=True)
    (root / "b.md").write_text("manual")
    with pytest.raises(ValueError, match="changed"):
        m.admin(cmd)
    assert (root / "a.md").read_text() == "new-a"
    assert (root / "b.md").read_text() == "manual"
    (root / "b.md").write_text("new-b")
    m.admin(cmd)
    assert (root / "a.md").read_text() == "first"
    assert (root / "b.md").read_text() == "second"
    assert not (root / "extra.md").exists()
    assert (m.folder(m.S["runs"][rid]) / "delivery/extra.md").read_text() == "created"
    with pytest.raises(ValueError):
        m.admin(cmd)


def test_partial_write_rollback_and_retry(hub, monkeypatch):
    m = hub
    root, rid = proposal(m)
    original = m.atomic

    def fail_on_b(path, data):
        if path == root / "b.md":
            raise OSError("write interrupted")
        original(path, data)

    monkeypatch.setattr(m, "atomic", fail_on_b)
    with pytest.raises(ValueError, match="interrupted"):
        m.admin(dict(op="merge", id=rid))
    assert (root / "a.md").read_text() == "first"
    assert (root / "b.md").read_text() == "second"
    assert not (root / "extra.md").exists()
    assert m.S["runs"][rid]["status"] == "ready"
    monkeypatch.setattr(m, "atomic", original)
    m.admin(dict(op="merge", id=rid))
    assert (root / "a.md").read_text() == "new-a"


def test_changed_during_partial_write_is_never_overwritten(hub, monkeypatch):
    m = hub
    root, rid = proposal(m)
    original = m.atomic

    def changed_on_b(path, data):
        if path == root / "b.md":
            (root / "a.md").write_text("edited separately")
            raise OSError("disk interrupted")
        original(path, data)

    monkeypatch.setattr(m, "atomic", changed_on_b)
    with pytest.raises(ValueError, match="Check files"):
        m.admin(dict(op="merge", id=rid))
    assert (root / "a.md").read_text() == "edited separately"
    assert m.S["runs"][rid]["status"] == "merging"
    assert m.S["runs"][rid]["error"]
    monkeypatch.setattr(m, "atomic", original)
    (root / "a.md").write_text("first")
    m.admin(dict(op="merge", id=rid))
    assert m.S["runs"][rid]["status"] == "done"


@pytest.mark.parametrize("undo", [True, False])
def test_hub_recovers_a_partial_commit(hub, undo):
    from loomfleet.server import maintain

    m = hub
    root, rid = proposal(m)
    if undo:
        m.admin(dict(op="merge", id=rid))
    r = m.S["runs"][rid]
    r.update(status="merging", direction="undo" if undo else "apply", error="")
    m.save()
    (root / "a.md").write_text("first" if undo else "new-a")
    m.DB.close()
    m.open_db()
    maintain()
    assert m.S["runs"][rid]["status"] == "done"
    assert (root / "a.md").read_text() == ("first" if undo else "new-a")
    assert (root / "b.md").read_text() == ("second" if undo else "new-b")
    assert (root / "extra.md").exists() != undo
