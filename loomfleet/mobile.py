"""Opt-in scoped HTTPS service, separate from the loopback operator and worker APIs."""

import asyncio
import ipaddress
import time

from aiohttp import web

from . import mesh as m
from . import mobile_direct, mobile_tls
from .mobile_access import Access
from .mobile_tasks import Denied
from .server import decode, listener, response

COOKIE = "__Host-LoomfleetPhone"
PUBLIC = {
    "phone.html": "text/html",
    "phone.css": "text/css",
    "phone.js": "text/javascript",
    "ui.js": "text/javascript",
    "app.css": "text/css",
    "mark.svg": "image/svg+xml",
}
MAX_REQUEST = 128 * 1024
OPERATIONS = frozenset(
    (
        "mobile_status",
        "mobile_check",
        "mobile_direct",
        "mobile_answer",
        "mobile_begin",
        "mobile_approve",
        "mobile_cancel",
        "mobile_revoke",
        "mobile_stop",
    )
)


def nearby(peer, networks):
    try:
        ip = ipaddress.ip_address(peer)
        return any(ip in subnet for subnet in networks)
    except ValueError:
        return False


def application(access, host, networks):
    app = web.Application(client_max_size=MAX_REQUEST)
    slots = asyncio.Semaphore(8)
    preparation = asyncio.Semaphore(1)
    last_seen = {}

    async def serve(req):
        if (
            not req.secure
            or req.headers.getall("Host", []) != [host]
            or not nearby(req.remote, networks)
            or any(
                header.lower() in ("forwarded", "x-real-ip")
                or header.lower().startswith("x-forwarded-")
                for header in req.headers
            )
        ):
            return response({"error": "origin"}, 403)
        if req.method == "GET":
            name = (
                "phone.html"
                if req.raw_path in ("/", "/?zh", "/?en")
                else req.raw_path.removeprefix("/")
            )
            if name not in PUBLIC:
                return response({"error": "missing"}, 404)
            return response((m.HERE / "static" / name).read_bytes(), kind=PUBLIC[name])
        if req.method != "POST" or req.raw_path != "/phone":
            return response({"error": "missing"}, 404)
        bindings = req.headers.getall("X-Loomfleet-Phone", [])
        if (
            req.headers.getall("Origin", []) != ["https://" + host]
            or len(bindings) != 1
            or req.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"
        ):
            return response({"error": "origin"}, 403)
        if (
            req.content_type != "application/json"
            or req.headers.get("Content-Encoding", "identity") != "identity"
        ):
            return response({"error": "invalid"}, 415)
        if not req.content_length or req.content_length > MAX_REQUEST:
            return response({"error": "size"}, 413)
        if slots.locked():
            return response({"error": "busy"}, 503)
        # A bounded per-address burst counter. Never use forwarded client headers.
        now = time.monotonic()
        start, count = last_seen.get(req.remote, (now, 0))
        if now - start >= 10:
            start, count = now, 0
        if count >= 80:
            return response({"error": "busy"}, 429)
        if len(last_seen) >= 512 and req.remote not in last_seen:
            last_seen.pop(next(iter(last_seen)))
        last_seen[req.remote] = start, count + 1
        async with slots:
            try:
                async with asyncio.timeout(8):
                    data = decode(await req.read())
                args = data, req.cookies.get(COOKIE, ""), bindings[0], req.remote
                if data["op"] == "start":
                    if preparation.locked():
                        return response({"error": "busy"}, 503)
                    async with preparation:
                        result, session = await asyncio.to_thread(access.request, *args)
                else:
                    result, session = await asyncio.to_thread(access.request, *args)
                reply = response(result)
                if session is not None:
                    token, lifetime = session
                    reply.set_cookie(
                        COOKIE,
                        token,
                        max_age=lifetime,
                        path="/",
                        secure=True,
                        httponly=True,
                        samesite="Strict",
                    )
                return reply
            except Denied as exc:
                return response(
                    {"error": str(exc)}, 401 if str(exc) == "unpaired" else 403
                )
            except TimeoutError:
                return response({"error": "timeout"}, 408)
            except (
                ValueError,
                KeyError,
                OSError,
                TypeError,
                OverflowError,
                RecursionError,
                web.HTTPException,
            ):
                return response({"error": "invalid"}, 400)
            except Exception:
                return response({"error": "failed"}, 500)

    app.router.add_route("*", "/{path:.*}", serve)
    return app


class Service:
    """Only the authenticated desktop can start or extend a pairing window."""

    def __init__(self):
        self.lock = asyncio.Lock()
        self.runner = self.access = self.identity = None

    async def _start_direct(self):
        with m.LOCK:
            access = Access()
            access.begin()
        link = mobile_direct.Direct(access)
        try:
            await link.start()
        except BaseException:
            await asyncio.to_thread(access.close)
            await link.cleanup()
            raise
        self.runner, self.access, self.identity = link, access, link.description()

    async def _start(self, address, remote):
        networks = await asyncio.to_thread(mobile_tls.policy, address, remote)
        public = (
            mobile_tls.public_scope(networks) or ipaddress.ip_address(address).is_global
        )
        ctx, identity = await asyncio.to_thread(
            mobile_tls.identity, address, remote=remote, public=public
        )
        identity["networks"] = list(map(str, networks))
        identity["qr"] = await asyncio.to_thread(mobile_tls.qr, identity["url"])
        with m.LOCK:
            access = Access()
        sock = listener(address, mobile_tls.port())
        try:
            runner = web.AppRunner(
                application(access, identity["host"], networks),
                access_log=None,
                auto_decompress=False,
                keepalive_timeout=6,
                shutdown_timeout=3,
                max_line_size=2048,
                max_field_size=4096,
            )
            await runner.setup()
            try:
                await web.SockSite(runner, sock, ssl_context=ctx).start()
            except BaseException:
                await runner.cleanup()
                raise
        except BaseException:
            sock.close()
            raise
        self.runner, self.access, self.identity = runner, access, identity

    async def _stop(self):
        if self.runner:
            await asyncio.to_thread(self.access.close)
            await self.runner.cleanup()
            self.runner = self.access = self.identity = None

    async def close(self):
        async with self.lock:
            await self._stop()

    async def prune(self):
        if self.runner:
            async with self.lock:
                if self.runner and await asyncio.to_thread(self.access.empty):
                    await self._stop()

    async def control(self, data):
        op = data["op"]
        m.check(op in OPERATIONS, "Unknown phone control.")
        if op == "mobile_check":
            return await asyncio.to_thread(mobile_tls.preflight, data.get("address"))
        async with self.lock:
            if op == "mobile_stop" or (
                self.runner and await asyncio.to_thread(self.access.empty)
            ):
                await self._stop()
            if op == "mobile_direct":
                m.check(not self.runner, "Disconnect existing phones first.")
                await self._start_direct()
            if op == "mobile_answer":
                m.check(
                    isinstance(self.runner, mobile_direct.Direct)
                    and self.access.window
                    and data.get("window") == self.access.window,
                    "Pairing expired. Start again.",
                )
                await self.runner.answer(data.get("code"))
            if op == "mobile_begin":
                m.check(
                    not isinstance(self.runner, mobile_direct.Direct),
                    "Disconnect the direct phone first.",
                )
                remote = data.get("remote", False)
                m.check(type(remote) is bool, "Choose a network mode.")
                if not self.runner:
                    await self._start(data.get("address"), remote)
                else:
                    m.check(
                        data.get("address") == self.identity["address"]
                        and remote == self.identity["remote"],
                        "Disconnect phones before switching networks.",
                    )
            if self.runner:
                state = await asyncio.to_thread(self.access.operator, data)
                if state["window"] or state["sessions"]:
                    if isinstance(self.runner, mobile_direct.Direct):
                        self.identity = self.runner.description()
                    return dict(enabled=True, **state, **self.identity)
                await self._stop()
            elif op not in (
                "mobile_status",
                "mobile_stop",
                "mobile_cancel",
                "mobile_revoke",
            ):
                raise ValueError("Phone access ended. Start pairing again.")
            options = await asyncio.to_thread(mobile_tls.options)
            options["direct_options"] = mobile_direct.config()
            return options
