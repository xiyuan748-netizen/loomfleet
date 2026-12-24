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


PRIVATE = tuple(
    ipaddress.ip_network(subnet)
    for subnet in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")
)


def hub_code(certificate):
    """An abbreviated SHA-256 certificate fingerprint for out-of-band comparison."""
    import hashlib
    import ssl

    der = ssl.PEM_cert_to_DER_cert(certificate.strip())
    digest = hashlib.sha256(der).hexdigest().upper()
    return "-".join(digest[i : i + 4] for i in range(0, 16, 4))


def interfaces(*, include_public=False):
    """Read local interface metadata only. Never probe other computers."""
    try:
        adapters = ifaddr.get_adapters()
    except OSError:
        return
    for adapter in adapters:
        name = (adapter.name + " " + adapter.nice_name).lower()
        virtual = any(
            marker in name
            for marker in (
                "docker",
                "veth",
                "vmnet",
                "vbox",
                "virbr",
                "utun",
                "bridge",
                "vpn",
                "hyper-v",
                "wsl",
            )
        )
        for item in adapter.ips:
            try:
                address = ipaddress.ip_address(item.ip if item.is_IPv4 else item.ip[0])
                subnet = ipaddress.ip_network(
                    (address, item.network_prefix), strict=False
                )
            except (ValueError, TypeError):
                continue
            if any(address in allowed for allowed in PRIVATE) or (
                include_public and address.is_global and not address.is_multicast
            ):
                yield address, subnet, virtual


def addresses():
    bound = os.getenv("LOOM_BIND", "")
    if bound and bound not in ("0.0.0.0", "::"):
        return [validate_host(bound)]
    options = {}
    for address, _, virtual in interfaces():
        if address.version == 6 and (bound == "0.0.0.0" or not socket.has_ipv6):
            continue
        if address.version == 4 and bound == "::":
            continue
        # Preserve OS order inside each group. Offer physical adapters first.
        options.setdefault(str(address), (virtual, address.version))
    return sorted(options, key=options.get)


def hosts(endpoint):
    if endpoint:
        return [validate_host(endpoint)]
    found = addresses()
    if os.getenv("LOOM_BIND") not in ("", None, "0.0.0.0", "::"):
        return found
    options = found[:6]
    try:
        name = validate_host(socket.gethostname())
        if name.rstrip(".").lower() != "localhost":
            if "." not in name:
                options.append(validate_host(name + ".local"))
            options.append(name)
    except (OSError, ValueError):
        pass
    if not options:
        raise ValueError("No usable address. Set a reachable host in settings.")
    return list(dict.fromkeys(options))[:8]


def nearby_first(hosts):
    """Prefer addresses that share a local subnet without doing DNS lookups."""
    if len(hosts) < 2:
        return list(hosts)
    local = [subnet for _, subnet, _ in interfaces()]

    def distant(host):
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            return True
        return not any(address in subnet for subnet in local)

    return sorted(hosts, key=distant)
