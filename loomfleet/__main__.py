"""Portable Loomfleet entry point."""

import argparse
import json
import os
import sys
import time
from pathlib import Path

from . import __version__


def wait_for_run(call, rid, timeout):
    end = time.monotonic() + timeout
    while True:
        run = call(dict(op="inspect", id=rid))
        if run["status"] not in ("working", "merging"):
            print(json.dumps(run, ensure_ascii=False, indent=2))
            return 0 if run["status"] in ("done", "ready") else 1
        after = end - time.monotonic()
        if after <= 0:
            print(
                f"Wait timed out. Task {rid} is still active. Check with loomfleet inspect {rid}.",
                file=sys.stderr,
            )
            return 124
        time.sleep(min(0.65, after))


def cli(argv=None):
    parser = argparse.ArgumentParser(prog="loomfleet")
    parser.add_argument(
        "--version", action="version", version="Loomfleet " + __version__
    )
    parser.add_argument(
        "--home",
        type=Path,
        help="Private profile directory (defaults to LOOM_HOME or ~/.loomfleet)",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in (
        "menu",
        "open",
        "panel",
        "status",
        "health",
        "sample",
        "doctor",
        "identity",
        "worker",
        "signal",
        "stop-service",
        "autostart",
    ):
        sub.add_parser(name)
    awake = sub.add_parser(
        "awake", help="Keep this Mac awake while this profile is running"
    )
    awake.add_argument("setting", nargs="?", choices=("on", "off"))
    phone_check = sub.add_parser(
        "phone-check",
        help="Check routed phone configuration offline without opening a port",
    )
    phone_check.add_argument(
        "--address", help="Select one hub IP if several local interfaces match"
    )
    demo = sub.add_parser(
        "demo", help="Run an isolated, account-free network using synthetic data"
    )
    demo.add_argument("--workers", type=int, default=3)
    demo.add_argument(
        "--orders",
        action="store_true",
        help="Find two problems in four sample orders and verify the source on local workers",
    )
    demo.add_argument("--rounds", type=int, default=1)
    demo.add_argument(
        "--burst",
        action="store_true",
        help="Run one targeted file task on every worker in each round",
    )
    demo.add_argument(
        "--rtc",
        action="store_true",
        help="Exercise optional local signaling and WebRTC",
    )
    for name in ("inspect", "cancel", "again", "merge", "diff"):
        sub.add_parser(name).add_argument("id", help="Run identifier")
    for name in ("storage", "cleanup"):
        disk = sub.add_parser(
            name, help="Report profile disk usage and old unreferenced blocks"
        )
        disk.add_argument("--older-than", type=int, default=7, metavar="DAYS")
        if name == "cleanup":
            disk.add_argument(
                "--confirm",
                action="store_true",
                help="Apply cleanup. Without this option, report only.",
            )
    for name in ("preview", "export"):
        artifact = sub.add_parser(name)
        artifact.add_argument("id")
        artifact.add_argument(
            "--path", help="Returned filename, optional for single outputs"
        )
        if name == "export":
            artifact.add_argument("destination", type=Path)
    prefs = sub.add_parser(
        "agents", help="List or enable model adapters on this computer"
    )
    group = prefs.add_mutually_exclusive_group()
    group.add_argument(
        "--allow", nargs="+", help="Replace the allowed engines in priority order"
    )
    group.add_argument(
        "--disable-all", action="store_true", help="Disable model tasks on this worker"
    )
    prefs.add_argument(
        "--delegate-search",
        action=argparse.BooleanOptionalAction,
        help="Let the hub enable public web search on supported agents",
    )
    prefs.add_argument("--name", help="Display name for this worker")
    prefs.add_argument(
        "--cache-mib",
        type=int,
        help="Remote block cache budget in MiB. Use 0 for temporary-only storage.",
    )
    prefs.add_argument(
        "--agent-seconds",
        type=int,
        help="Agent execution seconds, 0 disables this deadline",
    )
    prefs.add_argument(
        "--max-input-mib", type=int, help="File tool input limit in MiB (1–8192)"
    )
    prefs.add_argument("--model", help="Installed Ollama model")
    prefs.add_argument(
        "--opencode-model",
        help="Worker-local OpenCode provider/model (empty for default)",
    )
    sub.add_parser("local-models", help="List model names from the local Ollama API")
    sub.add_parser(
        "opencode-check",
        help="Check this computer's OpenCode CLI without calling a model",
    )
    undo = sub.add_parser("undo", help="Restore the pre-delivery files if unchanged")
    undo.add_argument("id")
    undo.add_argument("--confirm", action="store_true", required=True)
    sub.add_parser("queue", help="Show aggregate wait reasons and queue deadlines")
    history = sub.add_parser("history")
    history.add_argument(
        "--filter", help="Filter by status or use queued for waiting tasks"
    )
    history.add_argument("--q", help="Search goal or ID")
    history.add_argument("--offset", type=int, default=0)
    history.add_argument("--limit", type=int, default=25)
    h = sub.add_parser("hub", help="Run the controller and open the local console")
    h.add_argument("--project")
    h.add_argument("--host")
    h.add_argument("--headless", action="store_true")
    h.add_argument("--no-worker", action="store_true")
    invite = sub.add_parser(
        "invite", help="Save one private invitation or a ZIP for multiple workers"
    )
    invite.add_argument("file", type=Path)
    invite.add_argument(
        "--count",
        type=int,
        default=1,
        help="1 JSON file or 2–64 separate invitations in a .invites.zip file",
    )
    sub.add_parser(
        "invitations", help="List unused invitation references without the credentials"
    )
    sub.add_parser("expire-invite", help="Expire one unused invitation").add_argument(
        "reference"
    )
    migrate = sub.add_parser(
        "import-profile",
        help="Copy an offline Loomfleet profile on this computer. The project stays in place.",
    )
    migrate.add_argument("source", type=Path)
    migrate.add_argument(
        "--check",
        action="store_true",
        help="Validate the migration without installing it",
    )
    budget = sub.add_parser(
        "budget", help="Inspect or change the hub's daily model dispatch limit"
    )
    choice = budget.add_mutually_exclusive_group()
    choice.add_argument(
        "--limit", type=int, metavar="N", help="Share N model steps across the fleet"
    )
    choice.add_argument(
        "--unlimited",
        action="store_true",
        help="Allow all enabled models without a daily cap. Provider charges may apply.",
    )
    choice.add_argument(
        "--pause",
        action="store_true",
        help="Stop dispatching model work while keeping file tools available",
    )
    budget.add_argument(
        "--except-local",
        action="store_true",
        help="With --limit N, exempt the local Ollama adapter on compatible workers",
    )
    sub.add_parser(
        "inspect-invite", help="Review hub details without contacting it"
    ).add_argument("file", type=Path)
    j = sub.add_parser("join")
    j.add_argument(
        "file", type=Path, help="Invitation JSON file or - for standard input"
    )
    j.add_argument("--once", action="store_true")
    sub.add_parser("mcp").add_argument("--grant")
    sub.add_parser("drop").add_argument("grant")
    g = sub.add_parser("grant")
    g.add_argument("node")
    g.add_argument("--test")
    g.add_argument("--files", nargs="*", default=[])
    g.add_argument("--write", nargs="*", default=[])
    g.add_argument("--resources", nargs="*", default=[])
    duration = g.add_mutually_exclusive_group()
    duration.add_argument(
        "--ttl", type=int, default=argparse.SUPPRESS, help="Seconds, default 3600"
    )
    duration.add_argument(
        "--permanent", action="store_true", help="Until revoked, requires grant-hours 0"
    )
    from .limits import DEFAULTS

    policy = sub.add_parser("limits", help="Show limits or change selected hub limits")
    for name, default in DEFAULTS.items():
        policy.add_argument(
            "--" + name.replace("_", "-"),
            type=int,
            default=argparse.SUPPRESS,
            help=f"Default {default}",
        )
    a = sub.add_parser("run")
    a.add_argument("goal")
    a.add_argument(
        "--mode",
        choices=["team", "single", "report", "probe", "recipe"],
        default="team",
    )
    a.add_argument("--files", nargs="*", default=[])
    a.add_argument("--target", default="", help="First stage worker ID")
    a.add_argument(
        "--workers",
        nargs="+",
        default=[],
        help="Restrict all stages to this list of worker IDs",
    )
    a.add_argument(
        "--queue-timeout",
        type=int,
        default=argparse.SUPPRESS,
        help="Queue seconds, 0 for no deadline. Defaults to the hub policy.",
    )
    a.add_argument(
        "--timeout",
        type=int,
        default=1800,
        help="Seconds to wait in the CLI, without cancelling the task",
    )
    a.add_argument("--engine", default="auto")
    a.add_argument("--recipe")
    a.add_argument(
        "--lookup",
        nargs=3,
        metavar=("COLUMN", "VALUE", "RETURN"),
        help="Select rows matching a literal column value and return one column.",
    )
    a.add_argument(
        "--sum-values", action="store_true", help="Sum the matched decimal values."
    )
    a.add_argument("--verify")
    a.add_argument(
        "--deliver",
        action="append",
        default=[],
        dest="expected_files",
        metavar="PATH",
        help="Require exactly these nonempty text outputs. Repeat for multiple files.",
    )
    a.add_argument(
        "--contains",
        action="append",
        default=[],
        dest="required_text",
        metavar="TEXT",
        help="Require this literal text in a delivered file or report. Repeat as needed.",
    )
    a.add_argument(
        "--extract",
        action="store_true",
        help="For a report, require an exact excerpt from a selected file and cite the line.",
    )
    a.add_argument("--clone", action="store_true")
    a.add_argument("--wait", action="store_true")
    for cmd in ("backup", "backup-check", "restore", "standby"):
        a = sub.add_parser(cmd)
        a.add_argument("archive", type=Path)
        a.add_argument("--key", type=Path, required=True)
        if cmd == "backup":
            a.add_argument(
                "--replace",
                action="store_true",
                help="Replace a previous checkpoint at this path",
            )
    args = parser.parse_args(argv)
    if args.home:
        os.environ["LOOM_HOME"] = str(args.home.expanduser().resolve())
    del args.home
    cmd = args.cmd
    if cmd == "phone-check":
        from .mobile_tls import preflight

        report = preflight(args.address)
        print(json.dumps(report, indent=2))
        return 0 if report["configured"] else 1
    if cmd == "open":
        from . import welcome

        return welcome.run()
    if cmd == "menu":
        from . import menu

        return menu.run()
    if cmd == "demo":
        from .demo import run

        return run(args)
    from . import lifecycle, node
    from . import mesh as m

    if cmd == "awake":
        from . import power

        print(m.dump(power.configure(args.setting)))
        return 0
    if cmd == "budget":
        data = dict(op="budget")
        if args.except_local and (args.limit is None or args.limit <= 0):
            parser.error("Use --except-local with a positive --limit N")
        if args.limit is not None or args.unlimited or args.pause:
            data.update(
                cap=None if args.unlimited else 0 if args.pause else args.limit,
                unlimited_ollama=args.except_local,
            )
        print(json.dumps(m.call(data), ensure_ascii=False, indent=2))
        return 0
    if cmd == "opencode-check":
        from . import opencode

        report = opencode.check_cli()
        print(m.dump(report))
        return 0 if report["ok"] else 1
    if cmd == "local-models":
        import asyncio

        from .localmodel import available

        print(m.dump(asyncio.run(available())))
        return 0
    if cmd == "identity":
        print(m.dump(lifecycle.identity()))
        return 0
    if cmd == "import-profile":
        from .migration import import_profile

        print(m.dump(import_profile(args.source, check=args.check)))
        return 0
    if cmd in ("preview", "export"):
        data = m.call(dict(op=cmd, id=args.id, path=args.path))
        if cmd == "preview":
            print(
                data["text"]
                if data["kind"] == "text"
                else json.dumps(data, ensure_ascii=False)
            )
        else:
            with args.destination.open("xb") as f:
                f.write(data)
            print(f"Exported {len(data)} bytes.")
        return 0
    if cmd == "agents":
        from . import agents

        changes = dict(
            name=args.name,
            cache_mib=args.cache_mib,
            agent_seconds=args.agent_seconds,
            delegate_search=args.delegate_search,
            max_input_mib=args.max_input_mib,
            model=args.model,
            opencode_model=args.opencode_model,
            allow=[] if args.disable_all else args.allow,
        )
        if any(v is not None for v in changes.values()):
            result = agents.update(node.folder(), changes)
        else:
            result = agents.inventory(node.local_config())
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    if cmd == "doctor":
        from .diagnostics import doctor

        report = doctor()
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0 if report["ok"] else 1
    if cmd == "hub":
        lifecycle.hub(args)
    elif cmd == "panel":
        lifecycle.panel()
    elif cmd == "invite":
        lifecycle.invite(args.file, args.count)
    elif cmd == "invitations":
        print(m.dump(m.call(dict(op="invitations"))))
    elif cmd == "expire-invite":
        print(m.dump(m.call(dict(op="expire_invite", reference=args.reference))))
    elif cmd == "inspect-invite":
        print(m.dump(node.invitation_summary(lifecycle.read_invite(args.file))))
    elif cmd == "join":
        node.handle_shutdown()
        lifecycle.join(args.file, args.once)
    elif cmd == "worker":
        node.handle_shutdown()
        m.check(
            (node.folder() / "node.json").is_file(),
            "No worker identity. Join using an invitation first.",
        )
        node.loop()
    elif cmd == "mcp":
        from .mcp import serve

        serve(args.grant)
    elif cmd == "signal":
        from .rtc import signal_server

        signal_server()
    elif cmd in ("backup", "backup-check", "restore", "standby"):
        from .replica import operate

        print(m.dump(operate(args)))
    elif cmd in ("autostart", "stop-service"):
        from .service import configure

        configure(cmd == "autostart")
    else:
        a = vars(args).copy()
        if cmd == "limits":
            a = {"values": {k: a[k] for k in DEFAULTS if k in a}}
        if cmd == "run":
            m.check(args.timeout > 0, "Wait timeout must be positive.")
        a["op"] = {"run": "start", "status": "state"}.get(cmd, cmd)
        if cmd == "run" and args.lookup is not None:
            m.check(
                not args.recipe or args.recipe == "lookup", "Choose one tool per run."
            )
            a.update(mode="recipe", recipe="lookup")
        if cmd == "run" and args.recipe:
            a["mode"] = "recipe"
        out = m.call(a)
        if cmd == "run" and args.wait:
            return wait_for_run(m.call, out["id"], args.timeout)
        print(json.dumps(out, indent=2, ensure_ascii=False))


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        return cli()
    except KeyboardInterrupt:
        return 130
    except Exception as error:
        if os.getenv("LOOM_DEBUG"):
            raise
        reason = str(error) or type(error).__name__
        if isinstance(error, ConnectionRefusedError):
            reason = "Hub unreachable. Check the selected profile and ports."
        if isinstance(error, OSError) and getattr(error, "errno", None) in (
            48,
            98,
            10048,
        ):
            reason = "Port already in use. Check loomfleet health, or choose a different LOOM_PORT and LOOM_UI."
        print(f"Loomfleet · {reason}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
