"""One-way local import for an offline profile. Leave its project and original data in place."""

import contextlib
import hashlib
import json
import re
import sqlite3
import tempfile
from pathlib import Path

from . import lifecycle, node, replica, server
from . import mesh as m

STOP = "Close the previous Loomfleet process on this computer, then try again."


def offline():
    try:
        with server.listener("127.0.0.1", m.UI):
            pass
    except OSError:
        raise ValueError(STOP) from None


def import_hub(source, stage):
    offline()
    database = source / "mesh.db"
    initial = replica.stamp(database)
    with contextlib.closing(
        sqlite3.connect(database.as_uri() + "?mode=ro", uri=True, timeout=3)
    ) as old:
        revision = old.execute("PRAGMA data_version").fetchone()
        copied = stage / "mesh.db"
        with contextlib.closing(sqlite3.connect(copied)) as fresh:
            old.backup(fresh)
        files = replica.inventory(None, copied, source)
        for name, (path, expected) in files.items():
            if name == "mesh.db":
                continue
            target = stage / name
            target.parent.mkdir(exist_ok=True, parents=True)
            digest = hashlib.sha256() if name.startswith("blocks/") else None
            size = 0
            with path.open("rb") as src, target.open("xb") as out:
                while part := src.read(m.LIMIT):
                    size += len(part)
                    m.check(size <= expected[0], STOP)
                    if digest:
                        digest.update(part)
                    out.write(part)
            m.check(size == expected[0] and expected == replica.stamp(path), STOP)
            if digest:
                m.check(
                    digest.hexdigest() == path.name,
                    "A referenced file block is damaged.",
                )
        m.check(files == replica.inventory(None, copied, source), STOP)
        result = replica.prepare(stage, m.ROOT, keep_project=True)
        m.check(
            old.execute("PRAGMA data_version").fetchone() == revision
            and replica.stamp(database) == initial,
            STOP,
        )
    offline()
    return dict(role="hub", **result)


def import_worker(source, stage):
    path = source / "local/node.json"
    before = replica.stamp(path)
    m.check(before[0] < 65536, "Invalid worker identity.")
    m.check(
        not (path.parent / "pending.json").exists(),
        "Return the pending result before moving this worker.",
    )
    info = json.loads(path.read_bytes())
    m.check(
        "ticket" not in info
        and re.fullmatch(r"[0-9a-f]{16}", info["id"])
        and re.fullmatch(r"[A-Za-z0-9_-]{16,128}", info["secret"]),
        "Complete pairing on the previous worker first.",
    )
    node.validate_target(info)
    m.check(replica.stamp(path) == before, STOP)
    m.atomic(stage / "local/node.json", m.dump(info))
    return dict(role="worker")


def import_profile(path, *, check=False):
    source = path.expanduser().resolve(strict=True)
    m.check(
        source.is_dir()
        and not source.is_relative_to(m.ROOT)
        and not m.ROOT.is_relative_to(source),
        "Use two separate profile directories.",
    )
    m.check(
        node.folder() == m.ROOT / "local",
        "Import without overriding the worker directory.",
    )
    with contextlib.ExitStack() as stack:
        if not check:
            for kind in ("hub", "launcher"):
                stack.enter_context(lifecycle.singleton(m.ROOT, kind))
            m.check(
                all(
                    p.name in {".hub.lock", ".launcher.lock", ".allow-display-sleep"}
                    for p in m.ROOT.iterdir()
                ),
                "Import into a fresh profile only.",
            )
        stage = Path(
            stack.enter_context(
                tempfile.TemporaryDirectory(dir=None if check else m.ROOT)
            )
        ).resolve()
        try:
            if (source / "settings.json").exists():
                report = import_hub(source, stage)
            else:
                m.check(
                    (source / "local/node.json").is_file(),
                    "Select a Loomfleet profile directory.",
                )
                report = import_worker(source, stage)
        except (KeyError, TypeError, AttributeError, sqlite3.Error) as error:
            raise ValueError("Unsupported Loomfleet profile.") from error
        if not check:
            replica.publish(stage)
        return dict(report, installed=not check, auto=False, model_access=False)
