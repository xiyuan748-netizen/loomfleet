"""One revocable Android device. Only the loopback operator can enroll it.

The owner-only file contains the pinned TLS key pair and frozen scope. The
database holds a matching digest, never a credential. Both are required.
All mutations happen under mesh.LOCK together with project changes.
"""

import base64
import contextlib
import hmac
import json
import os
import re
import stat
import tempfile

from . import mesh as m
from . import mobile_relay

FILE = "phone-trust.json"
FIELDS = (
    "ref",
    "workers",
    "files",
    "models",
    "engines",
    "manage",
    "autonomous",
    "hours",
    "input_limits",
    "name",
    "peer",
    "last",
    "expires",
    "trusted",
)


def active(ref):
    marker = m.S.get("trusted_phone") or {}
    return bool(ref) and marker.get("ref") == ref


def forget(ref=None):
    marker = m.S.get("trusted_phone") or {}
    if not marker or (ref is not None and marker.get("ref") != ref):
        return False
    m.S.pop("trusted_phone", None)
    # A stale file alone can never restore a revoked permission.
    with contextlib.suppress(OSError):
        (m.ROOT / FILE).unlink()
    m.event("Phone trust removed · " + marker["ref"])
    m.save()
    return True


def provider(config):
    return {
        "url": config[0],
        "public": mobile_relay.encode(config[1].public_key().public_bytes_raw()),
    }


def enroll(scope, pairing, device):
    """Called on the approved phone's first board claim. No browser pairing."""
    config = mobile_relay.load()
    m.check(
        config
        and pairing
        and pairing["provider"] == provider(config)
        and not m.S.get("trusted_phone")
        and scope.get("trusted") is True,
        "Cannot save this phone. Reopen phone control.",
    )
    grant = mobile_relay.delegate(config, pairing["room"], device)
    data = dict(
        # Version one never granted authority to apply changes.
        v=2 if scope["autonomous"] else 1,
        root=m.S["project"],
        scope={k: scope[k] for k in FIELDS},
        **pairing,
    )
    blob = m.dump(data).encode("utf-8")
    m.check(len(blob) <= 8 * 1024 * 1024, "Phone profile is too large.")
    fd, name = tempfile.mkstemp(dir=m.ROOT, prefix=".phone-trust-")
    try:
        with os.fdopen(fd, "wb") as output:
            output.write(blob)
            output.flush()
            os.fsync(output.fileno())
        os.replace(name, m.ROOT / FILE)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(name)
    m.S["trusted_phone"] = {"ref": scope["ref"], "checksum": m.sha(blob)}
    m.event("Trusted phone · " + scope["ref"])
    try:
        m.save()
    except Exception:
        m.S.pop("trusted_phone", None)
        with contextlib.suppress(OSError):
            (m.ROOT / FILE).unlink()
        raise
    return grant


def restore():
    """Fail closed on unexpected files, changed relay, grant or project."""
    with m.LOCK:
        marker = m.S.get("trusted_phone")
        if not marker:
            return None
        try:
            path = m.ROOT / FILE
            if not stat.S_ISREG(path.lstat().st_mode):
                return None
            with os.fdopen(
                os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)), "rb"
            ) as f:
                meta = os.fstat(f.fileno())
                if (
                    not stat.S_ISREG(meta.st_mode)
                    or meta.st_size > 8 * 1024 * 1024
                    or meta.st_nlink != 1
                    or (
                        os.name == "posix"
                        and (meta.st_uid != os.getuid() or meta.st_mode & 0o077)
                    )
                ):
                    return None
                blob = f.read(8 * 1024 * 1024 + 1)
            if not hmac.compare_digest(marker["checksum"], m.sha(blob)):
                return None
            data = json.loads(blob)
            scope = data["scope"]
            config = mobile_relay.load()
            if data["root"] != m.S["project"]:
                forget(marker["ref"])
                return None
            if (
                not config
                or data["provider"] != provider(config)
                or type(data["v"]) is not int
                or data["v"] not in (1, 2)
                or scope["autonomous"] is not (data["v"] == 2)
                or (scope["autonomous"] and scope["models"] is not True)
                or set(scope) != set(FIELDS)
                or scope["trusted"] is not True
                or not active(scope["ref"])
                or scope["expires"] is not None
                or scope["hours"] != 0
                or not re.fullmatch("[a-f0-9]{32}", data["room"])
                or len(base64.urlsafe_b64decode(data["identity"]["seed"] + "=")) != 32
            ):
                return None
            return data
        except (KeyError, OSError, TypeError, ValueError, RecursionError):
            return None
