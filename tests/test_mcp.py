import io
import json
import sys


def test_tool_scope_and_strict_schema(hub, monkeypatch):
    from loomfleet import node

    def scoped(c, params):
        return hub.ws.access(params, c["id"])

    monkeypatch.setattr(node, "rpc", scoped)
    from loomfleet.mcp import answer

    def send(method, grant=None, **kw):
        return answer(
            {"jsonrpc": "2.0", "id": 0, "method": method, "params": kw}, grant
        )

    assert (
        send("initialize", protocolVersion="9999")["result"]["protocolVersion"]
        == "2025-11-25"
    )
    assert (
        send("initialize", protocolVersion="2025-03-26")["result"]["protocolVersion"]
        == "2025-03-26"
    )
    admin = send("tools/list")["result"]["tools"]
    remote = send("tools/list", "limited")["result"]["tools"]
    assert all(t["name"].startswith("mesh_") for t in admin)
    assert all(t["name"].startswith("remote_") for t in remote)
    assert not {"mesh_merge", "mesh_undo", "mesh_settings"}.intersection(
        t["name"] for t in admin
    )
    assert send("tools/call", "limited", name="mesh_status")["error"]["code"] == -32602
    for args in (
        {"goal": "x", "op": "settings"},
        {"goal": "x", "files": "file"},
        {"files": []},
    ):
        assert (
            send("tools/call", name="mesh_submit", arguments=args)["error"]["code"]
            == -32602
        )
    assert send("tools/call", name="remote_list_files", grant="not-valid")["result"][
        "isError"
    ]


def test_malformed_line_does_not_stop_the_next_request(hub, monkeypatch, capsys):
    from loomfleet.mcp import serve

    lines = [
        "{",
        "null",
        '{"jsonrpc":"2.0","method":"notifications/initialized"}',
        '{"jsonrpc":"2.0","id":1,"method":"unknown"}',
        '{"jsonrpc":"2.0","id":2,"method":"ping"}',
    ]
    monkeypatch.setattr(sys, "stdin", io.StringIO("\n".join(lines)))
    serve(None)
    out = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [r["error"]["code"] for r in out[:3]] == [-32700, -32600, -32601]
    assert out[3]["id"] == 2 and out[3]["result"] == {}
