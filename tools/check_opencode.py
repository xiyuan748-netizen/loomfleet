"""Exercise a trusted OpenCode CLI against a disposable local model endpoint.

Run from a source checkout with the Loomfleet dependencies installed.
This opt-in check requires an OpenCode v1 CLI. No real login is needed.
"""

import argparse
import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from loomfleet import agents, node, opencode  # noqa: E402

RESULT = {"summary": "Fixture completed", "edits": {}}


def encode(obj):
    return json.dumps(obj).encode()


class Model(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        if self.path != "/v1/chat/completions":
            return self.send_error(404)
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.requests.append(payload)
        if self.headers.get("Authorization") != "Bearer fixture-token":
            return self.send_error(401)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for delta, reason in (
            (dict(role="assistant", content=json.dumps(RESULT)), None),
            ({}, "stop"),
        ):
            event = dict(
                id="chatcmpl-test",
                object="chat.completion.chunk",
                model="demo",
                created=1,
                choices=[dict(index=0, delta=delta, finish_reason=reason)],
            )
            self.wfile.write(b"data: " + encode(event) + b"\n\n")
        self.wfile.write(b"data: [DONE]\n\n")


def exercise(base, server):
    config = base / ".config/opencode"
    data = base / ".local/share/opencode"
    local = base / "worker"
    for folder in (config, data, local):
        folder.mkdir(parents=True)
    provider = {
        "name": "Fixture",
        "npm": "@ai-sdk/openai-compatible",
        "options": {"baseURL": f"http://127.0.0.1:{server.server_port}/v1"},
        "models": {
            "demo": {"name": "Demo", "limit": {"context": 32768, "output": 4096}}
        },
    }
    (config / "opencode.json").write_bytes(
        encode(
            dict(
                provider={"fixture": provider},
                enabled_providers=["fixture"],
                model="fixture/demo",
                small_model="fixture/demo",
                permission={"*": "allow"},
            )
        )
    )
    (config / "AGENTS.md").write_text("unrelated-instruction", encoding="utf-8")
    # The CLI reads this test account. Loomfleet gets only a provider/model choice.
    (data / "auth.json").write_bytes(
        encode({"fixture": {"type": "api", "key": "fixture-token"}})
    )
    check = opencode.check_cli()
    if not check["ok"]:
        raise RuntimeError(check["message"])
    if server.requests:
        raise RuntimeError("The CLI check unexpectedly contacted the provider")
    if "opencode" in agents.inventory({})["active"]:
        raise RuntimeError("Unexpected consent")
    agents.update(local, {"allow": ["opencode"], "agent_seconds": 40})
    task = dict(
        kind="work", engine="opencode", prompt="Fixture 302. Return a JSON object."
    )
    with tempfile.TemporaryDirectory(dir=local) as tmp:
        result = node.execute(task, None, Path(tmp), threading.Event())
        if not (Path(tmp) / "profile/task.db").is_file():
            raise RuntimeError("Expected an isolated session database")
    agents.update(local, {"allow": []})
    if len(server.requests) != 1 or json.loads(result) != RESULT:
        raise RuntimeError("Expected one successful response")
    req = server.requests[0]
    payload = json.dumps(req["messages"])
    if (
        req["model"] != "demo"
        or "Fixture 302" not in payload
        or req.get("tools")
        or "unrelated-instruction" in payload
        or "fixture-token" in payload
        or (data / "opencode.db").exists()
        or agents.inventory(node.local_config())["active"]
    ):
        raise RuntimeError("Check session, tool and worker isolation")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cli", type=Path, required=True, help="Trusted OpenCode executable"
    )
    cli = parser.parse_args().cli.resolve(strict=True)
    with (
        tempfile.TemporaryDirectory() as tmp,
        ThreadingHTTPServer(("127.0.0.1", 0), Model) as server,
    ):
        base = Path(tmp).resolve()
        env = {
            k: os.environ[k]
            for k in ("SystemRoot", "WINDIR", "LANG")
            if k in os.environ
        }
        env.update(
            HOME=str(base),
            USERPROFILE=str(base),
            TMPDIR=str(base),
            TEMP=str(base),
            TMP=str(base),
            LOOM_NODE=str(base / "worker"),
            PATH=os.defpath,
        )
        server.requests = []
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with (
                patch.dict(os.environ, env, clear=True),
                patch.object(opencode, "executable", return_value=str(cli)),
            ):
                exercise(base, server)
        finally:
            server.shutdown()
            thread.join()
    print(
        "OpenCode passed with one loopback request, no model tools and a temporary session."
    )


if __name__ == "__main__":
    main()
