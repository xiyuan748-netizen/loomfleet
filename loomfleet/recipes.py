"""Model-free tasks for ordinary project folders. Input files are never executed."""

import ast
import codecs
import csv
import hashlib
import json
import re
import zipfile
from collections import Counter, defaultdict

from defusedxml.ElementTree import fromstring

BUILTINS = (
    "inventory",
    "table-audit",
    "lookup",
    "editorial",
    "sources",
    "duplicates",
    "syntax",
    "locales",
)


def xml(z, p):
    if z.getinfo(p).file_size > 20_000_000:
        raise ValueError("document component exceeds 20 MB")
    return fromstring(z.read(p))


def text(f):
    if f.suffix.lower() == ".docx":
        with zipfile.ZipFile(f) as z:
            doc = xml(z, "word/document.xml")
            return "\n".join(
                "".join(t.text or "" for t in p.iterfind(".//{*}t"))
                for p in doc.iterfind(".//{*}p")
            )
    if f.stat().st_size > 20_000_000:
        raise ValueError("text input exceeds 20 MB")
    return f.read_text(encoding="utf-8-sig")


def csv_encoding(f):
    with f.open("rb") as stream:
        sample = stream.read(32768)
    if sample.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return "utf-16"
    if b"\0" in sample:
        raise ValueError("Choose a text CSV or .xlsx workbook.")
    try:
        codecs.getincrementaldecoder("utf-8-sig")().decode(sample, final=False)
        return "utf-8-sig"
    except UnicodeDecodeError:
        codecs.getincrementaldecoder("gb18030")().decode(sample, final=False)
        return "gb18030"


def delimiter(header, suffix):
    if suffix == ".tsv":
        return "\t"
    # Count parsed header cells, respecting quoted delimiters.
    widths = {}
    for separator in (",", ";", "\t", "|"):
        row = next(csv.reader([header], delimiter=separator), [])
        widths[separator] = len(row)
    return max(widths, key=widths.get)


def tables(f):
    if f.suffix.lower() == ".xlsx":
        with zipfile.ZipFile(f) as z:
            sheets = [
                p
                for p in z.namelist()
                if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", p)
            ]
            if not sheets or len(sheets) > 100:
                raise ValueError("expected 1–100 sheets")
            for name in sheets:
                root = xml(z, name)
                rows = root.findall(".//{*}sheetData/{*}row")
                counts = [
                    sum(
                        c.find("{*}v") is not None
                        or c.find("{*}is") is not None
                        or c.find("{*}f") is not None
                        for c in row.findall("{*}c")
                    )
                    for row in rows
                ]
                yield (
                    name,
                    dict(
                        stored_rows=len(rows),
                        populated_cells=sum(counts),
                        formula_cells=len(root.findall(".//{*}c/{*}f")),
                        empty_stored_rows=counts.count(0),
                    ),
                )
        return
    if f.suffix.lower() not in (".csv", ".tsv", ".txt"):
        raise ValueError("Use CSV, TSV or XLSX for the table check.")
    encoding = csv_encoding(f)
    with f.open(encoding=encoding, newline="") as stream:
        sep = delimiter(stream.readline(65536), f.suffix.lower())
        stream.seek(0)
        rows = csv.reader(stream, delimiter=sep, strict=True)
        header = next(rows, [])
        if not header or len(header) > 16384:
            raise ValueError("Expected a header with 1-16384 columns.")
        missing = [0] * len(header)
        samples = [[] for _ in header]
        odd = []
        total = 0
        odd_count = 0
        for row in rows:
            total += 1
            if len(row) != len(header):
                odd_count += 1
                if len(odd) < 100:
                    odd.append(rows.line_num)
            for i in range(len(header)):
                if i >= len(row) or not row[i].strip():
                    missing[i] += 1
                    if len(samples[i]) < 5:
                        samples[i].append(rows.line_num)
        yield (
            "data",
            dict(
                rows=total,
                columns=len(header),
                headers=header,
                delimiter=sep,
                encoding=encoding,
                blank_headers=[
                    i + 1 for i, name in enumerate(header) if not name.strip()
                ],
                duplicates=[
                    k
                    for k, v in Counter(name.strip() for name in header).items()
                    if v > 1
                ],
                empty_by_column=missing,
                empty_sample_lines=samples,
                width_mismatch_count=odd_count,
                width_mismatch_lines_first_100=odd,
            ),
        )


def locale_paths(obj, prefix=""):
    for key, value in obj.items():
        escaped = key.replace("\\", "\\\\").replace(".", "\\.")
        path = (prefix + "." if prefix else "") + escaped
        if isinstance(value, dict) and value:
            yield from locale_paths(value, path)
        else:
            yield path


def digest(f):
    with f.open("rb") as b:
        return hashlib.file_digest(b, "sha256").hexdigest()


def run(name, manifest, source, out, query=None, sum_values=False):
    if name == "lookup":
        from . import lookup

        lookup.check({"lookup": query, "sum_values": sum_values}, list(manifest))
        return lookup.run(source / next(iter(manifest)), out, query, sum_values)
    data = {}
    groups = defaultdict(list)
    for p in manifest:
        f = source / p
        if name in ("inventory", "duplicates"):
            d = digest(f)
            groups[d].append(p)
            data[p] = [f.stat().st_size, d]
        elif name == "table-audit":
            data[p] = dict(tables(f))
        elif name == "editorial":
            lines = text(f).splitlines()
            seen = Counter(x.strip().casefold() for x in lines if x.strip())
            data[p] = dict(
                characters=sum(map(len, lines)),
                lines=len(lines),
                long_lines=[i for i, x in enumerate(lines, 1) if len(x) > 160],
                repeated=[
                    i for i, x in enumerate(lines, 1) if seen[x.strip().casefold()] > 1
                ],
                placeholders=[
                    i
                    for i, x in enumerate(lines, 1)
                    if re.search(r"\b(TODO|FIXME|TBD)\b|待补|待定", x, re.IGNORECASE)
                ],
            )
        elif name == "sources":
            for ref in re.findall(
                r"https?://[^\s<>\"）)]+|10\.\d{4,9}/[-._;()/:A-Za-z0-9]+", text(f)
            ):
                groups[ref.rstrip(".,;。")].append(p)
        elif name == "syntax":
            ext = f.suffix.lower()
            if ext == ".py":
                ast.parse(text(f))
            elif ext == ".json":
                json.loads(text(f))
            else:
                data[p] = "skipped"
                continue
            data[p] = "parsed"
        elif name == "locales":
            obj = json.loads(text(f))
            if not isinstance(obj, dict):
                raise ValueError("locales expects top-level JSON dictionaries")
            for k in locale_paths(obj):
                groups[k].append(p)
    if name == "syntax" and "parsed" not in data.values():
        raise ValueError("no .py or .json inputs")
    if name == "duplicates":
        data = {k: v for k, v in groups.items() if len(v) > 1}
    if name == "sources":
        data = {k: sorted(set(v)) for k, v in groups.items()}
    if name == "locales":
        data = {p: sorted(k for k, v in groups.items() if p not in v) for p in manifest}
    (out / (name + ".json")).write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return f"{name}: {len(manifest)} inputs, {len(data)} entries"
