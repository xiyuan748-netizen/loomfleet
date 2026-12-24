"""Copy the selected, stopped profile without changing the original."""

import hashlib
import json

import pytest


def target(m, monkeypatch, tmp_path):
    m.DB.close()
    source = m.ROOT
    new = (tmp_path / "fresh-profile").resolve()
    new.mkdir()
    monkeypatch.setattr(m, "ROOT", new)
    monkeypatch.setattr(m, "CFG", new / "settings.json")
    monkeypatch.setattr(m, "UI", 0)
    monkeypatch.setenv("LOOM_NODE", str(new / "local"))
    return source, new


def test_import_never_overwrites_existing_profile(hub, tmp_path, monkeypatch):
    from loomfleet import migration, server

    m = hub
    m.S.update(cap=1300, calls=60, auto=True, memory="local only")
    m.save()
    old, now = target(m, monkeypatch, tmp_path)
    digest = hashlib.file_digest
    with (old / "mesh.db").open("rb") as src:
        before = digest(src, "sha256").digest()
    (old / "local/tools.json").write_text(
        '{"enabled_agents":["codex"]}', encoding="utf-8"
    )
    assert not migration.import_profile(old, check=True)["installed"]
    assert not list(now.iterdir())
    with server.listener("127.0.0.1", 0) as active:
        m.UI = active.getsockname()[1]
        with pytest.raises(ValueError, match="Close"):
            migration.import_profile(old)
    m.UI = 0
    assert migration.import_profile(old)["installed"]
    m.open_db()
    assert m.S["project"] == str(old / "Project")
    assert m.S["cap"] == 1300 and m.S["calls"] == 60 and m.S["memory"] == "local only"
    assert not m.S["auto"] and not (now / "local/tools.json").exists()
    assert (
        m.conf()["admin"] != json.loads((old / "settings.json").read_bytes())["admin"]
    )
    with (old / "mesh.db").open("rb") as src:
        assert digest(src, "sha256").digest() == before
    with pytest.raises(ValueError, match="fresh"):
        migration.import_profile(old)


def test_require_idle_old_queue(hub, tmp_path, monkeypatch):
    from loomfleet import migration

    m = hub
    m.start(dict(goal="Do not silently execute this task"))
    m.save()
    old, now = target(m, monkeypatch, tmp_path)
    with pytest.raises(ValueError, match="active tasks"):
        migration.import_profile(old)
    assert not (now / "settings.json").exists() and not (now / "mesh.db").exists()


def test_import_paired_worker_offline(hub, tmp_path, monkeypatch):
    from loomfleet import migration, node

    m = hub
    original = node.settings()
    old, now = target(m, monkeypatch, tmp_path)
    peer = tmp_path / "peer"
    (peer / "local").mkdir(parents=True)
    (peer / "local/node.json").write_bytes((old / "local/node.json").read_bytes())
    pending = peer / "local/pending.json"
    pending.write_bytes(b"{}")
    with pytest.raises(ValueError, match="pending result"):
        migration.import_profile(peer)
    pending.unlink()
    imported = migration.import_profile(peer)
    assert imported["role"] == "worker"
    assert node.settings() == original and not (now / "settings.json").exists()
