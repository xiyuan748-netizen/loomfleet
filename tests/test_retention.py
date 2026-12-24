"""Disk reclamation never edits source files or live results."""

import base64
import json
import os
import time
from pathlib import Path

import pytest


def test_only_expired_orphan_blocks_are_removed(hub):
    from loomfleet import retention

    m = hub
    source = Path(m.S["project"]) / "example.md"
    original = source.read_bytes()
    run = m.S["runs"][
        m.start(
            dict(mode="recipe", goal="check", recipe="inventory", files=[source.name])
        )
    ]
    digest = m.loadfiles(run, "manifest")[source.name][0]
    needed = m.ws.block(digest)
    orphan = m.ws.cache(b"orphan", m.sha(b"orphan"))
    fresh = m.ws.cache(b"fresh", m.sha(b"fresh"))
    old = time.time() - 30 * 86400
    for p in (needed, orphan):
        os.utime(p, (old, old))
    assert retention.inspect()["unused_bytes"] == 6
    assert orphan.exists()
    with pytest.raises(ValueError, match="active"):
        retention.inspect(apply=True)
    m.stop(run, "")
    m.save()
    out = retention.inspect(apply=True)
    assert out["reclaimed_bytes"] == 6
    assert needed.read_bytes() == original and source.read_bytes() == original
    assert fresh.exists() and not orphan.exists()
    retention.trim_worker(0)
    assert needed.exists()


def test_corrupt_manifest_stops_cleanup(hub):
    from loomfleet import retention

    m = hub
    block = m.ws.cache(b"data", m.sha(b"data"))
    os.utime(block, (0, 0))
    m.atomic(m.ROOT / "runs/a/output.json", "invalid")
    with pytest.raises(ValueError):
        retention.inspect(apply=True)
    assert block.exists()


def test_no_cache_keeps_blocks_in_task_directory(hub, tmp_path, monkeypatch):
    import threading

    from loomfleet import node

    m = hub
    monkeypatch.setattr(node, "local_config", lambda: dict(cache_mib=0))
    task_folder = tmp_path / "scratch"
    task_folder.mkdir()
    data = b"Example for audit"
    digest = m.sha(data)
    uploads = {}

    def call(op, **kwargs):
        if op == "download":
            assert kwargs["digest"] == digest
            return dict(data=base64.b64encode(data).decode())
        assert op == "upload"
        uploads[kwargs["digest"]] = base64.b64decode(kwargs["data"])

    job = {"prompt": "inventory", "manifest": {"note.md": [digest]}}
    out = json.loads(node.recipe(job, call, task_folder, threading.Event()))
    assert (
        json.loads(uploads[out["manifest"]["inventory.json"][0]])["note.md"][1]
        == digest
    )
    assert not (m.ROOT / "blocks").exists()
