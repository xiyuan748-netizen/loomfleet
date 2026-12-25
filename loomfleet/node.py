"""Outbound workers. Only a machine's local operator defines executable recipes."""

import atexit
import base64
import contextlib
import http.client
import json
import os
import platform
import random
import re
import secrets
import shutil
import signal
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from functools import partial
from pathlib import Path

from . import __version__, agents, network, power, recipes, worker_policy
from . import mesh as m
from . import workspace as ws


def folder():
    return Path(os.environ.get("LOOM_NODE", m.ROOT / "local")).resolve()


def settings():
    return json.loads((folder() / "node.json").read_text(encoding="utf-8"))


def validate_invite(inv):
    m.check(
        isinstance(inv, dict)
        and all(x in inv for x in ("ticket", "hosts", "port", "cert")),
        "Select a Loomfleet invite JSON file.",
    )
    m.check(
        inv.get("format", "loomfleet-invitation-v1") == "loomfleet-invitation-v1",
        "Unsupported invitation version",
    )
    m.check(
        type(inv.get("expires", m.now() + 1)) is int
        and inv.get("expires", m.now() + 1) > m.now(),
        "Invitation expired. Request a fresh invitation.",
    )
    m.check(
        isinstance(inv["ticket"], str)
        and re.fullmatch(r"[A-Za-z0-9_-]{32,128}", inv["ticket"]),
        "Invalid invitation",
    )
    validate_target(inv)


def validate_target(inv):
    m.check(
        isinstance(inv["hosts"], list) and 1 <= len(inv["hosts"]) <= 8,
        "Check the hub address",
    )
    for host in inv["hosts"]:
        network.validate_host(host)
    m.check(type(inv["port"]) is int and 1 <= inv["port"] <= 65535, "Invalid hub port")
    m.check(
        isinstance(inv["cert"], str)
        and inv["cert"].count("-----BEGIN CERTIFICATE-----") == 1,
        "Expected one Loomfleet hub certificate.",
    )
    try:
        tls(inv["cert"])
        network.hub_code(inv["cert"])
    except (ssl.SSLError, ValueError, TypeError):
        raise ValueError("Invalid Loomfleet hub certificate.") from None
    if "signal" in inv:
        from urllib.parse import urlparse

        m.check(
            isinstance(inv["signal"], str) and inv["signal"].isascii(),
            "Invalid signaling address.",
        )
        url = urlparse(inv["signal"])
        m.check(
            url.scheme in ("ws", "wss")
            and url.hostname
            and url.username is None
            and url.password is None
            and not url.query
            and not url.fragment
            and url.port != 0,
            "Use an owner-controlled WebSocket endpoint.",
        )
        network.validate_host(url.hostname)
        m.check(
            all(isinstance(inv.get(k), str) for k in ("channel", "rtc_id", "rtc_key")),
            "Missing relay settings",
        )


def invitation_summary(inv):
    validate_invite(inv)
    summary = dict(
        hosts=inv["hosts"],
        port=inv["port"],
        expires=inv.get("expires"),
        signal=inv.get("signal"),
        code=network.hub_code(inv["cert"]),
    )
    ref = inv.get("reference")
    if isinstance(ref, str) and re.fullmatch(r"[0-9a-f]{12}(?:-[0-9]{2})?", ref):
        summary["reference"] = ref
    return summary


def init(inv):
    validate_invite(inv)
    if (folder() / "node.json").exists():
        current = settings()
        m.check(
            "ticket" in current,
            "This worker is paired. Run loomfleet worker, or choose a different --home for a new identity.",
        )
        if current["ticket"] == inv["ticket"]:
            m.check(
                current["cert"] == inv["cert"],
                "Invitation certificate changed. Ask for a fresh invitation.",
            )
            current.update(hosts=network.nearby_first(inv["hosts"]), port=inv["port"])
            m.atomic(folder() / "node.json", m.dump(current))
            return
        # Only an unfinished enrollment can be superseded by a different ticket.
        m.check(
            not (folder() / "pending.json").exists(),
            "Finish returning the previous result first.",
        )
    c = {k: inv[k] for k in ("ticket", "hosts", "port", "cert")}
    c["hosts"] = network.nearby_first(c["hosts"])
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
    return agents.load(folder())


def can_search(tools, engine):
    return (
        tools.get("delegate_search") is True
        and engine in worker_policy.SEARCH
        and engine not in tools.get("agents", {})
    )


def info():
    tools = local_config()
    engines = ["builtin", *agents.inventory(tools)["active"]]
    return dict(
        name=tools.get("name") or platform.node() or "worker",
        version=__version__,
        os=platform.system(),
        awake=power.refresh(),
        cpu=os.cpu_count() or 1,
        arch=platform.machine(),
        engines=engines,
        search=[e for e in engines if can_search(tools, e)],
        local_ollama="ollama" in engines,
        load=round(os.getloadavg()[0] / (os.cpu_count() or 1), 2)
        if hasattr(os, "getloadavg")
        else 0,
        recipes=[*recipes.BUILTINS, *tools.get("recipes", {})],
        skills=list(tools.get("skills", {})),
        apps=[k for k in ("blender", "unity", "git") if shutil.which(k)],
    )


def tls(pem):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_verify_locations(cadata=pem)
    ctx.verify_flags |= getattr(ssl, "VERIFY_X509_PARTIAL_CHAIN", 0)
    return ctx


def rpc(c, a):
    obj = dict(a, id=c["id"])
    key = c.get("ticket", c["secret"])
    if os.getenv("LOOM_RTC_ONLY") and "signal" in c:
        from .rtc import exchange

        return exchange(c, obj, key)
    ctx = tls(c["cert"])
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


def handle_shutdown():
    """Let a standalone worker unwind the in-flight tool and its scratch space."""
    if os.name == "posix" and threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, signal.default_int_handler)


def notify(state):
    if os.environ.get("LOOM_EVENTS") == "1":
        print(m.dump(dict(worker=state)), flush=True)


def stop_tool(child):
    if child.poll() is None:
        with contextlib.suppress(ProcessLookupError):
            if os.name == "posix":
                # Only the process group created for this tool invocation.
                os.killpg(child.pid, signal.SIGKILL)
            else:
                child.kill()
        child.wait()


class ToolTimeout(ValueError):
    pass


class ToolLogLimit(ValueError):
    pass


def run_process(
    argv,
    cwd,
    stdin,
    stop,
    timeout=720,
    *,
    env=None,
    read_limit=2 * m.LIMIT,
    on_error=None,
    merge_stderr=False,
):
    m.check(
        isinstance(argv, list) and argv and all(isinstance(v, str) for v in argv),
        "expected local argv array",
    )
    # Only adapters that can reduce failures to fixed, non-sensitive messages
    # opt into stderr. Never add raw tool output to an exception or worker log.
    with (
        tempfile.TemporaryFile() as src,
        tempfile.TemporaryFile() as output,
        tempfile.TemporaryFile() if on_error else contextlib.nullcontext() as err,
    ):

        def check_size():
            if output.tell() + (err.tell() if err else 0) > 16 * m.LIMIT:
                raise ToolLogLimit("Tool exceeded log limit.")

        def tail(f):
            f.seek(max(0, f.tell() - 128 * 1024))
            return f.read(128 * 1024).decode(errors="replace")

        src.write(stdin.encode())
        src.seek(0)
        m.check(not stop.is_set(), "job stopped")
        p = subprocess.Popen(
            argv,
            cwd=cwd,
            env=env,
            stdin=src,
            stdout=output,
            stderr=err
            if err
            else (subprocess.STDOUT if merge_stderr else subprocess.DEVNULL),
            start_new_session=os.name == "posix",
        )
        # A hub runs its local worker on a daemon thread. Clean up the launched
        # tool even when the main server exits before that thread can unwind.
        cleanup = atexit.register(partial(stop_tool, p))
        try:
            deadline = time.monotonic() + timeout if timeout else None
            while p.poll() is None:
                if stop.wait(0.2):
                    raise ValueError("job stopped")
                if deadline is not None and time.monotonic() > deadline:
                    raise ToolTimeout("job timed out")
                check_size()
            check_size()
            if p.returncode and on_error:
                raise on_error(p.returncode, tail(output), tail(err)) from None
            m.check(
                p.returncode == 0,
                "local tool failed with exit code " + str(p.returncode),
            )
            output.seek(0)
            return output.read(read_limit).decode(errors="replace")
        finally:
            cleanup()
            atexit.unregister(cleanup)


def recipe(j, call, tmp, stop):
    opts = local_config()

    cache_mib = opts.get("cache_mib", 512)
    block_dir = tmp / "scratch" if cache_mib == 0 else None

    def fetch(d):
        m.check(not stop.is_set(), "Task stopped.")
        f = ws.block(d, block_dir)
        if not f.exists() or f.stat().st_size > ws.CHUNK or m.sha(f.read_bytes()) != d:
            data = base64.b64decode(call("download", digest=d)["data"])
            m.check(m.sha(data) == d, "corrupt download")
            m.atomic(f, data)
        return f.read_bytes()

    total = ws.validate_manifest(j["manifest"]) * ws.CHUNK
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
    if name in recipes.BUILTINS:
        log = recipes.run(
            name,
            j["manifest"],
            incoming,
            out,
            j.get("lookup"),
            j.get("sum_values", False),
        )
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
    outputs = ws.pack(
        out,
        list(ws.project_files(out)),
        max_files=1000,
        max_blocks=8192,
        cache_root=block_dir,
    )
    for d in set(d for chunks in outputs.values() for d in chunks):
        call(
            "upload",
            digest=d,
            data=base64.b64encode(ws.block(d, block_dir).read_bytes()).decode(),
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
    m.check(
        eng in agents.inventory(tools)["active"], "Engine is disabled on this worker."
    )
    web = j.get("web_search") is True
    m.check(not web or can_search(tools, eng), "Web search is disabled on this worker.")
    if j.get("skill"):
        p = tools["skills"][j["skill"]] + "\n" + p
    if eng == "codex":
        args = [
            shutil.which("codex") or "codex",
            "exec",
            "--disable",
            "shell_tool",
            "--disable",
            "unified_exec",
            "--disable",
            "plugins",
            "-c",
            'web_search="live"' if web else 'web_search="disabled"',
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
            shutil.which("claude") or "claude",
            "-p",
            "--tools",
            "WebSearch" if web else "",
            *(
                [
                    "--allowedTools",
                    "WebSearch",
                    "--strict-mcp-config",
                    "--mcp-config",
                    '{"mcpServers":{}}',
                ]
                if web
                else []
            ),
            "--no-session-persistence",
            "--output-format",
            "text",
        ]
    elif eng == "opencode" and eng not in tools.get("agents", {}):
        from . import opencode

        return opencode.infer(
            p,
            tmp,
            stop,
            tools.get("agent_seconds", 720),
            tools.get("opencode_model", ""),
            **({"web_search": True} if web else {}),
        )
    elif eng == "ollama":
        from . import localmodel

        return localmodel.infer(
            tools["model"],
            p,
            j["kind"],
            report=j.get("mode") == "report",
            timeout=tools.get("agent_seconds", 720),
            proposal_files=j.get("proposal_files", 30),
            stop=stop,
            outputs=j.get("expected_files")
            if j.get("mode") == "single" or j["kind"] == "repair"
            else None,
        )
    else:
        args = tools["agents"][eng]
    text = run_process(args, tmp, p, stop, tools.get("agent_seconds", 720))
    return (tmp / "answer").read_text(encoding="utf-8") if eng == "codex" else text


def tick(c, progress=notify, shutdown=None):
    enroll(c)
    pending = folder() / "pending.json"
    if pending.exists():
        rpc(c, json.loads(pending.read_text(encoding="utf-8")))
        pending.unlink()
    if shutdown is not None and shutdown.is_set():
        return False
    job = rpc(c, dict(op="poll", info=info()))
    if not job:
        return False
    progress("busy")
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
            power.refresh()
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
    if job["kind"] == "recipe" and not m.CFG.exists():
        from .retention import trim_worker

        try:
            trim_worker(local_config().get("cache_mib", 512))
        except OSError:
            print("Local cache cleanup deferred.", file=sys.stderr, flush=True)
    return True


def loop(*, embedded=False):
    from .lifecycle import singleton

    with singleton(folder(), "worker"):
        run_loop(settings(), embedded=embedded)


def run_loop(c, *, shutdown=None, progress=notify, embedded=False):
    context = contextlib.nullcontext() if embedded else power.running("worker")
    with context:
        return _poll(c, shutdown, progress)


def _poll(c, shutdown, progress):
    """Stop taking new work after shutdown. Finish returning a held lease first."""
    if shutdown is None:
        shutdown = threading.Event()
    consecutive = 0
    ready = False
    progress("connecting")
    while not shutdown.is_set():
        try:
            worked = tick(c, progress, shutdown)
            if worked or not ready:
                progress("ready")
                ready = True
            if consecutive:
                print("Worker reconnected.", file=sys.stderr, flush=True)
                consecutive = 0
            if not worked:
                shutdown.wait(2)
        except Exception as e:
            if "ticket" in c and isinstance(e, ValueError):
                raise ValueError(
                    "Pairing declined. Request a new invitation and join again."
                ) from e
            consecutive += 1
            ready = False
            if consecutive == 1:
                progress("reconnecting")
            delay = min(60, 2 ** min(consecutive, 6)) + random.random()
            if consecutive <= 3 or consecutive % 10 == 0:
                print(
                    "Worker reconnecting.",
                    type(e).__name__,
                    str(e)[:140],
                    file=sys.stderr,
                    flush=True,
                )
            shutdown.wait(delay)
