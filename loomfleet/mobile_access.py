"""One-use pairing by entering a phone's code on the local desktop."""

import hmac
import re
import secrets
import time
import weakref

from . import mesh as m
from . import mobile_tasks as tasks
from . import mobile_trust

PAIR_SECONDS = 180

# Temporary approvals live only for the lifetime of a claimed session. All
# lookups, rotations and revocations are serialized by the scheduler lock.
_temporary = weakref.WeakSet()


def allows_delivery(ref):
    """Recheck desktop consent at dispatch, claim, review and commit."""
    if mobile_trust.active(ref):
        record = mobile_trust.restore()
        return bool(record and record["scope"]["autonomous"] is True)
    for access in list(_temporary):
        access.expire()
        if any(
            s["ref"] == ref and s.get("autonomous") is True and s["models"]
            for s in access.active.values()
        ):
            return True
    return False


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
        self.enrollment = None
        self.trusted_ref = ""

    def resume(self, record, token, binding):
        """Prepare a session accessible only through the pinned relay process."""
        with m.LOCK:
            phone = record["scope"]
            m.check(
                not self.window
                and not self.active
                and not self.approved
                and record["root"] == self.root == m.S["project"]
                and self.epoch is m.PROJECT_EPOCH
                and mobile_trust.active(phone["ref"]),
                "Phone trust ended.",
            )
            self.trusted_ref = phone["ref"]
            self.active[session_key(token, binding)] = dict(
                phone, deadline=None, receipts={}
            )

    def expire(self):
        if self.epoch is not m.PROJECT_EPOCH or self.root != m.S["project"]:
            self.close()
            return
        if self.trusted_ref and not mobile_trust.active(self.trusted_ref):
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
            self.enrollment = None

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
        trust = data.get("trusted", False)
        m.check(
            type(trust) is bool
            and (not trust or (self.enrollment and pending.get("device"))),
            "Trust requires a compatible Android encrypted connection.",
        )
        session = tasks.authorize(data, trusted=trust)
        session["trusted"] = trust
        if trust:
            session["device"] = pending["device"]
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
                            if session.get("trusted"):
                                mobile_trust.forget(session["ref"])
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
                can_trust=bool(
                    self.enrollment
                    and any(p.get("device") for p in self.pending.values())
                ),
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
                            "autonomous",
                            "manage",
                            "files",
                            "workers",
                            "trusted",
                        )
                    }
                    for item in (*self.active.values(), *self.approved.values())
                ],
            )

    def pair(self, data, binding, peer):
        tasks.only(data, "name", *(("device",) if self.enrollment else ()))
        device = data.get("device", "")
        tasks.require(
            isinstance(device, str)
            and (not device or re.fullmatch("[A-Za-z0-9_-]{43}", device)),
            "invalid",
        )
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
        self.pending[key] = {
            "name": name.strip(),
            "code": code,
            "peer": peer,
            "device": device,
        }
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
                if key in self.active and self.active[key].get("trusted"):
                    mobile_trust.forget(self.active[key]["ref"])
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
                if phone.get("trusted"):
                    result["phone_grant"] = mobile_trust.enroll(
                        phone, self.enrollment, phone["device"]
                    )
                    self.trusted_ref = phone["ref"]
                    self.enrollment = None
                    phone.pop("device", None)
                rotated = secrets.token_urlsafe(32)
                self.active[session_key(rotated, binding)] = self.approved.pop(key)
                if phone.get("autonomous") and not phone.get("trusted"):
                    _temporary.add(self)
                return result, (
                    rotated,
                    max(1, phone["expires"] - m.now())
                    if phone["expires"] is not None
                    else None,
                )
        return tasks.handle(lambda: self.verify(key), data), None
