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
