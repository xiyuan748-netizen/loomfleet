"""Direct HTTPS on isolated loopback. No network discovery or trust-store edits."""

import asyncio
import datetime
import ipaddress
import json
import os
import secrets
import socket
import ssl
import subprocess
import sys

import aiohttp
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from loomfleet import mobile
from loomfleet import mobile_tls as tls
from loomfleet.demo import ports


@pytest.fixture
def phone_hub(hub, monkeypatch):
    for name in ("CERT", "KEY", "CA", "ALLOW", "PUBLIC_PORT", "NAME", "BIND"):
        monkeypatch.delenv("LOOM_MOBILE_" + name, raising=False)
    monkeypatch.setenv("LOOM_BIND", "127.0.0.1")
    monkeypatch.setenv("LOOM_MOBILE_PORT", str(ports(1)[0]))
    return hub


def test_only_a_specific_available_address(phone_hub, monkeypatch):
    monkeypatch.delenv("LOOM_BIND")

    def fixtures(*, include_public=False):
        ips = ["10.2.0.1/24", "fd22::1/64"]
        if include_public:
            ips.append("2001:4860:1::1/64")
        for item in ips:
            interface = ipaddress.ip_interface(item)
            yield interface.ip, interface.network, False

    monkeypatch.setattr(tls.network, "interfaces", fixtures)
    private = ["10.2.0.1", "fd22::1"]
    assert list(tls.interfaces()) == private
    for host in ("0.0.0.0", "::", "2001:4860:1::1", "10.2.0.2"):
        with pytest.raises(ValueError):
            tls.policy(host, False)
    assert mobile.nearby("10.2.0.3", tls.policy(private[0], False))
    assert not mobile.nearby("10.2.1.3", tls.policy(private[0], False))
    with pytest.raises(ValueError):
        tls.policy(private[0], True)
    monkeypatch.setenv("LOOM_MOBILE_ALLOW", "10.2.1.0/24,fd11::4/128")
    assert mobile.nearby("10.2.1.3", tls.policy(private[0], True))
    assert not mobile.nearby("10.2.0.3", tls.policy(private[0], True))
    assert mobile.nearby("fd11::4", tls.policy(private[1], True))
    assert not mobile.nearby("fd11::5", tls.policy(private[1], True))
    assert tls.options()["remote"]["public"] is False
    monkeypatch.setenv("LOOM_MOBILE_BIND", "2001:4860:1::1")
    assert list(tls.interfaces()) == private
    assert tls.options()["remote"]["addresses"] == ["2001:4860:1::1"]
    assert tls.options()["remote"]["public"] is True
    monkeypatch.delenv("LOOM_MOBILE_BIND")
    monkeypatch.setenv("LOOM_MOBILE_ALLOW", "198.51.100.3")
    assert tls.options()["remote"]["public"] is True
    assert tls.public_scope(tls.policy(private[0], True))
    with pytest.raises(ValueError, match="trusted HTTPS"):
        tls.identity(private[0], remote=True, public=True)


@pytest.mark.parametrize(
    "route", ["0.0.0.0/0", "::/0", "10.0.2.3/16", "not-an-ip", "ff02::1", "169.254.5.1"]
)
def test_invalid_route_does_not_broaden_or_disable_lan(phone_hub, monkeypatch, route):
    monkeypatch.setenv("LOOM_MOBILE_ALLOW", route)
    assert tls.options().get("route_error") is True
    with pytest.raises(ValueError):
        tls.policy("127.0.0.1", True)
    assert tls.policy("127.0.0.1", False) == (ipaddress.ip_network("127.0.0.1"),)


def issue_test_identity(tmp_path, name="phone.test"):
    """A temporary trust store private to this test."""
    now = datetime.datetime.now(datetime.UTC)
    root = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Test only")])
    leaf = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, name)])
    signing = ec.generate_private_key(ec.SECP256R1())
    key = ec.generate_private_key(ec.SECP256R1())
    base = (
        x509.CertificateBuilder()
        .issuer_name(root)
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=2))
    )
    ca = (
        base.subject_name(root)
        .public_key(signing.public_key())
        .serial_number(x509.random_serial_number())
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), True)
        .add_extension(
            x509.KeyUsage(False, False, False, False, False, True, True, False, False),
            True,
        )
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(signing.public_key()), False
        )
        .sign(signing, hashes.SHA256())
    )
    cert = (
        base.subject_name(leaf)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), False)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(signing.public_key()),
            False,
        )
        .add_extension(
            x509.ExtendedKeyUsage([x509.ExtendedKeyUsageOID.SERVER_AUTH]), False
        )
        .sign(signing, hashes.SHA256())
    )
    pem = serialization.Encoding.PEM
    files = {
        "CA": ca.public_bytes(pem),
        "CERT": cert.public_bytes(pem),
        "KEY": key.private_bytes(
            pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        ),
    }
    for part, data in files.items():
        (tmp_path / part).write_bytes(data)
    return {part: str(tmp_path / part) for part in files}


def test_public_https_requires_trust_and_exact_name(phone_hub, monkeypatch, tmp_path):
    _, lan = tls.identity("127.0.0.1")
    assert not lan["custom"] and lan["url"].startswith("https://127.0.0.1:")
    assert lan["fingerprint"] == tls.identity("127.0.0.1")[1]["fingerprint"]
    monkeypatch.setenv("LOOM_MOBILE_NAME", "127.0.0.1")
    monkeypatch.setenv("LOOM_MOBILE_KEY", str(phone_hub.ROOT / "phone.key"))
    monkeypatch.setenv("LOOM_MOBILE_CERT", str(phone_hub.ROOT / "phone.pem"))
    with pytest.raises(ValueError, match="issued"):
        tls.identity("127.0.0.1", remote=True, public=True)
    for item, path in issue_test_identity(tmp_path).items():
        monkeypatch.setenv("LOOM_MOBILE_" + item, path)
    monkeypatch.setenv("LOOM_MOBILE_NAME", "other.test")
    with pytest.raises(ValueError, match="exact name"):
        tls.identity("10.1.0.5", remote=True, public=True)
    monkeypatch.setenv("LOOM_MOBILE_NAME", "phone.test")
    monkeypatch.setenv("LOOM_MOBILE_PUBLIC_PORT", "443")
    _, info = tls.identity("10.1.0.5", remote=True, public=True)
    assert info["url"] == "https://phone.test/" and info["public"]
    monkeypatch.setenv("LOOM_MOBILE_PUBLIC_PORT", "8443")
    _, info = tls.identity("10.1.0.5", remote=True, public=True)
    assert info["url"] == "https://phone.test:8443/"
    monkeypatch.setenv("LOOM_MOBILE_CA", str(phone_hub.ROOT / "phone.pem"))
    with pytest.raises(ssl.SSLCertVerificationError):
        tls.identity("10.1.0.5", remote=True, public=True)


def test_independent_lan_workers_and_routed_phone(phone_hub, monkeypatch, tmp_path):
    def interfaces(*, include_public=False):
        for item in ("192.168.5.2/24", "10.2.5.2/24", "fd00:12::2/64"):
            ip = ipaddress.ip_interface(item)
            yield ip.ip, ip.network, item.startswith("10.")

    monkeypatch.setattr(tls.network, "interfaces", interfaces)
    monkeypatch.setenv("LOOM_BIND", "192.168.5.2")
    monkeypatch.setenv("LOOM_MOBILE_BIND", "10.2.5.2")
    monkeypatch.setenv("LOOM_MOBILE_ALLOW", "198.51.100.13/32")
    assert tls.options()["addresses"] == ["192.168.5.2"]
    assert tls.options()["remote"]["addresses"] == ["10.2.5.2"]
    with pytest.raises(ValueError):
        tls.policy("192.168.5.2", True)
    assert tls.preflight()["tls"] == "missing"
    for item, path in issue_test_identity(tmp_path).items():
        monkeypatch.setenv("LOOM_MOBILE_" + item, path)
    monkeypatch.setenv("LOOM_MOBILE_NAME", "phone.test")
    monkeypatch.setenv("LOOM_MOBILE_PUBLIC_PORT", "443")
    service = mobile.Service()
    report = asyncio.run(service.control(dict(op="mobile_check", address="10.2.5.2")))
    assert report == dict(
        configured=True,
        route="untested",
        sources="set",
        interface="matched",
        ports="valid",
        tls="verified",
        scope="public",
        workers="bound",
    )
    assert service.runner is None and service.access is None
    assert os.environ["LOOM_BIND"] == "192.168.5.2"
    assert tls.preflight("192.168.5.2")["interface"] == "unavailable"
    monkeypatch.setenv("LOOM_MOBILE_NAME", "not-the-right-host.test")
    assert tls.preflight()["tls"] == "invalid"
    monkeypatch.setenv("LOOM_MOBILE_NAME", "phone.test")
    (tmp_path / "other").mkdir()
    monkeypatch.setenv("LOOM_MOBILE_CA", issue_test_identity(tmp_path / "other")["CA"])
    assert tls.preflight()["tls"] == "untrusted"


def test_offline_check_never_opens_or_generates(phone_hub, monkeypatch):
    def offline(*args, **kwargs):
        pytest.fail("The offline check must not open sockets or create credentials")

    def interfaces(*, include_public=False):
        for item in ("172.20.0.1/24", "10.13.19.1/24"):
            ip = ipaddress.ip_interface(item)
            yield ip.ip, ip.network, False

    monkeypatch.setattr(tls.network, "interfaces", interfaces)
    monkeypatch.setattr(tls, "generate", offline)
    monkeypatch.setattr(socket, "getaddrinfo", offline)
    monkeypatch.setattr(socket, "socket", offline)
    monkeypatch.delenv("LOOM_BIND")
    assert tls.preflight()["sources"] == "missing"
    monkeypatch.setenv("LOOM_MOBILE_ALLOW", "0.0.0.0/0")
    assert tls.preflight()["sources"] == "invalid"
    monkeypatch.setenv("LOOM_MOBILE_ALLOW", "10.20.0.9/32")
    assert tls.preflight()["interface"] == "choose"
    check = tls.preflight("10.13.19.1")
    assert check["configured"] and check["tls"] == "local_leaf"
    assert check["scope"] == "private" and check["route"] == "untested"
    assert check["workers"] == "unrestricted"
    monkeypatch.setenv("LOOM_MOBILE_PORT", os.getenv("LOOM_UI", "48335"))
    assert not tls.preflight("10.13.19.1")["configured"]
    assert tls.preflight("10.13.19.1")["ports"] == "invalid"
    monkeypatch.setenv("LOOM_MOBILE_BIND", "10.13.19.1")
    for address in ("::1", "127.0.0.1", "127.0.0.2", "localhost", "::ffff:127.0.0.1"):
        monkeypatch.setenv("LOOM_BIND", address)
        assert not tls.preflight()["configured"]
        with pytest.raises(ValueError):
            tls.policy("10.13.19.1", True)


def test_check_cli_needs_no_enrollment(tmp_path, monkeypatch):
    profile = tmp_path / "missing"
    monkeypatch.setenv("LOOM_HOME", str(profile))
    monkeypatch.setenv("LOOM_MOBILE_ALLOW", "")
    monkeypatch.setenv("LOOM_BIND", "127.0.0.1")
    check = subprocess.run(
        [sys.executable, "-m", "loomfleet", "phone-check"],
        capture_output=True,
        timeout=15,
    )
    assert check.returncode == 1
    assert not profile.exists()
    assert json.loads(check.stdout)["sources"] == "missing"
    assert str(profile).encode() not in check.stdout


def test_real_https_isolation_pairing_and_shutdown(phone_hub):
    m = phone_hub
    operator = m.conf()["admin"]
    uid = m.conf()["local"]
    port = tls.port()

    def closed():
        with socket.socket() as s:
            assert s.connect_ex(("127.0.0.1", port)) != 0

    async def exercise():
        service = mobile.Service()
        assert not (await service.control(dict(op="mobile_status")))["enabled"]
        assert not (await service.control(dict(op="mobile_check")))["configured"]
        assert not (m.ROOT / "phone.key").exists()
        closed()
        state = await service.control(dict(op="mobile_begin", address="127.0.0.1"))
        url = state["url"]
        assert state["qr"].startswith(
            "data:image/png;base64,"
        ) and operator not in m.dump(state)
        trust = ssl.create_default_context(cafile=str(m.ROOT / "phone.pem"))
        async with aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(ssl=trust),
            cookie_jar=aiohttp.CookieJar(unsafe=True),
        ) as client:
            headers = {"Origin": url[:-1], "X-Loomfleet-Phone": secrets.token_hex(32)}

            async def post(op="board", status=200, auth=None, **params):
                async with client.post(
                    url + "phone",
                    headers=headers if auth is None else auth,
                    json=dict(op=op, **params),
                ) as r:
                    assert r.status == status, (r.status, op)
                    text = await r.text()
                    assert operator not in text and str(m.ROOT) not in text
                    if op == "pair" and status == 200:
                        cookie = r.cookies[mobile.COOKIE]
                        assert (
                            cookie["secure"]
                            and cookie["httponly"]
                            and cookie["samesite"] == "Strict"
                        )
                    return await r.json()

            for path in ("", "phone.js", "ui.js", "phone.css", "mark.svg"):
                async with client.get(url + path) as r:
                    assert r.status == 200 and r.headers["Cache-Control"] == "no-store"
                    assert (
                        "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]
                    )
            for path in (
                "app.js",
                "queue.js",
                "limits.js",
                "workers.js",
                "common.js",
                "settings.json",
                "index.html",
                "pair-phone.js",
                "v1",
                "control",
            ):
                async with client.get(url + path) as r:
                    assert r.status == 404
            for auth in (
                {"Authorization": "Bearer " + operator},
                {**headers, "Origin": "https://example.com"},
                {**headers, "Host": "other.test"},
                {**headers, "X-Forwarded-For": "127.0.0.1"},
            ):
                await post(auth=auth, status=403)
            assert await post() == {"paired": False}
            challenge = await post("pair", name="Test phone")
            await service.control(
                dict(
                    op="mobile_approve",
                    code=challenge["code"],
                    window=state["window"],
                    workers=[uid],
                )
            )
            board = await post()
            assert board["paired"] and board["runs"] == []
            await post("settings", status=403)
            await post(
                "board",
                status=401,
                auth={**headers, "X-Loomfleet-Phone": secrets.token_hex(32)},
            )
            run = await post(
                "start", mode="sample", workers=[uid], nonce=secrets.token_hex(16)
            )
            assert (await post(id=run["id"]))["detail"]["sample"]
            await post("cancel", id=run["id"])
            assert (await post(id=run["id"]))["detail"]["status"] == "cancelled"
            await post("leave")
            assert await post() == {"paired": False}
        await service.prune()
        closed()
        await service.control(dict(op="mobile_begin", address="127.0.0.1"))
        await service.control(dict(op="mobile_stop"))
        closed()
        await service.close()

    asyncio.run(exercise())
