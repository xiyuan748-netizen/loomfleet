"""Interactive source launcher. No global pip install and no administrator rights."""

import os
import subprocess
import sys
import venv
from pathlib import Path


def launch():
    if sys.version_info < (3, 11):
        raise SystemExit("Please install Python 3.11 or newer.")
    here = Path(__file__).resolve().parent
    binary = here / ("loomfleet.exe" if sys.platform == "win32" else "loomfleet")
    if binary.is_file():
        cmd = [str(binary)]
    else:
        root = Path(os.environ.get("LOOM_HOME", Path.home() / ".loomfleet")) / "runtime"
        python = root / (
            "Scripts/python.exe" if sys.platform == "win32" else "bin/python"
        )
        if not python.exists():
            print("Creating a user environment / 正在创建独立运行环境", flush=True)
            venv.create(root, with_pip=True)
        if (
            not (root / "installed-v1").exists()
            or (here / "pyproject.toml").stat().st_mtime
            > (root / "installed-v1").stat().st_mtime
        ):
            subprocess.run(
                [python, "-m", "pip", "install", "--upgrade", str(here)], check=True
            )
            (root / "installed-v1").touch()
        cmd = [str(python), "-m", "loomfleet"]
    return subprocess.call(cmd + ["open"])


if __name__ == "__main__":
    sys.exit(launch())
