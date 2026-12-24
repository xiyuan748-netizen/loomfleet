"""File policy must hold for each way data can leave a project."""

import concurrent.futures
import json
import os
import threading
from pathlib import Path

import pytest


def test_policy_for_selection_model_workspace_and_clone(hub):
    m = hub
    root = Path(m.S["project"])
    for name in (
        "private/budget.csv",
        "sales/draft.csv",
        "sales/résumé (1).csv",
        "node.json",
        "staging.invite.json",
        "workers.invites.zip",
        "workers.invites (1).zip",
        "worker.invite 2.json",
        "signing.p12",
        "source/cache.sqlite3",
    ):
        f = root / name
        f.parent.mkdir(exist_ok=True)
        f.write_text("Example", encoding="utf-8")
    (root / ".loomignore").write_text(
        "# Internal\n/private/\n**/draft.csv\n", encoding="utf-8"
    )
    assert {s for s in m.catalog(root)} == {"example.md", "sales/résumé (1).csv"}
    assert list(m.ws.project_files(root)) == m.catalog(root)
    for name in (
        "private/budget.csv",
        "sales/draft.csv",
        "staging.invite.json",
        "workers.invites.zip",
        "workers.invites (1).zip",
        "worker.invite 2.json",
        "node.json",
    ):
        with pytest.raises(ValueError):
            m.readset(root, [name])
        with pytest.raises(ValueError):
            m.ws.pack(root, [name])
        with pytest.raises(ValueError):
            m.ws.grant(dict(node=m.conf()["local"], files=[name]))
    r = m.S["runs"][
        m.start(dict(goal="list", mode="recipe", recipe="inventory", clone=True))
    ]
    assert set(m.loadfiles(r, "manifest")) == {"example.md", "sales/résumé (1).csv"}
    (root / ".loomignore").write_text("*.csv\n", encoding="utf-8")
    assert m.catalog(root) == ["example.md"]
    (root / ".loomignore").write_text("!*.csv\n", encoding="utf-8")
    with pytest.raises(ValueError):
        m.catalog(root)


@pytest.mark.skipif(os.name == "nt", reason="No Windows symlink privileges assumed")
def test_policy_cannot_follow_links(hub, tmp_path):
    m = hub
    root = Path(m.S["project"])
    (root / "linked").symlink_to(tmp_path, target_is_directory=True)
    assert m.catalog(root) == ["example.md"]
    (root / ".loomignore").symlink_to(root / "example.md")
    with pytest.raises(ValueError):
        list(m.ws.project_files(root))
    with pytest.raises(ValueError):
        m.readset(root, ["example.md"])


def test_manifest_is_validated_and_corrupt_cache_can_recover(hub):
    ws = hub.ws
    root = Path(hub.S["project"])
    name = "example.md"
    data = (root / name).read_bytes()
    manifest = ws.pack(root, [name])
    sha = manifest[name][0]
    with pytest.raises(ValueError):
        ws.validate_manifest({"é.csv": [], "e\u0301.csv": []})
    with pytest.raises(ValueError):
        ws.validate_manifest({"QUARTER.md": [], "quarter.md": []})
    with pytest.raises(ValueError):
        ws.validate_manifest({name: [sha] * 3}, max_blocks=2)
    with pytest.raises(ValueError):
        ws.validate_manifest({name: ["no digest"]})
    with pytest.raises(ValueError):
        ws.pack(root, [name], max_blocks=0)
    ws.block(sha).write_bytes(b"!" * len(data))
    with pytest.raises(ValueError):
        ws.checked_block(sha)
    assert ws.pack(root, [name]) == manifest
    assert ws.checked_block(sha) == data
    with pytest.raises(ValueError):
        hub.start(dict(goal="list", mode="recipe", recipe="inventory", files=[]))


def test_prepare_does_not_block_heartbeat_or_attach_to_another_project(
    hub, monkeypatch, tmp_path
):
    from loomfleet import node, server

    m = hub
    start = threading.Event()
    done = threading.Event()
    original = m.ws.pack

    def slow(*args, **kw):
        start.set()
        assert done.wait(8)
        return original(*args, **kw)

    monkeypatch.setattr(m.ws, "pack", slow)
    request = dict(
        op="start",
        mode="recipe",
        recipe="inventory",
        goal="snapshot",
        files=["example.md"],
    )
    c = node.settings()
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        a = pool.submit(server.request, request, None, True)
        assert start.wait(3)
        try:
            beat = pool.submit(
                server.request,
                dict(op="poll", id=c["id"], info=node.info()),
                c["secret"],
                False,
            )
            assert json.loads(beat.result(timeout=2)) == {}
            assert m.S["nodes"][c["id"]]["last"] > 0
            updated = tmp_path / "second"
            updated.mkdir()
            with m.LOCK:
                m.S["project"] = str(updated)
        finally:
            done.set()
        with pytest.raises(ValueError, match="Project changed"):
            a.result(timeout=2)
    assert not m.S["runs"]
