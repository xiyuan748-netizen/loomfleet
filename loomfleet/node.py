"""Outbound workers. Only a machine's local operator defines executable recipes."""

import base64
import http.client
import json
import os
import platform
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from . import mesh as m
from . import workspace as ws


def folder():
    return Path(os.environ.get("LOOM_NODE", m.ROOT / "local")).resolve()


def settings():
    return json.loads((folder() / "node.json").read_text())


def init(inv):
    m.check(
        not (folder() / "node.json").exists(),
        "Use a fresh LOOM_NODE directory for each identity",
    )
    c = {k: inv[k] for k in ("ticket", "hosts", "port", "cert")}
    if "signal" in inv:
        c.update(
            rtc_key=inv["rtc_key"],
            rtc_id=inv["rtc_id"],
            signal=inv["signal"],
            channel=inv["channel"],
        )
    c.update(id=m.uid(), secret=secrets.token_urlsafe(32))
    m.atomic(folder() / "node.json", m.dump(c))


def local_config():
    p = folder() / "tools.json"
    return json.loads(p.read_text()) if p.is_file() else {}


def info():
    tools = local_config()
    engines = ["builtin"]
    for name in ("codex", "claude", "ollama"):
        if shutil.which(name) and (name != "ollama" or tools.get("model")):
            engines.append(name)
    engines += ws.names(list(tools.get("agents", {})))
    return dict(
        name=platform.node() or "worker",
        os=platform.system(),
        cpu=os.cpu_count() or 1,
        arch=platform.machine(),
        engines=engines,
        load=round(os.getloadavg()[0] / (os.cpu_count() or 1), 2)
        if hasattr(os, "getloadavg")
        else 0,
        recipes=["inventory", *tools.get("recipes", {})],
        skills=list(tools.get("skills", {})),
        apps=[k for k in ("blender", "unity", "git") if shutil.which(k)],
    )


def rpc(c, a):
    obj = dict(a, id=c["id"])
    key = c.get("ticket", c["secret"])
    if os.getenv("LOOM_RTC_ONLY") and "signal" in c:
        from .rtc import exchange

        return exchange(c, obj, key)
    ctx = ssl.create_default_context(cadata=c["cert"])
    ctx.verify_flags |= getattr(ssl, "VERIFY_X509_PARTIAL_CHAIN", 0)
    ctx.check_hostname = True
    last = OSError("no reachable controller")
    for host in c["hosts"]:
        conn = http.client.HTTPSConnection(host, c["port"], timeout=20, context=ctx)
        try:
            with socket.create_connection((host, c["port"]), timeout=4) as raw:
                conn.sock = ctx.wrap_socket(raw, server_hostname="loomfleet.local")
                conn.sock.settimeout(30)
                conn.request(
                    "POST",
                    "/v1",
                    m.dump(obj).encode(),
                    {"Authorization": "Bearer " + key},
                )
                res = conn.getresponse()
                body = json.loads(res.read(20 * m.LIMIT))
                if res.status != 200:
                    raise ValueError(body.get("error", "RPC rejected"))
                c["hosts"] = [host] + [h for h in c["hosts"] if h != host]
                return body
        except OSError as e:
            last = e
        finally:
            conn.close()
    if "signal" in c:
        from .rtc import exchange

        return exchange(c, obj, key)
    raise last


def enroll(c):
    if "ticket" in c:
        rpc(c, dict(op="join", info=info(), key=c["secret"]))
        del c["ticket"]
        m.atomic(folder() / "node.json", m.dump(c))


def run_process(argv, cwd, stdin, stop, timeout=720):
    m.check(
        isinstance(argv, list) and argv and all(isinstance(v, str) for v in argv),
        "expected local argv array",
    )
    with tempfile.TemporaryFile() as src, tempfile.TemporaryFile() as output:
        src.write(stdin.encode())
        src.seek(0)
        with subprocess.Popen(
            argv, cwd=cwd, stdin=src, stdout=output, stderr=subprocess.DEVNULL
        ) as p:
            deadline = time.monotonic() + timeout
            while p.poll() is None:
                if (
                    stop.wait(0.2)
                    or time.monotonic() > deadline
                    or output.tell() > 16 * m.LIMIT
                ):
                    p.kill()
                    raise ValueError("job stopped, timed out or exceeded log limit")
            m.check(
                p.returncode == 0,
                "local tool failed with exit code " + str(p.returncode),
            )
            output.seek(0)
            return output.read(2 * m.LIMIT).decode(errors="replace")


def recipe(j, call, tmp, stop):
    opts = local_config()

    def fetch(d):
        f = ws.block(d)
        if not f.exists() or m.sha(f.read_bytes()) != d:
            data = base64.b64decode(call("download", digest=d)["data"])
            m.check(m.sha(data) == d, "corrupt download")
            m.atomic(f, data)
        return f.read_bytes()

    total = sum(len(v) for v in j["manifest"].values()) * ws.CHUNK
    m.check(
        total <= opts.get("max_input_mib", 8192) * m.LIMIT,
        "bundle exceeds local policy",
    )
    incoming = tmp / "input"
    out = tmp / "output"
    incoming.mkdir()
    out.mkdir()
    ws.materialize(incoming, j["manifest"], fetch)
    name = j["prompt"]
    if name == "inventory":
        results = {
            k: [v.stat().st_size, m.sha(v.read_bytes())]
            if v.stat().st_size < 32 * m.LIMIT
            else [v.stat().st_size, "large"]
            for k in j["manifest"]
            for v in [incoming / k]
        }
        (out / "inventory.json").write_text(m.dump(results))
        log = f"Verified {len(results)} files"
    else:
        cfg = opts["recipes"][name]
        log = run_process(
            [
                arg.replace("{input}", str(incoming)).replace("{output}", str(out))
                for arg in cfg["argv"]
            ],
            tmp,
            "",
            stop,
            cfg.get("timeout", 720),
        )
    outputs = ws.pack(out, ws.project_files(out))
    for d in set(d for chunks in outputs.values() for d in chunks):
        call(
            "upload", digest=d, data=base64.b64encode(ws.block(d).read_bytes()).decode()
        )
    return m.dump(dict(summary=log[-3000:] or "Recipe completed", manifest=outputs))


def execute(j, call, tmp, stop):
    eng = j["engine"]
    p = j["prompt"]
    tools = local_config()
    if j["kind"] == "recipe":
        return recipe(j, call, tmp, stop)
    if eng == "builtin":
        return m.dump(dict(digest=m.sha(p.encode()), summary="Round trip verified"))
    if j.get("skill"):
        p = tools["skills"][j["skill"]] + "\n" + p
    if eng == "codex":
        args = [
            "codex",
            "exec",
            "--disable",
            "shell_tool",
            "--disable",
            "unified_exec",
            "--disable",
            "plugins",
            "--ephemeral",
            "--ignore-user-config",
            "--skip-git-repo-check",
            "-s",
            "read-only",
            "-o",
            str(tmp / "answer"),
            "-",
        ]
    elif eng == "claude":
        args = [
            "claude",
            "-p",
            "--tools",
            "",
            "--no-session-persistence",
            "--output-format",
            "text",
        ]
    elif eng == "ollama":
        args = ["ollama", "run", tools["model"]]
    else:
        args = tools["agents"][eng]
    text = run_process(args, tmp, p, stop)
    return (tmp / "answer").read_text() if eng == "codex" else text


def tick(c):
    enroll(c)
    pending = folder() / "pending.json"
    if pending.exists():
        rpc(c, json.loads(pending.read_text()))
        pending.unlink()
    job = rpc(c, dict(op="poll", info=info()))
    if not job:
        return False
    lease = dict(job=job["id"], lease=job["lease"])
    stop = threading.Event()

    def call(op, **kw):
        result = rpc(c, dict(lease, op=op, **kw))
        if result.get("stop"):
            stop.set()
            raise ValueError("lease ended")
        return result

    def beat():
        while not stop.wait(12):
            try:
                call("beat")
            except (ValueError, OSError, TimeoutError):
                pass

    threading.Thread(target=beat, daemon=True).start()
    try:
        with tempfile.TemporaryDirectory(dir=folder()) as tmp:
            out = execute(job, call, Path(tmp), stop)
            m.check(len(out.encode()) < 1500000, "oversized output")
            result = dict(lease, op="result", out=out)
    except Exception as e:
        result = dict(lease, op="result", error=str(e)[:300] or type(e).__name__)
    finally:
        stop.set()
    m.atomic(pending, m.dump(result))
    rpc(c, result)
    pending.unlink()
    return True


def loop():
    c = settings()
    while True:
        try:
            if not tick(c):
                time.sleep(2)
        except Exception as e:
            print(
                "Reconnecting:",
                type(e).__name__,
                str(e)[:140],
                file=sys.stderr,
                flush=True,
            )
            time.sleep(8)
