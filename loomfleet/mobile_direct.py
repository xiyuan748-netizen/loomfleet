"""One phone over WebRTC or an explicitly selected encrypted relay. The hub owns both pipes and every permission."""

import asyncio
import base64
import contextlib
import ipaddress
import json
import os
import re
import secrets
import sys
import time
import zlib
from pathlib import Path
from urllib.parse import urlsplit

from . import mesh as m
from . import mobile_relay, mobile_tls, mobile_trust, network
from .mobile_tasks import Denied

MAX_SIGNAL = 32768
MAX_REPLY = 8 * 1024 * 1024
LABEL = "Android · WebRTC"
PREFIX = "LF1."
ANSWER = "LFA1."


def binary():
    """Use only a bundled helper or an absolute path chosen by the local owner."""
    suffix = ".exe" if os.name == "nt" else ""
    configured = os.getenv("LOOM_PEER_BIN")
    if configured:
        path = Path(configured)
    elif getattr(sys, "frozen", False):
        path = Path(sys.executable).parent / "loomfleet-peer"
    else:
        path = m.HERE / ("loomfleet-peer" + suffix)
    if path.is_absolute() and path.is_file() and os.access(path, os.X_OK):
        return path.resolve()
    return None


def local_only():
    bound = os.getenv("LOOM_BIND", "")
    if not bound:
        return False
    try:
        ip = ipaddress.ip_address(bound)
        return (getattr(ip, "ipv4_mapped", None) or ip).is_loopback
    except ValueError:
        # Do not resolve aliases or infer a wider scope from an unknown bind.
        return True


def stun_url():
    raw = os.getenv("LOOM_MOBILE_STUN", "").strip()
    if not raw:
        return ""
    message = "Use one owner-controlled stun:host:port address."
    m.check(raw.startswith("stun:") and not re.search(r"[\s/?#@%\\]", raw), message)
    parts = urlsplit("//" + raw[5:])
    m.check(parts.hostname and parts.port and parts.port > 0, message)
    network.validate_host(parts.hostname)
    m.check(not local_only(), "This hub is restricted to loopback.")
    return raw


def config():
    try:
        options = dict(available=bool(binary()), local=local_only(), stun=stun_url())
        if options["available"] and not options["local"]:
            route = mobile_relay.load()
            if route:
                options["relay_host"] = urlsplit(route[0]).hostname
        return options
    except ValueError:
        return dict(available=False, invalid=True)


def pack(data, prefix=PREFIX):
    raw = zlib.compress(m.dump(data).encode(), 9)
    return prefix + base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def unpack(code, prefix=ANSWER):
    reason = "Use the complete response from the Android app."
    m.check(
        isinstance(code, str)
        and code.startswith(prefix)
        and len(code) <= MAX_SIGNAL
        and re.fullmatch(r"[A-Za-z0-9_-]+", code[len(prefix) :]),
        reason,
    )
    try:
        payload = code[len(prefix) :]
        raw = base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))
        d = zlib.decompressobj()
        body = d.decompress(raw, MAX_SIGNAL + 1)
        m.check(d.eof and not d.unused_data and len(body) <= MAX_SIGNAL, reason)
        result = json.loads(body)
        m.check(isinstance(result, dict), reason)
        return result
    except (ValueError, zlib.error, RecursionError):
        raise ValueError(reason) from None


class Direct:
    """One native process per pair. The phone never receives a hub session credential."""

    def __init__(self, access, via="direct"):
        self.via = via
        self.relay = self.refresher = None
        self.access = access
        self.proc = self.reader = None
        self.opened = False
        self.failed = False
        self.phase = "offer"
        self.stage = "offer"
        self.binding = secrets.token_hex(32)
        self.ref = secrets.token_hex(16)
        self.token = ""
        self.pair = {}
        self.code = self.qr = ""
        self.reflexive = False
        self.phone_mapped = False
        self.answered_at = None
        self.ending = False
        self.messages = []
        self.local_key = None
        self.restored = False
        self.revoke = False

    async def send(self, **message):
        self.proc.stdin.write((m.dump(message) + "\n").encode())
        async with asyncio.timeout(20):
            await self.proc.stdin.drain()

    async def read(self):
        raw = await self.proc.stdout.readline()
        if not raw:
            raise ConnectionError("Direct connection ended.")
        return json.loads(raw)

    async def start(self, record=None):
        helper = binary()
        m.check(helper, "Install the matching Loomfleet peer helper.")
        local = local_only()
        stun = "" if self.via == "cloudflare" else stun_url()
        extra = {}
        if self.via == "cloudflare":
            self.relay = mobile_relay.load()
            m.check(not local and self.relay, "Encrypted relay unavailable.")
            if record:
                m.check(
                    record["provider"] == mobile_trust.provider(self.relay),
                    "Phone relay changed.",
                )
                self.ref = record["room"]
                self.restored = True
                extra["identity"] = record["identity"]
            extra.update(
                ref=self.ref,
                remember=True,
                relay=mobile_relay.ticket(self.relay, self.ref, "hub"),
            )
        env = {
            k: os.environ[k]
            for k in ("SystemRoot", "WINDIR", "TMPDIR", "TEMP", "TMP")
            if k in os.environ
        }
        self.proc = await asyncio.create_subprocess_exec(
            str(helper),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=env,
            limit=256 * 1024,
        )
        async with asyncio.timeout(19):
            await self.send(op="offer", stun=stun, local=local, details=True, **extra)
            info = await self.read()
        m.check(info.get("event") == "offer", "Direct setup unavailable.")
        if record:
            m.check(
                self.relay and info.get("cert") == record["identity"]["leaf"],
                "Phone credential mismatch.",
            )
            self.token = secrets.token_urlsafe(32)
            self.access.resume(record, self.token, self.binding)
            self.phase, self.stage = "connecting", "relay_dial"
            await self.send(op="answer", cert=record["peer"])
            self.reader = asyncio.create_task(self.receive())
            self.refresher = asyncio.create_task(self.renew())
            return
        self.reflexive = bool(info.get("reflexive"))
        invitation = dict(
            v=1,
            ref=self.ref,
            expires=self.access.end,
            stun=stun,
            local=local,
        )
        if self.relay:
            self.local_key = info.get("identity")
            if self.local_key:
                invitation["remember"] = True
            invitation["relay"] = dict(
                mobile_relay.ticket(self.relay, self.ref, "phone"), cert=info["cert"]
            )
        else:
            invitation["sdp"] = info["sdp"]
        self.code = pack(invitation)
        m.check(len(self.code) <= MAX_SIGNAL, "Too many local network addresses.")
        if len(self.code) <= 2200:
            self.qr = await asyncio.to_thread(mobile_tls.qr, self.code)
        self.reader = asyncio.create_task(self.receive())

    def description(self):
        return dict(
            direct=True,
            via=self.via,
            relay_host=urlsplit(self.relay[0]).hostname if self.relay else "",
            reference=self.ref[:8].upper(),
            remote=False,
            public=False,
            address="",
            qr=self.qr,
            invitation=self.code,
            phase=self.phase,
            stage=self.stage,
            path=self.pair.copy(),
            reflexive=self.reflexive,
            phone_mapped=self.phone_mapped,
            elapsed=int(time.monotonic() - self.answered_at) if self.answered_at else 0,
            local=local_only(),
            stun="" if self.relay else stun_url(),
        )

    async def answer(self, code):
        m.check(
            self.phase == "offer" and not self.failed, "Start a new connection first."
        )
        data = unpack(code)
        m.check(
            data.get("ref") == self.ref
            and data.get("v") == 1
            and (
                (
                    set(data) == {"v", "ref", "relay_cert"}
                    and isinstance(data["relay_cert"], str)
                    and re.fullmatch(r"[A-Za-z0-9_-]{160,1024}", data["relay_cert"])
                )
                if self.relay
                else (
                    "relay_cert" not in data
                    and isinstance(data.get("sdp"), str)
                    and 10 < len(data["sdp"]) <= 24576
                )
            ),
            "That response belongs to a different invitation.",
        )
        self.phone_mapped = " typ srflx" in data.get("sdp", "")
        self.answered_at = time.monotonic()
        self.phase = "connecting"
        self.stage = "relay_dial" if self.relay else "checking"
        self.code = self.qr = ""
        if self.relay:
            if self.local_key:
                self.access.enrollment = {
                    "room": self.ref,
                    "identity": self.local_key,
                    "peer": data["relay_cert"],
                    "provider": mobile_trust.provider(self.relay),
                }
                self.local_key = None
            await self.send(op="answer", cert=data["relay_cert"])
            self.refresher = asyncio.create_task(self.renew())
        else:
            await self.send(op="answer", sdp=data["sdp"])

    async def renew(self):
        try:
            while not self.ending and not self.failed:
                await asyncio.sleep(180)
                if self.ending or self.failed:
                    break
                await self.send(
                    op="renew",
                    hub_ticket=mobile_relay.ticket(self.relay, self.ref, "hub")[
                        "ticket"
                    ],
                    phone_ticket=mobile_relay.ticket(self.relay, self.ref, "phone")[
                        "ticket"
                    ],
                )
        except (OSError, ValueError, RuntimeError):
            self.failed = True
            await asyncio.to_thread(self.access.close)

    async def handle(self, packet):
        now = time.monotonic()
        self.messages = [t for t in self.messages if now - t < 10]
        if len(self.messages) >= 80:
            raise ValueError("Too many requests.")
        self.messages.append(now)
        data = packet["body"]
        try:
            m.check(isinstance(data, dict), "Use a phone operation.")
            result, updated = await asyncio.to_thread(
                self.access.request,
                data,
                self.token,
                self.binding,
                mobile_relay.LABEL if self.relay else LABEL,
            )
            if updated is not None:
                self.token = updated[0]
        except Denied as exc:
            result = {"error": str(exc)}
        except (
            ValueError,
            TypeError,
            KeyError,
            OSError,
            OverflowError,
            RecursionError,
        ):
            result = {"error": "invalid"}
        except Exception:
            result = {"error": "failed"}
        if "phone_grant" in result:
            await self.send(op="standby")
        if len(m.dump(result).encode()) > MAX_REPLY - 2048:
            result = {"error": "size"}
        if not self.ending:
            await self.send(op="reply", result=dict(id=packet["id"], body=result))

    async def receive(self):
        try:
            while not self.ending:
                packet = await self.read()
                if packet.get("event") == "progress":
                    stage = packet.get("stage")
                    if stage not in (
                        "checking",
                        "relay_dial",
                        "relay_dns",
                        "relay_route",
                        "relay_cert",
                        "relay_upgrade",
                        "relay_wait",
                        "relay_tls",
                        "inbound",
                        "dtls",
                        "data",
                        "changed",
                        "open",
                        "interrupted",
                    ):
                        raise ValueError("Invalid stage.")
                    if stage == "changed" or self.opened == (
                        stage in ("open", "interrupted")
                    ):
                        self.stage = stage
                elif packet.get("event") == "connected" and self.phase == "connecting":
                    pair = {k: packet[k] for k in ("local", "remote")}
                    m.check(
                        all(
                            v
                            in (
                                ("cloudflare",)
                                if self.relay
                                else ("host", "srflx", "prflx")
                            )
                            for v in pair.values()
                        ),
                        "Wrong phone transport.",
                    )
                    self.opened = True
                    self.stage = "open"
                    self.phase, self.pair = "connected", pair
                elif self.opened and packet.get("event") == "request":
                    await self.handle(packet)
                else:
                    raise ValueError("Unexpected response.")
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            pass
        finally:
            self.failed = True
            self.phase = "closed"
            self.code = self.qr = ""
            await asyncio.to_thread(self.access.close)

    async def cleanup(self):
        self.ending = True
        if self.refresher:
            self.refresher.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self.refresher
        self.relay = None
        if self.reader and not self.reader.done():
            self.reader.cancel()
        if self.reader:
            with contextlib.suppress(asyncio.CancelledError):
                await self.reader
        self.local_key = None
        if self.proc:
            if self.proc.stdin:
                if self.revoke and self.proc.returncode is None:
                    with contextlib.suppress(OSError, RuntimeError):
                        await self.send(op="revoke")
                self.proc.stdin.close()
            try:
                async with asyncio.timeout(3 if self.revoke else 2):
                    await self.proc.wait()
            except TimeoutError:
                with contextlib.suppress(ProcessLookupError):
                    self.proc.kill()
                await self.proc.wait()
        self.token = self.binding = self.code = self.qr = ""
