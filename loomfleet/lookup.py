"""An exact, streaming CSV/TSV lookup with line numbers and optional decimal sum."""

import csv
import json
import re
from decimal import Decimal, localcontext
from pathlib import Path

NUMBER = re.compile(r"[+-]?(?:[0-9]{1,30}(?:\.[0-9]{1,15})?|\.[0-9]{1,15})")
LIMIT = 128 * 1024 * 1024


def validate(query, sum_values):
    if (
        not isinstance(query, list)
        or len(query) != 3
        or not all(
            isinstance(v, str) and len(v) <= 500 and "\x00" not in v for v in query
        )
        or not query[0].strip()
        or not query[2].strip()
        or type(sum_values) is not bool
    ):
        raise ValueError("Specify a filter column, match value and result column.")
    return tuple(s.strip() for s in query)


def columns(f):
    from .recipes import csv_encoding, delimiter

    if Path(f).suffix.lower() not in (".csv", ".tsv"):
        raise ValueError("Choose one CSV or TSV file.")
    encoding = csv_encoding(f)
    with f.open(encoding=encoding, newline="") as stream:
        line = stream.readline(65536)
    if len(line) >= 65536:
        raise ValueError("Use a single header line shorter than 64 KiB.")
    sep = delimiter(line, f.suffix.lower())
    try:
        header = next(csv.reader([line], delimiter=sep, strict=True), [])
    except csv.Error:
        raise ValueError("Expected a single header line.") from None
    header = [value.strip() for value in header]
    if (
        not 1 <= len(header) <= 2048
        or len(header) != len(set(header))
        or any(not name or len(name) > 500 or not name.isprintable() for name in header)
    ):
        raise ValueError("Use 1–2048 short, non-empty, distinct column names.")
    return dict(columns=header, delimiter=sep, encoding=encoding)


def check(data, paths):
    if (
        data.get("clone")
        or len(paths) != 1
        or Path(paths[0]).suffix.lower() not in (".csv", ".tsv")
    ):
        raise ValueError("Select a single CSV or TSV file for a lookup.")
    validate(data.get("lookup"), data.get("sum_values", False))


def run(source, out, query, sum_values=False):
    key, value, selected = validate(query, sum_values)
    metadata = columns(source)
    header = metadata["columns"]
    if key not in header or selected not in header:
        raise ValueError("The selected column is missing. Check the table header.")
    where, result = header.index(key), header.index(selected)
    preview = []
    scanned = matched = irregular = 0
    total = Decimal(0)
    with (
        source.open(encoding=metadata["encoding"], newline="") as stream,
        (out / "matches.jsonl").open("xb") as export,
        localcontext() as ctx,
    ):
        ctx.prec = 80
        rows = csv.reader(stream, delimiter=metadata["delimiter"], strict=True)
        next(rows)
        for row in rows:
            scanned += 1
            if len(row) != len(header):
                irregular += 1
            # Absent trailing cells are empty. A completely empty line has no record.
            if not row or (row[where].strip() if where < len(row) else "") != value:
                continue
            cell = row[result] if result < len(row) else ""
            if sum_values:
                if not NUMBER.fullmatch(cell.strip()):
                    raise ValueError(
                        f"Expected a plain decimal on line {rows.line_num}. No total produced."
                    )
                total += Decimal(cell.strip())
            matched += 1
            record = dict(line=rows.line_num, value=cell)
            export.write((json.dumps(record, ensure_ascii=False) + "\n").encode())
            if export.tell() > LIMIT:
                raise ValueError("Matched values exceed 128 MiB. Split this table.")
            if len(preview) < 100:
                preview.append(
                    dict(
                        line=rows.line_num, value=cell[:240], shortened=len(cell) > 240
                    )
                )
    summary = dict(
        file=source.name,
        filter_column=key,
        equals=value,
        result_column=selected,
        rows=scanned,
        matches=matched,
        uneven_rows=irregular,
        preview=preview,
        sum=format(total, "f") if sum_values else None,
    )
    (out / "lookup.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    matches = "match" if matched == 1 else "matches"
    rows = "row" if scanned == 1 else "rows"
    return f"{matched} {matches} in {scanned} {rows}"
