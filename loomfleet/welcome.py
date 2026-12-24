"""Desktop onboarding and worker control, restricted to the local login."""

import argparse
import asyncio
import contextlib
import http.client
import json
import os
import secrets
import sys
import threading
import webbrowser

from aiohttp import web

from . import agents, browser, demo, diagnostics, lifecycle, menu, node, server
from . import mesh as m

ASSETS = {
    "welcome.html": "text/html",
    "welcome.js": "text/javascript",
    "welcome.css": "text/css",
    **{k: server.ASSETS[k] for k in ("app.css", "common.js", "mark.svg")},
}
MAX_BYTES = 128 * 1024
HUB = argparse.Namespace(project=None, host=None, no_worker=False, headless=True)


class Worker:
    """The launcher can drain its own worker. It never signals unrelated processes."""

    def __init__(self):
        self.thread = None
        self.state = "idle"
        self.shutdown = threading.Event()

    @property
    def active(self):
        return self.thread is not None and self.thread.is_alive()

    def progress(self, state):
        self.state = state
        node.notify(state)

    def serve(self, invitation):
        try:
            with lifecycle.singleton(node.folder(), "worker"):
                m.check(not m.CFG.exists(), "This profile belongs to a hub.")
                if invitation is not None:
                    node.init(invitation)
                node.run_loop(
                    node.settings(), shutdown=self.shutdown, progress=self.progress
                )
            self.state = "idle"
        except (ValueError, OSError, KeyError, TypeError):
            self.state = "failed"

    def start(self, invitation=None):
        m.check(not self.active, "Worker already running.")
        self.shutdown.clear()
        self.state = "connecting"
        self.thread = threading.Thread(
            target=self.serve, args=(invitation,), name="worker", daemon=True
        )
        self.thread.start()

    def stop(self):
        self.shutdown.set()


class Launcher:
    def __init__(self):
        self.done = asyncio.Event()
        self.shutdown = threading.Event()
        self.worker = Worker()
        self.demo_state = "idle"
        self.demo_task = None
        self.hub_task = None
        self.preview = None

    def state(self):
        profile = lifecycle.identity()
        state = self.worker.state
        if self.worker.active:
            if self.worker.shutdown.is_set():
                state = "draining"
        elif profile["running"]:
            state = "external"
        return dict(
            role=profile["role"],
            version=profile["version"],
            state=state,
            demo=self.demo_state,
        )

    async def simulate(self):
        try:
            await asyncio.to_thread(demo.demo, burst=True, shutdown=self.shutdown)
            self.demo_state = "done"
        except Exception:
            self.demo_state = "failed"

    async def start_hub(self):
        m.check(not self.hub_task, "Starting hub.")
        ready = asyncio.get_running_loop().create_future()
        self.hub_task = asyncio.create_task(
            lifecycle.serve_hub(HUB, lambda: ready.set_result(True))
        )
        await asyncio.wait([ready, self.hub_task], return_when=asyncio.FIRST_COMPLETED)
        if self.hub_task.done():
            task, self.hub_task = self.hub_task, None
            await task
            raise ValueError("Hub stopped during startup.")
        target = await asyncio.to_thread(lifecycle.panel_url)
        self.done.set()
        return {"panel": target}

    async def control(self, data):
        op = data["op"]
        m.check(not self.done.is_set(), "Launcher is closing.")
        if op == "state":
            return self.state()
        if op == "quit":
            self.worker.stop()
            self.shutdown.set()
            self.done.set()
            return {"ok": True}
        if op == "doctor":
            return await asyncio.to_thread(diagnostics.doctor)
        profile = lifecycle.identity()
        role = profile["role"]
        if op == "agents":
            return agents.inventory(node.local_config())
        if op == "save":
            return agents.update(node.folder(), data)
        if op == "stop":
            self.worker.stop()
            return self.state()
        m.check(not self.worker.active and not profile["running"], "Already running.")
        m.check(self.demo_state != "running", "Wait for the demo to finish.")
        if op == "demo":
            self.demo_state = "running"
            self.demo_task = asyncio.create_task(self.simulate())
        elif op == "hub":
            m.check(role in ("new", "hub"), "This profile belongs to a worker.")
            return await self.start_hub()
        elif op == "resume":
            m.check(role in ("worker", "pending"), "Join a hub first.")
            self.worker.start()
        elif op == "inspect":
            self.preview = None
            m.check(role in ("new", "pending"), "Already configured.")
            inv = data.get("invitation")
            try:
                m.check(len(m.dump(inv).encode()) < 65536, "Invalid size.")
                node.validate_invite(inv)
            except (OSError, TypeError, ValueError, KeyError, AttributeError):
                raise ValueError(
                    "Invalid or expired invitation. Request a fresh file from the hub."
                ) from None
            if "signal" in inv:
                from importlib.util import find_spec

                m.check(
                    find_spec("aiortc") is not None,
                    "For relay invitations, use loomfleet[rtc]. For direct connections, request a standard invitation.",
                )
            ref = secrets.token_urlsafe(18)
            self.preview = ref, inv
            return {
                "ref": ref,
                "hosts": inv["hosts"],
                "port": inv["port"],
                "expires": inv.get("expires"),
                "signal": inv.get("signal"),
                "fingerprint": m.sha(inv["cert"].encode()),
            }
        elif op == "join":
            m.check(role in ("new", "pending"), "Already configured.")
            m.check(
                self.preview and self.preview[0] == data.get("ref"),
                "Check the invitation again.",
            )
            (_, invitation), self.preview = self.preview, None
            node.validate_invite(invitation)
            self.worker.start(invitation)
        else:
            raise ValueError("Unknown action.")
        return self.state()

    async def close(self):
        self.shutdown.set()
        self.worker.stop()
        if self.demo_task:
            await self.demo_task
        if self.worker.active:
            await asyncio.to_thread(self.worker.thread.join)


def application(launcher, host, sessions):
    app = web.Application(client_max_size=MAX_BYTES)
    serial = asyncio.Lock()

    async def handle(req):
        if not browser.local_origin(req, host):
            return server.response({"error": "Invalid launcher origin"}, 403)
        if req.method == "GET":
            name = (
                "welcome.html"
                if req.raw_path in ("/", "/?en", "/?zh")
                else req.raw_path.removeprefix("/")
            )
            if name in ASSETS:
                return server.response(
                    (m.HERE / "static" / name).read_bytes(), kind=ASSETS[name]
                )
        if req.method != "POST":
            return server.response({"error": "Not found"}, 404)
        key = browser.bearer(req)
        result = server.authenticate(req, key, sessions)
        if result is not None:
            return result
        if req.headers.get("Content-Encoding", "identity") != "identity":
            return server.response({"error": "Unsupported body encoding"}, 415)
        if not req.content_length or req.content_length >= MAX_BYTES:
            return server.response({"error": "Invalid request size"}, 413)
        try:
            async with asyncio.timeout(10):
                data = server.decode(await req.read())
            if data["op"] == "browser":
                if not sessions.operator(key):
                    return server.response({"error": "Use the local launcher."}, 403)
                return server.response({"link": sessions.link()})
            async with serial:
                return server.response(await launcher.control(data))
        except TimeoutError:
            return server.response({"error": "Request timed out."}, 408)
        except web.HTTPException as error:
            return server.response({"error": error.reason}, error.status)
        except ValueError as error:
            return server.response({"error": str(error)[:300]}, 400)
        except (TypeError, KeyError, AttributeError, RecursionError, OverflowError):
            return server.response({"error": "Invalid request."}, 400)
        except OSError:
            return server.response(
                {"error": "Check the local profile and available ports."}, 409
            )

    app.router.add_route("*", "/{path:.*}", handle)
    return app


def reopen():
    data = json.loads((m.ROOT / ".launcher.json").read_bytes())
    port = data["port"]
    with contextlib.closing(
        http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    ) as c:
        c.request(
            "POST",
            "/control",
            b'{"op":"browser"}',
            {"Authorization": "Bearer " + data["key"]},
        )
        reply = c.getresponse()
        m.check(reply.status == 200, "Check the running launcher.")
        link = json.loads(reply.read())["link"]
    return webbrowser.open(f"http://127.0.0.1:{port}/#" + link)


async def show(opener):
    """Release the welcome listener before handing the terminal over to a new hub."""
    launcher = Launcher()
    auth_file = m.ROOT / ".launcher.json"
    sessions = browser.Sessions(secrets.token_urlsafe(32))
    with contextlib.ExitStack() as stack:
        try:
            stack.enter_context(lifecycle.singleton(m.ROOT, "launcher"))
        except ValueError:
            return await asyncio.to_thread(reopen)
        with server.listener("127.0.0.1", 0) as sock:
            port = sock.getsockname()[1]
            host = f"127.0.0.1:{port}"
            runner = web.AppRunner(
                application(launcher, host, sessions),
                access_log=None,
                auto_decompress=False,
                keepalive_timeout=8,
                shutdown_timeout=5,
                max_line_size=4096,
                max_field_size=8192,
            )
            await runner.setup()
            try:
                await web.SockSite(runner, sock).start()
                m.atomic(auth_file, m.dump(dict(port=port, key=sessions.admin)))
                if not await asyncio.to_thread(
                    opener, f"http://{host}/#" + sessions.link()
                ):
                    return False
                initial = lifecycle.identity()
                if (
                    initial["role"] == "worker"
                    and not initial["running"]
                    and not launcher.worker.active
                ):
                    launcher.worker.start()
                await launcher.done.wait()
            finally:
                auth_file.unlink(missing_ok=True)
                await runner.cleanup()
                await launcher.close()
    if launcher.hub_task:
        await launcher.hub_task
    return True


def run():
    if os.environ.get("LOOM_TERMINAL") == "1" or (
        sys.platform.startswith("linux")
        and not any(os.environ.get(k) for k in ("DISPLAY", "WAYLAND_DISPLAY"))
    ):
        return menu.run()
    print(
        "Keep this window open. Ctrl+C to stop. / 请保持此窗口打开，按 Ctrl+C 可停止。",
        flush=True,
    )
    profile = lifecycle.identity()
    if profile["role"] == "hub":
        if profile["running"]:
            lifecycle.panel()
        else:
            lifecycle.hub(argparse.Namespace(**{**vars(HUB), "headless": False}))
        return 0
    node.handle_shutdown()
    if not asyncio.run(show(webbrowser.open)):
        return menu.run()
    return 0
