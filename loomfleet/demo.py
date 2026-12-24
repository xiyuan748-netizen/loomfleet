"""Run an isolated three-worker network without a model account."""

import concurrent.futures
import hashlib
import json
import os
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import engine


def ports(count):
    sockets = [socket.socket() for _ in range(count)]
    for s in sockets:
        s.bind(("127.0.0.1", 0))
    result = [s.getsockname()[1] for s in sockets]
    for s in sockets:
        s.close()
    return result


def demo(n=3, rtc=False, rounds=1, burst=False, *, shutdown=None):
    if not (1 <= n <= 64 and 1 <= rounds <= 20):
        raise ValueError("Use 1–64 workers and 1–20 rounds.")
    if rtc:
        from importlib.util import find_spec

        if find_spec("aiortc") is None:
            raise ValueError("Install loomfleet[rtc] to exercise the optional relay.")
    started = time.monotonic()
    port, ui, relay = ports(3)
    with tempfile.TemporaryDirectory() as d:
        base = Path(d).resolve()
        env = dict(
            os.environ,
            LOOM_HOME=str(base / "hub"),
            LOOM_BIND="127.0.0.1",
            LOOM_DEMO="1",
            LOOM_PORT=str(port),
            LOOM_UI=str(ui),
            LOOM_RELAY_PORT=str(relay),
        )
        for key in ("LOOM_SIGNAL", "LOOM_STUN", "LOOM_RTC_ONLY", "LOOM_NODE"):
            env.pop(key, None)
        env["LOOM_RELAY_BIND"] = "127.0.0.1"
        if rtc:
            env.update(LOOM_SIGNAL=f"ws://127.0.0.1:{relay}", LOOM_RTC_ONLY="1")
        processes = []
        cmd = engine.command()

        def spawn(*args, **extra):
            p = subprocess.Popen(cmd + list(args), env=dict(env, **extra))
            processes.append(p)
            return p

        def api(op, **kw):
            token = json.loads((base / "hub/settings.json").read_text())["admin"]
            req = urllib.request.Request(
                f"http://127.0.0.1:{ui}/control",
                json.dumps(dict(kw, op=op)).encode(),
                headers={"Authorization": "Bearer " + token},
            )
            try:
                with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
                    req, timeout=30
                ) as r:
                    return json.load(r)
            except urllib.error.HTTPError as error:
                raise RuntimeError(
                    "Demo "
                    + op
                    + " failed. "
                    + json.load(error).get("error", "Invalid request")
                ) from None

        def wait(pred, timeout=60):
            end = time.monotonic() + timeout
            while time.monotonic() < end:
                if shutdown is not None and shutdown.is_set():
                    raise InterruptedError("Demo cancelled.")
                try:
                    state = api("state")
                    if pred(state):
                        return state
                except (OSError, ValueError):
                    pass
                time.sleep(0.25)
            raise TimeoutError("Demo did not reach the requested state")

        def launch(i):
            invite = base / f"{i}.json"
            invite.write_text(json.dumps(api("pair")))
            spawn(
                "join",
                str(invite),
                LOOM_NODE=str(base / f"node-{i}"),
                LOOM_HOME=str(base / f"work-{i}"),
            )

        try:
            if rtc:
                spawn("signal")
                time.sleep(1)
            spawn("hub", "--no-worker", "--headless", "--host", "127.0.0.1")
            wait(lambda s: True)
            if rtc:
                time.sleep(2)
            with concurrent.futures.ThreadPoolExecutor(8) as pool:
                list(pool.map(launch, range(n)))
            initial = wait(lambda s: len(s["nodes"]) == n + 1)
            ids = [uid for uid in initial["nodes"] if uid != initial["local"]]
            print(f"Paired {n} isolated workers", flush=True)
            expected = hashlib.sha256(
                (base / "hub/Project/example.md").read_bytes()
            ).hexdigest()

            def progress(s):
                if any(r["status"] in ("failed", "cancelled") for r in s["runs"]):
                    raise RuntimeError("An isolated demo task failed.")
                return all(r["status"] == "done" for r in s["runs"])

            for iteration in range(rounds):
                rid = api(
                    "start", mode="probe", files=["example.md"], goal="Round-trip"
                )["id"]
                wait(progress)
                run = api("inspect", id=rid)
                if {j["node"] for j in run["jobs"]} != set(ids):
                    raise RuntimeError("Unexpected number of verified workers.")
                print(
                    f"{n}/{n} workers verified the same snapshot · round {iteration + 1}",
                    flush=True,
                )

                def inventory(worker_id):
                    rid = api(
                        "start",
                        mode="recipe",
                        recipe="inventory",
                        files=["example.md"],
                        goal="File inventory",
                        target=worker_id,
                    )["id"]
                    return rid, worker_id

                with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
                    submitted = list(pool.map(inventory, ids if burst else [""]))
                wait(progress, timeout=100)
                for rid, worker_id in submitted:
                    report = api("inspect", id=rid)
                    if worker_id and report["jobs"][0]["node"] != worker_id:
                        raise RuntimeError("Wrong destination.")
                    artifact = next(
                        (base / "hub/runs" / rid).glob("result-*/inventory.json")
                    )
                    if json.loads(artifact.read_bytes())["example.md"][1] != expected:
                        raise RuntimeError(
                            "Inventory digest does not match the source."
                        )
                print(
                    f"{len(submitted)} verified inventory.json · example.md · SHA-256 {expected}",
                    flush=True,
                )
            print(
                f"PASS · {time.monotonic() - started:.2f}s · isolated demo will now be removed"
            )
        finally:
            for p in processes:
                p.terminate()
            for p in processes:
                try:
                    p.wait(5)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait()


def run(args=None):
    if args is None:
        demo()
    else:
        demo(args.workers, args.rtc, args.rounds, args.burst)
