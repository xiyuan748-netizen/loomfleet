"""Run an isolated three-worker network without a model account."""

import concurrent.futures
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path


def ports(count):
    sockets = [socket.socket() for _ in range(count)]
    for s in sockets:
        s.bind(("127.0.0.1", 0))
    result = [s.getsockname()[1] for s in sockets]
    for s in sockets:
        s.close()
    return result


def demo(n=3, rtc=False):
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
        env.pop("LOOM_SIGNAL", None)
        if rtc:
            env.update(LOOM_SIGNAL=f"ws://127.0.0.1:{relay}", LOOM_RTC_ONLY="1")
        processes = []
        cmd = [sys.executable] + (
            [] if getattr(sys, "frozen", False) else ["-m", "loomfleet"]
        )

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
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
                req, timeout=30
            ) as r:
                return json.load(r)

        def wait(pred, timeout=60):
            end = time.monotonic() + timeout
            while time.monotonic() < end:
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
            wait(lambda s: len(s["nodes"]) == n + 1)
            print(f"Paired {n} isolated workers", flush=True)
            api("start", mode="probe", files=["example.md"], goal="Round-trip")
            s = wait(lambda s: s["runs"][0]["status"] == "done")
            assert len({j["node"] for j in s["jobs"]}) == n
            print(f"{n}/{n} workers verified the same snapshot", flush=True)
            api(
                "start",
                mode="recipe",
                recipe="inventory",
                files=["example.md"],
                goal="File inventory",
            )
            s = wait(lambda s: s["runs"][0]["status"] == "done")
            artifact = next(
                (base / "hub/runs" / s["runs"][0]["id"]).glob("result-*/inventory.json")
            )
            print(
                "Returned inventory.json · example.md · SHA-256",
                json.loads(artifact.read_text())["example.md"][1],
            )
            print("PASS · isolated demo will now be removed")
        finally:
            for p in processes:
                p.terminate()
            for p in processes:
                try:
                    p.wait(5)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait()


def run():
    demo()
