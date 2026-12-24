"""Exercise a disposable hub across forced worker and hub restarts.

Run with a trusted checkout or Mac bundle. Only processes started here are
terminated. The check needs no installed model or existing Loomfleet profile.
"""

import argparse
import contextlib
import hashlib
import http.client
import io
import json
import math
import os
import signal
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

HOST = "127.0.0.1"
MODES = ("probe", "table-audit", "inventory", "lookup", "syntax")
SOURCE = Path(__file__).resolve().parents[1]


def ports():
    with contextlib.ExitStack() as stack:
        sockets = [stack.enter_context(socket.socket()) for _ in range(2)]
        for s in sockets:
            s.bind((HOST, 0))
        return [s.getsockname()[1] for s in sockets]


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def exercise(root, args):
    port, ui = ports()
    hub, project = root / "hub", root / "project"
    project.mkdir()
    env = {
        key: os.environ[key]
        for key in ("SystemRoot", "LANG", "LC_ALL")
        if key in os.environ
    }
    env.update(
        PATH="",
        HOME=str(root),
        USERPROFILE=str(root),
        TMPDIR=str(root),
        TEMP=str(root),
        TMP=str(root),
        PYTHONUTF8="1",
        LOOM_PORT=str(port),
        LOOM_UI=str(ui),
        LOOM_BIND=HOST,
        LOOM_DEMO="1",
    )
    if not args.app:
        env["PYTHONPATH"] = str(SOURCE)
    children = {}

    def spawn(name, *opts):
        cmd = [sys.executable, "-B", "-m", "loomfleet"]
        if args.app:
            exe = args.app.resolve() / "Contents/MacOS/Loomfleet"
            cmd = [str(exe), "--cli"]
            if args.rosetta:
                cmd = ["/usr/bin/arch", "-x86_64" if name == "w1" else "-arm64", *cmd]
        children[name] = subprocess.Popen(
            [*cmd, *opts],
            env=dict(env, LOOM_HOME=str(root / name)),
            cwd=root,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    def stop(name, force=False):
        child = children[name]
        if force:
            child.kill()
        else:
            child.terminate()
        try:
            child.wait(timeout=6)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
        del children[name]

    def call(op, **kw):
        token = json.loads((hub / "settings.json").read_bytes())["admin"]
        with contextlib.closing(
            http.client.HTTPConnection(HOST, ui, timeout=10)
        ) as conn:
            conn.request(
                "POST",
                "/control",
                json.dumps(dict(kw, op=op)).encode(),
                {"Authorization": "Bearer " + token},
            )
            reply = conn.getresponse()
            require(
                reply.status == 200, f"Test operation {op} returned HTTP {reply.status}"
            )
            data = reply.read()
            return data if op == "pair_batch" else json.loads(data)

    def wait(predicate, action):
        until = time.monotonic() + 60
        while time.monotonic() < until:
            for name, child in children.items():
                require(
                    child.poll() is None, f"Test process {name} exited during {action}"
                )
            try:
                state = call("state")
            except (FileNotFoundError, ConnectionError):
                pass
            else:
                if predicate(state):
                    return state
            time.sleep(0.35)
        raise TimeoutError(f"Timed out during {action}")

    def start_hub():
        spawn(
            "hub",
            "hub",
            "--no-worker",
            "--headless",
            "--host",
            HOST,
            "--project",
            str(project),
        )
        wait(lambda s: True, "hub startup")

    def workers(state):
        return sorted(k for k in state["nodes"] if k != state["local"])

    def check(n, ids, mode, references):
        if mode == "probe":
            (project / "note.md").write_text(f"one\ntwo\n{n}", encoding="utf-8")
            task = dict(mode="probe", files=["note.md"])
        else:
            task = dict(mode="recipe", recipe=mode)
            if mode == "table-audit":
                (project / "orders.csv").write_text(
                    f"id,value\n1,{n}\n2,\n3\n", encoding="utf-8"
                )
                task["files"] = ["orders.csv"]
            elif mode == "inventory":
                content = b"0123456789abcdef" * 32768 + str(n).encode()
                (project / "blob.bin").write_bytes(content)
                task["files"] = ["blob.bin"]
            elif mode == "lookup":
                (project / "data.csv").write_text(
                    f"city,cost\n,0.10\n,0.20\n苏州,{n}\n", encoding="utf-8"
                )
                task.update(
                    files=["data.csv"],
                    lookup=["city", "", "cost"],
                    sum_values=True,
                    target=ids[n % len(ids)],
                )
            else:
                (project / "data.json").write_text(
                    json.dumps({"cycle": n}), encoding="utf-8"
                )
                task["files"] = ["data.json"]
        rid = call("start", goal=f"Check {n}", **task)["id"]
        state = wait(
            lambda s: any(
                r["id"] == rid and r["status"] not in ("working", "merging")
                for r in s["runs"]
            ),
            f"cycle {n}",
        )
        require(workers(state) == ids, "Worker identities changed")
        if references:
            require(
                references == {k: state["nodes"][k].get("invitation") for k in ids}
                and state["invitation_count"] == 0,
                "The batch or a worker reference changed",
            )
        run = call("inspect", id=rid)
        require(run["status"] == "done", f"Cycle {n} did not complete")
        if mode == "probe":
            require(
                sorted(job["node"] for job in run["jobs"]) == ids,
                "Snapshot did not reach every worker",
            )
            return
        result = next((hub / "runs" / rid).glob("result-*/" + mode + ".json"))
        report = json.loads(result.read_bytes())
        if mode == "table-audit":
            table = report["orders.csv"]["data"]
            require(
                table["rows"] == 3 and table["empty_by_column"] == [0, 2],
                "Unexpected table audit",
            )
        elif mode == "inventory":
            require(
                report["blob.bin"][1] == hashlib.sha256(content).hexdigest(),
                "Binary mismatch",
            )
        elif mode == "lookup":
            require(
                report["sum"] == "0.30"
                and report["rows"] == 3
                and report["matches"] == 2,
                "Exact lookup failed",
            )
            require(run["jobs"][0]["node"] == task["target"], "Wrong destination")
        else:
            require(report["data.json"] == "parsed", "JSON check failed")

    try:
        start_hub()
        if args.batch:
            archive = call("pair_batch", count=4)
            with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
                items = [json.loads(bundle.read(name)) for name in bundle.namelist()]
            require(len(items) == 4, "Expected four invitations")
            unused = items.pop()
            require(
                call("expire_invite", reference=unused["reference"])["expired"],
                "Could not expire an unused invitation",
            )
        else:
            items = [call("pair") for _ in range(3)]
        for i, data in enumerate(items):
            invite = root / f"w{i}.invite.json"
            require(
                data["hosts"] == [HOST] and data["port"] == port,
                "Expected local invitation",
            )
            invite.write_text(json.dumps(data), encoding="utf-8")
            spawn(f"w{i}", "join", str(invite))
        state = wait(lambda s: len(workers(s)) == 3, "enrollment")
        ids = workers(state)
        references = {}
        if args.batch:
            references = {k: state["nodes"][k]["invitation"] for k in ids}
            require(
                len(set(references.values())) == 3
                and set(references.values()) == {item["reference"] for item in items},
                "Expected three distinct references from the batch",
            )
        builds = sorted(
            (state["nodes"][k]["arch"], state["nodes"][k]["version"]) for k in ids
        )
        if args.rosetta:
            require(
                [arch for arch, _ in builds] == ["arm64", "arm64", "x86_64"],
                "Wrong worker architectures",
            )
        print(json.dumps(dict(event="ready", workers=builds)), flush=True)
        times = []
        for n in range(1, args.cycles + 1):
            start = time.monotonic()
            action = "none"
            if n % 36 == 12:
                stop("w0", True)
                spawn("w0", "worker")
                action = "restart-worker"
                time.sleep(1)
            elif n % 36 == 24:
                stop("hub", True)
                start_hub()
                action = "restart-hub"
                time.sleep(2.5)
            mode = MODES[(n - 1) % len(MODES)]
            check(n, ids, mode, references)
            elapsed = time.monotonic() - start
            times.append(elapsed)
            print(
                json.dumps(
                    dict(
                        event="ok",
                        n=n,
                        act=action,
                        mode=mode,
                        latency=round(elapsed, 3),
                    )
                ),
                flush=True,
            )
            if n < args.cycles:
                time.sleep(max(0, args.interval - elapsed))
        require(
            call("budget")["total"] == 0, "Unexpected model charge to the test counter"
        )
        print(
            json.dumps(
                dict(
                    event="finished",
                    total=len(times),
                    p50=round(statistics.median(times), 3),
                    p95=round(sorted(times)[math.ceil(0.95 * len(times)) - 1], 3),
                )
            ),
            flush=True,
        )
    finally:
        for name in reversed(list(children)):
            stop(name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cycles", type=int, default=36, help="Number of tasks, default 36"
    )
    parser.add_argument(
        "--interval", type=float, default=0, help="Minimum seconds between cycle starts"
    )
    parser.add_argument(
        "--app", type=Path, help="Test a trusted Loomfleet.app instead of the checkout"
    )
    parser.add_argument(
        "--rosetta", action="store_true", help="Run one Intel worker on Apple silicon"
    )
    parser.add_argument(
        "--batch",
        action="store_true",
        help="Issue four invitations together, expire one and check the other three (0.3.1+)",
    )
    args = parser.parse_args()
    if args.cycles < 1 or args.interval < 0 or not math.isfinite(args.interval):
        parser.error("Choose at least one cycle and a finite, nonnegative interval")
    if args.rosetta and not args.app:
        parser.error("--rosetta requires --app")
    if args.app and (
        sys.platform != "darwin"
        or not (args.app / "Contents/MacOS/Loomfleet").is_file()
    ):
        parser.error("--app requires the macOS application bundle on macOS")

    def interrupt(*_):
        raise SystemExit(1)

    signal.signal(signal.SIGTERM, interrupt)
    with tempfile.TemporaryDirectory(prefix="loomfleet-check-") as d:
        exercise(Path(d).resolve(), args)


if __name__ == "__main__":
    main()
