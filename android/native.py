"""Build a bounded phone data channel with the same pinned Pion modules as the hub."""

import os
import platform
import shutil
import subprocess
from pathlib import Path

DIRECT = Path(__file__).resolve().parent.parent / "direct"
TARGETS = {
    "arm64-v8a": ("arm64", "aarch64-linux-android"),
    "armeabi-v7a": ("arm", "armv7a-linux-androideabi"),
    "x86_64": ("amd64", "x86_64-linux-android"),
    "x86": ("386", "i686-linux-android"),
}


def build_native(ndk, tmp, abis):
    host = {"Darwin": "darwin", "Linux": "linux", "Windows": "windows"}[
        platform.system()
    ]
    tools = ndk.resolve() / "toolchains/llvm/prebuilt" / (host + "-x86_64") / "bin"
    modfile = tmp / "mobile.mod"
    modfile.write_text(
        (DIRECT / "go.mod").read_text(encoding="utf-8")
        + "\nreplace github.com/wlynxg/anet => ./handset/routed\n",
        encoding="utf-8",
    )
    shutil.copyfile(DIRECT / "go.sum", tmp / "mobile.sum")
    common = ["-mod=readonly", "-modfile=" + str(modfile)]
    modules = set()
    libs = {}
    for abi in abis:
        arch, triple = TARGETS[abi]
        cc = tools / (triple + "26-clang" + (".cmd" if host == "windows" else ""))
        if not cc.is_file():
            raise ValueError(f"Missing NDK compiler for {abi}")
        env = dict(
            os.environ,
            GOOS="android",
            GOARCH=arch,
            GOARM="7",
            CGO_ENABLED="1",
            CC=str(cc),
            GOWORK="off",
        )
        lib = tmp / abi / "libloomphone.so"
        lib.parent.mkdir(exist_ok=True)
        subprocess.run(
            [
                "go",
                "build",
                *common,
                "-trimpath",
                "-buildvcs=false",
                "-buildmode=c-shared",
                "-ldflags",
                "-s -w -extldflags=-Wl,-z,max-page-size=16384",
                "-o",
                lib,
                "./handset",
            ],
            cwd=DIRECT,
            env=env,
            check=True,
        )
        rows = subprocess.check_output(
            [
                "go",
                "list",
                *common,
                "-deps",
                "-f",
                "{{with .Module}}{{if not .Main}}{{.Path}}|{{.Version}}|{{.Dir}}{{end}}{{end}}",
                "./handset",
            ],
            cwd=DIRECT,
            env=env,
            text=True,
        )
        modules.update(rows.strip().splitlines())
        libs["lib/" + abi + "/" + lib.name] = lib
    root = Path(
        subprocess.check_output(["go", "env", "GOROOT"], cwd=DIRECT, text=True).strip()
    )
    notices = [
        "Go",
        *((root / n).read_text(encoding="utf-8") for n in ("LICENSE", "PATENTS")),
    ]
    for line in sorted(modules):
        module, version, folder = line.split("|")
        path = Path(folder)
        if path.resolve() == (DIRECT / "handset/routed").resolve():
            continue  # Our own MIT-licensed, Android-only no-enumeration adapter.
        if not (path / "LICENSE").is_file():
            raise ValueError(f"Missing license for {module}")
        notices.append(f"{module} {version}")
        for name in ("LICENSE", "NOTICE", "PATENTS", "COPYING"):
            if (path / name).is_file():
                notices.append((path / name).read_text(encoding="utf-8"))
    return libs, "\n\n".join(notices)
