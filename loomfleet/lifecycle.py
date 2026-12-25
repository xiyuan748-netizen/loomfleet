"""Process ownership, consistent startup and local identity handling."""

import asyncio
import contextlib
import json
import os
import sys
import threading
import time
import webbrowser
from pathlib import Path

import portalocker

from . import mesh as m
from . import node


@contextlib.contextmanager
def singleton(directory, role):
    directory.mkdir(parents=True, exist_ok=True)
    lock = portalocker.Lock(str(directory / f".{role}.lock"), mode="a", timeout=0)
    try:
        lock.acquire()
    except portalocker.exceptions.LockException:
        raise ValueError(
            f"A {role} may already be running in this profile. Check status before starting another instance."
        ) from None
    try:
        yield
    finally:
        lock.release()


def panel_url():
    return f"http://127.0.0.1:{m.UI}/#" + m.call({"op": "browser"})["link"]


def panel():
    if not webbrowser.open(panel_url()):
        raise ValueError(
            "Unable to open the system browser. Run loomfleet panel in your desktop session."
        )


def hub(args):
    asyncio.run(serve_hub(args))


async def serve_hub(args, on_ready=None):
    from . import server

    with singleton(m.ROOT, "hub"):
        if args.project:
            project = Path(args.project).expanduser().resolve()
            m.check(
                m.valid_project(project),
                "Use a dedicated project directory outside the profile.",
            )
        if args.host:
            m.network.validate_host(args.host)
        m.check(
            m.PORT != m.UI and all(0 < n < 65536 for n in (m.PORT, m.UI)),
            "Choose two different TCP ports between 1 and 65535.",
        )
        if not m.CFG.exists():
            m.setup()
            m.DB.close()
        if not args.no_worker:
            os.environ["LOOM_NODE"] = str(m.ROOT / "local")

        def prepared():
            identity = m.conf()["local"]
            if args.project and str(project) != m.S["project"]:
                if m.S.get("trusted_phone"):
                    from . import mobile_trust

                    mobile_trust.forget()
                m.S.update(
                    project=str(project), auto=False, autonomous=False, grants={}
                )
            if args.host:
                m.S["endpoint"] = args.host
            m.S["nodes"][identity]["last"] = 0
            if not args.no_worker:
                bind = os.getenv("LOOM_BIND") or "0.0.0.0"
                address = {"0.0.0.0": "127.0.0.1", "::": "::1"}.get(bind, bind)
                config = node.settings()
                m.check(
                    config["id"] == identity,
                    "This local worker belongs to another hub.",
                )
                config.update(port=m.PORT, hosts=[address])
                m.atomic(node.folder() / "node.json", m.dump(config))
            m.save()

        def ready():
            if on_ready:
                on_ready()
            if not args.no_worker:
                threading.Thread(
                    target=node.loop,
                    kwargs={"embedded": True},
                    daemon=True,
                    name="local-worker",
                ).start()
            if not args.headless:

                def open_panel():
                    try:
                        panel()
                    except (ValueError, OSError) as err:
                        print(str(err), flush=True)

                threading.Thread(
                    target=open_panel, daemon=True, name="open-console"
                ).start()

        await server.run(on_ready=ready, on_bound=prepared)


def identity():
    paired = (node.folder() / "node.json").is_file()
    ticket = paired and "ticket" in node.settings()
    role = (
        "hub"
        if m.CFG.is_file()
        else "pending"
        if ticket
        else "worker"
        if paired
        else "new"
    )
    kind, directory = ("hub", m.ROOT) if role == "hub" else ("worker", node.folder())
    running = False
    if (directory / f".{kind}.lock").is_file():
        try:
            with singleton(directory, kind):
                pass
        except ValueError:
            running = True
    return dict(role=role, version=m.__version__, running=running)


def invite(path, count=1):
    from .invitations import MAX_BATCH

    m.check(type(count) is int and 1 <= count <= MAX_BATCH, "Choose 1–64 invitations.")
    batch = count > 1
    if batch:
        m.check(
            path.name.lower().endswith(".invites.zip"),
            "Use a .invites.zip filename for multiple workers.",
        )
    else:
        m.check(
            not path.name.lower().endswith(".zip"),
            "Use a JSON filename for one worker.",
        )
    m.check(
        not path.exists(),
        "This file already exists. Choose a different invitation filename.",
    )
    root = Path(m.call(dict(op="preferences"))["project"]).resolve()
    m.check(
        not path.resolve().is_relative_to(root),
        "Keep private invitations outside your project.",
    )
    with path.open("xb") as f:
        try:
            data = m.call(
                dict(op="pair_batch", count=count) if batch else dict(op="pair")
            )
            f.write(data)
            f.flush()
        except BaseException:
            f.close()
            path.unlink(missing_ok=True)
            raise
    if batch:
        import io
        import zipfile

        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            first = json.loads(archive.read(archive.namelist()[0]))
        print(
            f"{count} single-use invitations expiring at {time.ctime(first['expires'])}. Extract privately. Share one JSON file per worker. Never share the ZIP."
        )
        print("Hub code", m.network.hub_code(first["cert"]))
        return
    item = json.loads(data)
    print(
        f"Single-use invitation expiring at {time.ctime(item['expires'])}. Share it privately with one trusted worker."
    )
    print("Hub code", m.network.hub_code(item["cert"]))
    if item.get("reference"):
        print("Invitation reference", item["reference"])


def read_invite(path):
    hint = "Select a small Loomfleet invitation JSON file."
    if str(path) == "-":
        data = sys.stdin.buffer.read(65536)
    else:
        m.check(path.is_file(), hint)
        with path.open("rb") as source:
            data = source.read(65536)
    m.check(
        not data.startswith(b"PK\x03\x04"),
        "Extract the ZIP on the hub and select just one .invite.json file.",
    )
    m.check(len(data) < 65536, hint)
    try:
        return json.loads(data.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        raise ValueError(
            "Could not read invitation. Use the original JSON file from the hub."
        ) from None


def join(path, once=False):
    inv = read_invite(path)
    with singleton(node.folder(), "worker"):
        node.init(inv)
        if once:
            node.enroll(node.settings())
            print("Enrolled. Run loomfleet worker to begin accepting tasks.")
            return
        node.run_loop(node.settings())
