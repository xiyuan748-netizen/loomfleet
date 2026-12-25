import json
import pytest
from loomfleet import node, opencode, scheduling, worker_policy


def join(m, web=True):
    uid, key = m.uid(), m.uid()
    info = dict(
        name="Lab",
        engines=["builtin", "codex", "opencode"],
        recipes=["inventory"],
        skills=["notes"],
        search=["codex"] if web else [],
    )
    m.worker(
        dict(op="join", id=uid, key=key, info=info), json.loads(m.pair())["ticket"]
    )
    return uid, key, info


def change(m, uid, selected, bulk=False):
    views = m.admin(dict(op="worker_policy", id=uid))
    previous = {k: v["previous"] for k, v in views.items() if bulk or k == uid}
    return m.admin(
        dict(op="worker_policy", id=uid, selected=selected, all=bulk, previous=previous)
    )


def test_stale_bulk_and_persistence(hub):
    m = hub
    a, _, _ = join(m)
    b, key, info = join(m, False)
    views = m.admin(dict(op="worker_policy", id=a))
    assert "agent:codex:search" not in views[a]["selected"]
    assert "agent:codex:search" not in views[b]["options"]
    change(m, a, ["agent:codex:search", "agent:codex:report"], True)
    with pytest.raises(ValueError, match="changed"):
        m.admin(
            dict(
                op="worker_policy",
                id=a,
                selected=[],
                all=True,
                previous={k: v["previous"] for k, v in views.items()},
            )
        )
    with pytest.raises(ValueError, match="Invalid"):
        change(m, b, ["agent:codex:search"])
    with pytest.raises(ValueError, match="Unknown"):
        change(m, m.conf()["local"], [])
    m.save()
    m.DB.close()
    m.open_db()
    m.worker(
        dict(op="poll", id=b, info=dict(info, search=["codex"], policy=["probe"])), key
    )
    n = m.S["nodes"][b]
    assert n["engines"] == ["builtin", "codex"]
    assert n["recipes"] == n["skills"] == []
    assert not worker_policy.search(n, "codex")
    assert worker_policy.search(m.S["nodes"][a], "codex")
    assert n["policy"] == ["agent:codex:report"]


def test_revoke_live_job(hub):
    m = hub
    uid, key, info = join(m)
    poll = dict(op="poll", id=uid, info=info)
    change(m, uid, ["agent:codex:team"])
    rid = m.start(dict(mode="report", goal="Check public docs", workers=[uid]))
    assert not m.worker(poll, key)
    change(m, uid, ["agent:codex:report", "agent:codex:search"])
    job = m.worker(poll, key)
    assert job["web_search"] and "公开网页搜索" in job["prompt"]
    assert change(m, uid, ["agent:codex:report"])["stopped"] == 1
    assert m.S["runs"][rid]["status"] == "failed"
    assert m.worker(
        dict(op="result", id=uid, job=job["id"], lease=job["lease"]), key
    ) == {"stop": True}


def test_live_grant(hub):
    m = hub
    uid, _, _ = join(m)
    grant = m.admin(dict(op="grant", node=uid, files=["example.md"]))["grant"]
    request = dict(grant=grant, tool="remote_list_files")
    assert m.ws.access(request, uid)
    change(m, uid, [])
    with pytest.raises(ValueError, match="disabled"):
        m.ws.access(request, uid)
    change(m, uid, ["mcp:list_files"])
    assert m.ws.access(request, uid)
    with pytest.raises(ValueError, match="disabled"):
        m.ws.access(dict(request, tool="remote_read_file", path="example.md"), uid)


def test_filters():
    n = dict(
        engines=["codex", "claude"], policy=["agent:codex:team", "agent:claude:report"]
    )
    job = dict(engine="auto", attempt=0)
    run = dict(mode="team")

    def pick(**kwargs):
        return scheduling.assignment_engine(job, dict(run, **kwargs), "worker", n)

    assert pick() == "codex"
    assert pick(mode="report") == "claude"
    assert not pick(files=["doc.md"])
    assert not pick(auto=True)
    assert not pick(phone="token")
    assert not pick(phone_engines={"worker": ["claude"]})
    assert not pick(mode="proposal")


@pytest.mark.parametrize("engine", ["codex", "claude"])
def test_search_flags(tmp_path, monkeypatch, engine):
    config = {}
    monkeypatch.setattr(node, "local_config", lambda: config)
    monkeypatch.setattr(node.agents, "inventory", lambda tools: dict(active=[engine]))
    calls = []

    def run(args, *rest):
        calls.append(args)
        (tmp_path / "answer").write_text("{}")
        return "{}"

    monkeypatch.setattr(node, "run_process", run)
    job = dict(engine=engine, kind="work", prompt="input", web_search=True)
    with pytest.raises(ValueError, match="disabled"):
        node.execute(job, None, tmp_path, None)
    config["delegate_search"] = True
    node.execute(job, None, tmp_path, None)
    node.execute(dict(job, web_search=False), None, tmp_path, None)
    flag = "WebSearch" if engine == "claude" else 'web_search="live"'
    assert flag in calls[0] and flag not in calls[1]


def test_opencode(tmp_path, monkeypatch):
    monkeypatch.setattr(opencode, "_worker_settings", lambda home: {})
    env = opencode.environment(tmp_path, web_search=True)
    assert json.loads(env["OPENCODE_PERMISSION"]) == {"*": "deny", "websearch": "allow"}
    stream = "\n".join(
        map(
            json.dumps,
            [
                dict(type="tool_use", part=dict(tool="websearch")),
                dict(type="step_finish", part=dict(reason="tool-calls")),
                dict(type="text", part=dict(text='{"summary":"ok"}')),
                dict(type="step_finish", part=dict(reason="stop")),
            ],
        )
    )
    assert json.loads(opencode.answer(stream, web_search=True))["summary"] == "ok"
    with pytest.raises(opencode.OpenCodeError):
        opencode.answer(stream)
    with pytest.raises(opencode.OpenCodeError):
        opencode.answer(stream.replace("websearch", "bash"), web_search=True)
    assert not node.can_search(
        dict(delegate_search=True, agents={"opencode": []}), "opencode"
    )


def test_verification_and_memory():
    n = dict(engines=["builtin", "codex"], policy=["inputs", "agent:codex:team"])
    run = dict(mode="team", memory="private")
    verify = dict(kind="recipe", engine="builtin")
    assert not scheduling.assignment_engine(verify, run, "w", n)
    n["policy"].append("verification")
    assert scheduling.assignment_engine(verify, run, "w", n) == "builtin"
    assert not worker_policy.accepts(n, run, "codex", "work")
    n["policy"].append("memory")
    assert worker_policy.accepts(n, run, "codex", "work")


def test_queue_and_recipe_restrictions(hub):
    m = hub
    uid, key, info = join(m)
    change(m, uid, [])
    rid = m.start(dict(mode="report", goal="Test", workers=[uid]))
    run = m.S["runs"][rid]
    assert (
        scheduling.reason(m.jobs(run)[0], run, m.S, m.now(), set()) == "worker_policy"
    )
    assert not m.worker(dict(op="poll", id=uid, info=info), key)
    change(m, uid, ["probe"])
    m.start(dict(mode="probe", goal="Check", workers=[uid]))
    assert m.worker(dict(op="poll", id=uid, info=info), key)["kind"] == "probe"


def test_local_consent(tmp_path, monkeypatch):
    monkeypatch.setattr(node.agents, "installed", lambda cmd: True)
    cfg = dict(delegate_search=True, enabled_agents=["codex", "opencode", "ollama"])
    monkeypatch.setattr(node, "local_config", lambda: cfg)
    monkeypatch.setattr(node.power, "refresh", lambda: "off")
    assert node.info()["search"] == ["codex", "opencode"]
    assert node.agents.update(tmp_path, {"delegate_search": True})["delegate_search"]
    assert not node.agents.update(tmp_path, {"delegate_search": False})[
        "delegate_search"
    ]
    with pytest.raises(ValueError):
        node.agents.update(tmp_path, {"delegate_search": "false"})


def test_pending_patch_cannot_outlive_permission(hub):
    m = hub
    uid, _, _ = join(m)
    m.admin(
        dict(
            op="settings", auto=True, autonomous=True, project=m.S["project"], memory=""
        )
    )
    grant = m.ws.grant(dict(node=uid, files=[], write=["patch.md"]))["grant"]
    request = dict(
        tool="remote_apply_patch",
        grant=grant,
        edits={"patch.md": "new text"},
        base={"patch.md": "new"},
    )
    change(m, uid, ["mcp:apply_patch"])
    with pytest.raises(ValueError, match="disabled"):
        m.ws.access(request, uid)
    change(m, uid, ["automatic", "mcp:apply_patch"])
    run = m.S["runs"][m.ws.access(request, uid)["run"]]
    local = m.conf()["local"]
    m.S["nodes"][local].update(engines=["builtin", "codex"], last=m.now())
    assert m.claim(local, m.S["nodes"][local])["kind"] == "review"
    change(m, uid, ["automatic"])
    m.complete(m.jobs(run)[-1], m.dump({"ok": True, "summary": "late"}))
    assert run["status"] == "failed"
    assert not m.safe(run["root"], "patch.md").exists()
