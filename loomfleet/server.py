"""Independent loopback control, TLS workers and opt-in phone listeners.

No shell, file server or proxy is exposed. A slow worker cannot use the console's
request slots. Disk-heavy work never runs on the HTTP event loop.
"""

import asyncio
import contextlib
import json
import os
import signal
import socket
import ssl
import threading

from aiohttp import web

from . import browser, power
from . import mesh as m
from . import workspace as ws

MAX_BODY = 4 * m.LIMIT
READS = frozenset(
    (
        "state",
        "health",
        "addresses",
        "invitations",
        "columns",
        "board",
        "queue",
        "browse_history",
        "grants",
        "preferences",
        "agents",
        "inspect",
        "history",
        "catalog",
        "asset_catalog",
        "diff",
        "download",
        "upload",
    )
)
HEADERS = {
    "Cache-Control": "no-store",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
}


def response(data, status=200, kind="application/json"):
    body = data if isinstance(data, bytes) else m.dump(data).encode()
    return web.Response(
        body=body, status=status, content_type=kind, charset="utf-8", headers=HEADERS
    )


# Leave the scheduler free to process heartbeats while the console builds a snapshot.
PREPARATIONS = threading.BoundedSemaphore(2)


def request(data, key, local):
    if local and data["op"] == "browse":
        from .console import browse

        return m.dump(browse()).encode()
    if local and data["op"] == "doctor":
        from .diagnostics import doctor

        return m.dump(doctor()).encode()
    if local and data["op"] in ("storage", "cleanup"):
        from . import retention

        return m.dump(
            retention.inspect(
                data.get("older_than", 7),
                apply=data["op"] == "cleanup" and data.get("confirm") is True,
            )
        ).encode()
    if local and data["op"] in ("preview", "export"):
        from . import artifacts

        result = artifacts.handle(data)
        return result if isinstance(result, bytes) else m.dump(result).encode()
    if local and data.get("op") == "start" and data.get("mode") == "recipe":
        m.check(
            PREPARATIONS.acquire(blocking=False),
            "Already preparing two jobs. Please retry shortly.",
        )
        try:
            with m.LOCK:
                root = m.S["project"]
            prepared = ws.prepare_data(root, data)
            with m.LOCK:
                m.expire()
                rid = m.start(data, prepared=prepared)
                m.save()
                return m.dump({"id": rid}).encode()
        finally:
            PREPARATIONS.release()

    with m.LOCK:
        m.expire()
        result = m.admin(data) if local else m.worker(data, key)
        op = data["op"]
        if op not in READS and (op != "poll" or result):
            m.save()
        # Snapshot mutable data before releasing the lock.
        return result if isinstance(result, bytes) else m.dump(result).encode()


def invalid_number(value):
    raise ValueError("Expected finite JSON numbers.")


def decode(raw):
    obj = json.loads(raw.decode("utf-8"), parse_constant=invalid_number)
    m.check(
        isinstance(obj, dict) and isinstance(obj.get("op"), str), "Invalid request."
    )
    return obj


ASSETS = {
    "index.html": "text/html",
    "mark.svg": "image/svg+xml",
    "app.css": "text/css",
    "app.js": "text/javascript",
    "queue.js": "text/javascript",
    "limits.js": "text/javascript",
    "common.js": "text/javascript",
    "ui.js": "text/javascript",
    "pair-phone.js": "text/javascript",
    "direct-phone.js": "text/javascript",
    "scan.html": "text/html",
    "scan.js": "text/javascript",
    "jsqr.js": "text/javascript",
    "forms.js": "text/javascript",
    "workers.js": "text/javascript",
    "invitations.js": "text/javascript",
    "reports.js": "text/javascript",
}


def static_resource(req):
    name = (
        "index.html"
        if req.raw_path in ("/", "/?en", "/?zh")
        else req.raw_path.removeprefix("/")
    )
    if name not in ASSETS:
        return response({"error": "Not found"}, 404)
    reply = response((m.HERE / "static" / name).read_bytes(), kind=ASSETS[name])
    if name == "scan.html":
        # The scanner opens separately without an opener or operator session.
        # Frames stay on the device. It cannot fetch or submit to the hub API.
        reply.headers["Permissions-Policy"] = (
            "camera=(self), microphone=(), geolocation=()"
        )
        reply.headers["Content-Security-Policy"] = (
            "default-src 'none'; script-src 'self'; style-src 'self'; "
            "connect-src 'none'; img-src 'self'; base-uri 'none'; "
            "frame-ancestors 'none'; form-action 'none'"
        )
    return reply


def authenticate(req, key, sessions):
    if not key:
        return response({"error": "Authorization required"}, 401)
    if req.raw_path == "/session":
        session = sessions.exchange(key)
        if session:
            return response({"access": session})
        return response({"error": "Open Loomfleet again to get a fresh link."}, 401)
    if req.raw_path != "/control":
        return response({"error": "Not found"}, 404)
    if not sessions.valid(key) and not (
        "Origin" not in req.headers and sessions.operator(key)
    ):
        return response({"error": "Authorization required"}, 401)


def application(local, phones=None):
    app = web.Application(client_max_size=MAX_BODY)
    slots = asyncio.Semaphore(12 if local else 64)
    snapshots = asyncio.Semaphore(2)
    host = f"127.0.0.1:{m.UI}"
    path = "/control" if local else "/v1"
    sessions = browser.Sessions(m.conf()["admin"]) if local else None

    async def handle(req):
        if local:
            if not browser.local_origin(req, host):
                return response({"error": "Invalid console origin"}, 403)
            if req.method == "GET":
                return static_resource(req)
        if req.method != "POST" or (not local and req.raw_path != path):
            return response({"error": "Not found"}, 404)
        key = browser.bearer(req)
        if local:
            result = authenticate(req, key, sessions)
            if result is not None:
                return result
        elif not key:
            return response({"error": "Authorization required"}, 401)
        if req.headers.get("Content-Encoding", "identity") != "identity":
            return response({"error": "Unsupported body encoding"}, 415)
        if not req.content_length or req.content_length > MAX_BODY:
            return response({"error": "Invalid request size"}, 413)
        if slots.locked():
            return response({"error": "At capacity. Retry shortly."}, 503)
        async with slots:
            try:
                async with asyncio.timeout(15):
                    raw = await req.read()
                data = decode(raw)
                if local and phones is not None and data["op"].startswith("mobile_"):
                    return response(await phones.control(data))
                if local and data["op"] == "local_models":
                    from .localmodel import available

                    return response(await available())
                if local and data["op"] == "browser":
                    if not sessions.operator(key):
                        return response({"error": "Use the local launcher."}, 403)
                    return response({"link": sessions.link()})
                if local and data["op"] == "lock":
                    sessions.revoke(key)
                    return response({"ok": True})
                if local and data["op"] == "start" and data.get("mode") == "recipe":
                    # Backpressure on bundle creation stays off the shared worker thread pool.
                    async with asyncio.timeout(45):
                        await snapshots.acquire()
                    try:
                        body = await asyncio.to_thread(request, data, key, local)
                    finally:
                        snapshots.release()
                else:
                    body = await asyncio.to_thread(request, data, key, local)
                if (
                    local
                    and data["op"] == "board"
                    and phones is not None
                    and phones.runner
                ):
                    parsed = json.loads(body)
                    parsed["mobile"] = True
                    return response(parsed)
                if local and data["op"] in ("export", "pair_batch"):
                    return web.Response(
                        body=body,
                        content_type="application/zip"
                        if data["op"] == "pair_batch"
                        else "application/octet-stream",
                        headers={**HEADERS, "Content-Disposition": "attachment"},
                    )
                return response(body)
            except TimeoutError:
                return response({"error": "Request timed out"}, 408)
            except web.HTTPException as e:
                return response({"error": e.reason}, e.status)
            except (
                ValueError,
                KeyError,
                TypeError,
                OSError,
                RecursionError,
                OverflowError,
            ) as error:
                detail = (
                    str(error)[:300]
                    if local or isinstance(error, ValueError)
                    else "Request rejected"
                )
                return response({"error": detail or "Invalid request"}, 400)
            except Exception:
                if os.environ.get("LOOM_DEBUG"):
                    import traceback

                    traceback.print_exc()
                return response({"error": "Request failed. Check the hub log."}, 500)

    app.router.add_route("*", "/{path:.*}", handle)
    return app


def listener(host, port):
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    sock = socket.socket(family, socket.SOCK_STREAM)
    try:
        if os.name == "nt":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if family == socket.AF_INET6:
            sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        sock.bind((host, port))
        sock.listen(128)
        sock.setblocking(False)
        return sock
    except BaseException:
        sock.close()
        raise


def maintain():
    with m.LOCK:
        m.expire()
        for r in m.S["runs"].active():
            if r["status"] == "merging" and not r["error"]:
                try:
                    m.merge(r, undo=r.get("direction") == "undo")
                except Exception as error:
                    r["error"] = str(error)
        m.save()


async def run(on_ready, on_bound):
    from .mobile import Service

    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(m.ROOT / "hub.pem", m.ROOT / "hub.key")
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    with contextlib.ExitStack() as stack:
        if threading.current_thread() is threading.main_thread() and os.name != "nt":
            for sig in (signal.SIGINT, signal.SIGTERM):
                loop.add_signal_handler(sig, stop.set)
                stack.callback(loop.remove_signal_handler, sig)
        local = stack.enter_context(listener("127.0.0.1", m.UI))
        bound = os.getenv("LOOM_BIND")
        workers = [stack.enter_context(listener(bound or "0.0.0.0", m.PORT))]
        if not bound and socket.has_ipv6:
            with contextlib.suppress(OSError):
                workers.append(stack.enter_context(listener("::", m.PORT)))
        m.open_db()
        stack.callback(m.DB.close)
        stack.enter_context(power.running("hub"))
        if on_bound:
            on_bound()
        async with contextlib.AsyncExitStack() as runners:
            phones = Service()
            for console, sockets in [(True, [local]), (False, workers)]:
                app = application(console, phones if console else None)
                runner = web.AppRunner(
                    app,
                    access_log=None,
                    auto_decompress=False,
                    keepalive_timeout=8,
                    shutdown_timeout=5,
                    max_line_size=4096,
                    max_field_size=8192,
                )
                await runner.setup()
                runners.push_async_callback(runner.cleanup)
                for sock in sockets:
                    await web.SockSite(
                        runner, sock, ssl_context=None if console else ctx
                    ).start()
            runners.push_async_callback(phones.close)
            if os.getenv("LOOM_SIGNAL"):
                from . import rtc

                threading.Thread(target=rtc.host, daemon=True, name="signaling").start()
            if on_ready:
                on_ready()
            print(
                f"Loomfleet · worker TLS {m.PORT} · console 127.0.0.1:{m.UI}",
                flush=True,
            )
            while not stop.is_set():
                power.refresh()
                await asyncio.to_thread(maintain)
                await phones.prune()
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), timeout=10)
        await asyncio.to_thread(maintain)
