"""Build a data-channel-only peer for the target and collect its licenses."""

import os
import shutil
import subprocess
from pathlib import Path

DIRECT = Path(__file__).resolve().parents[1] / "direct"


def build_peer(system, arch, destination, notices):
    system = {"macos": "darwin"}.get(system, system)
    arch = {"x64": "amd64", "x86_64": "amd64"}.get(arch, arch)
    env = dict(os.environ, CGO_ENABLED="0", GOOS=system, GOARCH=arch)

    def go(*args):
        return subprocess.check_output(
            ["go", *args], env=env, cwd=DIRECT, text=True
        ).strip()

    name = "loomfleet-peer.exe" if system == "windows" else "loomfleet-peer"
    output = destination / name
    go(
        "build",
        "-mod=readonly",
        "-trimpath",
        "-buildvcs=false",
        "-ldflags",
        "-s -w",
        "-o",
        str(output),
        ".",
    )
    output.chmod(0o755)
    notices.mkdir(parents=True, exist_ok=True)
    root = Path(go("env", "GOROOT"))
    for filename in ("LICENSE", "PATENTS"):
        shutil.copyfile(root / filename, notices / ("go-" + filename + ".txt"))
    rows = go(
        "list",
        "-mod=readonly",
        "-deps",
        "-f",
        "{{with .Module}}{{if not .Main}}{{.Path}}|{{.Version}}|{{.Dir}}{{end}}{{end}}",
        ".",
    )
    for row in sorted(set(rows.splitlines())):
        module, version, folder = row.split("|")
        label = module.replace("/", "-") + "-" + version
        source = Path(folder)
        if not (source / "LICENSE").is_file():
            raise ValueError(f"Missing license for {module}")
        for name in ("LICENSE", "NOTICE", "PATENTS", "COPYING"):
            f = source / name
            if f.is_file():
                shutil.copyfile(f, notices / (label + "-" + name + ".txt"))
    return output
