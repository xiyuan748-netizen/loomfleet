"""Owner opt-in, review evidence, rollback and isolation without model accounts."""

from pathlib import Path

import pytest

from loomfleet import autodelivery, mobile_tasks


def enable(m):
    m.admin(
        {
            "op": "settings",
            "auto": True,
            "autonomous": True,
            "project": m.S["project"],
            "memory": "Private hub note",
        }
    )
    m.save()
    assert m.admin({"op": "preferences"})["autonomous"]
    local = m.conf()["local"]
    m.S["nodes"][local].update(engines=["builtin", "codex"], last=m.now())
    return Path(m.S["project"])


def finish(m, r, kind, **reply):
    j = m.jobs(r)[-1]
    assert j["kind"] == kind and j["status"] == "queue"
    m.complete(j, m.dump({"summary": kind + " result", **reply}))


def start(m, **kw):
    return m.S["runs"][
        m.start({"mode": "single", "goal": "Prepare a deliverable", **kw})
    ]


def patch(m, name="patch.md", **params):
    local = m.conf()["local"]
    g = m.ws.grant({"node": local, "files": [], "write": [name], **params})["grant"]
    p = m.ws.access(
        {
            "tool": "remote_apply_patch",
            "edits": {name: "updated"},
            "base": {name: "new"},
            "grant": g,
        },
        local,
    )
    return g, m.S["runs"][p["run"]]


def test_policy_is_owned_by_the_hub_and_persisted(hub):
    m = hub
    r = start(m, auto=True, autonomous=True)
    assert not r.get("autonomous")
    finish(m, r, "work", edits={"draft.md": "hi"})
    finish(m, r, "review", ok=True)
    assert r["status"] == "ready"
    root = enable(m)
    assert not (root / "draft.md").exists()
    m.DB.close()
    m.open_db()
    assert autodelivery.enabled()
    with pytest.raises(ValueError):
        m.admin(
            {
                "op": "settings",
                "auto": True,
                "autonomous": "yes",
                "project": str(root),
                "memory": "",
            }
        )
    m.admin({"op": "settings", "auto": False, "project": str(root), "memory": ""})
    assert not m.S["autonomous"]


@pytest.mark.parametrize("mode", ["single", "team"])
def test_repair_review_commit_and_undo(hub, mode):
    m = hub
    root = enable(m)
    original = (root / "example.md").read_bytes()
    r = start(
        m, mode=mode, files=["example.md"], expected_files=["example.md", "new.json"]
    )
    if mode == "team":
        finish(m, r, "plan", tasks=["Write both files"])
    finish(m, r, "work", edits={"example.md": "first", "new.json": "{}"})
    finish(m, r, "review", ok=False)
    assert (root / "example.md").read_bytes() == original and not (
        root / "new.json"
    ).exists()
    finish(m, r, "repair", edits={"example.md": "final", "new.json": '{"ok":true}'})
    finish(m, r, "review", ok=True)
    saved = m.admin({"op": "inspect", "id": r["id"]})
    assert saved["status"] == "done" and saved["merged"] and saved["review"]
    assert (root / "example.md").read_text() == "final" and (root / "new.json").exists()
    m.admin({"op": "undo", "id": r["id"], "confirm": True})
    assert (root / "example.md").read_bytes() == original and not (
        root / "new.json"
    ).exists()


def test_changed_inputs_require_a_fresh_agent_review(hub):
    m = hub
    root = enable(m)
    f = root / "example.md"
    before = f.read_text()
    r = start(m, files=[f.name])
    finish(m, r, "work", edits={f.name: "first"})
    f.write_text("changed elsewhere", encoding="utf-8")
    finish(m, r, "review", ok=True)
    assert r["status"] == "working" and not r.get("merged") and r["rebases"] == 1
    assert m.loadfiles(r, "before-conflict") == {f.name: before}
    assert m.loadfiles(r, "base") == {f.name: "changed elsewhere"}
    assert "earlier_inputs" in m.prompt(r, m.jobs(r)[-1])
    finish(m, r, "repair", edits={f.name: "changed elsewhere + final"})
    assert f.read_text() == "changed elsewhere"
    finish(m, r, "review", ok=True)
    assert r["status"] == "done" and f.read_text() == "changed elsewhere + final"
    m.admin({"op": "undo", "id": r["id"], "confirm": True})
    assert f.read_text() == "changed elsewhere"


@pytest.mark.parametrize("identical", [True, False])
def test_never_overwrite_or_undo_someone_elses_new_file(hub, identical):
    m = hub
    root = enable(m)
    r = start(m)
    finish(m, r, "work", edits={"report.md": "same"})
    f = root / "report.md"
    f.write_text("same" if identical else "other", encoding="utf-8")
    finish(m, r, "review", ok=True)
    assert r["status"] == ("done" if identical else "failed")
    assert not r.get("merged") and bool(r.get("already_applied")) == identical
    assert f.read_text() == ("same" if identical else "other")


def test_new_mcp_patch_cannot_skip_review_or_escape_its_scope(hub):
    m = hub
    root = enable(m)
    grant, r = patch(m)
    assert r["status"] == "working" and m.jobs(r)[0]["kind"] == "review"
    assert not (root / "patch.md").exists() and not r["memory"]
    assert "Private hub note" not in m.prompt(r, m.jobs(r)[0])
    assert grant not in m.dump(m.public_run(r))
    with pytest.raises(ValueError):
        m.admin({"op": "merge", "id": r["id"]})
    finish(m, r, "review", ok=False)
    with pytest.raises(ValueError, match="Unexpected output"):
        finish(m, r, "repair", edits={"other.md": "no"})
    finish(m, r, "repair", edits={"patch.md": "approved"})
    finish(m, r, "review", ok=True)
    assert (root / "patch.md").read_text() == "approved"
    assert (
        r["status"] == "done" and r.get("merged") and not (root / "other.md").exists()
    )


@pytest.mark.parametrize("stage", ["before", "during"])
def test_revoking_grant_prevents_review_and_write(hub, stage):
    m = hub
    root = enable(m)
    grant, r = patch(m)
    uid = m.conf()["local"]
    if stage == "during":
        assert m.claim(uid, m.S["nodes"][uid])["kind"] == "review"
    m.admin({"op": "drop", "grant": grant})
    if stage == "during":
        m.complete(m.jobs(r)[-1], m.dump({"ok": True, "summary": "late"}))
    else:
        assert not m.claim(uid, m.S["nodes"][uid])
    assert not (root / "patch.md").exists() and r["status"] == "failed"


def test_mcp_waits_for_configured_verification(hub):
    m = hub
    root = enable(m)
    _, r = patch(m, test="syntax")
    finish(m, r, "review", ok=True)
    assert not (root / "patch.md").exists() and r["status"] == "working"
    j = m.jobs(r)[-1]
    assert j["kind"] == "recipe" and r["recipe"] == "syntax"
    j["lease"] = m.uid()
    m.complete(j, m.dump({"summary": "verified", "manifest": {}}))
    assert (root / "patch.md").read_text() == "updated" and r["status"] == "done"


def test_phone_requires_desktop_review_even_when_auto_is_enabled(hub):
    m = hub
    root = enable(m)
    local = m.conf()["local"]
    scope = mobile_tasks.authorize({"workers": [local], "files": [], "models": True})
    assert not scope["autonomous"]
    scope["autonomous"] = True  # A stale 0.5.6 scope cannot bypass review.
    r = m.S["runs"][
        m.start(
            {"mode": "single", "goal": "a small note", "workers": [local]}, phone=scope
        )
    ]
    assert not r["memory"] and r["phone_engines"] == {local: ["codex"]}
    finish(m, r, "work", edits={"phone.md": "mobile"})
    finish(m, r, "review", ok=True)
    assert r["status"] == "ready" and not (root / "phone.md").exists()
    assert not r["auto"] and not r.get("autonomous")
    assert m.S["auto"] and m.S["autonomous"]
    m.admin({"op": "merge", "id": r["id"]})
    assert r["merged"] and (root / "phone.md").read_text() == "mobile"
    assert start(m)["autonomous"]
    m.S["autonomous"] = False
    r = m.S["runs"][
        m.start({"mode": "single", "goal": "other", "workers": [local]}, phone=scope)
    ]
    assert not r.get("auto") and not r.get("autonomous")
    limited = mobile_tasks.authorize({"workers": [local], "models": True})
    m.S["autonomous"] = True
    r = m.S["runs"][
        m.start({"mode": "single", "goal": "other", "workers": [local]}, phone=limited)
    ]
    assert not r.get("autonomous")


def test_tampering_after_dispatch_never_writes(hub):
    m = hub
    root = enable(m)
    r = start(m)
    finish(m, r, "work", edits={"a.md": "approved"})
    m.storefiles(r, "edits", {"a.md": "substituted"})
    finish(m, r, "review", ok=True)
    assert r["status"] == "failed" and not (root / "a.md").exists()


def test_analysis_and_rejected_deliveries_never_wait_for_a_human(hub):
    m = hub
    root = enable(m)
    report = start(m, mode="report")
    finish(m, report, "work", edits={})
    finish(m, report, "review", ok=True)
    assert report["status"] == "done" and not report.get("merged")
    r = start(m)
    for step in ("work", "repair", "repair"):
        finish(m, r, step, edits={"no.md": "unacceptable"})
        finish(m, r, "review", ok=False)
    assert r["status"] == "failed" and not (root / "no.md").exists()


def test_automatic_write_cannot_replace_concurrent_create(hub, monkeypatch):
    m = hub
    root = enable(m)
    dest = root / "racing.txt"
    r = start(m)
    finish(m, r, "work", edits={dest.name: "from agent"})
    link = m.os.link

    def race(source, target):
        if target == dest:
            target.write_text("independent edit")
        return link(source, target)

    monkeypatch.setattr(m.os, "link", race)
    finish(m, r, "review", ok=True)
    m.save()
    assert dest.read_text() == "independent edit"
    persisted = m.admin({"op": "inspect", "id": r["id"]})
    assert persisted["status"] == "failed" and not persisted.get("merged")


def test_automatic_write_rollback_is_durable(hub, monkeypatch):
    m = hub
    root = enable(m)
    r = start(m)
    finish(m, r, "work", edits={"a.md": "new a", "b.md": "new b"})
    original = m.atomic

    def reject(path, data, **kw):
        if path == root / "b.md":
            raise OSError("disk write failed")
        original(path, data, **kw)

    monkeypatch.setattr(m, "atomic", reject)
    finish(m, r, "review", ok=True)
    m.save()
    assert not (root / "a.md").exists() and not (root / "b.md").exists()
    assert m.admin({"op": "inspect", "id": r["id"]})["status"] == "failed"


def test_granted_files_stay_inside_the_review_pool(hub):
    m = hub
    enable(m)
    _, r = patch(m)
    other = m.uid()
    m.S["nodes"][other] = {"engines": ["builtin", "opencode"], "last": m.now()}
    assert not m.claim(other, m.S["nodes"][other])
    assert m.jobs(r)[0]["status"] == "queue"
