"""Shared project boundary for the picker, model inputs, clones and MCP.

Ignore patterns only narrow the built-in rules. An unreadable policy fails
closed instead of silently broadening a selection.
"""

import fnmatch
import re
import stat
import unicodedata
from functools import lru_cache
from pathlib import Path

DENIED = frozenset(
    {
        "node_modules",
        "library",
        "target",
        "build",
        "dist",
        "vendor",
        "temp",
        "obj",
        "__pycache__",
        "venv",
        "env",
        "__macosx",
        "local settings",
        "appdata",
    }
)
SENSITIVE = re.compile(
    r"secret|credential|password|token|private[._ -]?key|\.env\b|id_rsa|id_ed25519|keychain|auth\.json|config\.local|\.pem\b|"
    r"\.invites?(?:[ _-]?\([0-9]+\)| [0-9]+)?\.(?:json|zip)|"
    r"(?:^|/)(?:invite|node|worker|hub|tools|service[-_]account|client[-_]secret)\.json(?:$|\.)|"
    r"(?:^|/)(?:ssh_config|known_hosts|authorized_keys)(?:$|\.)",
    re.IGNORECASE,
)
DEVICE = re.compile(
    r"^(con|nul|prn|aux|com[0-9¹²³]|lpt[0-9¹²³]) *(?:[.]|$)", re.IGNORECASE
)
PRIVATE_FORMAT = {
    ".pfx",
    ".key",
    ".pem",
    ".p12",
    ".kdbx",
    ".der",
    ".jks",
    ".db",
    ".sqlite",
    ".sqlite3",
    ".sealed",
    ".p8",
    ".ppk",
    ".ovpn",
    ".keystore",
    ".gpg",
    ".asc",
    ".mobileprovision",
}
FORBIDDEN = re.compile(
    r'[<>:"\\|?*\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069\ud800-\udfff]'
)


def normalize(name):
    return unicodedata.normalize("NFC", name).casefold()


def portable(name):
    if not isinstance(name, str) or not 0 < len(name) < 235 or FORBIDDEN.search(name):
        return False
    if SENSITIVE.search(name) or Path(name).suffix.lower() in PRIVATE_FORMAT:
        return False
    return all(
        part
        and not part.startswith(".")
        and part == part.strip()
        and not part.endswith(".")
        and len(part.encode("utf-8")) <= 255
        and not DEVICE.match(part)
        and normalize(part) not in DENIED
        for part in name.split("/")
    )


def linked(path):
    try:
        info = path.lstat()
        return stat.S_ISLNK(info.st_mode) or bool(
            getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        )
    except FileNotFoundError:
        return False


def project_root(root):
    root = Path(root)
    if not root.is_dir() or linked(root) or root.resolve() != root:
        raise ValueError("Project is unavailable or has moved.")
    return root


@lru_cache(maxsize=24)
def _parse(path, signature):
    if signature[1] > 65536:
        raise ValueError("Keep .loomignore smaller than 64 KiB.")
    patterns = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        rule = normalize(line.strip())
        if not rule or rule.startswith("#"):
            continue
        if (
            rule.startswith("!")
            or "\\" in rule
            or ".." in rule.split("/")
            or rule in ("/", "./")
        ):
            raise ValueError(
                "Invalid .loomignore rule. Use forward slashes and exclusions only."
            )
        anchored = rule.startswith("/")
        rule = rule.strip("/")
        if rule.startswith("**/"):
            rule = rule[3:]
        patterns.append((anchored or "/" in rule, rule))
    if len(patterns) > 512:
        raise ValueError("Use at most 512 .loomignore rules.")
    return tuple(patterns)


def rules(root):
    path = Path(root) / ".loomignore"
    try:
        info = path.lstat()
    except FileNotFoundError:
        return ()
    if linked(path) or not stat.S_ISREG(info.st_mode):
        raise ValueError(".loomignore must be a regular file.")
    return _parse(path, (info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns))


def excluded(relative, patterns):
    if not patterns:
        return False
    parts = normalize(relative).split("/")
    prefixes = ["/".join(parts[: i + 1]) for i in range(len(parts))]
    for anchored, rule in patterns:
        if any(fnmatch.fnmatchcase(p, rule) for p in (prefixes if anchored else parts)):
            return True
    return False


def enforce(root, relative):
    if not portable(relative):
        raise ValueError("Unsupported or private file path.")
    if excluded(relative, rules(root)):
        raise ValueError("Excluded by .loomignore.")
