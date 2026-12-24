"""Read-only local diagnostics. No model calls, file uploads, or external requests."""

import os
import platform
import shutil
import sqlite3

from . import __version__, node
from . import mesh as m
from .network import addresses


def doctor():
    checks = []

    def record(name, status, detail):
        checks.append(dict(check=name, status=status, detail=detail))

    space = shutil.disk_usage(m.ROOT).free // (1024 * 1024)
    record("storage", "ok" if space >= 512 else "warning", f"{space} MiB free")
    if os.name == "posix":
        private = not (m.ROOT.stat().st_mode & 0o077)
        record(
            "private_directory",
            "ok" if private else "warning",
            "User-only directory"
            if private
            else "Keep the Loomfleet directory private to your OS account.",
        )
    try:
        info = node.info()
        from . import agents

        status = agents.inventory(node.local_config())
        detected = ", ".join(status["detected"]) or "None"
        active = ", ".join(status["active"]) or "None"
        record(
            "model_cli",
            "ok" if status["active"] else "info",
            f"Detected {detected}. Enabled {active}. Login not checked. Model-free tools remain available.",
        )
        record("tools", "ok", ", ".join(info["recipes"]))
        if "ollama" in status["active"]:
            from . import localmodel

            try:
                localmodel.infer(status["model"])
                record(
                    "ollama",
                    "ok",
                    "Installed model metadata confirmed on this computer.",
                )
            except ValueError as error:
                record("ollama", "warning", str(error))
    except (ValueError, KeyError, OSError, TypeError) as error:
        record("tools", "error", f"Check tools.json ({type(error).__name__}).")
    local = addresses()
    record(
        "interfaces",
        "ok" if local else "info",
        f"{len(local)} LAN candidates. Use --host to choose an address.",
    )
    if m.CFG.exists():
        try:
            import datetime

            from cryptography import x509

            certificate = x509.load_pem_x509_certificate(
                (m.ROOT / "hub.pem").read_bytes()
            )
            now = datetime.datetime.now(datetime.UTC)
            days = (certificate.not_valid_after_utc - now).days
            record(
                "worker_tls",
                "ok" if days > 30 else ("warning" if days >= 0 else "error"),
                f"{days} full days until expiry",
            )
        except (ValueError, OSError):
            record("worker_tls", "error", "Cannot read the hub certificate.")
        try:
            db = sqlite3.connect(
                (m.ROOT / "mesh.db").as_uri() + "?mode=ro", uri=True, timeout=2
            )
            try:
                ok = db.execute("PRAGMA quick_check(1)").fetchone() == ("ok",)
                record(
                    "database",
                    "ok" if ok else "error",
                    "SQLite quick check passed"
                    if ok
                    else "Review from an offline copy.",
                )
            finally:
                db.close()
        except sqlite3.Error:
            record("database", "error", "Cannot open the local hub database.")
        try:
            state = m.call(dict(op="health"))
            record(
                "hub",
                "ok",
                f"{state['online']} workers online. {state['active']} active runs.",
            )
            if state["paused"]:
                record("queue", "warning", "Dispatch paused.")
        except (OSError, ValueError, KeyError):
            record(
                "hub",
                "warning",
                "Hub not running or unreachable. Check LOOM_UI and start the hub.",
            )
    else:
        record("hub", "info", "No hub initialized in this profile.")
    if (node.folder() / "node.json").exists():
        try:
            c = node.settings()
            node.tls(c["cert"])
            record(
                "identity",
                "warning" if c.get("ticket") else "ok",
                "Enrollment pending" if c.get("ticket") else "Local identity present",
            )
        except (ValueError, KeyError, OSError):
            record(
                "identity",
                "error",
                "Worker identity unreadable. Preserve a copy before joining again.",
            )
    return dict(
        version=__version__,
        os=platform.system(),
        arch=platform.machine(),
        python=platform.python_version(),
        checks=checks,
        ok=not any(item["status"] == "error" for item in checks),
    )
