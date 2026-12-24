"""Optional application-level WebRTC and opaque store-free forwarding.
Only Loomfleet JSON messages go over the data channel. No TCP forwarding.
"""

import asyncio
import json
import os
import secrets
import sys
import threading
import time

from aiohttp import ClientSession, WSMsgType, web
from aiortc import (
    RTCConfiguration,
    RTCIceServer,
    RTCPeerConnection,
    RTCSessionDescription,
)
from cryptography.fernet import Fernet

from . import mesh as m

SIZE = 26 * 1024 * 1024


def signal_server():
    peers = {}

    async def connect(req):
        room = req.match_info["room"]
        name = req.match_info["name"]
        if (
            len(room) != 64
            or len(name) > 48
            or (room, name) in peers
            or len(peers) >= 128
        ):
            raise web.HTTPForbidden()
        ws = web.WebSocketResponse(heartbeat=20, max_msg_size=SIZE)
        await ws.prepare(req)
        peers[room, name] = ws
        try:
            async for msg in ws:
                if msg.type != WSMsgType.TEXT:
                    break
                to, payload = json.loads(msg.data)
                if (to == "hub") == (name == "hub"):
                    continue
                dest = peers.get((room, to))
                if dest:
                    await dest.send_json([name, payload])
        finally:
            peers.pop((room, name), None)
        return ws

    app = web.Application()
    app.router.add_get("/{room}/{name}", connect)
    web.run_app(
        app,
        host=os.getenv("LOOM_RELAY_BIND", "127.0.0.1"),
        port=int(os.getenv("LOOM_RELAY_PORT", "48337")),
        access_log=None,
    )


def peer():
    ice = []
    if os.getenv("LOOM_STUN"):
        ice.append(RTCIceServer(os.environ["LOOM_STUN"]))
    return RTCPeerConnection(RTCConfiguration(iceServers=ice))


def room(channel):
    return m.sha(channel.encode())


def seal(cipher, data):
    return cipher.encrypt(m.dump(data).encode()).decode()


def read(cipher, data):
    return json.loads(cipher.decrypt(data.encode(), ttl=120))


def process(data):
    a = data["body"]
    with m.LOCK:
        m.expire()
        out = m.worker(a, data["bearer"])
        if a["op"] not in ("poll", "download", "upload") or out:
            m.save()
        return out


async def host_session():
    url = os.environ["LOOM_SIGNAL"].rstrip("/") + "/" + room(m.ws.channel()) + "/hub"
    pcs = {}
    channels = {}
    seen = {}
    async with (
        ClientSession() as session,
        session.ws_connect(url, heartbeat=20, max_msg_size=SIZE) as sock,
    ):

        async def handle(name, payload):
            try:
                token, body = payload.split(".", 1)
                cfg = m.S.get("rtc_keys", {}).get(token)
                if not cfg or (
                    not cfg.get("node")
                    and m.S["tickets"].get(cfg["ticket"], 0) <= m.now()
                ):
                    return
                cipher = Fernet(cfg["key"])
                req = read(cipher, body)
                if req["from"] != name or req["id"] in seen:
                    return
                seen[req["id"]] = time.monotonic()
                if len(seen) > 4096:
                    seen.pop(next(iter(seen)))
                result = {"reply": req["id"]}
                if "offer" in req:
                    if name in pcs:
                        await pcs.pop(name).close()
                    if len(pcs) >= 64:
                        return
                    pc = pcs[name] = peer()

                    @pc.on("datachannel")
                    def attach(ch):
                        channels[name] = ch

                        @ch.on("message")
                        def recv(message):
                            asyncio.create_task(handle(name, message))

                    @pc.on("connectionstatechange")
                    async def cleanup():
                        if (
                            pc.connectionState in ("closed", "failed")
                            and pcs.get(name) == pc
                        ):
                            pcs.pop(name, None)
                            channels.pop(name, None)

                    await pc.setRemoteDescription(
                        RTCSessionDescription(req["offer"], "offer")
                    )
                    await pc.setLocalDescription(await pc.createAnswer())
                    result["answer"] = pc.localDescription.sdp
                else:
                    try:
                        owner = cfg.get("node")
                        if owner and req["body"]["id"] != owner:
                            return
                        result["out"] = await asyncio.to_thread(process, req)
                    except Exception:
                        result["error"] = "RPC rejected by controller"
                message = seal(cipher, result)
                ch = channels.get(name)
                if (
                    "answer" not in result
                    and ch
                    and ch.readyState == "open"
                    and len(message) < 48000
                ):
                    ch.send(message)
                else:
                    await sock.send_json([name, message])
            except Exception:
                return

        try:
            async for msg in sock:
                if msg.type == WSMsgType.TEXT:
                    asyncio.create_task(handle(*json.loads(msg.data)))
        finally:
            await asyncio.gather(*(pc.close() for pc in list(pcs.values())))


def host():
    async def loop():
        while True:
            try:
                await host_session()
            except Exception as exc:
                print("Signal reconnect", type(exc).__name__, file=sys.stderr)
            await asyncio.sleep(3)

    asyncio.run(loop())


class Link:
    def __init__(self, c):
        self.loop = asyncio.new_event_loop()
        self.c = c
        self.cipher = Fernet(c["rtc_key"])
        self.name = secrets.token_hex(12)
        self.pending = {}
        self.sock = self.ch = self.pc = None
        threading.Thread(target=self.loop.run_forever, daemon=True).start()
        self.lock = threading.Lock()

    def accept(self, message):
        try:
            r = read(self.cipher, message)
            f = self.pending.get(r["reply"])
            if f and not f.done():
                f.set_result(r)
        except Exception:
            pass

    async def reader(self):
        async for msg in self.sock:
            if msg.type == WSMsgType.TEXT:
                name, payload = json.loads(msg.data)
                if name == "hub":
                    self.accept(payload)

    async def send(self, req):
        rid = m.uid()
        req.update({"id": rid, "from": self.name})
        payload = self.c["rtc_id"] + "." + seal(self.cipher, req)
        f = self.pending[rid] = self.loop.create_future()
        try:
            if self.ch and self.ch.readyState == "open" and len(payload) < 48000:
                self.ch.send(payload)
            else:
                await self.sock.send_json(["hub", payload])
            return await asyncio.wait_for(f, 20)
        finally:
            self.pending.pop(rid, None)

    async def call(self, body, key):
        if not self.sock or self.sock.closed:
            if self.pc:
                await self.pc.close()
            if hasattr(self, "session"):
                await self.session.close()
            self.ch = None
            self.session = ClientSession()
            url = (
                self.c["signal"].rstrip("/")
                + "/"
                + room(self.c["channel"])
                + "/"
                + self.name
            )
            self.sock = await self.session.ws_connect(
                url, max_msg_size=SIZE, heartbeat=20
            )
            self.task = asyncio.create_task(self.reader())
            if not os.getenv("LOOM_RELAY_ONLY"):
                self.pc = peer()
                self.ch = self.pc.createDataChannel("loomfleet")
                self.ch.on("message", self.accept)
                await self.pc.setLocalDescription(await self.pc.createOffer())
                r = await self.send({"offer": self.pc.localDescription.sdp})
                await self.pc.setRemoteDescription(
                    RTCSessionDescription(r["answer"], "answer")
                )
        r = await self.send(dict(body=body, bearer=key))
        if "error" in r:
            raise ValueError(r["error"])
        return r["out"]


links = {}


def exchange(c, body, key):
    if c["id"] not in links:
        links[c["id"]] = Link(c)
    link = links[c["id"]]
    with link.lock:
        return asyncio.run_coroutine_threadsafe(link.call(body, key), link.loop).result(
            55
        )
