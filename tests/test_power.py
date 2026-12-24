"""Profile preference, macOS assertions and non-Apple behavior."""

import os
import subprocess
import sys

import pytest

from loomfleet import power


def test_only_local_mac_can_configure(hub, monkeypatch):
    monkeypatch.setattr(power.sys, "platform", "linux")
    with power.running("worker"):
        assert power.refresh() == "" and power.configure() == dict(
            supported=False, enabled=False
        )
        with pytest.raises(ValueError, match="macOS"):
            power.configure("on")
    assert not power._owners


def test_preference_applies_during_work_and_releases(hub, monkeypatch):
    events = []

    class Assertion:
        def acquire(self, role):
            events.append(("start", role))

        def close(self):
            events.append(("stop",))

    monkeypatch.setattr(power, "MacAssertions", Assertion)
    monkeypatch.setattr(power.sys, "platform", "darwin")
    assert power.configure()["enabled"]
    with pytest.raises(RuntimeError, match="exit"), power.running("hub"):
        with power.running("worker"):
            assert power.refresh() == "on"
            assert events == [("start", "hub")]
        assert power.refresh() == "on"
        power.configure("off")
        assert power.refresh() == "off"
        assert not power.configure()["enabled"]
        power.configure("on")
        assert power.refresh() == "on"
        raise RuntimeError("exit")
    assert events == [("start", "hub"), ("stop",), ("start", "hub"), ("stop",)]
    assert power.refresh() == ""
    power.configure("off")
    with power.running("worker"):
        assert power.refresh() == "off"
    assert len(events) == 4


def test_recover_from_power_failure(hub, monkeypatch):
    class Failing:
        def acquire(self, role):
            raise OSError("Unknown IOKit assertion")

    monkeypatch.setattr(power, "MacAssertions", Failing)
    monkeypatch.setattr(power.sys, "platform", "darwin")
    with power.running("worker"):
        assert power.refresh() == "unavailable"
        power.configure("off")
        assert power.refresh() == "off"
    assert power.refresh() == ""


@pytest.mark.skipif(sys.platform != "darwin", reason="Requires native macOS IOKit")
def test_iokit_lifetime(hub):
    def active():
        text = subprocess.check_output(
            ["/usr/bin/pmset", "-g", "assertions"], text=True
        )
        return [
            s
            for s in text.splitlines()
            if f"pid {os.getpid()}(" in s and "Loomfleet worker" in s
        ]

    assert not active()
    with power.running("worker"):
        assert power.refresh() == "on"
        before = active()
        assert any("PreventUserIdleDisplaySleep" in s for s in before)
        assert any("PreventUserIdleSystemSleep" in s for s in before)
    assert not active()
