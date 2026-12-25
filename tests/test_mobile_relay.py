"""Offline checks for the opt-in phone relay, without a Cloudflare account."""

import asyncio
import base64
import json

import pytest

from loomfleet import mobile_direct as direct
from loomfleet import mobile_relay as relay

URL = "wss://loomfleet-demo.example.workers.dev/v1"
ROOM = "12345678" * 4


def test_role_tickets_and_owner_only(tmp_path, monkeypatch):
    path = tmp_path / "phone-relay.json"
    assert relay.load(tmp_path) is None
    public = relay.provision(path, URL)
    with pytest.raises(FileExistsError):
        relay.provision(path, URL)
    config = relay.load(tmp_path)
    assert config and config[0] == URL
    key = config[1]
    assert public == relay.encode(key.public_key().public_bytes_raw())
    monkeypatch.setattr(relay.time, "time", lambda: 1900000000)
    for role in ("hub", "phone"):
        route = relay.ticket(config, ROOM, role)
        message, sig = route["ticket"].rsplit(".", 1)
        assert message == f"lf1.{ROOM}.{role}.1900000600"
        key.public_key().verify(base64.urlsafe_b64decode(sig + "=="), message.encode())
        assert json.loads(path.read_text())["seed"] not in json.dumps(route)
    if relay.os.name == "posix":
        path.chmod(0o644)
        assert relay.load(tmp_path) is None


@pytest.mark.parametrize(
    "url",
    [
        "ws://loomfleet.example.com/v1",
        "wss://loomfleet.local/v1",
        "wss://127.0.0.1/v1",
        "wss://admin@loomfleet.example.com/v1",
        "wss://loomfleet.example.com:8099/v1",
        URL + "?target=a",
        URL + "/../",
        URL + "#frag",
    ],
)
def test_fixed_destination_only(tmp_path, url):
    with pytest.raises(ValueError):
        relay.provision(tmp_path / "phone-relay.json", url)
    assert not (tmp_path / "phone-relay.json").exists()


def test_setup_requires_opt_in_and_refuses_loopback(tmp_path, monkeypatch):
    monkeypatch.setattr(relay.m, "ROOT", tmp_path)
    monkeypatch.setattr(direct, "binary", lambda: tmp_path / "fake")
    monkeypatch.delenv("LOOM_MOBILE_STUN", raising=False)
    monkeypatch.delenv("LOOM_BIND", raising=False)
    assert "relay_host" not in direct.config()
    relay.provision(tmp_path / "phone-relay.json", "wss://loomfleet.example.com/v1")
    assert direct.config()["relay_host"] == "loomfleet.example.com"
    assert direct.Direct(None).via == "direct"
    monkeypatch.setenv("LOOM_BIND", "127.0.0.1")
    assert "relay_host" not in direct.config()
    with pytest.raises(ValueError, match="Encrypted relay unavailable"):
        asyncio.run(direct.Direct(None, "cloudflare").start())


def test_answer_cannot_switch_between_network_modes(tmp_path):
    relay.provision(tmp_path / "phone-relay.json", URL)

    async def exercise():
        link = direct.Direct(None, "cloudflare")
        link.relay = relay.load(tmp_path)
        sent = []

        async def send(**msg):
            sent.append(msg)

        link.send = send
        fields = {"v": 1, "ref": link.ref, "relay_cert": "C" * 400}
        for wrong in (
            {"sdp": "v=0\r\ns=fixture\r\n"},
            {"ref": "old"},
            {"relay_cert": ""},
            {"relay_cert": "c" * 1025},
        ):
            with pytest.raises(ValueError):
                await link.answer(direct.pack(fields | wrong, direct.ANSWER))
        assert not sent and link.phase == "offer"
        await link.answer(direct.pack(fields, direct.ANSWER))
        assert sent == [{"op": "answer", "cert": fields["relay_cert"]}]
        assert link.stage == "relay_dial" and link.refresher
        await link.cleanup()
        assert link.refresher.done() and not link.relay

    asyncio.run(exercise())
