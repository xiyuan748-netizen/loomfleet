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
    print("""
Loomfleet
  1   Start hub / 启动总控
  2   Join with an invitation / 用邀请文件加入
  3   Resume worker / 重新连接
  4   Try a private demo / 三节点演示
  5   Open running console / 打开已启动的控制台
""")
    choice = input("Select / 选择 [1] ").strip() or "1"
    if choice == "2":
        f = (
            Path(input("Invite path / 邀请文件路径 ").strip().strip('"').strip("'"))
            .expanduser()
            .resolve(strict=True)
        )
        args = ["join", str(f)]
    else:
        args = [{"1": "hub", "3": "worker", "4": "demo", "5": "panel"}[choice]]
    return subprocess.call(cmd + args)


if __name__ == "__main__":
    sys.exit(launch())
