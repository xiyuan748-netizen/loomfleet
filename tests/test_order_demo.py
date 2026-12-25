"""The first-run demo should exercise the network without touching an existing hub."""

import os
import subprocess
import sys
from pathlib import Path


def test_sample_orders_use_three_temporary_workers(tmp_path):
    sentinel = tmp_path / "profile" / "keep.txt"
    sentinel.parent.mkdir()
    sentinel.write_text("existing")
    result = subprocess.run(
        [sys.executable, "-m", "loomfleet", "demo", "--orders"],
        cwd=tmp_path,
        env=dict(
            os.environ,
            LOOM_HOME=str(sentinel.parent),
            LOOM_NODE=str(tmp_path / "worker"),
            PYTHONPATH=str(Path(__file__).resolve().parents[1]),
        ),
        text=True,
        encoding="utf-8",
        capture_output=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    assert "3 reports from 3 local worker(s)" in result.stdout
    assert "1002 · line 3" in result.stdout and "1003 · line 4" in result.stdout
    assert "Source verified" in result.stdout and "PASS" in result.stdout
    assert list(sentinel.parent.iterdir()) == [sentinel]
    assert sentinel.read_text() == "existing"
    assert not (tmp_path / "worker").exists()
