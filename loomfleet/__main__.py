"""Portable Loomfleet entry point."""

import argparse
import json
import os
import sys
import threading
import time
import webbrowser
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(prog="loomfleet")
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in (
        "panel",
        "status",
        "worker",
        "demo",
        "signal",
        "stop-service",
        "autostart",
    ):
        sub.add_parser(name)
    h = sub.add_parser("hub")
    h.add_argument("--project")
    h.add_argument("--host")
    h.add_argument("--headless", action="store_true")
    h.add_argument("--no-worker", action="store_true")
    sub.add_parser("invite").add_argument("file", type=Path)
    j = sub.add_parser("join")
    j.add_argument("file", type=Path)
    j.add_argument("--once", action="store_true")
    sub.add_parser("mcp").add_argument("--grant")
    sub.add_parser("drop").add_argument("grant")
    g = sub.add_parser("grant")
    g.add_argument("node")
    g.add_argument("--test")
    g.add_argument("--files", nargs="*", default=[])
    g.add_argument("--write", nargs="*", default=[])
    g.add_argument("--resources", nargs="*", default=[])
    g.add_argument("--ttl", type=int, default=3600)
    a = sub.add_parser("run")
    a.add_argument("goal")
    a.add_argument(
        "--mode",
        choices=["team", "single", "report", "probe", "recipe"],
        default="team",
    )
    a.add_argument("--files", nargs="*", default=[])
    a.add_argument("--target", default="")
    a.add_argument("--engine", default="auto")
    a.add_argument("--recipe")
    a.add_argument("--verify")
    a.add_argument("--clone", action="store_true")
    a.add_argument("--wait", action="store_true")
    for cmd in ("backup", "restore", "standby"):
        a = sub.add_parser(cmd)
        a.add_argument("archive", type=Path)
        a.add_argument("--key", type=Path, required=True)
    args = parser.parse_args()
    cmd = args.cmd
    if cmd == "demo":
        from .demo import run

        return run()
    from . import mesh as m
    from . import node

    def panel():
        webbrowser.open(f"http://127.0.0.1:{m.UI}/#" + m.conf()["admin"])

    if cmd == "hub":
        m.setup()
        m.open_db()
        if args.project:
            root = Path(args.project).resolve()
            m.check(
                root.is_dir()
                and root != Path.home()
                and root != Path(root.anchor)
                and m.ROOT not in root.parents
                and m.ROOT != root
                and root not in m.ROOT.parents,
                "use a dedicated project folder",
            )
            m.S.update(project=str(root), auto=False)
        if args.host:
            m.S["endpoint"] = args.host
        m.save()
        m.DB.close()
        if not args.headless:
            threading.Timer(1, panel).start()
        if not args.no_worker:
            os.environ["LOOM_NODE"] = str(m.ROOT / "local")
            threading.Timer(
                1, lambda: threading.Thread(target=node.loop, daemon=True).start()
            ).start()
        m.serve()
    elif cmd == "panel":
        panel()
    elif cmd == "invite":
        with args.file.open("xb") as f:
            f.write(m.call({"op": "pair"}))
        print("Share privately. Single enrollment within 24 hours.")
    elif cmd in ("join", "worker"):
        if cmd == "join":
            node.init(json.loads(args.file.read_text()))
            if args.once:
                node.enroll(node.settings())
                print("Enrolled")
                return
        if not os.getenv("LOOM_DEMO"):
            print("Node directory:", node.folder(), flush=True)
        node.loop()
    elif cmd == "mcp":
        from .mcp import serve

        serve(args.grant)
    elif cmd == "signal":
        from .rtc import signal_server

        signal_server()
    elif cmd in ("backup", "restore", "standby"):
        from .replica import operate

        operate(args)
    elif cmd in ("autostart", "stop-service"):
        from .service import configure

        configure(cmd == "autostart")
    else:
        a = vars(args)
        a["op"] = {"run": "start", "status": "state"}.get(cmd, cmd)
        if cmd == "run" and args.recipe:
            a["mode"] = "recipe"
        out = m.call(a)
        if cmd == "run" and args.wait:
            for _ in range(1800):
                run = next(
                    (
                        r
                        for r in m.call({"op": "state"})["runs"]
                        if r["id"] == out["id"]
                    ),
                    None,
                )
                if run and run["status"] != "working":
                    print(m.dump(run))
                    return 0 if run["status"] in ("done", "ready") else 1
                time.sleep(1)
            raise TimeoutError(out["id"])
        print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    sys.exit(main())
