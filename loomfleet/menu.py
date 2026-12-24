"""Bilingual, terminal-friendly menu for offline and source distributions."""

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

from . import engine


def choose_invitation():
    path = input("Drop the invitation here / 请拖入邀请文件  ").strip()
    if os.name == "posix" and not Path(path).is_file():
        parts = shlex.split(path)
        if len(parts) == 1:
            path = parts[0]
    return str(Path(path.strip('"')).expanduser().resolve(strict=True))


def run():
    cmd = engine.command()
    details = subprocess.check_output(cmd + ["identity"], timeout=30)
    role = json.loads(details)["role"]
    choice = "3" if role == "worker" else "2" if role == "pending" else "1"
    while True:
        print(
            """
  Loomfleet

  1   Start or open the hub      启动或打开总控
  2   Join with an invitation    用邀请文件加入
  3   Resume this worker         恢复接单
  4   Run an isolated demo       三节点演示
  5   Check system health        本机诊断
  6   Manage AI adapters         模型权限
  0   Quit                       退出
""",
            flush=True,
        )
        try:
            picked = input(f"Choose / 选择 [{choice}] ").strip() or choice
            if picked == "0":
                return 0
            if picked == "1":
                online = (
                    subprocess.run(
                        cmd + ["health"], capture_output=True, timeout=15
                    ).returncode
                    == 0
                )
                args = ["panel" if online else "hub"]
            elif picked == "2":
                path = Path(choose_invitation())
                with path.open("rb") as source:
                    content = source.read(65536)
                if len(content) >= 65536:
                    raise ValueError("Choose a small invitation JSON file.")
                check = subprocess.run(
                    cmd + ["inspect-invite", "-"],
                    input=content,
                    stdout=subprocess.PIPE,
                    timeout=30,
                )
                if check.returncode:
                    continue
                info = json.loads(check.stdout)
                print("Hub / 总控", " · ".join(info["hosts"]), "· TLS", info["port"])
                print(
                    "Compare this code with the hub / 请通过另一个可信渠道与总控核对识别码",
                    info["code"],
                )
                if info["signal"]:
                    print("Signaling / 信令", info["signal"])
                if input("Trust and join? / 信任并加入？ [y/N] ").lower() not in (
                    "y",
                    "yes",
                ):
                    continue
                args = ["join", "-"]
            elif picked == "3":
                args = ["worker"]
            elif picked == "4":
                args = ["demo"]
            elif picked == "5":
                args = ["doctor"]
            elif picked == "6":
                current = json.loads(
                    subprocess.check_output(cmd + ["agents"], timeout=30)
                )
                print("Detected / 检测到", ", ".join(current["detected"]) or "—")
                print("Enabled / 已开启", ", ".join(current["active"]) or "—")
                print(
                    "Enabled adapters may forward project data to providers and incur charges."
                )
                print("使用模型可能向服务商发送所选数据并产生费用。")
                names = input(
                    "Enable names separated by spaces, 0 to disable, Enter to keep / 输入名称，空格分隔，0 关闭，回车保留  "
                ).split()
                if not names:
                    continue
                args = (
                    ["agents", "--disable-all"]
                    if names == ["0"]
                    else ["agents", "--allow", *names]
                )
                if "ollama" in names:
                    model = input("Installed Ollama model / 已安装的模型  ").strip()
                    if model:
                        args.extend(["--model", model])
            else:
                continue
            if args[0] in ("worker", "join", "hub"):
                print(
                    "Keep this window open. Press Ctrl+C to stop. / 请保持此窗口打开，按 Ctrl+C 可停止。",
                    flush=True,
                )
            subprocess.run(
                [*cmd, *args],
                check=False,
                input=content if args == ["join", "-"] else None,
            )
        except (EOFError, KeyboardInterrupt):
            return 0
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            print(f"Loomfleet · {error}", file=sys.stderr)
