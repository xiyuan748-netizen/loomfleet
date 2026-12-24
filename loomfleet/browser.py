"""Ephemeral browser access, separate from the on-disk operator credential."""

import hashlib
import hmac
import secrets
import time


class Sessions:
    """One instance per loopback listener. Only used by its event loop."""

    def __init__(self, admin=None):
        self.admin = admin
        self.links = {}
        self.active = {}

    @staticmethod
    def digest(token):
        return hashlib.sha256(token.encode("ascii")).digest()

    @staticmethod
    def _issue(store, lifetime, capacity=64):
        now = time.monotonic()
        for key, expires in list(store.items()):
            if expires <= now:
                del store[key]
        if len(store) >= capacity:
            del store[next(iter(store))]
        token = secrets.token_urlsafe(32)
        store[Sessions.digest(token)] = now + lifetime
        return token

    def link(self):
        return self._issue(self.links, 90)

    def exchange(self, token):
        if self.links.pop(self.digest(token), 0) <= time.monotonic():
            return None
        return self._issue(self.active, 24 * 60 * 60)

    def revoke(self, token):
        self.active.pop(self.digest(token), None)

    def valid(self, token):
        return self.active.get(self.digest(token), 0) > time.monotonic()

    def operator(self, token):
        return self.admin is not None and hmac.compare_digest(self.admin, token)


def bearer(request):
    keys = request.headers.getall("Authorization", [])
    if len(keys) == 1 and keys[0].startswith("Bearer "):
        token = keys[0][7:]
        if 1 <= len(token) <= 142 and token.isascii():
            return token
    return ""


def local_origin(request, host):
    return request.headers.getall("Host", []) == [host] and request.headers.getall(
        "Origin", []
    ) in ([], ["http://" + host])
