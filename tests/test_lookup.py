"""Lookup is a deterministic tool. No model account is involved."""

import json

import pytest

from loomfleet import lookup


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ("1,desk\n", "0 matches in 1 row"),
        ("1,lamp\n", "1 match in 1 row"),
        ("1,lamp\n2,desk\n", "1 match in 2 rows"),
        ("1,lamp\n2,lamp\n", "2 matches in 2 rows"),
    ],
)
def test_count_summary(tmp_path, data, expected):
    f = tmp_path / "items.csv"
    f.write_text("id,product\n" + data, encoding="utf-8")
    assert lookup.run(f, tmp_path, ["product", "lamp", "id"], False) == expected


@pytest.mark.parametrize("encoding", ["utf-8-sig", "gb18030", "utf-16"])
def test_empty_cells_and_decimal_totals(tmp_path, encoding):
    f = tmp_path / "orders.csv"
    f.write_bytes(
        ('订单;城市;金额;备注\n1;北京;99;"换\n行"\n2;;0.10;ok\n3; ;0.20\n').encode(
            encoding
        )
    )
    lookup.run(f, tmp_path, ["城市", "", "金额"], True)
    info = json.loads((tmp_path / "lookup.json").read_bytes())
    assert info["rows"] == 3 and info["matches"] == 2 and info["sum"] == "0.30"
    assert info["uneven_rows"] == 1
    assert [x["line"] for x in info["preview"]] == [4, 5]
    rows = (tmp_path / "matches.jsonl").read_bytes().splitlines()
    assert [json.loads(x)["value"] for x in rows] == ["0.10", "0.20"]


def test_details_retained_beyond_preview(tmp_path):
    f = tmp_path / "ledger.tsv"
    f.write_text("key\tvalue\n" + "entry\t0.02\n" * 350)
    lookup.run(f, tmp_path, ["key", "entry", "value"], True)
    info = json.loads((tmp_path / "lookup.json").read_bytes())
    assert (
        len(info["preview"]) == 100 and info["matches"] == 350 and info["sum"] == "7.00"
    )
    assert len((tmp_path / "matches.jsonl").read_bytes().splitlines()) == 350


@pytest.mark.parametrize("bad", ["", "1e30", "NaN", "1 234.20", "-0.002 EUR", "=10+5"])
def test_no_silent_numeric_conversions(tmp_path, bad):
    f = tmp_path / "data.csv"
    f.write_text("name,amount\napple,0.30\napple," + bad + "\n")
    with pytest.raises(ValueError, match="line 3"):
        lookup.run(f, tmp_path, ["name", "apple", "amount"], True)
    assert not (tmp_path / "lookup.json").exists()


def test_duplicate_headers_and_ambiguous_sources(tmp_path):
    f = tmp_path / "data.csv"
    f.write_text("order, price ,price\n1,1,9\n")
    with pytest.raises(ValueError, match="distinct"):
        lookup.columns(f)
    for data, files in [
        ({}, [f.name]),
        ({"lookup": ["a", "", "b"]}, [f.name] * 2),
        ({"lookup": ["x", "", 0]}, [f.name]),
    ]:
        with pytest.raises(ValueError):
            lookup.check(data, files)
