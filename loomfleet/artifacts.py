"""Preview only completed output manifests. Never interpret returned HTML or scripts."""

from pathlib import Path

from . import mesh as m
from . import workspace as ws

MAX_DOWNLOAD = 32 * m.LIMIT
MAX_PREVIEW = 256 * 1024
TEXT = {
    ".txt",
    ".log",
    ".md",
    ".json",
    ".jsonl",
    ".csv",
    ".tsv",
    ".diff",
    ".xml",
    ".yaml",
    ".yml",
    ".py",
    ".js",
    ".toml",
    ".sql",
    ".html",
    ".css",
}


def handle(a):
    with m.LOCK:
        run = m.S["runs"].peek(a["id"])
        m.check(
            run["status"] in ("ready", "done"), "No completed output for this task."
        )
        manifest = m.loadfiles(run, "output")
        path = a.get("path")
        if not path and len(manifest) == 1:
            path = next(iter(manifest))
        m.check(
            isinstance(path, str)
            and path in manifest
            and path in run.get("artifacts", []),
            "Choose a returned artifact.",
        )
        ws.relative(path)
        blocks = list(manifest[path])
        recipe = run.get("recipe")
    size = sum(ws.block(d).stat().st_size for d in blocks)
    if a["op"] == "export":
        m.check(
            size <= MAX_DOWNLOAD, "Use the local results folder for files above 32 MiB."
        )
        return b"".join(ws.checked_block(d) for d in blocks)
    out = dict(path=path, bytes=size, recipe=recipe, downloadable=size <= MAX_DOWNLOAD)
    if size > MAX_PREVIEW or Path(path).suffix.lower() not in TEXT:
        return dict(out, kind="large" if size > MAX_PREVIEW else "binary")
    raw = b"".join(ws.checked_block(d) for d in blocks)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeError:
        return dict(out, kind="binary")
    if "\x00" in text:
        return dict(out, kind="binary")
    return dict(out, kind="text", text=text, sha256=m.sha(raw))
