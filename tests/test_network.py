"""Exercise multi-NIC pairing without contacting the network."""

from types import SimpleNamespace

import pytest

from loomfleet import network


def adapter(name, *addresses):
    ips = [
        SimpleNamespace(
            ip=host if ":" not in host else (host, 0, 0),
            is_IPv4=":" not in host,
            network_prefix=64 if ":" in host else 24,
        )
        for host in addresses
    ]
    return SimpleNamespace(ips=ips, name=name, nice_name=name)


@pytest.fixture
def devices(monkeypatch):
    monkeypatch.delenv("LOOM_BIND", raising=False)
    monkeypatch.setattr(network.socket, "has_ipv6", True)
    monkeypatch.setattr(network.socket, "gethostname", lambda: "studio")
    monkeypatch.setattr(
        network.ifaddr,
        "get_adapters",
        lambda: [
            adapter("lo", "127.0.0.1", "::1"),
            adapter("bridge1", "172.16.1.1"),
            adapter("en0", "192.168.20.8", "fe80::1", "fd11::a", "169.254.4.8"),
            adapter("en1", "10.2.1.70", "203.0.113.1", "2001:db8::2"),
        ],
    )


def test_lan_order_and_visibility(devices):
    assert network.hosts("") == [
        "192.168.20.8",
        "10.2.1.70",
        "fd11::a",
        "172.16.1.1",
        "studio.local",
        "studio",
    ]
    assert network.hosts("example.org") == ["example.org"]
    assert network.hosts("2001:db8::a") == ["2001:db8::a"]
    original = ["10.3.1.2", "office.local", "192.168.20.50", "fd11::3"]
    assert network.nearby_first(original) == [*original[2:], *original[:2]]


def test_explicit_bind_and_hostname_fallback(monkeypatch, devices):
    monkeypatch.setenv("LOOM_BIND", "127.0.0.1")
    assert network.hosts("") == ["127.0.0.1"]
    monkeypatch.setenv("LOOM_BIND", "::1")
    assert network.hosts("") == ["::1"]
    monkeypatch.setenv("LOOM_BIND", "::")
    assert network.addresses() == ["fd11::a"]
    monkeypatch.setenv("LOOM_BIND", "0.0.0.0")
    assert "fd11::a" not in network.addresses()
    monkeypatch.setattr(network.ifaddr, "get_adapters", lambda: [])
    assert network.hosts("") == ["studio.local", "studio"]
    monkeypatch.setattr(network.socket, "gethostname", lambda: "localhost")
    with pytest.raises(ValueError, match="address"):
        network.hosts("")


def test_ticket_address_limit_and_deduplication(monkeypatch, devices):
    many = [adapter("en0", *(f"10.0.0.{i}" for i in range(1, 20)))]
    monkeypatch.setattr(network.ifaddr, "get_adapters", lambda: many + many)
    options = network.hosts("")
    assert len(set(options)) == len(options) == 8
