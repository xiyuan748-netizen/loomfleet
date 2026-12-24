"""Rehearse an offline team handoff and conflicting MCP proposals.

All input files, actions and profiles are disposable. Two deterministic adapters
take the place of models. No provider credentials or installed agents are used.
Run with Python 3.11+ from a trusted checkout.
"""

import argparse
import contextlib
import csv
import hashlib
import http.client
import io
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve()
ROOT = HERE.parents[1]
HOST = "127.0.0.1"
QUESTION = "Which order is missing a quantity?"
TOOLS = {"writer": "draft", "analyst": "count"}


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def reply(role):
    """The worker starts this fixture with a single task on stdin."""
    prompt = sys.stdin.buffer.read().decode()
    data = json.loads(prompt.rstrip().rsplit("\n", 1)[-1])
    require(set(data["files"]) == {"orders.csv"}, "Unexpected task input")
    rows = csv.DictReader(io.StringIO(data["files"]["orders.csv"]))
    (missing,) = (r["order_id"] for r in rows if not r["units"])
    task = data["task"]
    if "proposed_files" in data:
        files = data["proposed_files"]
        ok = (
            json.loads(files["check.json"]) == {"needs_quantity": [missing]}
            and missing in files["note.md"]
            and len(data["reports"]) == 2
        )
        return dict(ok=ok, summary="Checked both outputs against the input.")
    if task == QUESTION:
        return dict(summary=missing)
    if task.startswith("@draft "):
        require(role == "writer", "Unexpected writer")
        if not data.get("teammate_reply"):
            return dict(ask=QUESTION)
        order = data["teammate_reply"]
        return dict(
            summary="Drafted a note using the reply.",
            edits={"note.md": f"Check order {order} before dispatch.\n"},
        )
    if task.startswith("@count "):
        require(role == "analyst", "Unexpected analyst")
        return dict(
            summary="Found one missing quantity.",
            edits={"check.json": json.dumps({"needs_quantity": [missing]})},
        )
    require(set(data["available_skills"]) == set(TOOLS.values()), "Missing skills")
    return dict(
        tasks=["@count Identify missing quantities", "@draft Draft a shipment note"]
    )


def ports():
    with contextlib.ExitStack() as stack:
        sockets = [stack.enter_context(socket.socket()) for _ in range(2)]
        for s in sockets:
            s.bind((HOST, 0))
        return [s.getsockname()[1] for s in sockets]


def stop(child):
    if child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=10)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()


class Lab:
    def __init__(self, base, command, stack):
        self.command, self.stack = command, stack
        self.base = base
        self.project = base / "Shipping"
        self.project.mkdir()
        self.children = {}
        self.port, self.ui = ports()

    def environment(self, name):
        env = {
            k: os.environ[k]
            for k in ("SystemRoot", "WINDIR", "LANG", "LC_ALL")
            if k in os.environ
        }
        env.update(
            HOME=str(self.base),
            USERPROFILE=str(self.base),
            TEMP=str(self.base),
            TMP=str(self.base),
            TMPDIR=str(self.base),
            PATH=os.defpath if os.name != "nt" else "",
            LOOM_HOME=str(self.base / name),
            LOOM_BIND=HOST,
            LOOM_PORT=str(self.port),
            LOOM_UI=str(self.ui),
            PYTHONPATH=str(ROOT),
            PYTHONUTF8="1",
        )
        return env

    def spawn(self, name, *arguments):
        child = subprocess.Popen(
            [*self.command, *arguments],
            env=self.environment(name),
            cwd=self.base,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
        )
        self.stack.callback(stop, child)
        self.children[name] = child

    @staticmethod
    def request_body(op, **fields):
        return json.dumps({"op": op, **fields}).encode()

    def hub(self, op, *, conflict=False, expected=200, **fields):
        config = json.loads((self.base / "hub/settings.json").read_bytes())
        with contextlib.closing(
            http.client.HTTPConnection(HOST, self.ui, timeout=12)
        ) as conn:
            conn.request(
                "POST",
                "/control",
                self.request_body(op, **fields),
                headers={"Authorization": "Bearer " + config["admin"]},
            )
            response = conn.getresponse()
            raw = response.read()
        if conflict:
            require(
                response.status in (400, 409)
                and "File changed since review" in json.loads(raw)["error"],
                "A stale proposal must be rejected",
            )
            return
        require(
            response.status == expected,
            f"Hub operation {op} returned HTTP {response.status}, expected {expected}",
        )
        return raw if op == "pair_batch" else json.loads(raw)

    def wait(self, predicate, label):
        end = time.monotonic() + 75
        while time.monotonic() < end:
            for name, child in self.children.items():
                require(child.poll() is None, f"{name} exited during {label}")
            try:
                state = self.hub("state")
            except (FileNotFoundError, ConnectionError):
                pass
            else:
                if predicate(state):
                    return state
            time.sleep(0.2)
        raise TimeoutError(f"Timed out during {label}")

    def pair(self):
        self.spawn(
            "hub",
            "hub",
            "--headless",
            "--no-worker",
            "--host",
            HOST,
            "--project",
            str(self.project),
        )
        self.wait(lambda s: True, "startup")
        with zipfile.ZipFile(io.BytesIO(self.hub("pair_batch", count=2))) as archive:
            invitations = [
                json.loads(archive.read(f)) for f in sorted(archive.namelist())
            ]
        for (name, skill), item in zip(TOOLS.items(), invitations, strict=True):
            require(
                item["hosts"] == [HOST] and item["port"] == self.port,
                "Expected a private test address",
            )
            local = self.base / name / "local"
            local.mkdir(parents=True)
            adapter = [sys.executable, "-I", "-B", str(HERE), "--reply", name]
            config = dict(
                name=name,
                skills={skill: "Follow the assigned role."},
                agents={name: adapter},
                enabled_agents=[name],
            )
            (local / "tools.json").write_text(json.dumps(config), encoding="utf-8")
            path = self.base / f"{name}.invite.json"
            path.write_text(json.dumps(item), encoding="utf-8")
            self.spawn(name, "join", str(path))
        state = self.wait(
            lambda s: s["invitation_count"] == 0 and len(s["nodes"]) == 3, "pairing"
        )
        self.ids = {
            row["name"]: uid
            for uid, row in state["nodes"].items()
            if uid != state["local"]
        }
        require(set(self.ids) == set(TOOLS), "Expected two independent workers")
        print("Paired writer and analyst in temporary profiles.", flush=True)

    def team(self):
        orders = self.project / "orders.csv"
        orders.write_bytes((ROOT / "examples/orders.csv").read_bytes())
        run = self.hub(
            "start",
            goal="Find orders that need a quantity.",
            mode="team",
            files=[orders.name],
            target=self.ids["writer"],
            workers=list(self.ids.values()),
            expected_files=["note.md", "check.json"],
            required_text=["1002"],
            verify="syntax",
        )["id"]
        self.wait(
            lambda s: any(
                r["id"] == run and r["status"] not in ("working", "merging")
                for r in s["runs"]
            ),
            "team delivery",
        )
        result = self.hub("inspect", id=run)
        require(result["status"] == "ready", "Expected a reviewed proposal")
        jobs = result["jobs"]
        require(
            {j["kind"] for j in jobs} == {"plan", "work", "help", "review", "recipe"},
            "Missing assignment",
        )
        require(
            {j["node"] for j in jobs if j["kind"] == "work"} == set(self.ids.values()),
            "Expected both workers",
        )
        require(all(j["status"] == "done" for j in jobs), "A job did not complete")
        by_engine = self.hub("budget")["by_engine"]
        require(
            set(by_engine) == set(TOOLS) and sum(by_engine.values()) == 6,
            "Expected six simulated steps",
        )
        helper = next(j["node"] for j in jobs if j["kind"] == "help")
        label = next(name for name, uid in self.ids.items() if uid == helper)
        print(
            f"Plan, both skills, help from {label}, review and syntax check passed.",
            flush=True,
        )
        note = self.project / "note.md"
        check = self.project / "check.json"
        require(not (note.exists() or check.exists()), "Unexpected automatic write")
        self.hub("merge", id=run)
        require(
            note.read_text(encoding="utf-8") == "Check order 1002 before dispatch.\n"
            and json.loads(check.read_bytes()) == {"needs_quantity": ["1002"]},
            "Unexpected delivery",
        )
        self.hub("undo", id=run, confirm=True)
        require(not (note.exists() or check.exists()), "Undo failed")
        print("Verified order 1002 in both files. Merge and undo passed.", flush=True)

    def mcp(self, name, grant, calls):
        requests = [
            dict(
                jsonrpc="2.0",
                id=0,
                method="initialize",
                params={"protocolVersion": "2025-11-25"},
            ),
            dict(jsonrpc="2.0", method="notifications/initialized"),
        ]
        for i, (tool, args, _) in enumerate(calls, 1):
            requests.append(
                dict(
                    jsonrpc="2.0",
                    id=i,
                    method="tools/call",
                    params=dict(name=tool, arguments=args),
                )
            )
        raw = subprocess.run(
            [*self.command, "mcp", "--grant", grant],
            cwd=self.base,
            env=self.environment(name),
            input=b"".join(json.dumps(r).encode() + b"\n" for r in requests),
            stdout=subprocess.PIPE,
            timeout=35,
            check=True,
        ).stdout
        replies = [json.loads(line) for line in raw.splitlines()]
        require(
            replies[0]["id"] == 0 and "result" in replies[0],
            "MCP initialization failed",
        )
        result = []
        for i, ((tool, _, denied), row) in enumerate(
            zip(calls, replies[1:], strict=True), 1
        ):
            require(
                row["id"] == i and "result" in row, f"Unexpected MCP reply to {tool}"
            )
            message = row["result"]
            require(
                bool(message.get("isError")) == denied,
                f"Unexpected permission result for {tool}",
            )
            result.append(None if denied else json.loads(message["content"][0]["text"]))
        return result

    def proposals(self):
        document = self.project / "guide.json"
        initial = b'{"status":"pending"}\n'
        document.write_bytes(initial)
        proposals = []
        for name, uid in self.ids.items():
            grant = self.hub(
                "grant", node=uid, files=[document.name], write=[document.name], ttl=300
            )["grant"]
            read = ("remote_read_file", dict(path=document.name), False)
            listed, item, _ = self.mcp(
                name,
                grant,
                [
                    ("remote_list_files", {}, False),
                    read,
                    ("remote_read_file", dict(path="orders.csv"), True),
                ],
            )
            require(
                listed == [document.name]
                and item["text"].encode() == initial
                and item["sha256"] == hashlib.sha256(initial).hexdigest(),
                "Unexpected workspace view",
            )
            edits = {document.name: json.dumps({"status": name})}
            _, staged = self.mcp(
                name,
                grant,
                [
                    (
                        "remote_apply_patch",
                        dict(edits=edits, base={document.name: "new"}),
                        True,
                    ),
                    (
                        "remote_apply_patch",
                        dict(edits=edits, base={document.name: item["sha256"]}),
                        False,
                    ),
                ],
            )
            proposal = staged["run"]
            diff, report = self.mcp(
                name,
                grant,
                [
                    ("remote_get_diff", dict(run=proposal), False),
                    ("remote_run_tests", dict(run=proposal), False),
                ],
            )
            require(
                document.name in json.dumps(diff)
                and report["checked"] == [document.name],
                "Expected a checked JSON proposal",
            )
            proposals.append((proposal, name))
            self.hub("drop", grant=grant)
            self.mcp(name, grant, [(read[0], read[1], True)])
        require(document.read_bytes() == initial, "Staging changed the project")
        first, second = proposals
        self.hub("merge", id=first[0])
        self.hub("merge", id=second[0], conflict=True)
        require(
            json.loads(document.read_bytes()) == {"status": first[1]},
            "Unexpected overwrite",
        )
        self.hub("undo", id=first[0], confirm=True)
        require(document.read_bytes() == initial, "Original file was not restored")
        print(
            "Scoped MCP access, revocation, stale proposal rejection and byte-for-byte undo passed.",
            flush=True,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--app", type=Path, help="A trusted macOS Loomfleet.app bundle (0.3.1+)"
    )
    parser.add_argument("--reply", choices=TOOLS, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.reply:
        print(json.dumps(reply(args.reply)))
        return
    command = [sys.executable, "-B", "-m", "loomfleet"]
    if args.app:
        exe = args.app.resolve() / "Contents/MacOS/Loomfleet"
        if sys.platform != "darwin" or not exe.is_file():
            parser.error("Choose an extracted Loomfleet.app on macOS.")
        command = [str(exe), "--cli"]

    def interrupt(*_):
        raise SystemExit(1)

    signal.signal(signal.SIGTERM, interrupt)
    with (
        tempfile.TemporaryDirectory(prefix="loomfleet-team-") as tmp,
        contextlib.ExitStack() as stack,
    ):
        lab = Lab(Path(tmp).resolve(), command, stack)
        lab.pair()
        lab.team()
        lab.proposals()
    print("PASS · No provider calls. Temporary profiles removed.")


if __name__ == "__main__":
    main()
