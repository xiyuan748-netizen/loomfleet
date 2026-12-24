"""End-to-end desktop setup, in isolated profiles. No default browser is opened."""

import argparse
import contextlib
import json
import os
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from loomfleet.demo import ports

# Substitute only the OS URL opener. The rest is the normal CLI in a new process.
OPEN = """
import sys, webbrowser
from pathlib import Path
def capture(url):
    Path(sys.argv[1]).write_text(url,encoding="ascii")
    return True
webbrowser.open = capture
from loomfleet.__main__ import cli
sys.exit(cli(["open"]))
"""


@contextlib.contextmanager
def start(root, name):
    profile = root / name
    url = root / (name + ".url")
    url.unlink(missing_ok=True)
    port, ui = ports(2)
    env = {k: v for k, v in os.environ.items() if not k.startswith("LOOM_")}
    env.update(
        LOOM_HOME=str(profile),
        LOOM_BIND="127.0.0.1",
        LOOM_PORT=str(port),
        LOOM_UI=str(ui),
        PYTHONPATH=str(Path(__file__).resolve().parents[1]),
        PATH="",
        HOME=str(root),
        DISPLAY=":0",
    )
    child = subprocess.Popen([sys.executable, "-c", OPEN, str(url)], env=env, cwd=root)
    try:
        for _ in range(100):
            if url.is_file() and url.read_text(encoding="ascii").count("#") == 1:
                break
            if child.poll() is not None:
                raise RuntimeError("Launcher exited early")
            time.sleep(0.1)
        else:
            raise RuntimeError("Launcher did not open")
        yield child, url.read_text(encoding="ascii")
    finally:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(10)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


def exercise(browser, root, snapshot=lambda *_: None):
    errors = []

    def visit(url, mobile=False):
        page = browser.new_page(
            viewport=dict(width=390 if mobile else 1280, height=880),
            reduced_motion="reduce",
            locale="zh-CN" if mobile else "en-US",
        )
        page.set_default_timeout(20000)
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.goto(url)
        page.locator("h1").wait_for()
        assert "#" not in page.url
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        return page

    def click(page, name):
        page.locator(f'[data-do="{name}"]').first.click()

    def quit_worker(worker, proc):
        click(worker, "quit")
        click(worker, "accept")
        worker.get_by_text("可以关闭此标签页了").wait_for()
        assert proc.wait(timeout=10) == 0
        worker.close()

    with start(root, "hub") as (_, url):
        main = visit(url)
        snapshot(main, "first")
        click(main, "demo")
        main.get_by_text("Three workers passed").wait_for(timeout=90000)
        assert not (root / "hub/settings.json").exists()
        snapshot(main, "tried")
        click(main, "doctor")
        main.locator(".diagnostics").wait_for()
        main.keyboard.press("Escape")
        click(main, "hub")
        main.locator(".metrics").wait_for()
        assert "#" not in main.url
        assert not (root / "hub/.launcher.json").exists()
        main.locator('#side [data-key="devices"]').click()
        click(main, "invite")
        code = main.locator(".hub-code").inner_text()
        count = main.locator("#invite-count")
        assert count.input_value() == "1"
        main.locator("#more").click()
        assert count.input_value() == "2"
        count.fill("65")
        assert main.locator("[data-do=download-invite]").is_disabled()
        count.fill("3")
        with main.expect_download() as artifact:
            click(main, "download-invite")
        assert artifact.value.suggested_filename.endswith(".invites.zip")
        with zipfile.ZipFile(artifact.value.path()) as package:
            files = package.namelist()
            invites = [package.read(name) for name in files]
        assert (
            len(invites) == len({json.loads(data)["ticket"] for data in invites}) == 3
        )
        invite = invites[0]
        reference = json.loads(invite)["reference"]
        main.locator("#invite-manage [data-do=pending-invites]").click()
        main.locator("#find-invite").fill(files[1])
        assert main.locator("[data-do=expire-invite]").count() == 1
        assert all(json.loads(data)["ticket"] not in main.content() for data in invites)
        click(main, "expire-invite")
        main.locator("#confirm [data-do=accept]").click()
        main.locator("[data-do=expire-invite]").wait_for(state="detached")
        main.locator("#find-invite").fill("")
        assert main.locator("[data-do=expire-invite]").count() == 2
        main.keyboard.press("Escape")
        assert json.loads(invite)["hosts"] == ["127.0.0.1"]
        with start(root, "worker") as (process, worker_url):
            page = visit(worker_url, True)
            snapshot(page, "first-zh")
            click(page, "agents")
            page.locator("#worker-name").fill("Office")
            page.locator("#cache").fill("0")
            snapshot(page, "permission-zh")
            page.locator('button[form="permissions"]').click()
            page.get_by_text("已保存设置。").wait_for()
            page.locator("#invite").set_input_files(
                {"name": "test.json", "mimeType": "application/json", "buffer": invite}
            )
            page.locator('[data-do="join"]').wait_for()
            assert page.locator(".hub-code").inner_text() == code
            assert reference in page.locator("#sheet").inner_text()
            assert not (root / "worker/local/node.json").exists()
            assert json.loads(invite)["ticket"] not in page.content()
            snapshot(page, "trust-zh")
            click(page, "join")
            page.get_by_text("在线，等待任务").wait_for()
            main.get_by_text("Office", exact=True).first.wait_for()
            main.locator("#worker-query").fill(files[0])
            assert main.locator(".worker-card").count() == 1
            assert reference in main.locator(".worker-code").inner_text()
            main.locator("#worker-status").select_option("paused")
            main.locator("[data-do=reset-workers]").click()
            assert main.locator(".worker-card").count() == 2
            main.locator("#main [data-do=pending-invites]").click()
            main.locator("#find-invite").wait_for()
            assert main.locator("[data-do=expire-invite]").count() == 1
            click(main, "invalidate")
            main.locator("#confirm [data-do=accept]").click()
            main.locator("#find-invite").wait_for(state="detached")
            main.keyboard.press("Escape")
            snapshot(page, "ready-zh")
            click(page, "stop")
            page.get_by_text("已停止接单").wait_for()
            click(page, "resume")
            page.get_by_text("在线，等待任务").wait_for()
            with start(root, "worker") as (duplicate, second_url):
                duplicate_page = visit(second_url)
                duplicate_page.get_by_text("Ready for tasks").wait_for()
                assert duplicate.wait(5) == 0
                duplicate_page.close()
            quit_worker(page, process)
        with start(root, "worker") as (process, worker_url):
            page = visit(worker_url, True)
            page.get_by_text("在线，等待任务").wait_for()
            quit_worker(page, process)
        main.close()
        assert not errors, "Browser logged a script error"


def check():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--chromium", type=Path, help="Use an existing Chromium installation"
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        desktop = pw.chromium.launch(executable_path=args.chromium)
        try:
            exercise(desktop, Path(tmp).resolve())
        finally:
            desktop.close()
    print("Launcher, demo, desktop hub, mobile worker, permissions and restart passed.")


if __name__ == "__main__":
    check()
