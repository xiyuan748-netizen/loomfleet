"""Reproduce capped and unlimited dispatch with an isolated, model-free hub."""

import concurrent.futures
import contextlib
import json
import os
import secrets
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from loomfleet.demo import ports

COUNT = 320
CAP = 500
NODES = 8


def exercise(profile):
    # mesh resolves the profile on first import. Run this script in its own process.
    port, ui = ports(2)
    for key in list(os.environ):
        if key.startswith("LOOM_"):
            del os.environ[key]
    os.environ.update(
        LOOM_HOME=str(profile),
        LOOM_PORT=str(port),
        LOOM_UI=str(ui),
        LOOM_BIND="127.0.0.1",
    )
    from loomfleet import mesh, node

    assert mesh.ROOT == profile

    def rpc(op, **fields):
        return mesh.call(dict(op=op, **fields))

    @contextlib.contextmanager
    def controller():
        child = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "loomfleet",
                "hub",
                "--no-worker",
                "--headless",
                "--host",
                "127.0.0.1",
            ],
            cwd=Path(__file__).resolve().parents[1],
        )
        try:
            for _ in range(200):
                if child.poll() is not None:
                    raise RuntimeError("Test controller exited early.")
                try:
                    if rpc("health"):
                        break
                except (OSError, ValueError):
                    pass
                time.sleep(0.1)
            else:
                raise TimeoutError("Hub did not become ready.")
            yield
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(12)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()

    def enroll(i):
        profile = dict(
            id=mesh.uid(), secret=secrets.token_urlsafe(32), **json.loads(rpc("pair"))
        )
        assert profile["hosts"] == ["127.0.0.1"]
        info = dict(name=f"Example {i}", engines=["builtin", "fixture"], os="fixture")
        node.rpc(profile, dict(op="join", info=info, key=profile["secret"]))
        del profile["ticket"]
        return profile, info

    def submit(i):
        return rpc("start", goal=f"Example report {i}", mode="report", engine="fixture")

    stop = threading.Event()

    def respond(worker):
        identity, info = worker
        count = 0
        while not stop.is_set():
            job = node.rpc(identity, dict(op="poll", info=info))
            if not job:
                stop.wait(0.08)
                continue
            assert job["engine"] == "fixture"
            answer = {
                "work": dict(summary="Example", edits={}),
                "review": dict(ok=True, summary="Checked"),
            }[job["kind"]]
            node.rpc(
                identity,
                dict(
                    op="result",
                    job=job["id"],
                    lease=job["lease"],
                    out=mesh.dump(answer),
                ),
            )
            count += 1
        return count

    with (
        controller(),
        concurrent.futures.ThreadPoolExecutor(max_workers=NODES + 4) as pool,
    ):
        day = rpc("budget", cap=CAP, unlimited_ollama=False)["day"]
        enrolled = list(pool.map(enroll, range(NODES)))
        tasks = [pool.submit(respond, w) for w in enrolled]

        def until(condition):
            deadline = time.monotonic() + 150
            while time.monotonic() < deadline:
                for task in tasks:
                    if task.done():
                        task.result()
                stats = rpc("budget")
                if stats["day"] != day:
                    raise RuntimeError(
                        "The local day changed during the test. Try again."
                    )
                if condition(stats, rpc("board")):
                    return
                time.sleep(0.2)
            raise TimeoutError("Test queue failed to reach the expected state.")

        try:
            list(pool.map(submit, range(COUNT)))
            until(
                lambda stats, board: (
                    stats["total"] >= CAP and board["holds"].get("daily_limit", 0) > 0
                )
            )
            time.sleep(0.75)
            assert rpc("budget")["total"] == CAP
            print(f"PASS · {NODES} synthetic workers stopped at {CAP} assignments")
            rpc("budget", cap=None)
            until(lambda stats, board: board["counts"].get("done") == COUNT)
        finally:
            stop.set()
            delivered = sum(task.result() for task in tasks)
        assert delivered == 2 * COUNT and rpc("budget")["total"] == delivered
        print(f"PASS · {COUNT} reports completed with {delivered} assignments")

    with controller():
        stats = rpc("budget")
        assert stats["limit"] is None and stats["total"] == 2 * COUNT
        assert rpc("budget", cap=9000)["remaining"] == 9000 - 2 * COUNT
        print("PASS · Unlimited policy and usage survived a restart")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with assertions enabled.")
    with tempfile.TemporaryDirectory() as tmp:
        exercise(Path(tmp).resolve())
