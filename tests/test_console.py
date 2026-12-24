from pathlib import Path


def test_quickstart_is_isolated_and_can_be_repeated(hub, tmp_path):
    m = hub
    current = tmp_path / "customer"
    current.mkdir()
    note = current / "note.md"
    note.write_text("Owner data")
    m.S.update(project=str(current), memory="Only for the customer")
    cmd = dict(op="sample")
    rid = m.admin(cmd)["id"]
    m.save()
    r = m.S["runs"][rid]
    assert r["sample"] and r["mode"] == "recipe" and r["recipe"] == "table-audit"
    assert r["root"] != m.S["project"] == str(current)
    assert r["files"] == ["sample-orders.csv"]
    assert m.loadfiles(r, "manifest").keys() == {"sample-orders.csv"}
    assert note.read_text() == "Owner data" and len(list(current.iterdir())) == 1
    assert m.admin(dict(op="again", id=rid))["id"] != rid
    assert Path(r["root"]).is_relative_to(m.ROOT)


def test_board_and_history_minimize_data(hub):
    m = hub
    m.S["memory"] = "Do not echo"
    for i in range(15):
        goal = f"销售 résumé {i}"
        r = m.S["runs"][m.start(dict(goal=goal, mode="report"))]
        if i % 2 == 0:
            m.stop(r, "")
    m.save()
    board = m.admin(dict(op="board"))
    assert "Do not echo" not in m.dump(board)
    assert "hash" not in board["nodes"][m.conf()["local"]]
    assert len(board["recent"]) == 8 and board["counts"] == {
        "working": 7,
        "cancelled": 8,
    }
    page = m.admin(
        dict(op="browse_history", filter="working", q="RÉSUMÉ", limit=3, offset=1)
    )
    assert page["total"] == 7 and len(page["runs"]) == 3
    assert page["runs"][0]["goal"].endswith("11")
    assert m.admin(dict(op="browse_history", q="销售"))["total"] == 15
    assert m.admin(dict(op="browse_history", q="nothing matching"))["total"] == 0
