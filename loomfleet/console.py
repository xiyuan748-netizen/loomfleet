"""Small, loopback-only projections for the local console."""

import json
import os
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import NamedTuple

from . import limits, scheduling
from . import mesh as m

SAMPLE = "order_id,product,units,region\n1001,desk,3,East\n1002,lamp,,North\n1003,chair,4\n1004,monitor,1,West\n"


def sample(*, workers=None, phone=None):
    # A separate synthetic input never touches, reads or switches the real project.
    root = m.ROOT / "samples"
    root.mkdir(exist_ok=True)
    name = "sample-orders.csv"
    path = m.safe(root, name)
    if not path.exists():
        m.atomic(path, SAMPLE)
    m.check(
        path.read_bytes() == SAMPLE.encode(),
        "Sample changed. The existing file has been preserved.",
    )
    return m.start(
        dict(
            goal="Sample · Order quality",
            mode="recipe",
            recipe="table-audit",
            files=[name],
            workers=workers or [],
        ),
        sample=True,
        phone=phone,
    )


def summary(r):
    item = {
        k: r[k]
        for k in (
            "id",
            "status",
            "mode",
            "goal",
            "created",
            "ended",
            "error",
            "sample",
            "recipe",
            "engine",
            "merged",
            "reverted",
            "autonomous",
            "direction",
            "phone",
            "held",
        )
        if k in r
    }
    item.update(
        summary=r.get("summary", "")[:350],
        file_count=len(r.get("files", [])),
        other_project=r["root"] != m.S["project"] and not r.get("sample"),
    )
    return item


def statuses():
    counts = Counter()
    for status, count in m.DB.execute(
        "SELECT status,count(*) FROM records WHERE kind='runs' GROUP BY status"
    ):
        counts[status] = count
    return counts


def history(a):
    status = a.get("filter", "")
    search = a.get("q", "").strip().casefold()[:160]
    limit = max(1, min(100, int(a.get("limit", 25))))
    offset = max(0, int(a.get("offset", 0)))
    if status == "queued":
        return queued_history(search, offset, limit)
    if not status and not search:
        runs = m.S["runs"]
        return dict(
            total=len(runs),
            offset=offset,
            runs=[summary(r) for r in runs.recent(limit, offset)],
        )
    # Use a fixed parameterized query and only hydrate matches on this page.
    where = "kind='runs'"
    values = []
    if status:
        m.check(
            status in ("working", "ready", "done", "failed", "cancelled", "merging"),
            "Unknown status.",
        )
        where += " AND status=?"
        values.append(status)
    if search:
        m.DB.create_function(
            "fold", 1, lambda s: (s or "").casefold(), deterministic=True
        )
        where += " AND (instr(fold(json_extract(payload,'$.goal')),?) OR instr(uid,?))"
        values.extend([search, search])
    count = m.DB.execute(
        "SELECT count(*) FROM records WHERE " + where, values
    ).fetchone()[0]
    cursor = m.DB.execute(
        "SELECT payload FROM records WHERE "
        + where
        + " ORDER BY seq DESC LIMIT ? OFFSET ?",
        [*values, limit, offset],
    )
    return dict(
        total=count, offset=offset, runs=[summary(json.loads(row[0])) for row in cursor]
    )


class QueueSnapshot(NamedTuple):
    busy: set
    waiting: dict
    report: dict


def queue_snapshot(t):
    """Count each run once, retaining every step in the reason totals."""

    def order(item):
        # All steps in one run inherit the same timeout. On a tie, prefer
        # a concrete obstacle over a step ready for immediate pickup.
        return item["since"], item["reason"] == "dispatching"

    active = m.S["jobs"].active()
    busy = {j["node"] for j in active if j["status"] == "busy"}
    running = Counter(j["run"] for j in active if j["status"] == "busy")
    holds = Counter()
    states = {}
    for j in active:
        if j["status"] != "queue":
            continue
        run = m.S["runs"][j["run"]]
        step = scheduling.queue_detail(j, run, m.S, t, busy)
        holds[step["reason"]] += 1
        previous = states.get(j["run"])
        if previous:
            step = min(previous, step, key=order)
        step["steps"] = (previous["steps"] if previous else 0) + 1
        step["running"] = running[j["run"]]
        states[j["run"]] = step
    report = {
        "now": t,
        "running_steps": running.total(),
        "parallel": limits.current(m.S)["parallel"],
        "queued_tasks": len(states),
        "queued_steps": holds.total(),
        "oldest_since": min((s["since"] for s in states.values()), default=None),
        "next_deadline": min(
            (s["deadline"] for s in states.values() if s["deadline"] is not None),
            default=None,
        ),
        "reasons": holds,
    }
    return QueueSnapshot(busy, states, report)


def queued_history(search, offset, limit):
    """List live queue entries by earliest deadline, without reading old results."""
    waiting = queue_snapshot(m.now()).waiting
    runs = m.S["runs"]
    ids = [
        uid
        for uid in waiting
        if not search or search in uid or search in runs.peek(uid)["goal"].casefold()
    ]
    ids.sort(
        key=lambda uid: (
            waiting[uid]["deadline"] is None,
            waiting[uid]["deadline"],
            waiting[uid]["since"],
            uid,
        )
    )
    if offset >= len(ids):
        offset = ((len(ids) - 1) // limit) * limit if ids else 0
    return {
        "total": len(ids),
        "offset": offset,
        "runs": [
            {**summary(runs.peek(uid)), "queue": waiting[uid]}
            for uid in ids[offset : offset + limit]
        ],
    }


def board():
    t = m.now()
    snapshot = queue_snapshot(t)
    nodes = {
        k: {p: x for p, x in v.items() if p not in ("hash", "enroll")}
        for k, v in m.S["nodes"].items()
    }
    for uid, n in nodes.items():
        n.update(
            online=n["last"] > t - scheduling.ONLINE_FOR
            and not n.get("revoked", False),
            busy=uid in snapshot.busy,
        )
    return dict(
        now=t,
        version=m.__version__,
        nodes=nodes,
        local=m.conf()["local"],
        events=m.S["events"][:30],
        recent=[summary(r) for r in m.S["runs"].recent(8)],
        counts=statuses(),
        waiting=snapshot.waiting,
        holds=snapshot.report["reasons"],
        queue=snapshot.report,
        project=m.S["project"],
        port=m.PORT,
        paused=m.S["paused"],
        auto=m.S["auto"],
        autonomous=m.S.get("autonomous", False) and m.S["auto"],
        cap=m.S["cap"],
        calls=m.S["calls"],
        limits=limits.current(m.S),
        budget=m.budget.report(m.S),
        endpoint=m.S["endpoint"],
        invitation_count=sum(exp > t for exp in m.S["tickets"].values()),
    )


def grants():
    now = m.now()
    return [
        dict(
            id=k,
            node=g["node"],
            expires=g["expires"],
            files=len(g["files"]),
            write=len(g["write"]),
            resources=len(g.get("resources", [])),
        )
        for k, g in m.S.get("grants", {}).items()
        if limits.grant_active(g, now)
    ]


def browse():
    """Only built-in folder dialogs, with no command arguments supplied by a request."""
    if sys.platform == "darwin":
        args = [
            "/usr/bin/osascript",
            "-e",
            'POSIX path of (choose folder with prompt "Loomfleet")',
        ]
    elif os.name == "nt":
        args = [
            str(
                Path(os.environ["SystemRoot"])
                / "System32/WindowsPowerShell/v1.0/powershell.exe"
            ),
            "-NoProfile",
            "-STA",
            "-Command",
            '[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new(); Add-Type -AssemblyName System.Windows.Forms; $f=New-Object System.Windows.Forms.FolderBrowserDialog; if ($f.ShowDialog() -eq "OK") { Write-Output $f.SelectedPath }',
        ]
    elif shutil.which("zenity"):
        args = ["zenity", "--file-selection", "--directory"]
    elif shutil.which("kdialog"):
        args = ["kdialog", "--getexistingdirectory"]
    else:
        raise ValueError(
            "No desktop picker. Paste the project directory into the path field."
        )
    result = subprocess.run(args, capture_output=True, timeout=85)
    selected = result.stdout.decode("utf-8").strip() if result.returncode == 0 else ""
    if selected:
        m.check(
            m.valid_project(Path(selected).resolve()), "Use a dedicated project folder."
        )
    return dict(path=selected)
