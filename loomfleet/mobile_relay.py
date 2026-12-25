"""Provisioning and short-lived role credentials for the optional phone relay."""

import base64
import json
import os
import re
import stat
import time

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from . import mesh as m

LABEL = "Android · Cloudflare · TLS 1.3"
ENDPOINT = re.compile(
    r"wss://loomfleet(?:-[a-z0-9][a-z0-9-]{0,51}[a-z0-9]\."
    r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.workers\.dev"
    r"|\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.[a-z]{2,63})/v1"
)


def encode(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def provision(path, url):
    """Create an owner-only configuration once. Return only its public key."""
    m.check(ENDPOINT.fullmatch(url), "Use a dedicated Loomfleet Worker.")
    key = Ed25519PrivateKey.generate()
    with os.fdopen(
        os.open(path, os.O_EXCL | os.O_CREAT | os.O_WRONLY, 0o600), "w"
    ) as out:
        json.dump({"url": url, "seed": encode(key.private_bytes_raw())}, out)
    return encode(key.public_key().public_bytes_raw())


def load(root=None):
    path = (root or m.ROOT) / "phone-relay.json"
    try:
        meta = path.lstat()
        if not stat.S_ISREG(meta.st_mode) or meta.st_size > 1024:
            return None
        if os.name == "posix" and (meta.st_uid != os.getuid() or meta.st_mode & 0o077):
            return None
        data = json.loads(path.read_bytes())
        url, seed = data["url"], data["seed"]
        if not ENDPOINT.fullmatch(url) or not re.fullmatch(
            r"[\w-]{43}", seed, re.ASCII
        ):
            return None
        return url, Ed25519PrivateKey.from_private_bytes(
            base64.urlsafe_b64decode(seed + "=")
        )
    except (ValueError, TypeError, KeyError, OSError, RecursionError):
        return None


def ticket(config, room, role):
    url, key = config
    m.check(
        role in ("hub", "phone") and re.fullmatch("[0-9a-f]{32}", room),
        "Invalid relay role.",
    )
    text = f"lf1.{room}.{role}.{int(time.time()) + 600}"
    return dict(url=url, ticket=text + "." + encode(key.sign(text.encode("ascii"))))


def delegate(config, room, device):
    """Grant a routing key the phone role only. Never export the owner key."""
    m.check(
        isinstance(device, str)
        and re.fullmatch(r"[A-Za-z0-9_-]{43}", device)
        and encode(base64.urlsafe_b64decode(device + "=")) == device
        and re.fullmatch(r"[0-9a-f]{32}", room),
        "Invalid phone routing key.",
    )
    text = f"lf2.{room}.phone.{device}"
    return text + "." + encode(config[1].sign(text.encode("ascii")))
