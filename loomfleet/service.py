"""An explicit, per-user login task for a paired worker."""

import json
import os
import plistlib
import subprocess
import sys
from pathlib import Path

from . import mesh as m
from . import node


def configure(enable):
    base = node.folder()
    m.check((base / "node.json").exists(), "Pair this node first")
    label = "org.loomfleet.worker"
    command = (
        [sys.executable]
        + ([] if getattr(sys, "frozen", False) else ["-m", "loomfleet"])
        + ["worker"]
    )
    env = dict(LOOM_HOME=str(m.ROOT), LOOM_NODE=str(base), PATH=os.environ["PATH"])
    if sys.platform == "darwin":
        p = Path.home() / "Library/LaunchAgents" / (label + ".plist")
        domain = "gui/" + str(os.getuid())
        if p.exists():
            subprocess.run(
                ["launchctl", "bootout", domain + "/" + label], capture_output=True
            )
            p.unlink()
        if enable:
            m.atomic(
                p,
                plistlib.dumps(
                    dict(
                        Label=label,
                        ProgramArguments=command,
                        RunAtLoad=True,
                        KeepAlive=True,
                        EnvironmentVariables=env,
                        StandardErrorPath=str(base / "worker.log"),
                    )
                ),
            )
            subprocess.run(["launchctl", "bootstrap", domain, p], check=True)
    elif sys.platform == "win32":
        p = (
            Path(os.environ["APPDATA"])
            / "Microsoft/Windows/Start Menu/Programs/Startup/Loomfleet.cmd"
        )
        if enable:
            m.check(
                all(
                    not any(ch in v for ch in '%!"\r\n')
                    for v in [*env.values(), *command]
                ),
                "unsupported startup path",
            )
            m.atomic(
                p,
                "@echo off\r\n"
                + "".join(f'set "{k}={v}"\r\n' for k, v in env.items())
                + subprocess.list2cmdline(command)
                + "\r\n",
            )
        else:
            p.unlink(missing_ok=True)
    else:
        p = Path.home() / ".config/systemd/user/loomfleet.service"
        if enable:
            quote = lambda v: json.dumps(v).replace("%", "%%")
            m.atomic(
                p,
                "[Unit]\nDescription=Loomfleet worker\n[Service]\n"
                + "".join(f"Environment={quote(k + '=' + v)}\n" for k, v in env.items())
                + "ExecStart="
                + " ".join(quote(x) for x in command)
                + "\nRestart=on-failure\n[Install]\nWantedBy=default.target\n",
            )
        subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
        subprocess.run(
            ["systemctl", "--user", "enable" if enable else "disable", "--now", p.name],
            check=True,
        )
        if not enable:
            p.unlink(missing_ok=True)
