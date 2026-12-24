"""Test Android's transport module and a real Pion peer using only loopback.

The client runs in an isolated Chromium context, with no camera, external STUN,
relay, phone or model account. This is a protocol test, not a test of a network.
"""

import argparse
import contextlib
import json
import os
import secrets
import signal
import sys
import tempfile
import time
from pathlib import Path

from check_phone import PhoneLab
from check_team import HOST, ROOT, require


class DirectLab(PhoneLab):
    peer = None

    def environment(self, name):
        env = super().environment(name)
        if self.peer and name == "hub":
            env["LOOM_PEER_BIN"] = str(self.peer)
        return env


def browser_page(browser, port):
    """Intercept all page requests. Never serve a route or call the hub over HTTP."""
    page = browser.new_page(service_workers="block")
    origin = f"http://{HOST}:{port}/"
    source = (ROOT / "android/assets/transport.js").read_bytes()

    def serve(route):
        if route.request.url == origin:
            route.fulfill(
                content_type="text/html", body="<!doctype html><title>Test</title>"
            )
        elif route.request.url == origin + "transport.js":
            route.fulfill(content_type="text/javascript", body=source)
        else:
            route.abort()

    page.route("**/*", serve)
    page.goto(origin)
    return page


def exercise(lab, page, delay):
    lab.pair()
    approved, other = lab.ids.values()
    table = lab.project / "orders.csv"
    table.write_bytes((ROOT / "examples/orders.csv").read_bytes())
    private = lab.project / "outside.md"
    private.write_text("Do not share", encoding="utf-8")
    status = lab.hub("mobile_status")
    require(not status["enabled"], "Phone access should start off")
    cfg = status["direct_options"]
    require(
        cfg.get("available") and cfg["local"] and not cfg["stun"],
        "Expected a local peer",
    )
    window = lab.hub("mobile_direct")
    require(
        window["phase"] == "offer" and not window["stun"], "Unexpected direct settings"
    )
    reply = page.evaluate(
        """async code => {
          const {invitation, Link} = await import("/transport.js");
          const info = await invitation(code);
          const addresses = info.sdp.split("\\r\\n")
              .filter(x => x.startsWith("a=candidate:"))
              .map(x => x.split(" ")[4]);
          if (!info.local || info.stun || addresses.some(x => !["127.0.0.1","::1"].includes(x)))
            throw Error("Non-loopback invitation");
          const client = new Link(() => {window.ended = true});
          window.client = client;
          return await client.prepare(info, () => {window.connected = true});
        }""",
        window["invitation"],
    )
    require(reply.startswith("LFA1."), "Missing phone response")
    if delay:
        print(f"Simulating a {delay} second handoff.", flush=True)
        time.sleep(delay)
    before = lab.hub("mobile_status")
    require(
        before["phase"] == "offer" and not before["pending"],
        "Connected before response",
    )
    linking = lab.hub("mobile_answer", window=window["window"], code=reply)
    require(
        linking["phase"] == "connecting" and not linking["sessions"],
        "Missing approval gate",
    )
    require(not linking["invitation"] and not linking["qr"], "Invitation left visible")
    page.evaluate("() => client.startChecks()")
    page.wait_for_function("() => window.connected || window.ended", timeout=42000)
    connected = lab.hub("mobile_status")
    require(connected.get("phase") == "connected", "Local WebRTC connection failed")
    require("relay" not in connected["path"].values(), "Expected a direct path")

    def ask(op, **data):
        return page.evaluate("([op,data]) => client.request(op,data)", [op, data])

    def refused(op, expected, **data):
        code = page.evaluate(
            """async ([op,data]) => {
              try { await client.request(op,data); return "allowed" }
              catch (e) { return e.message }
            }""",
            [op, data],
        )
        require(code == expected, f"Expected {expected} rejection for {op}")

    require(
        ask("board") == {"paired": False}, "Private information visible before pairing"
    )
    pin = ask("pair", name="Loopback test")["code"]
    require(len(pin) == 8 and pin.isdigit(), "Missing approval code")
    refused("columns", "unpaired", path=table.name)
    lab.hub(
        "mobile_approve",
        window=window["window"],
        code=pin,
        workers=[approved],
        files=[table.name],
    )
    board = ask("board")
    require(
        board["paired"] and list(board["nodes"]) == [approved], "Worker scope mismatch"
    )
    require([f["name"] for f in board["files"]] == [table.name], "File scope mismatch")
    require(
        not board["models"] and private.name not in json.dumps(board),
        "Unexpected access",
    )
    task = {
        "mode": "recipe",
        "recipe": "lookup",
        "lookup": ["units", "", "order_id"],
        "files": [table.name],
        "workers": [approved],
        "nonce": secrets.token_hex(16),
    }
    refused("start", "files", **(task | {"files": [private.name]}))
    refused("start", "workers", **(task | {"workers": [other]}))
    rid = ask("start", **task)["id"]
    lab.wait(
        lambda st: any(r["id"] == rid and r["status"] == "done" for r in st["runs"]),
        "file lookup",
    )
    require(ask("start", **task)["id"] == rid, "Duplicate work")
    preview = ask("preview", id=rid, path="lookup.json")
    require(
        json.loads(preview["text"])["preview"]
        == [{"line": 3, "value": "1002", "shortened": False}],
        "Wrong lookup result",
    )
    require(lab.hub("budget")["total"] == 0, "Unexpected model steps")
    require(lab.hub("board")["counts"] == {"done": 1}, "Expected one completed task")
    revoked = lab.hub("mobile_revoke", ref=board["ref"])
    require(not revoked["enabled"], "Direct peer was left running")
    page.wait_for_function("() => window.ended", timeout=16000)
    print(
        "PASS · One direct phone, one authorized lookup, order 1002, zero model steps, revoked."
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    run = parser.add_mutually_exclusive_group(required=True)
    run.add_argument("--app", type=Path, help="Extracted Loomfleet.app 0.5.2+ on macOS")
    run.add_argument(
        "--peer", type=Path, help="Trusted helper built from the direct directory"
    )
    parser.add_argument(
        "--chromium", type=Path, help="Optional local Chromium executable"
    )
    parser.add_argument(
        "--delay",
        type=int,
        default=0,
        help="Wait 0 to 90 seconds before returning the response",
    )
    args = parser.parse_args()
    if not 0 <= args.delay <= 90:
        parser.error("Choose a delay of 0 to 90 seconds.")
    command = [sys.executable, "-B", "-m", "loomfleet"]
    if args.app:
        exe = args.app.resolve() / "Contents/MacOS/Loomfleet"
        if sys.platform != "darwin" or not exe.is_file():
            parser.error("Choose an extracted Mac app.")
        command = [str(exe), "--cli"]
    elif not args.peer.is_file() or not os.access(args.peer, os.X_OK):
        parser.error("Choose an executable peer built for this machine.")
    from playwright.sync_api import sync_playwright

    def stop(*_):
        raise SystemExit(1)

    signal.signal(signal.SIGTERM, stop)
    with (
        tempfile.TemporaryDirectory(prefix="loomfleet-direct-") as tmp,
        contextlib.ExitStack() as stack,
        sync_playwright() as driver,
    ):
        lab = DirectLab(Path(tmp).resolve(), command, stack)
        if args.peer:
            lab.peer = args.peer.resolve()
        browser = driver.chromium.launch(
            executable_path=str(args.chromium.resolve()) if args.chromium else None
        )
        try:
            exercise(lab, browser_page(browser, lab.phone_port), args.delay)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
