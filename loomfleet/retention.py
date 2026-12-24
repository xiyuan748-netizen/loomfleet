"""Storage accounting and conservative deletion of unreferenced cached blocks."""

import contextlib
import json
import re
import shutil
import time

from . import filepolicy
from . import mesh as m
from . import workspace as ws


def entries():
    root = m.ROOT / "blocks"
    if not root.is_dir():
        return
    m.check(not filepolicy.linked(root), "Cache location is a link. Cleanup refused.")
    for shard in root.iterdir():
        if (
            not re.fullmatch("[a-f0-9]{2}", shard.name)
            or filepolicy.linked(shard)
            or not shard.is_dir()
        ):
            continue
        for p in shard.iterdir():
            if (
                not re.fullmatch(shard.name + "[a-f0-9]{62}", p.name)
                or filepolicy.linked(p)
                or not p.is_file()
            ):
                continue
            info = p.stat()
            yield (info.st_mtime, info.st_size, p)


def trim_worker(cap_mib):
    # A hub and its local worker share one store. Its manifest references always take priority.
    if m.CFG.exists() or (m.ROOT / "mesh.db").exists():
        return
    records = sorted(entries())
    total = sum(n for _, n, _ in records)
    for _, n, path in records:
        if total <= cap_mib * m.LIMIT:
            return
        if filepolicy.linked(path):
            continue
        path.unlink(missing_ok=True)
        total -= n


def scan():
    refs = set()
    run_bytes = 0
    root = m.ROOT / "runs"
    m.check(not filepolicy.linked(root), "Run directory must not be a link.")
    for name in ("manifest.json", "output.json"):
        for manifest in root.glob("*/" + name):
            m.check(
                not filepolicy.linked(manifest.parent)
                and not filepolicy.linked(manifest),
                "Linked manifest. Cleanup refused.",
            )
            data = json.loads(manifest.read_text(encoding="utf-8"))
            m.check(
                isinstance(data, dict)
                and all(isinstance(v, list) for v in data.values()),
                "Invalid manifest. Cleanup refused.",
            )
            for digests in data.values():
                for d in digests:
                    ws.block(d)
                    refs.add(d)
    for path in root.rglob("*"):
        if path.is_file() and not filepolicy.linked(path):
            run_bytes += path.stat().st_size
    return refs, run_bytes


@contextlib.contextmanager
def maintenance():
    from .server import PREPARATIONS

    with contextlib.ExitStack() as stack:
        for _ in range(2):
            m.check(
                PREPARATIONS.acquire(blocking=False),
                "A snapshot is being prepared. Try again later.",
            )
            stack.callback(PREPARATIONS.release)
        with m.LOCK:
            m.check(
                not m.S["runs"].active() and not m.S["jobs"].active(),
                "Wait until all active jobs finish.",
            )
            yield


def inspect(days=7, apply=False):
    m.check(type(days) is int and 1 <= days <= 3650, "Choose an age of 1 to 3650 days.")
    with maintenance() if apply else contextlib.nullcontext():
        cutoff = time.time() - days * 86400
        referenced, run_bytes = scan()
        count = size = unused = reclaimed = selected = 0
        for stamp, n, path in entries():
            count += 1
            size += n
            if path.name in referenced or stamp > cutoff:
                continue
            unused += n
            selected += 1
            if apply:
                # Never operate outside the shard, or on a file that has been repurposed.
                m.check(
                    not filepolicy.linked(path)
                    and path.stat().st_mtime == stamp
                    and n <= ws.CHUNK
                    and m.sha(path.read_bytes()) == path.name,
                    "Modified cache file. Cleanup stopped.",
                )
                path.unlink()
                reclaimed += n
        with m.LOCK:
            active = bool(m.S["runs"].active() or m.S["jobs"].active())
            runs = len(m.S["runs"])
        db = (m.ROOT / "mesh.db").stat().st_size
        return dict(
            days=days,
            active=active,
            runs=runs,
            db_bytes=db,
            run_bytes=run_bytes,
            block_count=count,
            block_bytes=size,
            unused_count=selected,
            unused_bytes=unused,
            applied=apply,
            reclaimed_bytes=reclaimed,
            free_bytes=shutil.disk_usage(m.ROOT).free,
        )
