"""Daily model dispatch policy. Counts leases issued by this hub, not provider bills."""

from . import mesh as m


def policy(state, cap, exempt=None):
    m.check(
        cap is None or type(cap) is int and 0 <= cap <= 2**53 - 1,
        "Choose a whole daily limit, pause, or select unlimited.",
    )
    if exempt is None:
        exempt = state.get("unlimited_ollama", False)
    m.check(type(exempt) is bool, "Invalid local model policy.")
    return dict(cap=cap, unlimited_ollama=exempt)


def used(state):
    if state.get("unlimited_ollama") and state["cap"]:
        return state["calls"] - state.get("local_calls", 0)
    return state["calls"]


def allowed(state, engine, worker=None):
    if engine == "builtin" or state["cap"] is None:
        return True
    if state["cap"] == 0:
        return False
    if (
        state.get("unlimited_ollama")
        and engine == "ollama"
        and worker
        and worker.get("local_ollama") is True
    ):
        return True
    return used(state) < state["cap"]


def account(state, engine, worker):
    if engine == "builtin":
        return
    state["calls"] += 1
    if engine == "ollama" and worker.get("local_ollama") is True:
        state["local_calls"] = state.get("local_calls", 0) + 1
    counters = state.setdefault("model_dispatches", {})
    if engine not in counters and len(counters) >= 100:
        engine = "other"
    counters[engine] = counters.get(engine, 0) + 1


def report(state):
    cap = state["cap"]
    limited = used(state)
    return dict(
        mode="unlimited"
        if cap is None
        else "paused"
        if cap == 0
        else "except_local"
        if state.get("unlimited_ollama")
        else "shared",
        limit=cap,
        day=state["day"],
        total=state["calls"],
        local_ollama=state.get("local_calls", 0),
        counted=limited,
        remaining=None if cap is None else max(0, cap - limited),
        by_engine=dict(state.get("model_dispatches", {})),
    )
