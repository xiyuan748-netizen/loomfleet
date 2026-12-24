"""Offline contract tests for the optional Android transport."""

import asyncio
import base64
import json
import zlib

import pytest

from loomfleet import mobile_direct as direct


def test_offline_defaults_and_self_hosted_address(monkeypatch):
    monkeypatch.delenv("LOOM_MOBILE_STUN", raising=False)
    monkeypatch.delenv("LOOM_BIND", raising=False)
    monkeypatch.setenv("LOOM_PEER_BIN", "relative/loomfleet-peer")
    assert direct.config() == dict(available=False, local=False, stun="")
    for addr in ["stun:stun.example.org:3478", "stun:[fd00::1]:3478"]:
        monkeypatch.setenv("LOOM_MOBILE_STUN", addr)
        assert direct.stun_url() == addr
    for addr in ["127.0.0.1", "::1", "::ffff:127.0.0.1", "localhost"]:
        monkeypatch.setenv("LOOM_BIND", addr)
        assert direct.local_only()
        assert direct.config() == dict(available=False, invalid=True)


def test_direct_link_rejects_other_transports(monkeypatch):
    monkeypatch.setenv("LOOM_BIND", "192.168.1.2")
    for url in (
        "turn:server.example.org:3478",
        "https://example.org:443",
        "stun:example.org:3478?transport=tcp",
        "stun:first.example:3478 stun:second.example:3478",
        "stun:example.org:3478/path",
        "stun:user@example.org:3478",
        "stun:example.org:65536",
        "stun:example.org:0",
        "stun:example.org",
    ):
        monkeypatch.setenv("LOOM_MOBILE_STUN", url)
        assert direct.config() == dict(available=False, invalid=True)


def test_signal_format_and_bounds():
    data = {"ref": "a" * 32, "v": 1, "sdp": "v=0\r\n"}
    offer = direct.pack(data)
    response = direct.pack(data, direct.ANSWER)
    assert direct.unpack(offer, direct.PREFIX) == data
    assert direct.unpack(response) == data

    def wrap(raw):
        return direct.ANSWER + base64.urlsafe_b64encode(raw).decode().rstrip("=")

    raw = zlib.compress(json.dumps(data).encode())
    for bad in (
        None,
        "",
        offer,
        response[:-12],
        response + "!",
        wrap(raw + raw),
        wrap(b"incomplete"),
        wrap(zlib.compress(b"[]")),
        direct.pack({"sdp": "x" * direct.MAX_SIGNAL}, direct.ANSWER),
        direct.ANSWER + "x" * direct.MAX_SIGNAL,
    ):
        with pytest.raises(ValueError, match="complete response"):
            direct.unpack(bad)


def test_one_answer_for_the_active_invitation():
    async def exercise():
        link = direct.Direct(None)
        sent = []

        async def capture(**message):
            sent.append(message)

        link.send = capture
        link.code = link.qr = "test-only"
        data = dict(v=1, ref=link.ref, sdp="v=0\r\ns=fixture\r\n")
        for changed in ({"ref": "old"}, {"v": 2}, {"sdp": 3}, {"sdp": "x" * 24577}):
            with pytest.raises(ValueError):
                await link.answer(direct.pack(data | changed, direct.ANSWER))
        assert not sent and link.phase == "offer"
        code = direct.pack(data, direct.ANSWER)
        await link.answer(code)
        assert sent == [dict(op="answer", sdp=data["sdp"])]
        assert not link.code and not link.qr and link.phase == "connecting"
        with pytest.raises(ValueError):
            await link.answer(code)
        await link.cleanup()
        assert not link.binding and not link.token

    asyncio.run(exercise())


def test_direct_scope_requires_desktop_consent(hub):
    from loomfleet.mobile_access import Access

    async def exercise():
        rights = Access()
        rights.begin()
        link = direct.Direct(rights)
        replies = []

        async def capture(**message):
            replies.append(message["result"]["body"])

        async def request(op, **params):
            await link.handle(dict(id=len(replies) + 1, body=dict(op=op, **params)))
            return replies[-1]

        link.send = capture
        assert await request("board") == {"paired": False}
        pending = await request("pair", name="Test handset")
        assert not pending["paired"]
        assert "error" in await request("limits", values={"workers": 3})
        rights.operator(
            dict(
                op="mobile_approve",
                window=rights.window,
                code=pending["code"],
                workers=[hub.conf()["local"]],
                files=["example.md"],
            )
        )
        approved = await request("board")
        assert approved["paired"] and not approved["models"]
        assert [f["name"] for f in approved["files"]] == ["example.md"]
        assert "error" in await request("limits", values={"workers": 3})
        assert hub.admin(dict(op="limits"))["workers"] == 0
        assert "error" in await request("grant", files=["example.md"])
        rights.close()
        assert "error" in await request("board")
        await link.cleanup()

    asyncio.run(exercise())


@pytest.mark.parametrize("mapped", [True, False])
def test_direct_progress_is_private_and_does_not_imply_consent(monkeypatch, mapped):
    monkeypatch.delenv("LOOM_MOBILE_STUN", raising=False)

    async def exercise():
        link = direct.Direct(None)
        sent = []

        async def capture(**message):
            sent.append(message["op"])

        link.send = capture
        link.code = "private-invitation"
        before = link.description()
        assert before["elapsed"] == 0 and not before["phone_mapped"]
        kind = "srflx" if mapped else "host"
        value = f"v=0\r\na=candidate:1 1 udp 20 192.0.2.5 54321 typ {kind}\r\n"
        data = dict(v=1, ref=link.ref, sdp=value)
        await link.answer(direct.pack(data, direct.ANSWER))
        link.answered_at -= 2
        progress = link.description()
        assert progress["phone_mapped"] is mapped and progress["elapsed"] >= 2
        assert progress["phase"] == "connecting" and not link.opened
        assert not progress["invitation"] and not progress["qr"]
        assert "192.0.2.5" not in json.dumps(progress)
        assert not link.token and sent == ["answer"]
        await link.cleanup()

    asyncio.run(exercise())
