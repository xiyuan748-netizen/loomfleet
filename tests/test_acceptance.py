"""Acceptance checks run on the hub, independently of model approval."""

import json
from pathlib import Path

import pytest


def test_report_exact_extraction_and_independent_review(hub):
    root = Path(hub.S["project"])
    hub.atomic(root / "orders.csv", "id,city\nAB-10,Shanghai\nCN-42,\nAB-95,Shenzhen\n")
    run = hub.S["runs"][
        hub.start(
            dict(
                goal="找出没有城市的订单编号",
                files=["orders.csv"],
                mode="report",
                extract=True,
                required_text=["CN-"],
            )
        )
    ]
    work = hub.jobs(run)[0]
    for summary in ("no match", "AB-10"):
        with pytest.raises(ValueError):
            hub.complete(work, hub.dump(dict(edits={}, summary=summary)))
    assert not run["parts"]
    hub.complete(work, hub.dump(dict(edits={}, summary="CN-42")))
    hub.complete(hub.jobs(run)[-1], hub.dump(dict(ok=True, summary="confirms source")))
    assert run["status"] == "done" and run["summary"] == "CN-42"
    assert run["review"] == "confirms source"
    assert run["evidence"]["source"] == dict(path="orders.csv", line=3, end_line=3)
    assert run["evidence"]["phrases"] == 1
    again = hub.admin(dict(op="again", id=run["id"]))["id"]
    assert hub.S["runs"][again]["extract"]
    assert hub.S["runs"][again]["required_text"] == ["CN-"]


def test_report_echo_never_moves_to_review(hub):
    run = hub.S["runs"][
        hub.start(
            dict(
                goal="只阅读输入。找出 city 为空的那条记录的 id。只返回编号。",
                mode="report",
                files=["example.md"],
            )
        )
    ]
    job = hub.jobs(run)[0]
    with pytest.raises(ValueError, match="repeats"):
        hub.complete(
            job, hub.dump(dict(edits={}, summary="找出city为空的那条记录的id"))
        )
    assert len(hub.jobs(run)) == 1


def test_delivery_whitelist_and_changed_staging(hub):
    run = hub.S["runs"][
        hub.start(
            dict(
                goal="reconcile files",
                mode="single",
                expected_files=["a.md", "b.md"],
                required_text=["FINAL"],
            )
        )
    ]
    work = hub.jobs(run)[0]
    for payload in (
        {"a.md": "FINAL"},
        {"other.md": "FINAL"},
        {"a.md": "FINAL", "b.md": ""},
        {"a.md": "A", "b.md": "B"},
    ):
        with pytest.raises(ValueError):
            hub.complete(work, hub.dump(dict(summary="PROPOSED", edits=payload)))
        assert hub.loadfiles(run, "edits") == {}
    hub.complete(
        work, hub.dump(dict(summary="PROPOSED", edits={"a.md": "A", "b.md": "FINAL"}))
    )
    hub.complete(hub.jobs(run)[-1], hub.dump(dict(ok=True, summary="checked")))
    assert run["evidence"]["outputs"] == 2
    assert run["status"] == "ready"
    hub.storefiles(run, "edits", {"a.md": "not reviewed", "b.md": "FINAL"})
    with pytest.raises(ValueError, match="changed"):
        hub.merge(run)
    assert not (Path(run["root"]) / "a.md").exists()


def test_full_team_checks_and_repair(hub):
    run = hub.S["runs"][
        hub.start(
            dict(
                goal="collaborate",
                expected_files=["a.txt", "b.txt"],
                required_text=["checked"],
            )
        )
    ]
    hub.complete(hub.jobs(run)[0], hub.dump(dict(tasks=["one", "two"])))
    first, second = hub.jobs(run)[1:]
    hub.complete(first, hub.dump(dict(edits={"a.txt": "checked"}, summary="done")))
    hub.complete(second, hub.dump(dict(edits={"b.txt": "ok"}, summary="done")))
    hub.complete(hub.jobs(run)[-1], hub.dump(dict(ok=False, summary="revise")))
    with pytest.raises(ValueError, match="Missing required"):
        hub.complete(
            hub.jobs(run)[-1], hub.dump(dict(edits={"b.txt": "check"}, summary="done"))
        )
    assert run["status"] == "working"
    hub.complete(
        hub.jobs(run)[-1],
        hub.dump(
            dict(edits={"a.txt": "checked", "b.txt": "updated"}, summary="revised")
        ),
    )
    hub.complete(hub.jobs(run)[-1], hub.dump(dict(ok=True, summary="final")))
    hub.merge(run)
    assert (Path(run["root"]) / "b.txt").read_text() == "updated"


def test_required_files_and_source_preflight(hub):
    for data in (
        dict(expected_files=["A.md", "a.md"]),
        dict(expected_files=["example.md"]),
        dict(expected_files=["private.key"]),
        dict(required_text="yes"),
        dict(required_text=[""]),
        dict(mode="report", expected_files=["file.txt"]),
        dict(mode="report", extract=True),
        dict(mode="probe", required_text=["text"]),
    ):
        with pytest.raises(ValueError):
            hub.start(dict(goal="example", **data))
    assert not len(hub.S["runs"])


def test_constrained_local_model_filenames():
    from loomfleet import localmodel

    e = localmodel.schema("work", outputs=["output.json"])["properties"]["edits"]
    assert e["required"] == ["output.json"]
    assert not e["additionalProperties"]
    item = {"summary": "draft", "files": [{"path": "file.md", "content": "notes"}]}
    assert json.loads(localmodel.canonical(json.dumps(item)))["edits"] == {
        "file.md": "notes"
    }
    item["files"] *= 2
    with pytest.raises(ValueError, match="repeated"):
        localmodel.canonical(json.dumps(item))
