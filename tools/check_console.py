"""Run the optional real-browser acceptance check against an isolated profile."""

import argparse
import contextlib
import http.client
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from loomfleet import node
from loomfleet.demo import ports


@contextlib.contextmanager
def test_hub(executable):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        profile = root / "profile"
        project = root / "Operations"
        project.mkdir()
        (profile / "local").mkdir(parents=True)
        (profile / "local/tools.json").write_text('{"name":"Studio"}', encoding="utf-8")
        (project / "orders.csv").write_text("id,units\n1,4\n2,\n3\n", encoding="utf-8")
        (project / "returns.csv").write_text("id,units\n2,1\n", encoding="utf-8")
        (project / ".loomignore").write_text("excluded.csv\n")
        (project / "excluded.csv").write_text("private\n")
        port, ui = ports(2)
        env = {k: v for k, v in os.environ.items() if not k.startswith("LOOM_")}
        env.update(
            LOOM_HOME=str(profile),
            LOOM_BIND="127.0.0.1",
            LOOM_PORT=str(port),
            LOOM_UI=str(ui),
            PATH="",
            HOME=str(root),
        )
        cmd = (
            [str(executable.resolve())]
            if executable
            else [sys.executable, "-m", "loomfleet"]
        )
        child = subprocess.Popen(
            [*cmd, "hub", "--headless", "--project", str(project)], env=env
        )
        try:
            for _ in range(120):
                try:
                    token = json.loads((profile / "settings.json").read_bytes())[
                        "admin"
                    ]
                    with contextlib.closing(
                        http.client.HTTPConnection("127.0.0.1", ui, timeout=3)
                    ) as conn:
                        conn.request(
                            "POST",
                            "/control",
                            b'{"op":"health"}',
                            {"Authorization": "Bearer " + token},
                        )
                        if json.loads(conn.getresponse().read())["online"]:
                            break
                except (OSError, ValueError):
                    pass
                if child.poll() is not None:
                    raise RuntimeError("Hub did not start")
                time.sleep(0.2)
            else:
                raise TimeoutError("No local worker")

            def control(op, **args):
                with contextlib.closing(
                    http.client.HTTPConnection("127.0.0.1", ui, timeout=5)
                ) as conn:
                    conn.request(
                        "POST",
                        "/control",
                        json.dumps({"op": op, **args}).encode(),
                        {"Authorization": "Bearer " + token},
                    )
                    response = conn.getresponse()
                    assert response.status == 200
                    return json.loads(response.read())

            yield f"http://127.0.0.1:{ui}", control
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()


def check_policy_form(page, control, locale):
    defaults = control("limits", defaults=True)
    page.locator("[data-do=edit-limits]").click()
    form = page.locator("#limits-form")
    form.wait_for()
    assert form.locator("input[type=number]").count() == 15
    save = page.locator("button[form=limits-form]")
    accept = page.locator("#confirm [data-do=accept]")
    form.locator("#limit-invite_hours").fill("0")
    save.click()
    assert not page.locator("#confirm").is_visible()
    form.locator("#limit-invite_hours").fill(str(defaults["invite_hours"]))
    changes = {"grant_hours": 0, "file_bytes": 524288, "queue_seconds": 73}
    for key, value in changes.items():
        form.locator("#limit-" + key).fill(str(value))
    assert "512 KiB" in form.locator("#limit-file_bytes-note").inner_text()
    wait_label = "1 分钟 13 秒" if locale == "zh" else "1 min 13 s"
    assert wait_label in form.locator("#limit-queue_seconds-note").inner_text()
    save.click()
    accept.wait_for()
    assert page.locator("#confirm .change-review dt").count() == len(changes)
    assert page.locator("#confirm .dialog-body").get_attribute("tabindex") == "0"
    page.keyboard.press("Escape")
    assert control("limits") == defaults
    save.click()
    accept.click()
    form.wait_for(state="hidden")
    assert control("limits") == defaults | changes
    page.locator("[data-do=edit-limits]").click()
    page.locator("[data-do=reset-limits]").click()
    assert control("limits") == defaults | changes
    save.click()
    accept.click()
    form.wait_for(state="hidden")
    assert control("limits") == defaults


def check_queue(page, control, locale):
    control("pause")
    long = control("start", goal="Open duration", mode="probe", queue_timeout=0)
    short = control("start", goal="Sooner", mode="probe", queue_timeout=73)
    assert control("queue")["reasons"] == {"fleet_paused": 2}
    page.locator('#side [data-key="home"]').click()
    page.locator(".queue-notice [data-key=queued]").click()
    page.locator(".in-queue .queue-time").first.wait_for()
    assert page.locator("#filter").input_value() == "queued"
    rows = page.locator(".task-row")
    assert rows.count() == 2 and rows.first.get_attribute("data-key") == short["id"]
    assert rows.last.get_attribute("data-key") == long["id"]
    description = "No queue deadline" if locale == "en" else "排队不限时"
    assert description in rows.last.inner_text()
    page.locator("#query").fill("duration")
    rows.nth(1).wait_for(state="detached")
    assert rows.first.get_attribute("data-key") == long["id"]
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    for row in (short, long):
        control("cancel", id=row["id"])
    assert control("queue")["queued_tasks"] == 0
    control("pause")


def check_worker_update(page, control, locale):
    """Use one synthetic TLS worker. No updater, provider or external network."""
    invitation = control("pair")
    assert invitation["hosts"] == ["127.0.0.1"]
    uid = secrets.token_hex(8)
    worker = dict(invitation, id=uid, secret=secrets.token_urlsafe(32))
    legacy = dict(os="Darwin", name="Lab Mac", engines=["builtin"])
    node.rpc(worker, dict(op="join", key=worker["secret"], info=legacy))
    del worker["ticket"]
    page.locator('#side [data-key="devices"]').click()
    page.locator("#worker-query").fill(uid)
    check = page.locator("#worker-check")
    check.select_option("missing")
    card = page.locator(".worker-card")
    card.wait_for()
    assert "Lab Mac" in card.inner_text()
    check.select_option("display")
    manage = card.locator("[data-do=worker]")
    manage.click()
    change = page.locator("#sheet [data-do=disable]")
    assert change.get_attribute("data-pause") == "true"
    change.click()
    page.locator("#worker-info").wait_for(state="hidden")
    page.locator("#worker-status").select_option("paused")
    manage.click()
    assert change.get_attribute("data-pause") == "false"
    page.locator(".worker-guide summary").click()
    version = control("board")["version"]
    current = dict(
        legacy, version=version, awake="on", engines=["builtin", "codex", "opencode"]
    )
    assert not node.rpc(worker, dict(op="poll", info=current))
    # The open dialog must follow the same identity even after its card
    # stops matching the display filter.
    expected = "屏幕常亮" if locale == "zh" else "Display kept on"
    page.locator("#worker-info").get_by_text(expected, exact=True).wait_for()
    assert page.locator(".worker-guide[open]").is_visible()
    assert card.count() == 0 and check.input_value() == "display"
    change.click()
    page.locator("#worker-info").wait_for(state="hidden")
    assert not control("board")["nodes"][uid]["paused"]
    page.locator("[data-do=reset-workers]").click()
    assert not check.input_value() and not page.locator("#worker-query").input_value()
    page.locator("#worker-query").fill(uid)
    manage.click()
    page.locator("[data-do=worker-policy]").click()
    permission = page.locator('input[value="agent:codex:team"]')
    permission.uncheck()
    page.locator("[data-do=save-policy]").click()
    page.locator("#policy-form").wait_for(state="hidden")
    manage.click()
    page.locator("[data-do=worker-policy]").click()
    permission.wait_for()
    assert not permission.is_checked()
    page.locator("#sheet [data-do=close]").click()
    page.locator("#worker-query").fill("opencode")
    page.locator(f'[data-do=use-opencode][data-key="{uid}"]').click()
    assert page.locator("#mode").input_value() == "report"
    assert not page.locator("#goal").input_value()
    page.locator("#task-form .advanced summary").click()
    for mode in ("single", "team", "report"):
        page.locator("#mode").select_option(mode)
        assert page.locator("#target").input_value() == uid
        assert page.locator("#engine").input_value() == "opencode"
        assert (
            page.locator("#target").is_disabled()
            and page.locator("#engine").is_disabled()
        )
        pool = page.locator("#worker-pool input:checked")
        assert pool.count() == 1 and pool.input_value() == uid and pool.is_disabled()
    page.keyboard.press("Escape")
    page.locator("#task-form").wait_for(state="hidden")
    control("revoke", id=uid)


def check():
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary", type=Path, help="Optional packaged CLI executable")
    parser.add_argument(
        "--chromium", type=Path, help="Use an existing Chromium installation"
    )
    args = parser.parse_args()
    with test_hub(args.binary) as (base, control), sync_playwright() as pw:
        desktop = pw.chromium.launch(executable_path=args.chromium)
        try:
            problems = []
            for width, locale in ((1360, "en"), (390, "zh")):
                page = desktop.new_page(
                    viewport=dict(width=width, height=875), reduced_motion="reduce"
                )
                page.on("pageerror", lambda error: problems.append(str(error)))
                page.set_default_timeout(15000)
                page.goto(f"{base}/?{locale}#{control('browser')['link']}")
                page.locator(".metrics").wait_for()
                assert "#" not in page.url
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                if locale == "en":
                    page.locator(".budget").get_by_text(
                        "Local Ollama is unlimited.", exact=False
                    ).wait_for()
                    page.locator('[data-do="budget"]').click()
                    page.locator("#policy").select_option("unlimited")
                    assert page.locator("#cap").is_disabled()
                    page.locator('button[form="budget-form"]').click()
                    page.locator('#confirm [data-do="accept"]').click()
                    page.locator(".budget").get_by_text("· Unlimited").wait_for()
                    page.locator('[data-do="sample"]').click()
                    page.locator(".report-table").wait_for()
                    assert page.locator(".stats b").all_text_contents() == [
                        "4",
                        "2",
                        "1",
                    ]
                    page.keyboard.press("Escape")
                else:
                    page.locator(".budget").get_by_text("· 不限次数").wait_for()
                    page.locator('[data-do="budget"]').click()
                    page.locator("#policy").select_option("shared")
                    page.locator("#cap").fill("10000")
                    page.locator('button[form="budget-form"]').click()
                    page.locator(".budget").get_by_text("· 上限 10,000").wait_for()
                page.locator('[data-key="table-audit"]').click()
                page.locator('[data-do="pick-inputs"]').click()
                page.locator("#files").wait_for()
                assert page.locator("#files").inner_text().split() == [
                    "orders.csv",
                    "returns.csv",
                ]
                for name in ("orders.csv", "returns.csv"):
                    page.locator("#files").get_by_text(name, exact=True).click()
                page.locator("#use-files").click()
                page.locator('button[form="task-form"]').click()
                for name in ("orders.csv", "returns.csv"):
                    page.get_by_role("region", name=name).wait_for()
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                with page.expect_download() as event:
                    page.locator("[data-do=download-output]").click()
                data = json.loads(event.value.path().read_bytes())
                assert data["returns.csv"]["data"]["rows"] == 1
                assert data["orders.csv"]["data"]["width_mismatch_lines_first_100"] == [
                    4
                ]
                page.keyboard.press("Escape")
                page.locator('[data-key="table-audit"]').click()
                page.locator("#preset").select_option("lookup")
                page.locator('[data-do="pick-inputs"]').click()
                page.locator("#files").get_by_text("orders.csv", exact=True).click()
                page.locator("#use-files").click()
                page.locator("#match-key").select_option("units")
                page.locator("#match-result").select_option("id")
                page.locator('button[form="task-form"]').click()
                page.locator(".report-table").wait_for()
                if locale == "en":
                    page.get_by_text(
                        "1 row differs from the header width.", exact=False
                    ).wait_for()
                assert page.locator(".report-table tbody td").all_text_contents() == [
                    "3",
                    "2",
                    "4",
                    "3",
                ]
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                page.locator("#output").select_option("matches.jsonl")
                page.locator(
                    '[data-do="download-output"][data-key="matches.jsonl"]'
                ).wait_for()
                with page.expect_download() as details:
                    page.locator("[data-do=download-output]").click()
                assert [
                    json.loads(row)
                    for row in details.value.path().read_bytes().splitlines()
                ] == [dict(line=3, value="2"), dict(line=4, value="3")]
                page.keyboard.press("Escape")
                page.locator('#side [data-key="devices"]').click()
                page.locator(".worker-card").wait_for()
                page.locator("#worker-query").fill("Studio")
                assert page.locator(".worker-card").count() == 1
                page.locator("#main [data-do=invite]").click()
                with page.expect_download() as single:
                    page.locator("#sheet [data-do=download-invite]").click()
                invitation = json.loads(single.value.path().read_bytes())
                assert invitation["reference"] in single.value.suggested_filename
                assert invitation["ticket"] not in page.content()
                page.locator("#invite-manage [data-do=pending-invites]").click()
                page.locator("#sheet [data-do=expire-invite]").click()
                page.locator("#confirm [data-do=accept]").click()
                page.locator("#find-invite").wait_for(state="detached")
                page.keyboard.press("Escape")
                assert page.locator("#worker-query").input_value() == "Studio"
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                if not args.binary:
                    check_worker_update(page, control, locale)
                page.locator('#side [data-key="settings"]').click()
                page.locator("#settings-form").wait_for()
                if not args.binary:
                    check_policy_form(page, control, locale)
                if not args.binary or "queue" in control("board"):
                    check_queue(page, control, locale)
                page.close()
            assert not problems, "Browser logged a script error"
            print("Console passed for English desktop and Chinese mobile layouts.")
        finally:
            desktop.close()


if __name__ == "__main__":
    check()
