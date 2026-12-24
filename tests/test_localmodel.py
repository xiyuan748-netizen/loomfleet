"""An offline, loopback-only Ollama test double. Requests never leave this host."""

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from loomfleet import localmodel


@pytest.fixture
def ollama(monkeypatch):
    calls = []
    replies = [
        (200, {"model_info": {"general.architecture": "example"}}),
        (200, {"done": True, "message": {"content": '{"summary":"ok","edits":{}}'}}),
    ]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            calls.append((self.path, None))
            self.reply()

        def do_POST(self):
            calls.append(
                (
                    self.path,
                    json.loads(self.rfile.read(int(self.headers["Content-Length"]))),
                )
            )
            self.reply()

        def reply(self):
            code, body = replies.pop(0)
            self.send_response(code)
            if code == 307:
                self.send_header("Location", "/unexpected")
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        t = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        t.start()
        monkeypatch.setenv("OLLAMA_HOST", f"127.0.0.1:{server.server_port}")
        try:
            yield calls, replies
        finally:
            server.shutdown()
            t.join(2)


def test_local_schema_and_no_proxy(ollama, monkeypatch):
    calls, _ = ollama
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:1")
    monkeypatch.setenv("no_proxy", "")
    answer = localmodel.infer("demo", "合成订单", "work", report=True)
    assert json.loads(answer)["summary"] == "ok"
    assert [path for path, payload in calls] == ["/api/show", "/api/chat"]
    assert calls[0][1] == {"model": "demo"}
    request = calls[1][1]
    assert request["messages"] == [{"role": "user", "content": "合成订单"}]
    assert request["format"]["properties"]["edits"]["additionalProperties"] is False
    assert request["stream"] is request["truncate"] is False
    assert "tools" not in request


def test_list_on_request_filters_cloud_models(ollama):
    calls, replies = ollama
    replies[:] = [
        (
            200,
            dict(
                models=[
                    {"name": "test:t1"},
                    {"name": "other:cloud"},
                    {"name": "bad", "remote_host": "host"},
                    {"name": "bad2", "remote_model": "cloud"},
                    None,
                    {},
                    {"name": "model<script>"},
                    {"name": "test:t1"},
                ]
            ),
        )
    ]
    assert asyncio.run(localmodel.available()) == {"models": ["test:t1"]}
    assert calls == [("/api/tags", None)]


def test_model_choice_does_not_enable_access_without_consent(hub, monkeypatch):
    from loomfleet import agents, node

    monkeypatch.setattr(agents, "installed", lambda name: False)
    monkeypatch.delenv("OLLAMA_HOST", raising=False)
    cfg = agents.update(node.folder(), {"model": "test:local"})
    assert not cfg["active"] and not cfg["allowed"]
    assert "ollama" in cfg["detected"]
    cfg = agents.update(node.folder(), {"allow": ["ollama"]})
    assert cfg["active"] == ["ollama"]
    cfg = agents.update(node.folder(), {"allow": [], "model": "test:v2"})
    assert not cfg["active"]


@pytest.mark.parametrize(
    "unsafe",
    [
        (404, {"error": "missing"}),
        (307, {}),
        (200, {"remote_host": "other"}),
        (200, {"remote_model": "other"}),
        (200, {}),
        (200, {"error": "failed"}),
    ],
)
def test_unverified_model_never_receives_prompt(ollama, unsafe):
    calls, replies = ollama
    replies[0] = unsafe
    with pytest.raises(ValueError):
        localmodel.infer("test", "unshared", "work")
    assert calls == [("/api/show", {"model": "test"})]


def test_reject_remote_hosts_and_cloud_tags(monkeypatch):
    for host in [
        "192.0.2.2",
        "other.invalid",
        "https://localhost",
        "http://u@127.0.0.1",
        "127.0.0.1:12/path",
        "127.0.0.1:0",
    ]:
        monkeypatch.setenv("OLLAMA_HOST", host)
        with pytest.raises(ValueError):
            localmodel.endpoint()
    monkeypatch.setenv("OLLAMA_HOST", "http://[::1]:1122")
    assert localmodel.endpoint() == "http://[::1]:1122"
    for tag in ["model:cloud", "m:big-cloud", "m:CLOUD"]:
        with pytest.raises(ValueError, match="Cloud"):
            localmodel.infer(tag, "unshared", "work")


def test_cancel_checks_before_local_request(ollama):
    calls, _ = ollama
    stop = threading.Event()
    stop.set()
    with pytest.raises(ValueError, match="stopped"):
        localmodel.infer("test", "unshared", "work", stop=stop)
    assert not calls


def test_inspection_never_asks_for_inference(ollama):
    calls, _ = ollama
    assert localmodel.infer("test")
    assert calls == [("/api/show", {"model": "test"})]
    assert set(localmodel.schema("review")["required"]) == {"ok", "summary"}
    assert set(localmodel.schema("plan")["required"]) == {"tasks"}
