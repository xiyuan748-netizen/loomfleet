"""One-use pairing by entering a phone's code on the local desktop."""

import hmac
import re
import secrets
import time

from . import mesh as m
from . import mobile_tasks as tasks

PAIR_SECONDS = 180


def session_key(token, binding):
    # Cookies are not port-specific. Also require an independent browser value
    # scoped to this exact HTTPS origin. Store neither raw value on the hub.
    tasks.require(
        isinstance(binding, str) and re.fullmatch(r"[0-9a-f]{64}", binding), "binding"
    )
    tasks.require(
        isinstance(token, str) and re.fullmatch(r"[A-Za-z0-9_-]{43}", token), "unpaired"
    )
    return m.sha((token + "." + binding).encode("ascii"))


class Access:
    """Per-listener state. Only accessed while holding the controller lock."""

    def __init__(self):
        self.epoch = m.PROJECT_EPOCH
        self.root = m.S["project"]
        self.window = ""
        self.deadline = 0
        self.end = 0
        self.tries = 0
        self.pending = {}
        self.approved = {}
        self.active = {}

    def expire(self):
        if self.epoch is not m.PROJECT_EPOCH or self.root != m.S["project"]:
            self.close()
            return
        if time.monotonic() >= self.deadline or m.now() >= self.end:
            self.end_window()
        for store in (self.active, self.approved):
            for key, session in list(store.items()):
                if session["expires"] is not None and (
                    session["expires"] <= m.now()
                    or session["deadline"] <= time.monotonic()
                ):
                    del store[key]
        for key, session in list(self.approved.items()):
            if session["claim_by"] <= time.monotonic():
                del self.approved[key]

    def empty(self):
        with m.LOCK:
            self.expire()
            return not (self.window or self.active or self.approved)

    def end_window(self):
        self.pending.clear()
        self.window = ""
        self.deadline = 0
        self.end = 0

    def close(self):
        with m.LOCK:
            self.epoch = None
            self.end_window()
            self.active.clear()
            self.approved.clear()

    def begin(self):
        self.expire()
        m.check(self.epoch is not None, "Open phone access for the current project.")
        m.check(not self.window, "A phone pairing window is already open.")
        m.check(
            m.limits.permits(
                len(self.active) + len(self.approved) + 1,
                m.limits.current(m.S)["phones"],
            ),
            "Disconnect a phone first.",
        )
        self.window = m.uid()
        self.deadline = time.monotonic() + PAIR_SECONDS
        self.end = m.now() + PAIR_SECONDS
        self.tries = 0

    def approve(self, data):
        code = data.get("code")
        m.check(
            isinstance(code, str) and re.fullmatch(r"[0-9]{8}", code),
            "Enter the 8 digits shown on your phone.",
        )
        match = next(
            (
                key
                for key, v in self.pending.items()
                if hmac.compare_digest(v["code"], code)
            ),
            None,
        )
        if not match:
            self.tries += 1
            if self.tries >= 5:
                self.end_window()
            raise ValueError("Pairing code did not match. Check your phone.")
        pending = self.pending[match]
        m.check(
            m.limits.permits(
                len(self.active) + len(self.approved) + 1,
                m.limits.current(m.S)["phones"],
            ),
            "Disconnect a phone first.",
        )
        session = tasks.authorize(data)
        seconds = session["hours"] * 3600
        session.update(
            name=pending["name"],
            peer=pending["peer"],
            last=m.now(),
            expires=m.now() + seconds if seconds else None,
            deadline=time.monotonic() + seconds if seconds else None,
            claim_by=time.monotonic() + 90,
        )
        self.end_window()
        self.approved[match] = session
        m.event("Phone approved · " + session["ref"])
        m.save()

    def operator(self, data):
        with m.LOCK:
            self.expire()
            op = data["op"]
            if op == "mobile_begin":
                self.begin()
            elif op in ("mobile_approve", "mobile_cancel"):
                m.check(
                    self.window and data.get("window") == self.window,
                    "Pairing expired. Start again.",
                )
                if op == "mobile_approve":
                    self.approve(data)
                else:
                    self.end_window()
            elif op == "mobile_revoke":
                for store in (self.approved, self.active):
                    for key, session in list(store.items()):
                        if session["ref"] == data.get("ref"):
                            del store[key]
                            m.event("Phone revoked · " + session["ref"])
                            m.save()
            return dict(
                window=self.window,
                remaining=max(
                    0,
                    min(
                        self.end - m.now(), int(self.deadline - time.monotonic() + 0.99)
                    ),
                ),
                pending=len(self.pending),
                sessions=[
                    {
                        k: item[k]
                        for k in (
                            "ref",
                            "name",
                            "peer",
                            "expires",
                            "last",
                            "models",
                            "manage",
                            "files",
                            "workers",
                        )
                    }
                    for item in (*self.active.values(), *self.approved.values())
                ],
            )

    def pair(self, data, binding, peer):
        tasks.only(data, "name")
        tasks.require(self.window, "closed")
        tasks.require(
            len(self.pending) < 12
            and sum(v["peer"] == peer for v in self.pending.values()) < 3,
            "busy",
        )
        name = data.get("name", "")
        tasks.require(
            isinstance(name, str)
            and name.isprintable()
            and 1 <= len(name.strip()) <= 40,
            "name",
        )
        used = {v["code"] for v in self.pending.values()}
        code = f"{secrets.randbelow(10**8):08d}"
        while code in used:
            code = f"{secrets.randbelow(10**8):08d}"
        token = secrets.token_urlsafe(32)
        key = session_key(token, binding)
        self.pending[key] = dict(name=name.strip(), code=code, peer=peer)
        return dict(paired=False, code=code, remaining=self.end - m.now()), (
            token,
            PAIR_SECONDS + 90,
        )

    def verify(self, key):
        self.expire()
        tasks.require(key in self.active, "unpaired")
        self.active[key]["last"] = m.now()
        return self.active[key]

    def request(self, data, token, binding, peer):
        """Return data and an optional rotated (cookie, lifetime) pair."""
        with m.LOCK:
            self.expire()
            op = data["op"]
            if not token and op == "board":
                return {"paired": False}, None
            if op == "pair":
                if token:
                    key = session_key(token, binding)
                    tasks.require(
                        key not in self.active and key not in self.approved, "connected"
                    )
                    if key in self.pending:
                        tasks.require(self.pending[key]["peer"] == peer, "unpaired")
                        return dict(
                            paired=False,
                            code=self.pending[key]["code"],
                            remaining=self.end - m.now(),
                        ), None
                return self.pair(data, binding, peer)
            key = session_key(token, binding)
            if op == "leave":
                for store in (self.active, self.approved, self.pending):
                    store.pop(key, None)
                return {"ok": True}, ("", 0)
            if op == "board" and key in self.pending:
                tasks.require(self.pending[key]["peer"] == peer, "unpaired")
                return dict(
                    paired=False,
                    code=self.pending[key]["code"],
                    remaining=self.end - m.now(),
                ), None
            if op == "board" and key in self.approved:
                phone = self.approved[key]
                tasks.require(phone["peer"] == peer, "unpaired")
                result = tasks.board(phone, data)
                rotated = secrets.token_urlsafe(32)
                self.active[session_key(rotated, binding)] = self.approved.pop(key)
                return result, (
                    rotated,
                    max(1, phone["expires"] - m.now())
                    if phone["expires"] is not None
                    else None,
                )
        return tasks.handle(lambda: self.verify(key), data), None
