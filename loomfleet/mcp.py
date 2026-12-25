import json
import sys

from . import __version__, node
from . import mesh as m

STR = {"type": "string"}
TOOLS = {
    "remote_list_files": {},
    "remote_get_structure": {},
    "remote_read_file": {"path": STR},
    "remote_search_code": {"query": STR},
    "remote_apply_patch": {
        "base": {"type": "object", "additionalProperties": STR},
        "edits": {"type": "object", "additionalProperties": STR},
    },
    "remote_run_tests": {"run": STR},
    "remote_preview": {"run": STR, "path": STR},
    "remote_get_logs": {"run": STR},
    "remote_screenshot": {"run": STR, "path": STR},
    "remote_get_diff": {"run": STR},
}
ADMIN = {
    "mesh_status": ("state", {}),
    "mesh_inspect": ("inspect", {"id": STR}),
    "mesh_preview": ("preview", {"id": STR, "path": STR}),
    "mesh_files": ("catalog", {}),
    "mesh_submit": (
        "start",
        {
            "goal": STR,
            "files": {"type": "array", "items": STR},
            "mode": {"enum": ["team", "single", "report", "recipe", "probe"]},
            "recipe": STR,
            "verify": STR,
            "expected_files": {"type": "array", "items": STR},
            "required_text": {"type": "array", "items": STR},
            "extract": {"type": "boolean"},
            "lookup": {"type": "array", "items": STR},
            "sum_values": {"type": "boolean"},
            "engine": STR,
            "target": STR,
            "workers": {"type": "array", "items": STR},
        },
    ),
    "mesh_diff": ("diff", {"id": STR}),
    "mesh_cancel": ("cancel", {"id": STR}),
}


PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
DESCRIPTIONS = {
    "remote_list_files": "List only the paths included in the current grant.",
    "remote_get_structure": "Return authorized file sizes in bytes.",
    "remote_read_file": "Read UTF-8 text and its SHA-256 digest.",
    "remote_search_code": "Search authorized text within the hub's result and line length limits.",
    "remote_run_tests": "Run the owner-approved check for a proposal, or parse staged Python and JSON.",
    "remote_apply_patch": "Stage replacements with prior SHA-256 or new. With autonomous delivery, the hub runs Agent review and required checks before merging.",
    "remote_get_logs": "Read the status and summaries of an authorized task.",
    "remote_preview": "Preview an explicitly shared result up to 256 KiB as untrusted text.",
    "remote_screenshot": "Read an existing PNG returned by an authorized task.",
    "remote_get_diff": "Read a staged change without applying it.",
    "mesh_status": "Summarize recent runs and registered workers.",
    "mesh_inspect": "Get task progress, queue reasons and summaries by ID.",
    "mesh_files": "List supported text files in the current project.",
    "mesh_preview": "Look at a completed artifact as untrusted text.",
    "mesh_submit": "Submit a new task. Models can receive selected data and memory. Choose a recipe for model-free processing.",
    "mesh_cancel": "Cancel an active task or discard a staged proposal.",
    "mesh_diff": "Read the staged diff for a task.",
}


def required(name, properties):
    return ["goal"] if name == "mesh_submit" else list(properties)


def valid(value, schema):
    if "enum" in schema:
        return value in schema["enum"]
    match schema["type"]:
        case "boolean":
            return type(value) is bool
        case "string":
            return isinstance(value, str)
        case "object":
            return isinstance(value, dict) and all(
                valid(x, schema["additionalProperties"]) for x in value.values()
            )
        case "array":
            return isinstance(value, list) and all(
                valid(x, schema["items"]) for x in value
            )
        case _:
            return False


def invoke(name, args, grant):
    if grant:
        out = node.rpc(
            node.settings(), dict(args, op="workspace", grant=grant, tool=name)
        )
    else:
        args = dict(args)
        if name == "mesh_submit" and args.get("recipe"):
            args.setdefault("mode", "recipe")
        out = m.call(dict(args, op=ADMIN[name][0]))
        if name == "mesh_status":
            out = dict(
                online=sum(
                    1
                    for w in out["nodes"].values()
                    if w["last"] > out["now"] - 30 and not w.get("revoked")
                ),
                nodes=out["nodes"],
                paused=out["paused"],
                run_count=out.get("run_count", len(out["runs"])),
                recent=[
                    {
                        key: r.get(key)
                        for key in ("id", "status", "mode", "created", "goal")
                    }
                    for r in out["runs"][:10]
                ],
            )
        if name == "mesh_inspect":
            out.pop("root", None)
    if name == "remote_screenshot":
        return dict(content=[dict(type="image", mimeType="image/png", data=out["png"])])
    return dict(content=[dict(type="text", text=m.dump(out))])


def answer(q, grant):
    def fail(code, message):
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": code, "message": message},
        }

    req_id = None
    if (
        not isinstance(q, dict)
        or q.get("jsonrpc") != "2.0"
        or not isinstance(q.get("method"), str)
    ):
        return fail(-32600, "Expected a JSON-RPC request.")
    if "id" not in q:
        return None
    if type(q["id"]) not in (int, str):
        return fail(-32600, "Expected a request ID.")
    req_id = q["id"]
    method = q["method"]
    params = q.get("params", {})
    if not isinstance(params, dict):
        return fail(-32602, "Invalid parameters.")
    specs = TOOLS if grant else {k: v[1] for k, v in ADMIN.items()}
    if method == "initialize":
        version = params.get("protocolVersion")
        result = dict(
            protocolVersion=version if version in PROTOCOLS else PROTOCOLS[0],
            capabilities={"tools": {}},
            serverInfo=dict(name="loomfleet", version=__version__),
        )
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = dict(
            tools=[
                dict(
                    name=k,
                    description=DESCRIPTIONS[k],
                    inputSchema=dict(
                        type="object",
                        properties=v,
                        required=required(k, v),
                        additionalProperties=False,
                    ),
                )
                for k, v in specs.items()
            ]
        )
    elif method == "tools/call":
        name = params.get("name")
        if not isinstance(name, str) or name not in specs:
            return fail(-32602, "Unknown tool in this session.")
        schema = specs[name]
        args = params.get("arguments", {})
        if not (
            isinstance(args, dict)
            and set(required(name, schema)) <= set(args) <= set(schema)
            and all(valid(v, schema[k]) for k, v in args.items())
        ):
            return fail(-32602, "Arguments do not match the tool schema.")
        try:
            result = invoke(name, args, grant)
        except (OSError, ValueError, KeyError, TypeError) as error:
            result = dict(
                isError=True,
                content=[
                    dict(type="text", text=str(error)[:500] or "Request rejected.")
                ],
            )
    else:
        return fail(-32601, "Unknown method.")
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def serve(grant):
    if grant is not None:
        m.check(bool(grant.strip()), "Specify a valid grant ID.")
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    for line in sys.stdin:
        try:
            result = answer(json.loads(line), grant)
            if result is None:
                continue
            response = m.dump(result)
            response.encode("utf-8")
        except (ValueError, TypeError, RecursionError):
            response = m.dump(
                {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": "Invalid JSON."},
                }
            )
        except Exception:
            response = m.dump(
                {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32603, "message": "Request failed."},
                }
            )
        print(response, flush=True)
