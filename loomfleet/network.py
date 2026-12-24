"""Local address selection. Invitation creation never waits for multicast DNS."""

import ipaddress
import os
import re
import socket

import ifaddr


def validate_host(host):
    if (
        not isinstance(host, str)
        or not host
        or len(host) > 253
        or not host.isascii()
        or any(c.isspace() for c in host)
    ):
        raise ValueError("Expected a DNS name or IP address without port")
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        if not all(
            re.fullmatch("[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", part)
            for part in host.rstrip(".").split(".")
        ):
            raise ValueError("Expected a DNS name or IP address without port") from None
        return host


def addresses():
    bound = os.getenv("LOOM_BIND", "")
    if bound and bound not in ("0.0.0.0", "::"):
        return [validate_host(bound)]
    try:
        adapters = ifaddr.get_adapters()
    except OSError:
        return []
    found = []
    for adapter in adapters:
        for item in adapter.ips:
            if not item.is_IPv4:
                continue
            address = ipaddress.ip_address(item.ip)
            if address.is_loopback or address.is_link_local or address.is_unspecified:
                continue
            if address.is_private and item.ip not in found:
                found.append(item.ip)
    return found


def hosts(endpoint):
    if endpoint:
        return [validate_host(endpoint)]
    options = addresses()[:1]
    if options == ["127.0.0.1"]:
        return options
    try:
        options.append(validate_host(socket.gethostname()))
    except ValueError:
        pass
    if not options:
        raise ValueError("No usable address. Set a reachable host in settings.")
    return list(dict.fromkeys(options))
