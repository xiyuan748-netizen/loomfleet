"""Recoverable multi-file delivery with a last writer check at every path.

Each replacement is atomic on its own filesystem. If a later write fails, roll
back only paths that are still identical to what this attempt wrote. A stored
intent lets a restarted process resume without guessing which version is newer.
"""

from . import filepolicy
from . import mesh as m


class VersionChanged(ValueError):
    """A project file differs from the snapshot, before any write."""


def current(path):
    if not path.exists():
        return None
    m.check(path.stat().st_size <= 16 * m.LIMIT, "File has changed since review.")
    return path.read_bytes()


def encoded(files, path):
    return files[path].encode("utf-8") if path in files else None


def change(root, path, old, new):
    target = m.safe(root, path)
    m.check(current(target) == old, "File changed during delivery. Review " + path)
    if new is None:
        # Only a new file created by this proposal, with content rechecked above.
        target.unlink()
    elif old is None:
        m.atomic(target, new, create_only=True)
    else:
        m.atomic(target, new)


def preview(run, undo=False):
    m.check(run["root"] == m.S["project"], "Select the original project first.")
    recovering = run["status"] == "merging"
    if undo:
        m.check(
            (recovering or run["status"] == "done")
            and run.get("merged")
            and not run.get("reverted"),
            "This delivery cannot be undone.",
        )
    else:
        m.check(
            run["status"] in ("ready", "merging"),
            "The proposal is not ready for delivery.",
        )
    if recovering:
        m.check(
            run.get("direction", "apply") == ("undo" if undo else "apply"),
            "Finish the pending delivery first.",
        )
    base = m.loadfiles(run, "base")
    edits = m.loadfiles(run, "edits")
    m.validate(edits, staged=True)
    m.check(edits, "No changes to deliver.")
    expected = run.get("delivery_hash") or run.get("review_input_hash")
    fingerprint = m.sha(m.dump([base, edits]).encode())
    m.check(
        not expected or expected == fingerprint,
        "Staged data changed. Review the original delivery.",
    )
    paths = sorted(set(base) | set(edits))
    m.check(
        len({filepolicy.normalize(p) for p in paths}) == len(paths),
        "Filenames differ only by case or Unicode form.",
    )
    changes = []
    for path in paths:
        if undo and path not in edits:
            continue
        old = encoded(base, path)
        new = encoded(edits, path) if path in edits else old
        if undo:
            old, new = new, old
        observed = current(m.safe(run["root"], path))
        if recovering and observed == new:
            continue
        if observed != old:
            raise VersionChanged(
                "File changed since review. Original preserved at " + path
            )
        if old != new:
            changes.append((path, old, new))
    return changes, fingerprint


def apply(run, undo=False):
    changes, fingerprint = preview(run, undo)
    _commit(run, changes, fingerprint, undo)


def _commit(run, changes, fingerprint, undo=False):
    """Journal a validated plan, recheck each path and undo partial writes."""
    recovering = run["status"] == "merging"
    run.update(
        status="merging",
        direction="undo" if undo else "apply",
        delivery_hash=fingerprint,
        error="",
    )
    m.save()
    written = []
    try:
        for path, old, new in changes:
            change(run["root"], path, old, new)
            written.append((path, old, new))
    except Exception as exc:
        unresolved = []
        for path, old, new in reversed(written):
            try:
                change(run["root"], path, new, old)
            except (ValueError, OSError):
                unresolved.append(path)
        message = str(exc)[:240]
        if unresolved:
            message += (
                " · Check files changed during recovery: " + ", ".join(unresolved)[:180]
            )
        # Keep the intent in the database for interrupted resumptions.
        run.update(status="merging", error=message)
        if not recovering and not written and isinstance(exc, FileExistsError):
            # A concurrent exclusive create failed before our first write.
            run.update(status="done" if undo else "ready")
            run.pop("direction", None)
        elif not unresolved:
            try:
                base = m.loadfiles(run, "base")
                edits = m.loadfiles(run, "edits")
                before = edits if undo else base
                if all(
                    current(m.safe(run["root"], p)) == encoded(before, p) for p in edits
                ):
                    run.update(status="done" if undo else "ready")
                    run.pop("direction", None)
            except (ValueError, OSError):
                pass
        m.event("Delivery stopped · " + message[:160])
        m.save()
        raise ValueError(message) from exc
    run.pop("direction", None)
    run.update(status="done", error="", ended=m.now())
    run["reverted" if undo else "merged"] = m.now()
    m.event(("Undid delivery · " if undo else "Applied delivery · ") + run["goal"][:50])
    m.save()
