"""Scheduler eligibility and human-readable queue reasons, with no network I/O."""

from . import budget, worker_policy

ONLINE_FOR = 30


def eligible_engine(job, node, state=None, allowed=None):
    available = node.get("engines", ())
    choices = (
        [k for k in available if k not in ("builtin", "auto")]
        if job["engine"] == "auto"
        else [job["engine"]]
    )
    matches = [
        name
        for name in choices
        if name in available
        and (allowed is None or name in allowed)
        and (state is None or budget.allowed(state, name, node))
    ]
    if len(matches) > 1 and job["attempt"] and matches[0] == job.get("used"):
        return matches[1]
    return matches[0] if matches else None


def assignment_engine(job, run, uid, node, state=None):
    allowed = None
    if "phone_engines" in run and job["engine"] != "builtin":
        allowed = run["phone_engines"].get(uid, ())
    if "policy" in node:
        allowed = [
            e
            for e in node.get("engines", ())
            if (allowed is None or e in allowed)
            and worker_policy.accepts(node, run, e, job.get("kind"))
        ]
    return eligible_engine(job, node, state, allowed)


def requirement(job, run):
    return job.get("skill") or (
        run.get("recipe") if job["kind"] == "recipe" else job["engine"]
    )


def matches(job, run, uid, node, state=None):
    if run.get("held") or node.get("revoked") or node.get("paused"):
        return False
    if job["target"] and job["target"] != uid:
        return False
    if run.get("workers") and uid not in run["workers"]:
        return False
    if job["kind"] == "recipe" and run["recipe"] not in node.get("recipes", []):
        return False
    if job.get("skill") and job["skill"] not in node.get("skills", []):
        return False
    return assignment_engine(job, run, uid, node, state) is not None


def reason(job, run, state, t, busy):
    """Explain the first unsatisfied condition. Never change a job from a read path."""
    if job["status"] != "queue":
        return None
    if run.get("held"):
        return "task_paused"
    if state["paused"]:
        return "fleet_paused"
    if job.get("after", 0) > t:
        return "retry_delay"
    if job["engine"] != "builtin" and state["cap"] == 0:
        return "daily_limit"
    allowed = run.get("workers") or state["nodes"]
    target = job["target"]
    if target != "":
        allowed = (target,) if target in allowed else ()
    # One idle match settles the question. Avoid building a list of every
    # compatible worker for every queued step on each dashboard refresh.
    found = online = enabled = occupied = over_budget = restricted = False
    for uid in allowed:
        node = state["nodes"].get(uid)
        if not node or node.get("revoked"):
            continue
        found = True
        if node["last"] <= t - ONLINE_FOR:
            continue
        online = True
        if node.get("paused"):
            continue
        enabled = True
        if not matches(job, run, uid, node, state):
            if not over_budget and matches(job, run, uid, node):
                over_budget = True
            elif not restricted and "policy" in node:
                raw = {**node, **worker_policy.capabilities(node)}
                del raw["policy"]
                restricted = matches(job, run, uid, raw)
            continue
        if uid in busy:
            occupied = True
            continue
        ceiling = state.get("limits", {}).get("parallel", 0)
        if ceiling and len(busy) >= ceiling:
            return "parallel_limit"
        return "dispatching"
    if not found:
        return "no_workers"
    if not online:
        return "offline"
    if not enabled:
        return "worker_paused"
    if occupied:
        return "busy"
    if over_budget:
        return "daily_limit"
    if restricted:
        return "worker_policy"
    if job["kind"] == "recipe":
        return "missing_tool"
    return "missing_skill" if job.get("skill") else "missing_model"


def queue_detail(job, run, state, t, busy):
    """Describe one waiting step for the local operator, without changing it."""
    why = reason(job, run, state, t, busy)
    if not why:
        return None
    since = job.get("queued", t)
    timeout = run.get("queue_timeout", 86400)
    workers = run.get("workers", ())
    worker = job["target"] or (workers[0] if len(workers) == 1 else None)
    return {
        "reason": why,
        "requirement": requirement(job, run),
        "since": since,
        "deadline": since + timeout if timeout else None,
        "worker": worker,
    }


def public_job(job, run, state, t, busy):
    output = {k: v for k, v in job.items() if k not in ("lease", "uploaded", "advice")}
    detail = queue_detail(job, run, state, t, busy)
    if detail:
        output.update(detail)
    return output
