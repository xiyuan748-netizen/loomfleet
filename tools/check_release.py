"""Compare our own release artifacts with this checkout and print SHA-256 sums.

Use on the maintainer's staging directory only. This reads trusted build output
without installing the code. Diagnostics never print the bytes of a match.
"""

import argparse
import hashlib
import posixpath
import stat
import tarfile
import tempfile
import tomllib
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
TARGETS = tomllib.loads((ROOT / "tools/runtimes.toml").read_text())["builds"]
NAME = f"loomfleet-{VERSION}"
MAC = f"{NAME}-macos-universal.zip"
WHEEL = f"{NAME}-py3-none-any.whl"
SOURCE = f"{NAME}-source.zip"
ANDROID = f"{NAME}-android.apk"
PRIVATE = {
    ".env",
    "mesh.db",
    "hub.key",
    "hub.pem",
    "node.json",
    "phone-trust.json",
    "phone-relay.json",
    "settings.json",
    "direct_url.json",
    "pre-v3.sqlite",
    ".DS_Store",
}


def expected():
    return {MAC, ANDROID, WHEEL, SOURCE} | {
        f"{NAME}-{key}" + (".zip" if key.startswith("windows") else ".tar.gz")
        for key in TARGETS
    }


def markers():
    paths = {
        str(ROOT.resolve()),
        str(Path.home().resolve()),
        str(Path(tempfile.gettempdir()).resolve()),
    }
    # Skip short, shared prefixes such as /tmp and /home.
    paths = {p for p in paths if len(p) > 8}
    values = {x for p in paths for x in (p, p.replace("\\", "/"))}
    return tuple(v.encode(e) for v in values for e in ("utf-8", "utf-16-le"))


def valid_name(name, target=None):
    parts = PurePosixPath(name).parts
    if (
        not parts
        or "/" == parts[0]
        or ".." in parts
        or "\\" in name
        or ":" in parts[0]
        or ".git" in parts
        or parts[-1] in PRIVATE
        or name.lower().endswith(
            (
                ".invite.json",
                ".invites.zip",
                ".sealed",
                ".jks",
                ".keystore",
                ".p12",
                ".pwd",
            )
        )
    ):
        raise ValueError(f"Unexpected release path: {name}")
    if target is not None:
        final = posixpath.normpath(posixpath.join(posixpath.dirname(name), target))
        if (
            not target
            or target.startswith("/")
            or "\\" in target
            or not final.startswith(parts[0] + "/")
        ):
            raise ValueError(f"Unexpected link: {name}")


def files(path):
    if path.name.endswith(".tar.gz"):
        with tarfile.open(path, "r|gz") as tf:
            for item in tf:
                valid_name(item.name, item.linkname if item.issym() else None)
                if item.isfile():
                    yield item.name, tf.extractfile(item).read()
                elif not (item.isdir() or item.issym()):
                    raise ValueError(f"Unexpected tar member: {item.name}")
    else:
        with zipfile.ZipFile(path) as archive:
            for item in archive.infolist():
                name = item.filename
                valid_name(name)
                if item.is_dir():
                    continue
                data = archive.read(item)
                if stat.S_ISLNK(item.external_attr >> 16):
                    valid_name(name, data.decode("utf-8"))
                else:
                    yield name, data


def check(path, source, private):
    mac = path.name == MAC
    android = path.name == ANDROID
    wheel = path.name == WHEEL
    prefix = {
        SOURCE: NAME + "/loomfleet/",
        WHEEL: "loomfleet/",
    }.get(path.name)
    if android:
        prefixes = []
    elif mac:
        prefixes = [
            f"Loomfleet.app/Contents/Resources/engine-{arch}/_internal/loomfleet/"
            for arch in ("arm64", "x86_64")
        ]
    elif prefix:
        prefixes = [prefix]
    else:
        base = "runtime/Lib" if path.suffix == ".zip" else "python/lib/python3.14"
        prefixes = [f"Loomfleet/{base}/site-packages/loomfleet/"]
    need = {
        pref + relative: content
        for pref in prefixes
        for relative, content in source.items()
        if not mac or relative.startswith("static/")
    }
    transport = set()
    if android:
        for item in ("ui.js", "phone.js", "app.css", "phone.css", "mark.svg"):
            need["assets/" + item] = source["static/" + item]
        for item in ("android.js", "native.js", "transport.js", "android.css"):
            need["assets/" + item] = (ROOT / "android/assets" / item).read_bytes()
        transport = {
            "AndroidManifest.xml",
            "classes.dex",
            "assets/android.html",
            "assets/licenses.js",
        }
    elif mac:
        transport = {
            p.partition("/_internal/")[0] + "/loomfleet-peer" for p in prefixes
        }
    elif prefix is None:
        transport = {
            prefixes[0]
            + ("loomfleet-peer.exe" if path.suffix == ".zip" else "loomfleet-peer")
        }
    elif path.name == SOURCE:
        for pattern in (
            "direct/**/*.go",
            "direct/go.*",
            "android/**/*.java",
            "android/**/*.xml",
            "android/assets/*",
            "android/*.py",
            "android/*.LICENSE",
            "tools/peer.py",
        ):
            for member in ROOT.glob(pattern):
                if member.is_file():
                    need[NAME + "/" + member.relative_to(ROOT).as_posix()] = (
                        member.read_bytes()
                    )
    seen = set()
    license_found = False
    for name, data in files(path):
        if name in seen:
            raise ValueError(f"Duplicate file in {path.name}: {name}")
        seen.add(name)
        if any(m in data for m in private) or b"-----BEGIN PRIVATE KEY-----\n" in data:
            raise ValueError(f"Inspect private metadata in {path.name}: {name}")
        if (
            name.endswith(("/LICENSE", "/LICENSE.txt"))
            and data == (ROOT / "LICENSE").read_bytes()
        ):
            license_found = True
        if name in need and need.pop(name) != data:
            raise ValueError(f"Checkout mismatch in {path.name}: {name}")
        if android and name == "assets/licenses.js":
            import json

            notices = json.loads(
                data.decode()
                .removeprefix("window.loomfleetNotices=")
                .strip()
                .removesuffix(";")
            )
            license_found = all(
                (ROOT / p).read_text(encoding="utf-8") in notices
                for p in ("LICENSE", "android/ZXING.LICENSE")
            )
        if (
            android
            and name.startswith("assets/")
            and name.rsplit("/", 1)[1]
            in (
                "common.js",
                "app.js",
                "queue.js",
                "limits.js",
                "pair-phone.js",
                "direct-phone.js",
            )
        ):
            raise ValueError("A desktop-only asset was included in the phone app")
        if wheel and name.endswith(".dist-info/METADATA"):
            if f"Version: {VERSION}\n".encode() not in data:
                raise ValueError("Wheel metadata does not match the checkout")
    if transport - seen:
        raise ValueError(
            f"Missing component in {path.name}: {sorted(transport - seen)}"
        )
    if need:
        raise ValueError(f"Missing files from {path.name}: {list(need)[:5]}")
    if not license_found:
        raise ValueError(f"Project license absent from {path.name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    subset = parser.add_mutually_exclusive_group()
    subset.add_argument("--portable-only", action="store_true")
    subset.add_argument(
        "--desktop-only",
        action="store_true",
        help="Check all desktop builds, source and wheel without an Android APK",
    )
    args = parser.parse_args()
    source = {
        p.relative_to(ROOT / "loomfleet").as_posix(): p.read_bytes()
        for pattern in ("*.py", "static/*")
        for p in (ROOT / "loomfleet").glob(pattern)
        if p.is_file() and not p.name.startswith(".")
    }
    private = markers()
    artifacts = expected()
    if args.portable_only:
        artifacts -= {WHEEL, SOURCE}
    if args.desktop_only:
        artifacts.remove(ANDROID)
    lines = []
    for filename in sorted(artifacts):
        path = args.directory / filename
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Missing regular archive: {filename}")
        with path.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        check(path, source, private)
        lines.append(f"{digest}  {filename}")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
