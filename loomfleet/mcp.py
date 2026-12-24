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
            "engine": STR,
            "target": STR,
            "workers": {"type": "array", "items": STR},
        },
    ),
    "mesh_diff": ("diff", {"id": STR}),
    "mesh_cancel": ("cancel", {"id": STR}),
}


def serve(grant):
    specs = TOOLS if grant else {k: v[1] for k, v in ADMIN.items()}
    for line in sys.stdin:
        q = json.loads(line)
        if "id" not in q:
            continue
        ans = {"jsonrpc": "2.0", "id": q["id"]}
        try:
            method = q["method"]
            p = q.get("params", {})
            if method == "initialize":
                result = dict(
                    protocolVersion=p.get("protocolVersion", "2025-03-26"),
                    capabilities={"tools": {}},
                    serverInfo=dict(name="loomfleet", version=__version__),
                )
            elif method == "tools/list":
                result = dict(
                    tools=[
                        dict(
                            name=k,
                            description={
                                "remote_run_tests": "Run the owner-approved test recipe, or parse Python and JSON when none is approved.",
                                "remote_apply_patch": "Stage full replacement texts with prior sha256 or new. Owner merges.",
                                "remote_screenshot": "Read a previously rendered PNG artifact.",
                                "mesh_submit": "Dispatch to trusted devices. Files and memory may be sent to cloud models.",
                            }.get(k, k.replace("_", " ")),
                            inputSchema=dict(
                                type="object",
                                properties=v,
                                additionalProperties=False,
                                required=list(v) if k != "mesh_submit" else ["goal"],
                            ),
                        )
                        for k, v in specs.items()
                    ]
                )
            elif method == "tools/call":
                name = p["name"]
                args = {
                    k: v for k, v in p.get("arguments", {}).items() if k in specs[name]
                }
                if grant:
                    out = node.rpc(
                        node.settings(),
                        dict(args, op="workspace", grant=grant, tool=name),
                    )
                else:
                    out = m.call(dict(args, op=ADMIN[name][0]))
                if name == "remote_screenshot":
                    result = dict(
                        content=[
                            dict(type="image", mimeType="image/png", data=out["png"])
                        ]
                    )
                else:
                    result = dict(content=[dict(type="text", text=m.dump(out))])
            elif method == "ping":
                result = {}
            else:
                raise ValueError("unknown method")
            ans["result"] = result
        except Exception as e:
            ans["error"] = dict(code=-32603, message=str(e))
        print(m.dump(ans), flush=True)
