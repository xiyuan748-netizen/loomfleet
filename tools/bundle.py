"""Build portable Windows and Linux archives from a locked, hash-checked wheel set.

Run with Python 3.12+ and uv on a Unix build host. Nothing here executes a
target interpreter or consumes state from a running hub or a worker.
"""

import argparse
import gzip
import hashlib
import os
import shutil
import stat
import subprocess
import tarfile
import tempfile
import tomllib
import zipfile
from pathlib import Path

from peer import build_peer

ROOT = Path(__file__).resolve().parents[1]
SOURCES = tomllib.loads((ROOT / "tools/runtimes.toml").read_text())
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
IGNORE = shutil.ignore_patterns(
    "bin", ".lock", ".*", "*.pyc", "__pycache__", "direct_url.json"
)
QUICKSTART = """Loomfleet   https://github.com/xiyuan748-netizen/loomfleet

Unpack the whole folder onto a local disk before running it.
Windows   Double-click Start.cmd
Linux     Run ./Start.sh in a terminal

The launcher opens in your default browser. A terminal menu is also available.
Try three local workers with temporary sample files. No account required.
Start a hub. Use the console to download one invitation for each computer.
Join on another computer using an invitation from a hub you trust.
Open the launcher again to resume. Model access stays off until enabled.

Keep the app running on each computer. Never post an invitation publicly.
Keep the app, project, and private profile in separate directories.
For the full CLI run loomfleet.cmd --help or ./loomfleet --help.

请完整解压到本机磁盘。Windows 双击 Start.cmd，Linux 在终端运行 ./Start.sh。
图形界面在本机浏览器中打开。也可以使用终端菜单。
可先体验三个本机节点，无需模型账号。启动总控后，按电脑分别下载邀请。
在其他电脑上导入可信总控的邀请。下次打开自动恢复接单。
各台电脑均需保持程序运行。请私下传递邀请，不要上传到公开网站。
项目目录、程序目录和个人配置目录应各自独立。模型权限默认关闭。
"""


def verified(path, spec):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.is_file():
        staging = path.with_suffix(".part")
        subprocess.run(
            [
                "curl",
                "--fail",
                "--silent",
                "--show-error",
                "--location",
                "--proto",
                "=https",
                "--retry",
                "3",
                "--max-time",
                "300",
                spec["url"],
                "-o",
                staging,
            ],
            check=True,
        )
        staging.replace(path)
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != spec["sha256"]:
            raise ValueError(
                f"Checksum mismatch for {path.name}. Remove the cached copy."
            )
    return path


def runtime_notices(cache, folder):
    archive = verified(cache / "notices.tar.gz", SOURCES["notices"])
    folder.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive) as tf:
        for member in tf:
            p = Path(member.name)
            if (
                not member.isfile()
                or len(p.parts) != 2
                or not p.name.startswith("LICENSE")
            ):
                continue
            (folder / p.name).write_bytes(tf.extractfile(member).read())
    if not (folder / "LICENSE.cpython.txt").is_file():
        raise ValueError("Missing Python notices.")


def executable(path, content):
    path.write_text(content, encoding="utf-8", newline="\n")
    path.chmod(0o755)


def setup_linux(archive, folder, cache):
    # Skip terminfo before extraction. Its case-only aliases form cycles on
    # case-insensitive build volumes. Leave pip and build tools out as well.
    def selected(member):
        name = member.name
        if name in ("python/bin/python", "python/bin/python3", "python/bin/python3.14"):
            return True
        if not name.startswith("python/lib/"):
            return False
        return not name.startswith(
            tuple(
                "python/lib/python3.14/" + key
                for key in ("site-packages/", "ensurepip/", "idlelib/", "venv/")
            )
        )

    with tarfile.open(archive) as tf:
        tf.extractall(folder, members=(p for p in tf if selected(p)), filter="data")
    runtime = folder / "python"
    lib = runtime / "lib/python3.14"
    for path in runtime.rglob("__pycache__"):
        shutil.rmtree(path)
    runtime_notices(cache, folder / "THIRD_PARTY/python")
    for name, args in (("loomfleet", '"$@"'), ("Start.sh", "open")):
        executable(
            folder / name,
            '#!/bin/sh\nset -eu\nbase=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)\n'
            f'exec "$base/python/bin/python3" -I -B -m loomfleet {args}\n',
        )
    return lib / "site-packages"


def setup_windows(archive, folder):
    runtime = folder / "runtime"
    with zipfile.ZipFile(archive) as zf:
        zf.extractall(runtime)
    (runtime / "python314._pth").write_bytes(
        b"python314.zip\r\n.\r\nLib/site-packages\r\nimport site\r\n"
    )
    for name, args in (("loomfleet.cmd", "%*"), ("Start.cmd", "open")):
        (folder / name).write_bytes(
            (
                "@echo off\r\nsetlocal DisableDelayedExpansion\r\n"
                f'"%~dp0runtime\\python.exe" -I -B -X utf8 -m loomfleet {args}\r\n'
                + ("if errorlevel 1 pause\r\n" if args == "open" else "")
                + "exit /b %errorlevel%\r\n"
            ).encode("ascii")
        )
    return runtime / "Lib/site-packages"


def safe_paths(folder):
    for p in sorted(folder.rglob("*")):
        if p.is_symlink() and (
            not p.resolve(strict=True).is_relative_to(folder)
            or Path(os.readlink(p)).is_absolute()
        ):
            raise ValueError(f"Unexpected link {p.relative_to(folder)}")
        if p.is_file() and p.stat().st_nlink > 1:
            # No outer hard links should enter a release tarball.
            raise ValueError(f"Hard link {p.relative_to(folder)}")
        yield p


def write_archive(folder, out, windows):
    # Normalize ownership and timestamps. Keep the archive root short on Windows.
    if windows:
        with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for p in safe_paths(folder):
                if p.is_symlink():
                    raise ValueError("Links are not supported in Windows archives")
                if p.is_file():
                    header = zipfile.ZipInfo(p.relative_to(folder.parent).as_posix())
                    header.create_system = 3
                    header.external_attr = (stat.S_IFREG | 0o644) << 16
                    zf.writestr(
                        header, p.read_bytes(), compress_type=zipfile.ZIP_DEFLATED
                    )
    else:
        with gzip.GzipFile(
            filename="", fileobj=out, mode="wb", mtime=0, compresslevel=6
        ) as gz:
            with tarfile.open(fileobj=gz, mode="w|") as tf:
                for p in [folder, *safe_paths(folder)]:
                    name = p.relative_to(folder.parent).as_posix()
                    member = tf.gettarinfo(str(p), arcname=name)
                    member.uid = member.gid = member.mtime = 0
                    member.uname = member.gname = ""
                    member.mode = 0o755 if p.is_dir() or member.mode & 0o111 else 0o644
                    if member.isfile():
                        with p.open("rb") as src:
                            tf.addfile(member, src)
                    else:
                        tf.addfile(member)


def build(key, cache, dest, requirements):
    spec = SOURCES["builds"][key]
    windows = key.startswith("windows-")
    suffix = ".zip" if windows else ".tar.gz"
    archive = verified(cache / "runtimes" / (key + suffix), spec)
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / f"loomfleet-{VERSION}-{key}{suffix}"
    with tempfile.TemporaryDirectory(dir=dest) as temp:
        root = Path(temp)
        folder = root / "Loomfleet"
        deps = root / "deps"
        subprocess.run(
            [
                "uv",
                "pip",
                "install",
                "--target",
                deps,
                "--link-mode",
                "copy",
                "--only-binary",
                ":all:",
                "--python-version",
                "3.14",
                "--python-platform",
                spec["platform"],
                "--require-hashes",
                "--quiet",
                "-r",
                requirements,
            ],
            check=True,
            cwd=ROOT,
        )
        folder.mkdir()
        packages = (
            setup_windows(archive, folder)
            if windows
            else setup_linux(archive, folder, cache)
        )
        shutil.copytree(deps, packages, ignore=IGNORE, dirs_exist_ok=True)
        app = packages / "loomfleet"
        app.mkdir()
        system, cpu, *_ = key.split("-")
        build_peer(system, cpu, app, folder / "THIRD_PARTY/direct")
        for p in sorted((ROOT / "loomfleet").glob("*.py")):
            shutil.copyfile(p, app / p.name)
        for p in sorted((ROOT / "loomfleet/static").glob("*")):
            if p.suffix in (".html", ".svg", ".js", ".css"):
                (app / "static").mkdir(exist_ok=True)
                shutil.copyfile(p, app / "static" / p.name)
        shutil.copyfile(ROOT / "LICENSE", folder / "LICENSE.txt")
        (folder / "README.txt").write_text(QUICKSTART, encoding="utf-8-sig")
        with (root / "output").open("wb") as f:
            write_archive(folder, f, windows)
        (root / "output").replace(target)
    print(f"Built {target.name} ({target.stat().st_size:,} bytes)", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=ROOT / "build/cache")
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    parser.add_argument("--target", action="append", choices=sorted(SOURCES["builds"]))
    args = parser.parse_args()
    cache = args.cache.resolve()
    cache.mkdir(exist_ok=True, parents=True)
    requirements = cache / "requirements.txt"
    subprocess.run(
        [
            "uv",
            "export",
            "--locked",
            "--no-dev",
            "--no-emit-project",
            "--quiet",
            "--output-file",
            requirements,
        ],
        check=True,
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
    )
    for key in args.target or SOURCES["builds"]:
        build(key, cache, args.out.resolve(), requirements)


if __name__ == "__main__":
    main()
