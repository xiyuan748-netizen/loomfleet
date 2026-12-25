"""Fail-closed recovery, bounded streaming and backwards compatibility."""

import io
import zipfile
from pathlib import Path

import pytest
from cryptography.fernet import Fernet


def locations(tmp_path):
    return tmp_path / "checkpoints/latest.sealed", tmp_path / "separate/offline.key"


def move_to_new_profile(m, monkeypatch, tmp_path):
    m.DB.close()
    root = (tmp_path / "restore").resolve()
    root.mkdir()
    monkeypatch.setattr(m, "ROOT", root)
    monkeypatch.setattr(m, "CFG", root / "settings.json")
    return root


def test_protect_paths_before_creating_key_or_archive(hub, tmp_path):
    from loomfleet import replica

    backup, key = locations(tmp_path)
    root = Path(hub.S["project"])
    for blocked in [root / "unsafe.key", hub.ROOT / "local/wrong.key"]:
        with pytest.raises(ValueError, match="outside"):
            replica.snapshot(backup, blocked)
        assert not blocked.exists()
    with pytest.raises(ValueError, match="outside"):
        replica.snapshot(root / "bad.sealed", key)
    assert not key.exists()
    backup.parent.mkdir()
    backup.write_bytes(b"unrelated")
    for replace in (False, True):
        with pytest.raises(ValueError):
            replica.snapshot(backup, key, replace=replace)
    assert backup.read_bytes() == b"unrelated" and not key.exists()


def test_reject_corrupt_before_install(hub, tmp_path, monkeypatch):
    from loomfleet import replica

    backup, key = locations(tmp_path)
    replica.snapshot(backup, key)
    original = backup.read_bytes()
    root = move_to_new_profile(hub, monkeypatch, tmp_path)
    other = tmp_path / "other.key"
    other.write_bytes(Fernet.generate_key())
    with pytest.raises(ValueError):
        replica.restore(backup, other)
    for damaged in (original[:-1], original[:60] + b"error" + original[60:], b"bad"):
        backup.write_bytes(damaged)
        with pytest.raises(ValueError):
            replica.restore(backup, key)
        assert not list(root.iterdir())
    backup.write_bytes(original)
    marker = root / "existing"
    marker.write_bytes(b"keep")
    with pytest.raises(ValueError, match="fresh"):
        replica.restore(backup, key)
    assert marker.read_bytes() == b"keep"
    assert replica.restore(backup, key, verify=True)["format"] == 2
    assert not hub.CFG.exists()


def test_filtered_checkpoint_keeps_policy_and_discards_unused_invites(
    hub, tmp_path, monkeypatch
):
    from loomfleet import replica

    m = hub
    backup, key = locations(tmp_path)
    project = Path(m.S["project"])
    (project / "keep.txt").write_text("demo")
    (project / "skip.txt").write_text("excluded")
    (project / ".loomignore").write_text("skip.txt\n")
    m.S.update(auto=True, grants={"test": {}}, cap=1200)
    m.S["trusted_phone"] = {"ref": "original-hub-only"}
    unused = m.sha(b"unreferenced")
    m.ws.cache(b"unreferenced", unused)
    old = m.conf()["admin"]
    m.pair()
    rid = m.start(
        dict(mode="recipe", recipe="inventory", goal="export", files=["keep.txt"])
    )
    local = m.conf()["local"]
    m.S["nodes"][local].update(recipes=["inventory"], engines=["builtin"])
    assert m.claim(local, m.S["nodes"][local])
    m.save()
    report = replica.snapshot(backup, key)
    assert report["entries"] > 5 and b"keep.txt" not in backup.read_bytes()
    with pytest.raises(ValueError, match="exists"):
        replica.snapshot(backup, key)
    replica.snapshot(backup, key, replace=True)
    assert replica.restore(backup, key, verify=True)["runs"] == 1
    root = move_to_new_profile(m, monkeypatch, tmp_path)
    replica.restore(backup, key)
    m.open_db()
    assert not m.S["auto"] and not m.S["grants"] and not m.S["tickets"]
    assert not m.S.get("invite_labels")
    assert not m.S.get("trusted_phone")
    assert m.S["cap"] == 1200 and m.conf()["admin"] != old
    assert not (root / "Project/skip.txt").exists()
    assert (root / "Project/.loomignore").read_text() == "skip.txt\n"
    assert (root / "Project/keep.txt").read_text() == "demo"
    assert not m.ws.block(unused).exists()
    r = m.S["runs"][rid]
    assert r["root"] == str(root / "Project") and not r["auto"]
    job = m.jobs(r)[0]
    assert job["status"] == "queue" and not job["lease"]
    block = m.loadfiles(r, "manifest")["keep.txt"][0]
    assert m.ws.checked_block(block) == b"demo"


def test_legacy_format_and_reject_invalid_entries(hub, tmp_path, monkeypatch):
    from loomfleet import checkpoint, replica

    m = hub
    archive, key = locations(tmp_path)
    replica.snapshot(archive, key)
    with checkpoint.reader(archive, key) as (data, _):
        entries = {name: data.read(name) for name in data.namelist()}

    def older(extra=None):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as out:
            for k, v in entries.items():
                out.writestr(k, v)
            if extra:
                out.writestr(extra, b"untrusted")
        archive.write_bytes(Fernet(key.read_bytes()).encrypt(data.getvalue()))

    root = move_to_new_profile(m, monkeypatch, tmp_path)
    for name in (
        "../out.txt",
        "Project/../outside",
        "local/tools.json",
        "Project/EXAMPLE.md",
        "/external",
        "Project/hidden.key",
    ):
        older(name)
        with pytest.raises(ValueError):
            replica.restore(archive, key)
        assert not list(root.iterdir())
    older()
    assert replica.restore(archive, key)["format"] == 1
    assert (root / "Project/example.md").exists()


def test_failed_replace_preserves_prior_checkpoint(hub, tmp_path, monkeypatch):
    from loomfleet import replica

    backup, key = locations(tmp_path)
    replica.snapshot(backup, key)
    original = backup.read_bytes()

    def failed(*args):
        raise OSError("simulated unavailable storage")

    monkeypatch.setattr(replica, "write_file", failed)
    with pytest.raises(OSError):
        replica.snapshot(backup, key, replace=True)
    assert backup.read_bytes() == original
    assert list(backup.parent.iterdir()) == [backup]


def test_regular_file_limit_enforced_before_output(hub, tmp_path, monkeypatch):
    from loomfleet import checkpoint, replica

    backup, key = locations(tmp_path)
    monkeypatch.setattr(checkpoint, "MAX", 512)
    with pytest.raises(ValueError):
        replica.snapshot(backup, key)
    assert not backup.exists() and not key.exists()
