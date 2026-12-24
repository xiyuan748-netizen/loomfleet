"""Pair a disposable HTTPS client with a hub and two simulated Agents.

Run from a trusted source checkout. Only loopback sockets, synthetic inputs and
temporary profiles are used. No browser, model access or network account needed.
"""

import argparse
import contextlib
import http.client
import http.cookies
import json
import secrets
import signal
import socket
import ssl
import sys
import tempfile
from pathlib import Path

from check_team import HOST, ROOT, Lab, require


class PhoneLab(Lab):
    def __init__(self, base, command, stack):
        super().__init__(base, command, stack)
        with socket.socket() as sock:
            sock.bind((HOST, 0))
            self.phone_port = sock.getsockname()[1]
        require(self.phone_port not in (self.port, self.ui), "Run again for new ports.")

    def environment(self, name):
        return dict(super().environment(name), LOOM_MOBILE_PORT=str(self.phone_port))


class Client:
    def __init__(self, lab):
        self.port = lab.phone_port
        self.origin = f"https://{HOST}:{self.port}"
        # Trust only the temporary phone leaf from this local test. No OS changes.
        self.context = ssl.create_default_context(
            cafile=str(lab.base / "hub/phone.pem")
        )
        self.binding = secrets.token_hex(32)
        self.cookie = ""

    def request(self, op, expected=200, **kwargs):
        with contextlib.closing(
            http.client.HTTPSConnection(
                HOST, self.port, timeout=10, context=self.context
            )
        ) as client:
            client.request(
                "POST",
                "/phone",
                json.dumps(dict(op=op, **kwargs)),
                {
                    "Origin": self.origin,
                    "Content-Type": "application/json",
                    "Cookie": self.cookie,
                    "X-Loomfleet-Phone": self.binding,
                },
            )
            response = client.getresponse()
            raw = response.read()
            require(
                response.status == expected,
                f"Phone {op} returned HTTP {response.status}",
            )
            if response.headers.get("Set-Cookie"):
                cookies = http.cookies.SimpleCookie(response.headers["Set-Cookie"])
                session = cookies["__Host-LoomfleetPhone"]
                require(
                    session["secure"]
                    and session["httponly"]
                    and session["samesite"] == "Strict",
                    "Missing cookie safeguards",
                )
                self.cookie = session.OutputString(attrs=[])
            return json.loads(raw)


def run(lab):
    lab.pair()
    table = lab.project / "orders.csv"
    table.write_bytes((ROOT / "examples/orders.csv").read_bytes())
    excluded = lab.project / "outside.md"
    excluded.write_text("Not approved for the phone.", encoding="utf-8")
    workers = list(lab.ids.values())
    require(not lab.hub("mobile_status")["enabled"], "Phone listener should start off")
    window = lab.hub("mobile_begin", address=HOST)
    require(window["url"] == f"https://{HOST}:{lab.phone_port}/", "Unexpected URL")
    phone = Client(lab)
    pairing = phone.request("pair", name="Test phone")
    require(not pairing["paired"], "Approval must happen on the hub")
    phone.request("columns", expected=401, path=table.name)
    lab.hub(
        "mobile_approve",
        window=window["window"],
        code=pairing["code"],
        workers=workers,
        files=[table.name],
        models=True,
    )
    board = phone.request("board")
    require(
        board["paired"] and set(board["nodes"]) == set(workers), "Wrong worker scope"
    )
    require(excluded.name not in json.dumps(board), "Unapproved file name exposed")
    phone.request("settings", expected=403, auto=True)
    phone.request(
        "start",
        expected=403,
        mode="recipe",
        recipe="inventory",
        nonce=secrets.token_hex(16),
        files=[excluded.name],
        workers=workers,
    )
    print(
        "Paired one browser. Checked file scope and blocked administrative settings.",
        flush=True,
    )

    lab.hub("pause")
    request = dict(
        mode="team",
        goal="Find orders that need a quantity.",
        files=[table.name],
        workers=workers,
        nonce=secrets.token_hex(16),
        confirm_cost=True,
    )
    rid = phone.request("start", **request)["id"]
    phone.request("hold", id=rid, held=True)
    lab.hub("pause")
    queued = phone.request("board", id=rid)["detail"]
    require(
        queued["held"] and queued["jobs"][0]["reason"] == "task_paused", "Missing pause"
    )
    require(phone.request("start", **request)["id"] == rid, "Duplicate work")
    phone.request("hold", id=rid, held=False)
    # No client requests during execution. Work and subsequent review must still finish.
    lab.wait(
        lambda st: any(r["id"] == rid and r["status"] != "working" for r in st["runs"]),
        "review while client is away",
    )
    result = phone.request("board", id=rid)
    detail = result["detail"]
    require(
        detail["status"] == "ready" and len(result["runs"]) == 1,
        "Expected a single proposal",
    )
    require(
        {j["node"] for j in detail["jobs"] if j["kind"] == "work"} == set(workers),
        "Both workers should participate",
    )
    require(any(j["kind"] == "help" for j in detail["jobs"]), "Missing peer help")
    require(set(detail["proposals"]) == {"note.md", "check.json"}, "Wrong delivery")
    note = phone.request("preview", id=rid, path="note.md", proposal=True)
    require("1002" in note["text"], "Check the order number")
    phone.request("merge", expected=403, id=rid)
    require(not (lab.project / "note.md").exists(), "Unexpected write")
    require(lab.hub("budget")["total"] == 6, "Expected six simulated model steps")
    print(
        "Order 1002 verified. Two workers, help, review and staged files. No project write.",
        flush=True,
    )
    lab.hub("mobile_begin", address=HOST)
    lab.hub("mobile_revoke", ref=board["ref"])
    phone.request("board", expected=401)
    lab.hub("mobile_stop")
    require(not lab.hub("mobile_status")["enabled"], "Listener did not stop")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--app", type=Path, help="A trusted Loomfleet.app 0.4.0 or later on macOS"
    )
    args = parser.parse_args()
    command = [sys.executable, "-B", "-m", "loomfleet"]
    if args.app:
        exe = args.app.resolve() / "Contents/MacOS/Loomfleet"
        if sys.platform != "darwin" or not exe.is_file():
            parser.error("Choose an extracted Mac app.")
        command = [str(exe), "--cli"]

    def stop(*_):
        raise SystemExit(1)

    signal.signal(signal.SIGTERM, stop)
    with (
        tempfile.TemporaryDirectory(prefix="loomfleet-phone-") as tmp,
        contextlib.ExitStack() as stack,
    ):
        run(PhoneLab(Path(tmp).resolve(), command, stack))
    print("PASS · Phone revoked, listener closed, temporary profiles removed.")


if __name__ == "__main__":
    main()
