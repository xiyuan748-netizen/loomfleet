"""Model-free tasks for ordinary project folders. Input files are never executed."""

import ast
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
    with f.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.reader(stream, delimiter="\t" if f.suffix.lower() == ".tsv" else ",")
        header = next(rows, [])
        missing = [0] * len(header)
        odd = []
        total = 0
        for row in rows:
            total += 1
            if len(row) != len(header) and len(odd) < 100:
                odd.append(rows.line_num)
            for i in range(len(header)):
                if i >= len(row) or not row[i].strip():
                    missing[i] += 1
        yield (
            "data",
            dict(
                rows=total,
                columns=len(header),
                duplicates=[k for k, v in Counter(header).items() if v > 1],
                empty_by_column=missing,
                width_mismatch_lines_first_100=odd,
            ),
        )


def digest(f):
    with f.open("rb") as b:
        return hashlib.file_digest(b, "sha256").hexdigest()


def run(name, manifest, source, out):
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
            for k in obj:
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
