"""Hub-owned permissions. Heartbeats can advertise capabilities, never grant them."""

import hashlib
import json

MODES = ("report", "single", "team", "proposal")
TOOLS = (
    "list_files",
    "get_structure",
    "read_file",
    "search_code",
    "preview",
    "get_diff",
    "get_logs",
    "screenshot",
    "apply_patch",
    "run_tests",
)
SEARCH = ("codex", "claude", "opencode")


def capabilities(node):
    return node.get("advertised") or {
        key: node.get(key, []) for key in ("engines", "recipes", "skills")
    }


def options(node):
    caps = capabilities(node)
    keys = ["probe", "inputs", "memory", "verification", "automatic", "phone"]
    for engine in caps["engines"]:
        if engine in ("auto", "builtin"):
            continue
        keys.extend(f"agent:{engine}:{mode}" for mode in MODES)
        if engine in caps.get("search", []):
            keys.append(f"agent:{engine}:search")
    for key in ("recipes", "skills"):
        keys.extend(f"{key}:{name}" for name in caps[key])
    keys.extend(f"mcp:{tool}" for tool in TOOLS)
    return list(dict.fromkeys(keys))


def permits(node, permission):
    if "policy" in node:
        return permission in node["policy"]
    return not (permission.startswith("agent:") and permission.endswith(":search"))


def search(node, engine):
    return engine in capabilities(node).get("search", []) and permits(
        node, f"agent:{engine}:search"
    )


def project(node):
    caps = capabilities(node)
    node["engines"] = [
        e
        for e in caps["engines"]
        if e == "builtin" or any(permits(node, f"agent:{e}:{mode}") for mode in MODES)
    ]
    for key in ("recipes", "skills"):
        node[key] = [name for name in caps[key] if permits(node, f"{key}:{name}")]


def report(node, search_engines):
    raw = {key: node[key] for key in ("engines", "recipes", "skills")}
    raw["search"] = [e for e in SEARCH if e in search_engines and e in raw["engines"]]
    node["advertised"] = raw
    project(node)


def accepts(node, run, engine, kind):
    if "policy" not in node:
        return True
    if run.get("phone") and not permits(node, "phone"):
        return False
    mode = run.get("mode")
    if (run.get("files") or kind in ("recipe", "review", "repair")) and not permits(
        node, "inputs"
    ):
        return False
    if mode == "probe":
        return permits(node, "probe")
    if mode == "recipe":
        return True
    if (
        (run.get("auto") or run.get("autonomous"))
        and mode != "report"
        and not permits(node, "automatic")
    ):
        return False
    if kind == "recipe":
        return permits(node, "verification")
    if run.get("memory") and not permits(node, "memory"):
        return False
    return permits(node, f"agent:{engine}:{mode}")


def view(uid, node):
    keys = options(node)
    selected = [key for key in keys if permits(node, key)]
    data = [uid, keys, node.get("policy"), node.get("policy_version", 0)]
    token = hashlib.sha256(json.dumps(data).encode()).hexdigest()
    return dict(options=keys, selected=selected, previous=token, name=node["name"])


def manage(request):
    from . import mesh as m

    local = m.conf()["local"]
    devices = {
        uid: n
        for uid, n in m.S["nodes"].items()
        if uid != local and not n.get("revoked")
    }
    uid = request.get("id")
    m.check(uid in devices, "Unknown worker")
    views = {k: view(k, n) for k, n in devices.items()}
    if "selected" not in request:
        return views
    selected = request["selected"]
    m.check(
        isinstance(selected, list)
        and all(isinstance(k, str) for k in selected)
        and set(selected) <= set(views[uid]["options"]),
        "Invalid permissions",
    )
    targets = devices if request.get("all") is True else {uid: devices[uid]}
    m.check(
        request.get("previous") == {k: views[k]["previous"] for k in targets},
        "Worker settings changed. Reopen permissions.",
    )
    for key, node in targets.items():
        node.setdefault("advertised", capabilities(node))
        node["policy"] = sorted(set(selected).intersection(views[key]["options"]))
        node["policy_version"] = node.get("policy_version", 0) + 1
        project(node)
    cancelled = 0
    for job in list(m.S["jobs"].active()):
        if job["status"] != "busy" or job["node"] not in targets:
            continue
        node = targets[job["node"]]
        run = m.S["runs"][job["run"]]
        engine = job["used"]
        if (
            not accepts(node, run, engine, job["kind"])
            or (job.get("web_search") and not search(node, engine))
            or (job.get("skill") and job["skill"] not in node["skills"])
            or (job["kind"] == "recipe" and run["recipe"] not in node["recipes"])
        ):
            m.stop(run, "Worker permission withdrawn")
            cancelled += 1
    m.event(f"Updated worker permissions ({len(targets)}), stopped {cancelled} runs")
    return dict(updated=len(targets), stopped=cancelled)
