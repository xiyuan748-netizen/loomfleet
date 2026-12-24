"""Opt-in warm standby. Requires a single shared filesystem with reliable exclusive locking."""

import io
import json
import sqlite3
import tempfile
import threading
import time
import zipfile
from pathlib import Path

import portalocker
from cryptography.fernet import Fernet

from . import mesh as m
from . import workspace as ws

MAX = 128 * m.LIMIT


def snapshot(path, key):
    m.check(key.resolve() != path.resolve(), "archive cannot be its own key")
    if not (m.ROOT / "mesh.db").is_file():
        raise ValueError("No hub database to back up")
    if not key.exists():
        key.parent.mkdir(parents=True, exist_ok=True)
        with key.open("xb") as f:
            f.write(Fernet.generate_key())
    cipher = Fernet(key.read_bytes())
    with tempfile.TemporaryDirectory() as tmp:
        dest = sqlite3.connect(Path(tmp) / "db")
        src = sqlite3.connect(m.ROOT / "mesh.db")
        try:
            src.backup(dest)
            state = json.loads(
                dest.execute("select data from mesh where id=1").fetchone()[0]
            )
        finally:
            src.close()
            dest.close()
        buf = io.BytesIO()
        total = 0
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:

            def put(f, name):
                nonlocal total
                m.check(f.is_file() and not f.is_symlink(), "invalid snapshot source")
                total += f.stat().st_size
                m.check(total <= MAX, "warm snapshot exceeds 128 MiB")
                z.write(f, name)

            put(Path(tmp) / "db", "mesh.db")
            for f in [
                "hub.pem",
                "hub.key",
                "settings.json",
                "local/node.json",
                "channel",
            ]:
                if (m.ROOT / f).exists():
                    put(m.ROOT / f, f)
            for name in ("runs", "blocks"):
                for f in (m.ROOT / name).rglob("*"):
                    if f.is_file():
                        put(f, f.relative_to(m.ROOT).as_posix())
            root = Path(state["project"])
            m.check(
                not key.resolve().is_relative_to(root)
                and not path.resolve().is_relative_to(root),
                "keep backups outside project",
            )
            for p in ws.project_files(root):
                put(ws.member(root, p), "Project/" + p)
        m.atomic(path, cipher.encrypt(buf.getvalue()))


def restore(path, key):
    m.check(not m.CFG.exists(), "restore only into a fresh LOOM_HOME")
    data = Fernet(key.read_bytes()).decrypt(path.read_bytes())
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for f in z.namelist():
            target = m.ROOT / f
            m.check(
                target.resolve().is_relative_to(m.ROOT) and not target.exists(),
                "unsafe archive destination",
            )
        z.extractall(m.ROOT)
    m.open_db()
    old = m.S["project"]
    m.S.update(project=str(m.ROOT / "Project"), auto=False, grants={})
    (m.ROOT / "Project").mkdir(exist_ok=True)
    for r in m.S["runs"].values():
        if r["root"] != old:
            r["root"] = str(m.ROOT / "detached")
            if r["status"] in ("working", "merging", "ready"):
                m.stop(r, "different project")
        else:
            r.update(root=m.S["project"], auto=False)
            if r["status"] == "merging":
                r["status"] = "ready"
    for j in m.S["jobs"].active():
        if j["status"] == "busy":
            m.retry(j, "restored checkpoint")
    m.save()
    m.DB.close()


def operate(a):
    if a.cmd == "backup":
        return snapshot(a.archive, a.key)
    if a.cmd == "restore":
        return restore(a.archive, a.key)
    lock = portalocker.Lock(str(a.archive) + ".lock", mode="a", timeout=31536000)
    with lock:
        if a.archive.exists():
            restore(a.archive, a.key)
        else:
            m.check(m.CFG.exists(), "start the existing hub first")

        def replicate():
            while True:
                try:
                    with m.LOCK:
                        snapshot(a.archive, a.key)
                except Exception as e:
                    print("Checkpoint failed:", e, flush=True)
                time.sleep(30)

        threading.Thread(target=replicate, daemon=True).start()
        m.serve()
