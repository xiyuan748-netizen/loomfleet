"""Owner-selected AI review and delivery. Never accept policy from an assignment."""

from . import delivery, worker_policy
from . import mesh as m


def enabled():
    return m.S["auto"] and m.S.get("autonomous") is True


def phone_allowed(ref):
    from . import mobile_access

    return enabled() and mobile_access.allows_delivery(ref)


def authorized(run):
    """Phone and MCP consent must remain valid for the whole delivery."""
    if run.get("phone") and run.get("autonomous"):
        return run["root"] == m.S["project"] and phone_allowed(run["phone"])
    if run["mode"] != "proposal" or not run.get("autonomous"):
        return True
    g = m.S.get("grants", {}).get(run.get("review_grant"))
    return bool(
        g
        and enabled()
        and m.limits.grant_active(g, m.now())
        and g["root"] == run["root"] == m.S["project"]
        and g["node"] in m.S["nodes"]
        and not m.S["nodes"][g["node"]].get("revoked")
        and worker_policy.permits(m.S["nodes"][g["node"]], "automatic")
        and worker_policy.permits(m.S["nodes"][g["node"]], "mcp:apply_patch")
        and (
            not run.get("verify")
            or worker_policy.permits(m.S["nodes"][g["node"]], "mcp:run_tests")
        )
        and run["id"] in g["runs"]
        and set(run["files"]) <= set(g["files"])
        and set(run["expected_files"]) <= set(g["write"])
        and set(run["workers"]) <= {g["node"], m.conf()["local"]}
    )


def enqueue_patch(run, grant_id, grant, edits, base):
    """A proposed patch has no model approval yet. Require one before tests and delivery."""
    if not enabled():
        return
    run.update(
        status="working",
        memory="",
        auto=True,
        autonomous=True,
        review_grant=grant_id,
        engine="auto",
        input_digest=m.sha(m.dump(base).encode()),
        workers=list(dict.fromkeys((m.conf()["local"], grant["node"]))),
        expected_files=sorted(edits),
        queue_timeout=m.limits.current(m.S)["queue_seconds"],
        verify=grant.get("test"),
        summary="Agent review queued",
    )
    run["evidence"] = m.acceptance.verify(run, base, edits, run["summary"])
    m.schedule(run, "review", "检查授权补丁的范围、内容及安全性")


def pin_review(run):
    """Bind the review to the exact inputs and outputs, including before optional tests."""
    if not run.get("autonomous"):
        return
    base = m.loadfiles(run, "base")
    edits = m.loadfiles(run, "edits")
    m.check(
        m.sha(m.dump(base).encode()) == run.get("input_digest"),
        "The input files changed before review.",
    )
    if edits:
        m.check(
            m.sha(m.dump(edits).encode()) == run.get("evidence", {}).get("digest"),
            "The proposed files changed before review.",
        )
        run["review_input_hash"] = m.sha(m.dump([base, edits]).encode())


def check_review(run):
    if run.get("autonomous") and run.get("review_input_hash"):
        pair = [m.loadfiles(run, name) for name in ("base", "edits")]
        m.check(
            run["review_input_hash"] == m.sha(m.dump(pair).encode()),
            "The reviewed files changed before verification.",
        )


def _reconcile(run):
    # Re-read only paths selected by the original operator. A new file that
    # appeared meanwhile was never selected and must not be fed to a model.
    base = m.loadfiles(run, "base")
    edits = m.loadfiles(run, "edits")
    different = False
    for name, text in edits.items():
        present = delivery.current(m.safe(run["root"], name))
        if present is not None and name not in base and present != text.encode():
            raise ValueError("A new output path was taken. Preserved the other file.")
        different |= present != text.encode()
    if not different and all(
        delivery.current(m.safe(run["root"], p)) == text.encode()
        for p, text in base.items()
        if p not in edits
    ):
        # Someone else already wrote identical contents. Do not claim undo rights.
        run.update(status="done", already_applied=True, error="", ended=m.now())
        m.event("项目已包含相同内容 · " + run["goal"][:60])
        return
    m.check(not run.get("phone"), "Phone input changed. Original preserved.")
    m.check(run["round"] < 2, "Files kept changing. Original preserved.")
    scope = None
    if run.get("review_grant"):
        grant = m.S["grants"][run["review_grant"]]
        scope = m.limits.effective_files(m.S, grant.get("input_limits"))
    m.check(set(base) == set(run["files"]), "Original input list changed.")
    current = m.readset(run["root"], run["files"], scope)
    m.check(current != base, "Output conflict. Original preserved.")
    m.storefiles(run, "before-conflict", base)
    m.storefiles(run, "base", current)
    run.update(
        status="working",
        error="",
        round=run["round"] + 1,
        rebases=run.get("rebases", 0) + 1,
        input_digest=m.sha(m.dump(current).encode()),
        feedback="项目已更新。对照 earlier_inputs 和 files，将提案重新应用到最新版，保留他人的改动。不可覆盖无关内容。",
    )
    for name in ("ended", "review", "review_input_hash", "delivery_hash", "direction"):
        run.pop(name, None)
    m.schedule(run, "repair", "保留并行修改，重新生成交付后复核")
    m.event("检测到版本变化，重新交给 Agent · " + run["goal"][:50])


def finish(run):
    """Called only after the final approval and any required verification."""
    if not (run.get("auto") and m.S["auto"] and run["root"] == m.S["project"]):
        return
    autonomous = run.get("autonomous")
    if autonomous and not enabled():
        return
    try:
        if autonomous:
            m.check(authorized(run), "Workspace authorization ended.")
            m.check(
                run.get("review") and run.get("review_input_hash"),
                "Missing Agent approval for the current files.",
            )
        try:
            m.merge(run)
        except delivery.VersionChanged:
            if not autonomous:
                raise
            _reconcile(run)
    except (ValueError, OSError, KeyError, TypeError) as error:
        # A partially committed write keeps its durable recovery journal.
        if autonomous and run["status"] == "ready":
            m.stop(run, str(error)[:280] or "Delivery failed safely.")
            # Rollback can flush and evict a terminal record before we get here.
            m.S["runs"][run["id"]] = run
        else:
            run["error"] = str(error)[:280]
