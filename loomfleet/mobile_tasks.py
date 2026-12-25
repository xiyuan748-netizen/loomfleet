"""Narrow projections and explicit actions for approved phones.

Run state is always read or committed under the same lock as the scheduler.
A phone payload is never forwarded to the operator or worker request handler.
"""

import hashlib
import json
import re
from pathlib import Path

from . import artifacts, autodelivery, budget, console, lookup, scheduling
from . import mesh as m
from . import workspace as ws
from .recipes import BUILTINS


class Denied(ValueError):
    """Stable error codes. No filesystem paths or driver exceptions on a phone."""


def require(value, message="denied"):
    if not value:
        raise Denied(message)


def only(data, *keys):
    require(set(data).issubset({"op", *keys}), "invalid")


def subset(items, allowed):
    return (
        isinstance(items, list)
        and all(isinstance(name, str) and name in allowed for name in items)
        and len(items) == len(set(items))
    )


def authorize(data, *, trusted=False):
    """The local operator alone can choose a scope. Pin worker IDs and model names."""
    nodes = m.S["nodes"]
    files = data.get("files", [])
    workers = data.get("workers")
    models = data.get("models", False)
    manage = data.get("manage", False)
    policy = m.limits.current(m.S)
    maximum = policy["phone_hours"] or m.limits.DATE_HOURS
    hours = data.get("hours", 0 if trusted else min(8, maximum))
    if trusted:
        # A separate, explicitly confirmed device grant, never inferred from
        # a zero-hour temporary session or a request made by a phone.
        m.check(
            data.get("trusted") is True
            and type(hours) is int
            and hours == 0
            and not data.get("until_disconnect"),
            "Choose trusted access or temporary access.",
        )
    else:
        m.check(
            type(hours) is int
            and (
                1 <= hours <= maximum
                or (
                    hours == 0
                    and not policy["phone_hours"]
                    and data.get("until_disconnect") is True
                )
            ),
            "Choose a duration allowed by the hub.",
        )
    m.check(type(models) is bool and type(manage) is bool, "Select permissions.")
    allow_delivery = data.get("allow_delivery", False)
    m.check(
        type(allow_delivery) is bool
        and (not allow_delivery or (models and autodelivery.enabled())),
        "Automatic delivery needs model access and the matching workspace setting.",
    )
    m.check(
        workers
        and subset(workers, nodes)
        and all(not nodes[uid].get("revoked") for uid in workers),
        "Select at least one enrolled worker.",
    )
    m.check(
        isinstance(files, list)
        and m.limits.permits(len(files), policy["files"])
        and all(isinstance(p, str) for p in files)
        and len(set(files)) == len(files),
        "Choose distinct files within the hub limit.",
    )
    for name in files:
        ws.member(m.S["project"], name)
    engines = {
        uid: [
            engine
            for engine in nodes[uid].get("engines", ())
            if engine not in ("builtin", "auto")
        ]
        if models
        else []
        for uid in workers
    }
    m.check(
        not models or any(engines.values()),
        "Enable an Agent on a selected worker first.",
    )
    return dict(
        ref=m.uid(),
        workers=list(workers),
        files=list(files),
        models=models,
        autonomous=allow_delivery,
        engines=engines,
        manage=manage,
        hours=hours,
        input_limits=m.limits.effective_files(m.S, policy),
        receipts={},
    )


def available(phone):
    return {
        uid: m.S["nodes"][uid]
        for uid in phone["workers"]
        if uid in m.S["nodes"] and not m.S["nodes"][uid].get("revoked")
    }


def public_nodes(phone, busy):
    t = m.now()
    return {
        uid: dict(
            name=node["name"],
            os=node.get("os", ""),
            awake=node.get("awake", ""),
            online=node["last"] > t - scheduling.ONLINE_FOR,
            paused=node.get("paused", False),
            busy=uid in busy,
            engines=[e for e in node.get("engines", ()) if e in phone["engines"][uid]],
            recipes=[r for r in node.get("recipes", ()) if r in BUILTINS],
        )
        for uid, node in available(phone).items()
    }


def visible(phone, run):
    if run.get("sample"):
        return run.get("phone") == phone["ref"]
    return run["root"] == m.S["project"] and (
        run.get("phone") == phone["ref"] or phone["manage"]
    )


def find(phone, data, *, write=False):
    rid = data.get("id")
    runs = m.S["runs"]
    require(isinstance(rid, str) and rid in runs)
    run = runs.peek(rid)
    require(visible(phone, run))
    return runs[rid] if write else run


def history(phone, offset):
    # Include only this session by default. The operator must explicitly approve
    # access to other tasks, and even then only within the current project.
    require(type(offset) is int and 0 <= offset <= 2**31 - 1, "invalid")
    ids = m.DB.execute(
        """SELECT uid FROM records WHERE kind='runs' AND (
           json_extract(payload,'$.phone')=? OR
           (? AND json_extract(payload,'$.root')=? AND NOT coalesce(json_extract(payload,'$.sample'),0))
           ) ORDER BY seq DESC LIMIT 21 OFFSET ?""",
        (phone["ref"], int(phone["manage"]), m.S["project"], offset),
    )
    rows = [m.S["runs"].peek(uid) for (uid,) in ids]
    return [r for r in rows[:20] if visible(phone, r)], len(rows) > 20


def summary(phone, run):
    return dict(
        id=run["id"],
        own=run.get("phone") == phone["ref"],
        mode=run["mode"],
        recipe=run.get("recipe", ""),
        goal=run["goal"][:240],
        status=run["status"],
        held=bool(run.get("held") and run["status"] == "working"),
        created=run["created"],
        ended=run.get("ended"),
        sample=bool(run.get("sample")),
        merged=bool(run.get("merged")),
        autonomous=bool(run.get("autonomous")),
        reverted=bool(run.get("reverted")),
    )


def detail(phone, run, busy):
    t = m.now()
    item = summary(phone, run)
    jobs = []
    for job in m.jobs(run):
        uid = job["node"] or job["target"]
        jobs.append(
            dict(
                kind=job["kind"],
                status=job["status"],
                attempt=job["attempt"],
                node=uid if uid in phone["workers"] else "",
                reason=scheduling.reason(job, run, m.S, t, busy),
            )
        )
    ready = run["status"] in ("ready", "done")
    item.update(
        goal=run["goal"],
        summary=run.get("summary", "") if ready else "",
        review=run.get("review", "") if ready else "",
        jobs=jobs,
        artifacts=run.get("artifacts", []) if ready else [],
        proposals=list(m.loadfiles(run, "edits"))
        if ready and item["own"] and run["mode"] in ("team", "single")
        else [],
    )
    return item


def board(phone, data):
    only(data, "id", "offset")
    busy = {j["node"] for j in m.S["jobs"].active() if j["status"] == "busy"}
    offset = data.get("offset", 0)
    rows, more = history(phone, offset)
    limits = budget.report(m.S)
    return dict(
        paired=True,
        trusted=bool(phone.get("trusted")),
        name=phone["name"],
        ref=phone["ref"],
        expires=phone["expires"],
        now=m.now(),
        paused=m.S["paused"],
        nodes=public_nodes(phone, busy),
        project=Path(m.S["project"]).name if phone["files"] or phone["manage"] else "",
        budget={k: limits[k] for k in ("mode", "limit", "counted", "remaining")}
        if phone["models"]
        else None,
        models=phone["models"],
        autonomous=phone.get("autonomous") is True and autodelivery.enabled(),
        manage=phone["manage"],
        files=[dict(name=p, text=m.valid(p)) for p in phone["files"]],
        runs=[summary(phone, r) for r in rows],
        offset=offset,
        more=more,
        detail=detail(phone, find(phone, data), busy) if data.get("id") else None,
    )


def parameters(phone, data):
    """Build a fresh request from a closed set of fields. No cloning, grants or commands."""
    mode = data.get("mode")
    workers = data.get("workers")
    require(workers and subset(workers, available(phone)), "workers")
    params = dict(mode=mode, workers=list(workers))
    keys = ["mode", "workers", "nonce"]
    if mode in ("sample", "probe"):
        only(data, *keys)
        params["goal"] = "Connection check"
        return params
    files = data.get("files", [])
    require(subset(files, phone["files"]), "files")
    params["files"] = list(files)
    keys.extend(("files", "goal"))
    goal = data.get("goal", "")
    require(isinstance(goal, str) and len(goal) <= 6000 and "\x00" not in goal, "goal")
    goal.encode("utf-8")
    params["goal"] = goal.strip()
    if mode == "recipe":
        name = data.get("recipe")
        require(name in BUILTINS)
        require(files, "files")
        keys.append("recipe")
        if name == "lookup":
            keys.extend(("lookup", "sum_values"))
            params.update(
                lookup=data.get("lookup"), sum_values=data.get("sum_values", False)
            )
            lookup.check(params, files)
        only(data, *keys)
        params["recipe"] = name
        params["goal"] = goal.strip() or name + " · " + files[0][:150]
    else:
        only(data, *keys, "engine", "confirm_cost")
        require(mode in ("team", "single", "report") and phone["models"])
        require(data.get("confirm_cost") is True, "cost")
        require(params["goal"], "goal")
        require(all(m.valid(p) for p in files), "files")
        engine = data.get("engine", "auto")
        choices = {e for uid in workers for e in phone["engines"][uid]}
        require(choices and (engine == "auto" or engine in choices), "agent")
        params["engine"] = engine
    return params


def receipt(phone, data):
    nonce = data.get("nonce")
    require(isinstance(nonce, str) and re.fullmatch(r"[0-9a-f]{32}", nonce), "invalid")
    digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).digest()
    if nonce in phone["receipts"]:
        old, rid = phone["receipts"][nonce]
        require(old == digest, "duplicate")
        return digest, rid
    if phone.get("trusted"):
        # A lost response may outlive a process. Store the idempotency receipt
        # atomically with the task so even a restart cannot enqueue it twice.
        old = m.DB.execute(
            """SELECT uid, json_extract(payload, '$.phone_digest') FROM records
               WHERE kind='runs' AND json_extract(payload,'$.phone')=?
               AND json_extract(payload,'$.phone_nonce')=? LIMIT 1""",
            (phone["ref"], nonce),
        ).fetchone()
        if old:
            require(old[1] == digest.hex(), "duplicate")
            return digest, old[0]
    return digest, None


def start(authorize_again, data):
    """Prepare immutable snapshots off-lock, then recheck scope before dispatching."""
    with m.LOCK:
        phone = authorize_again()
        digest, rid = receipt(phone, data)
        if rid:
            return {"id": rid}
        params = parameters(phone, data)
        root = m.S["project"]
    prepared = ws.prepare_data(root, params) if params["mode"] == "recipe" else None
    with m.LOCK:
        require(authorize_again() is phone and root == m.S["project"])
        digest, rid = receipt(phone, data)
        if not rid:
            params = parameters(phone, data)
            m.expire()
            if params["mode"] == "sample":
                rid = console.sample(workers=params["workers"], phone=phone)
            else:
                rid = m.start(params, prepared=prepared, phone=phone)
            if phone.get("trusted"):
                m.S["runs"][rid].update(
                    phone_nonce=data["nonce"], phone_digest=digest.hex()
                )
            phone["receipts"][data["nonce"]] = (digest, rid)
            m.event("Phone · " + phone["ref"] + " · " + rid)
            m.save()
        return {"id": rid}


def handle(authorize_again, data):
    op = data["op"]
    if op == "start":
        return start(authorize_again, data)
    with m.LOCK:
        phone = authorize_again()
        if op == "board":
            return board(phone, data)
        if op == "columns":
            only(data, "path")
            path = data.get("path")
            require(path in phone["files"])
            return dict(
                columns=lookup.columns(ws.member(m.S["project"], path))["columns"]
            )
        if op == "preview":
            only(data, "id", "path", "proposal")
            run = find(phone, data)
            path = data.get("path")
            require(isinstance(path, str) and run["status"] in ("ready", "done"))
            if data.get("proposal") is True:
                require(
                    run.get("phone") == phone["ref"]
                    and run["mode"] in ("team", "single")
                )
                edits = m.loadfiles(run, "edits")
                require(path in edits)
                return dict(kind="text", text=edits[path], path=path)
            require(path in run.get("artifacts", ()))
            result = artifacts.handle(dict(op="preview", id=run["id"], path=path))
            return {k: result[k] for k in ("kind", "path", "text") if k in result}
        if op in ("hold", "cancel"):
            only(data, "id", *(["held"] if op == "hold" else []))
            run = find(phone, data, write=True)
            require(run["status"] in ("working", "ready"), "finished")
            if op == "hold":
                m.set_hold(run, data.get("held"))
            else:
                m.stop(run, "")
            m.event("Phone · " + phone["ref"] + " · " + op + " · " + run["id"])
            m.save()
            return {"ok": True}
        raise Denied("denied")
