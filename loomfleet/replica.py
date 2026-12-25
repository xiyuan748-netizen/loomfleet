"""Checkpoints and opt-in standby on storage with reliable exclusive locks."""

import contextlib
import hashlib
import json
import os
import re
import secrets
import shutil
import sqlite3
import ssl
import stat
import tempfile
import threading
from pathlib import Path

import portalocker

from . import checkpoint, filepolicy, lifecycle, storage
from . import mesh as m
from . import workspace as ws

IDENTITY = ("hub.pem", "hub.key", "settings.json", "local/node.json")
REQUIRED = {"mesh.db", *IDENTITY}
RUN_FILE = re.compile(
    r"runs/[0-9a-f]{16}/(?:base\.json|changes\.diff|edits\.json|manifest\.json|output\.json|(?:result-[0-9a-f]{16}|delivery|check-[0-9a-f]{16})/(.+))$"
)
BLOCK = re.compile(r"blocks/([0-9a-f]{2})/(\1[0-9a-f]{62})$")


def permitted(name):
    if name in REQUIRED or name in {"channel", "Project/.loomignore"}:
        return True
    if name.startswith("Project/"):
        return filepolicy.portable(name[8:])
    result = RUN_FILE.fullmatch(name)
    if result:
        return result[1] is None or filepolicy.portable(result[1])
    return bool(BLOCK.fullmatch(name))


def stamp(path):
    info = path.lstat()
    m.check(
        stat.S_ISREG(info.st_mode)
        and not filepolicy.linked(path)
        and path.resolve() == path,
        "Checkpoint sources must be regular files.",
    )
    return info.st_size, info.st_ino, info.st_mtime_ns, info.st_ctime_ns


def locations(path, key, root):
    m.check(
        path.resolve() != key.resolve(), "Use separate paths for the archive and key."
    )
    for item in (path, key):
        m.check(
            not filepolicy.linked(item)
            and not item.resolve().is_relative_to(root)
            and not item.resolve().is_relative_to(m.ROOT),
            "Keep the backup and key outside the project and Loomfleet profile.",
        )


def inventory(root, db, profile=None):
    profile = profile or m.ROOT
    files = {}
    names = set()
    total = 0

    def add(item, name):
        nonlocal total
        marker = filepolicy.normalize(name)
        m.check(
            marker not in names and permitted(name),
            "Invalid or colliding checkpoint entry.",
        )
        info = stamp(item)
        total += info[0]
        m.check(
            total <= checkpoint.MAX and len(files) < checkpoint.MAX_ITEMS,
            "Checkpoint exceeds 16 GiB or 100,000 entries.",
        )
        names.add(marker)
        files[name] = (item, info)

    add(db, "mesh.db")
    for name in IDENTITY:
        add(profile / name, name)
    if (profile / "channel").exists():
        add(profile / "channel", "channel")
    files_root = profile / "runs"
    m.check(not filepolicy.linked(files_root), "Linked run directory.")
    referenced = set()
    if files_root.exists():

        def failed(err):
            raise err

        for directory, folders, items in os.walk(files_root, onerror=failed):
            parent = Path(directory)
            folders[:] = [f for f in folders if not f.startswith(".")]
            m.check(
                not any(filepolicy.linked(parent / f) for f in folders),
                "Linked run subdirectory.",
            )
            for item in items:
                source = parent / item
                name = source.relative_to(profile).as_posix()
                # Only include Loomfleet-owned records and declared output layouts.
                if not permitted(name):
                    continue
                add(source, name)
                if parent.parent == files_root and item in (
                    "manifest.json",
                    "output.json",
                ):
                    m.check(
                        files[name][1][0] <= 12 * m.LIMIT, "Oversized file manifest."
                    )
                    manifest = json.loads(source.read_bytes())
                    ws.validate_manifest(manifest)
                    referenced.update(d for values in manifest.values() for d in values)
                    m.check(
                        len(referenced) <= checkpoint.MAX_ITEMS,
                        "Too many referenced blocks.",
                    )
    for digest in sorted(referenced):
        block = ws.block(digest, profile / "blocks")
        add(block, block.relative_to(profile).as_posix())
    if root is None:
        return files
    filepolicy.rules(root)
    if (root / ".loomignore").exists():
        add(root / ".loomignore", "Project/.loomignore")
    for rel in ws.project_files(root):
        add(root / rel, "Project/" + rel)
    return files


def write_file(archive, name, path, expected):
    m.check(stamp(path) == expected, "Source changed while preparing the checkpoint.")
    digest = hashlib.sha256() if name.startswith("blocks/") else None
    size = 0
    with path.open("rb") as src, archive.open(name, "w", force_zip64=True) as dest:
        while chunk := src.read(m.LIMIT):
            size += len(chunk)
            m.check(size <= expected[0], "Checkpoint source changed.")
            if digest:
                digest.update(chunk)
            dest.write(chunk)
    m.check(
        size == expected[0] and stamp(path) == expected, "Checkpoint source changed."
    )
    if digest:
        m.check(digest.hexdigest() == path.name, "A referenced file block is damaged.")


def snapshot(path, key, *, replace=False):
    m.check(
        (m.ROOT / "mesh.db").is_file() and m.CFG.is_file(),
        "No initialized hub to back up.",
    )
    path = Path(path).expanduser().absolute()
    key = Path(key).expanduser().absolute()
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp).resolve() / "mesh.db"
        with (
            contextlib.closing(sqlite3.connect(db)) as dest,
            contextlib.closing(
                sqlite3.connect(
                    (m.ROOT / "mesh.db").as_uri() + "?mode=ro", uri=True, timeout=15
                )
            ) as src,
        ):
            src.backup(dest)
            state = storage.meta(dest)
            root = filepolicy.project_root(state["project"])
            locations(path, key, root)
        files = inventory(root, db)
        with checkpoint.writer(path, key, replace=replace) as archive:
            for name, (source, expected) in files.items():
                write_file(archive, name, source, expected)
            m.check(
                inventory(root, db) == files,
                "Files changed. Retry the checkpoint during a quiet period.",
            )
        return dict(
            entries=len(files),
            bytes=sum(info[0] for _, info in files.values()),
            format=2,
        )


def extract(archive, folder):
    entries = archive.infolist()
    m.check(0 < len(entries) <= checkpoint.MAX_ITEMS, "Invalid checkpoint entry count.")
    total = sum(item.file_size for item in entries)
    m.check(
        total <= checkpoint.MAX and total < shutil.disk_usage(folder).free,
        "Not enough space or checkpoint exceeds 16 GiB.",
    )
    seen = set()
    for item in entries:
        name = item.filename
        unique = filepolicy.normalize(name)
        m.check(
            permitted(name)
            and unique not in seen
            and item.orig_filename == name
            and not item.is_dir()
            and not stat.S_ISLNK(item.external_attr >> 16),
            "Invalid checkpoint entry.",
        )
        seen.add(unique)
    m.check(REQUIRED.issubset(archive.namelist()), "Missing hub identity or database.")
    for item in entries:
        name = item.filename
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256() if name.startswith("blocks/") else None
        length = 0
        with archive.open(item) as src, target.open("xb") as out:
            while chunk := src.read(m.LIMIT):
                length += len(chunk)
                m.check(length <= item.file_size, "Invalid checkpoint file length.")
                if digest:
                    digest.update(chunk)
                out.write(chunk)
        m.check(length == item.file_size, "Incomplete checkpoint entry.")
        if digest:
            m.check(digest.hexdigest() == target.name, "Damaged block in checkpoint.")
    for name in ("manifest.json", "output.json"):
        for item in (folder / "runs").glob("*/" + name):
            m.check(item.stat().st_size <= 12 * m.LIMIT, "Oversized file manifest.")
            manifest = json.loads(item.read_bytes())
            ws.validate_manifest(manifest)
            for values in manifest.values():
                m.check(
                    all(f"blocks/{d[:2]}/{d}" in seen for d in values),
                    "Incomplete checkpoint manifest.",
                )
    return dict(entries=len(entries), bytes=total)


def prepare(folder, destination, *, keep_project=False):
    """Validate offline, keep paired identities, and remove stale authorizations."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(folder / "hub.pem", folder / "hub.key")
    operator = json.loads((folder / "settings.json").read_bytes())
    local = json.loads((folder / "local/node.json").read_bytes())
    m.check(
        local["cert"] == (folder / "hub.pem").read_text()
        and operator["local"] == local["id"],
        "Mismatched hub identity.",
    )
    operator["admin"] = secrets.token_urlsafe(32)
    m.atomic(folder / "settings.json", m.dump(operator))
    db, state = storage.open_store(folder / "mesh.db", m.default_state())
    try:
        m.check(
            db.execute("PRAGMA quick_check(1)").fetchone() == ("ok",),
            "Invalid checkpoint database.",
        )
        m.check(
            state["nodes"][local["id"]]["hash"] == m.sha(local["secret"].encode()),
            "Invalid local worker in checkpoint.",
        )
        old = state["project"]
        if keep_project:
            m.check(
                m.valid_project(Path(old)),
                "Select an available project in the old hub before importing.",
            )
            m.check(
                not state["jobs"].active() and not state["runs"].active(),
                "Finish or cancel active tasks in the old hub before importing.",
            )
        # A device grant is local to its original controller and project.
        # The private phone profile is never part of the checkpoint.
        state.pop("trusted_phone", None)
        state.update(
            project=old if keep_project else str(destination / "Project"),
            auto=False,
            autonomous=False,
            grants={},
            tickets={},
            invite_labels={},
        )
        state["rtc_keys"] = {
            k: v
            for k, v in state.get("rtc_keys", {}).items()
            if v.get("node") in state["nodes"]
            and not state["nodes"][v["node"]].get("revoked")
        }
        for record in state["nodes"].values():
            record["last"] = 0
        if not keep_project:
            (folder / "Project").mkdir(exist_ok=True)
        filepolicy.rules(Path(old) if keep_project else folder / "Project")
        for index, run in enumerate(state["runs"].values()):
            run["auto"] = False
            run.pop("autonomous", None)
            run.pop("review_grant", None)
            if run["root"] != old:
                run["root"] = str(destination / "detached")
                if run["status"] in ("working", "merging", "ready"):
                    run.update(
                        status="failed",
                        error="Different project in checkpoint.",
                        ended=m.now(),
                    )
                    for job in state["jobs"].children(run["id"]):
                        if job["status"] in ("queue", "busy", "waiting"):
                            job.update(
                                status="cancelled", ended=m.now(), lease="", until=0
                            )
                            job.pop("uploaded", None)
            else:
                run["root"] = state["project"]
                if run["status"] == "merging":
                    run["status"] = (
                        "done" if run.get("direction") == "undo" else "ready"
                    )
                    run.pop("direction", None)
                    run["error"] = (
                        "Check project files before resuming this interrupted delivery."
                    )
            if (index + 1) % 256 == 0:
                storage.commit(db, state)
        for job in state["jobs"].active():
            if job["status"] == "busy":
                job.update(
                    status="queue",
                    error="Restored checkpoint.",
                    lease="",
                    until=0,
                    queued=m.now(),
                    attempt=max(0, job["attempt"] - 1),
                )
                job.pop("uploaded", None)
        storage.commit(db, state)
        return dict(runs=len(state["runs"]), workers=len(state["nodes"]))
    finally:
        db.close()


def publish(folder):
    published = []
    try:
        # settings.json is the ready marker. Publish it last.
        for source in sorted(folder.iterdir(), key=lambda p: p.name == "settings.json"):
            dest = m.ROOT / source.name
            m.check(
                not dest.exists() and not filepolicy.linked(dest),
                "Destination is no longer empty.",
            )
            source.rename(dest)
            published.append(dest)
    except BaseException:
        for item in reversed(published):
            item.rename(folder / item.name)
        raise


def restore(path, key, *, verify=False):
    if not verify:
        m.check(
            not any(
                p.name not in (".hub.lock", ".allow-display-sleep")
                for p in m.ROOT.iterdir()
            ),
            "Restore requires a fresh, empty Loomfleet profile.",
        )
    with tempfile.TemporaryDirectory(dir=None if verify else m.ROOT) as tmp:
        folder = Path(tmp).resolve()
        try:
            with checkpoint.reader(path, key) as (archive, version):
                report = extract(archive, folder)
            report.update(format=version, **prepare(folder, m.ROOT))
        except (
            KeyError,
            TypeError,
            AttributeError,
            sqlite3.Error,
            ssl.SSLError,
            RecursionError,
        ) as error:
            raise ValueError("Checkpoint metadata could not be validated.") from error
        if not verify:
            publish(folder)
        return report


def operate(a):
    path = a.archive.expanduser()
    key = a.key.expanduser()
    if a.cmd == "backup":
        return snapshot(path, key, replace=a.replace)
    if a.cmd == "backup-check":
        return restore(path, key, verify=True)
    with lifecycle.singleton(m.ROOT, "hub"):
        if a.cmd == "restore":
            return restore(path, key)
        with portalocker.Lock(str(path) + ".lock", mode="a", timeout=31536000):
            if path.exists():
                restore(path, key)
            else:
                m.check(
                    m.CFG.exists(), "Initialize the first standby hub before starting."
                )
                snapshot(path, key)
            print("Checkpoint ready. Holding the shared storage lock.", flush=True)
            stop = threading.Event()

            def replicate():
                while not stop.wait(30):
                    try:
                        snapshot(path, key, replace=True)
                    except Exception as e:
                        print("Checkpoint failed:", e, flush=True)

            thread = threading.Thread(target=replicate, daemon=True)
            thread.start()
            try:
                m.serve()
            finally:
                stop.set()
                thread.join()
            snapshot(path, key, replace=True)
    return {"stopped": True}
