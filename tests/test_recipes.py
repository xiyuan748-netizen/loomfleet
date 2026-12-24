import json
from zipfile import ZipFile

from loomfleet import recipes


def test_business_tools(tmp_path):
    p = tmp_path

    def run(name, *files):
        recipes.run(name, files, p, p)
        return json.loads((p / (name + ".json")).read_text(encoding="utf-8"))

    (p / "orders.csv").write_text("id,sku\n1,abc\n2,\n3\n")
    assert run("table-audit", "orders.csv")["orders.csv"]["data"][
        "empty_by_column"
    ] == [0, 2]
    with ZipFile(p / "plan.xlsx", "w") as z:
        z.writestr(
            "xl/worksheets/sheet1.xml",
            "<worksheet><sheetData><row><c><v>1</v></c><c><f>A1+1</f><v>2</v></c></row></sheetData></worksheet>",
        )
    stats = run("table-audit", "plan.xlsx")["plan.xlsx"]["xl/worksheets/sheet1.xml"]
    assert stats["formula_cells"] == 1 and stats["populated_cells"] == 2
    with ZipFile(p / "brief.docx", "w") as z:
        z.writestr(
            "word/document.xml",
            "<doc><p><t>TODO</t></p><p><t>10.1000/example</t></p></doc>",
        )
    assert run("editorial", "brief.docx")["brief.docx"]["placeholders"] == [1]
    assert run("sources", "brief.docx") == {"10.1000/example": ["brief.docx"]}
    for f in ["a.json", "b.json"]:
        (p / f).write_text('{"yes":1}')
    assert len(run("duplicates", "a.json", "b.json")) == 1
    assert run("syntax", "a.json", "orders.csv")["a.json"] == "parsed"
    (p / "b.json").write_text("{}")
    assert run("locales", "a.json", "b.json")["b.json"] == ["yes"]


def test_table_details_and_localized_files(tmp_path):
    f = tmp_path / "report.csv"
    for encoding in ("utf-8-sig", "gb18030", "utf-16"):
        f.write_bytes(
            '订单;城市;备注;备注\n1;北京;;\n2;上海;"换\n行"\n'.encode(encoding)
        )
        info = dict(recipes.tables(f))["data"]
        assert info["headers"] == ["订单", "城市", "备注", "备注"]
        assert info["rows"] == 2 and info["duplicates"] == ["备注"]
        assert info["encoding"] == encoding
        assert info["empty_sample_lines"] == [[], [], [2], [2, 4]]
        assert info["width_mismatch_count"] == 1
    f.write_text('a,"b,c"\n' + ("1\n" * 150))
    info = dict(recipes.tables(f))["data"]
    assert info["width_mismatch_count"] == 150
    assert len(info["width_mismatch_lines_first_100"]) == 100
    assert info["empty_by_column"] == [0, 150]


def test_nested_locale_paths_keep_literal_dot_distinct(tmp_path):
    (tmp_path / "a.json").write_text('{"a":{"b":"ok"},"a.b":"fail"}')
    (tmp_path / "b.json").write_text('{"a":{"b":"ok"}}')
    recipes.run("locales", ["a.json", "b.json"], tmp_path, tmp_path)
    result = json.loads((tmp_path / "locales.json").read_bytes())
    assert result == {"a.json": [], "b.json": [r"a\.b"]}
