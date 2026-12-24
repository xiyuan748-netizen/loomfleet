"""Scheduler eligibility and human-readable queue reasons, with no network I/O."""

from . import budget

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
    pool = [
        (k, n)
        for k, n in state["nodes"].items()
        if k in allowed and not n.get("revoked") and job["target"] in ("", k)
    ]
    if not pool:
        return "no_workers"
    online = [(k, n) for k, n in pool if n["last"] > t - ONLINE_FOR]
    if not online:
        return "offline"
    enabled = [(k, n) for k, n in online if not n.get("paused")]
    if not enabled:
        return "worker_paused"
    compatible = [k for k, n in enabled if matches(job, run, k, n, state)]
    if not compatible:
        if any(matches(job, run, k, n) for k, n in enabled):
            return "daily_limit"
        if job["kind"] == "recipe":
            return "missing_tool"
        if job.get("skill"):
            return "missing_skill"
        return "missing_model"
    ceiling = state.get("limits", {}).get("parallel", 0)
    if (ceiling and len(busy) >= ceiling) or all(k in busy for k in compatible):
        return "busy"
    return "dispatching"


def public_job(job, run, state, t, busy):
    output = {k: v for k, v in job.items() if k not in ("lease", "uploaded", "advice")}
    why = reason(job, run, state, t, busy)
    if why:
        output.update(reason=why, requirement=requirement(job, run))
    return output
