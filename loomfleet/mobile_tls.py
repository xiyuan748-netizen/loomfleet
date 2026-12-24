"""Explicit interface, source network and HTTPS identity for the phone console."""

import datetime
import ipaddress
import os
import ssl
from pathlib import Path

from . import network


def _check(ok, message):
    if not ok:
        raise ValueError(message)


def interfaces(*, remote=False):
    """Only offer a specific local interface. No wildcard or automatic public bind."""
    bound = os.getenv("LOOM_BIND", "")
    if bound:
        try:
            worker_ip = ipaddress.ip_address(bound)
        except ValueError:
            # Do not resolve names, or expand a local-only alias.
            return {}
        if worker_ip.is_loopback:
            return {str(worker_ip): ipaddress.ip_network(worker_ip)}
        if getattr(worker_ip, "ipv4_mapped", None) is not None:
            return {}
        bound = str(worker_ip)
    result = {}
    # A second, explicit phone address can sit on a separate interface. Keep
    # the worker bind unchanged. Never override a loopback-only installation.
    phone_ip = os.getenv("LOOM_MOBILE_BIND", "") if remote else ""
    for addr, subnet, _virtual in sorted(
        network.interfaces(include_public=True) if phone_ip else network.interfaces(),
        key=lambda x: (x[2], x[0].version),
    ):
        if phone_ip and str(addr) != phone_ip:
            continue
        if (
            not phone_ip
            and bound
            and bound not in (str(addr), "0.0.0.0" if addr.version == 4 else "::")
        ):
            continue
        if phone_ip or any(
            addr in block and subnet.subnet_of(block) for block in network.PRIVATE
        ):
            result.setdefault(str(addr), subnet)
    return result


def routes():
    """Opt-in peer CIDRs. Never infer trust from the operator's worker endpoint."""
    raw = os.getenv("LOOM_MOBILE_ALLOW", "").strip()
    if not raw:
        return ()
    values = tuple(ipaddress.ip_network(p.strip(), strict=True) for p in raw.split(","))
    _check(
        all(
            net.prefixlen
            and not net.is_multicast
            and not net.is_unspecified
            and not net.is_link_local
            for net in values
        ),
        "Use explicit phone source networks, not a default route.",
    )
    return tuple(dict.fromkeys(values))


def public_scope(networks):
    return any(
        not (
            net.is_loopback
            or any(
                net.version == private.version and net.subnet_of(private)
                for private in network.PRIVATE
            )
        )
        for net in networks
    )


def options():
    result = dict(enabled=False, addresses=list(interfaces()), remote=None)
    try:
        networks = routes()
        if networks:
            choices = [
                ip
                for ip in interfaces(remote=True)
                if any(ipaddress.ip_address(ip).version == n.version for n in networks)
            ]
            result["remote"] = dict(
                networks=list(map(str, networks)),
                addresses=choices,
                name=os.getenv("LOOM_MOBILE_NAME", ""),
                public=public_scope(networks)
                or any(ipaddress.ip_address(ip).is_global for ip in choices),
            )
    except ValueError:
        result["route_error"] = True
    return result


def policy(address, remote):
    choices = interfaces(remote=remote)
    _check(address in choices, "Select a local network address.")
    networks = (choices[address],)
    if remote:
        ip = ipaddress.ip_address(address)
        networks = tuple(n for n in routes() if n.version == ip.version)
        _check(
            networks and (not ip.is_loopback or all(n.is_loopback for n in networks)),
            "Configure allowed phone source networks for this interface.",
        )
    return networks


def port():
    number = int(os.environ.get("LOOM_MOBILE_PORT", "48338"))
    worker = int(os.getenv("LOOM_PORT", "48336"))
    console = int(os.getenv("LOOM_UI", "48335"))
    _check(
        1024 <= number <= 65535 and number not in (worker, console),
        "Choose an unused phone port between 1024 and 65535.",
    )
    return number


def public_port():
    number = int(os.environ.get("LOOM_MOBILE_PUBLIC_PORT", port()))
    _check(1 <= number <= 65535, "Expected a valid published port.")
    return number


def preflight(address=None):
    """Check routed settings without a profile, generated credentials or sockets.

    Only return status codes. Keep local paths, addresses and certificate details
    out of diagnostic reports. Peer routing and phone trust need a separate test.
    """
    result = dict(
        configured=False,
        route="untested",
        sources="missing",
        interface="pending",
        ports="invalid",
        tls="pending",
        scope="unknown",
        workers="unrestricted",
    )
    if os.getenv("LOOM_BIND", "") not in ("", "0.0.0.0", "::"):
        result["workers"] = "bound"
    try:
        public_port()
    except ValueError:
        pass
    else:
        result["ports"] = "valid"
    settings = options()
    if settings.get("route_error"):
        result["sources"] = "invalid"
        return result
    remote = settings.get("remote")
    if not remote:
        return result
    result["sources"] = "set"
    choices = remote["addresses"]
    if address is None and len(choices) == 1:
        address = choices[0]
    if not address and len(choices) > 1:
        result["interface"] = "choose"
        return result
    try:
        _check(isinstance(address, str) and address in choices, "No matching interface")
        networks = policy(address, True)
    except ValueError:
        result["interface"] = "unavailable"
        return result
    ip = ipaddress.ip_address(address)
    if ip.is_loopback:
        result["interface"] = "local_only"
        return result
    result["interface"] = "matched"
    public = public_scope(networks) or ip.is_global
    result["scope"] = "public" if public else "private"
    if result["ports"] != "valid":
        return result
    name, pem, key = [os.getenv("LOOM_MOBILE_" + k) for k in ("NAME", "CERT", "KEY")]
    if not public and not any((name, pem, key)):
        # A local leaf will only be created if the operator opens pairing.
        result["tls"] = "local_leaf"
    elif not (pem and key) or (public and not name):
        result["tls"] = "missing"
        return result
    else:
        try:
            identity(address, remote=True, public=public)
        except ssl.SSLCertVerificationError:
            result["tls"] = "untrusted"
            return result
        except (OSError, ValueError, OverflowError):
            result["tls"] = "invalid"
            return result
        result["tls"] = "verified" if public else "loaded"
    result["configured"] = True
    return result


def generate(address, pem, key_file):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    from . import mesh as m

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Loomfleet Phone")])
    now = datetime.datetime.now(datetime.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=90))
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(address)]), False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
        .add_extension(
            x509.ExtendedKeyUsage([x509.ExtendedKeyUsageOID.SERVER_AUTH]), False
        )
        .sign(key, hashes.SHA256())
    )
    m.atomic(
        key_file,
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ),
    )
    m.atomic(pem, cert.public_bytes(serialization.Encoding.PEM))
    return cert


def check_certificate(pem, host):
    from cryptography import x509

    cert = x509.load_pem_x509_certificate(pem.read_bytes())
    now = datetime.datetime.now(datetime.UTC)
    _check(
        cert.not_valid_before_utc <= now < cert.not_valid_after_utc,
        "Check the dates on the phone certificate.",
    )
    try:
        names = cert.extensions.get_extension_for_class(
            x509.SubjectAlternativeName
        ).value
    except x509.ExtensionNotFound:
        raise ValueError(
            "The phone certificate needs a subject alternative name."
        ) from None
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        matches = host.lower() in [
            item.lower() for item in names.get_values_for_type(x509.DNSName)
        ]
    else:
        matches = address in names.get_values_for_type(x509.IPAddress)
    _check(matches, "Use a phone certificate for this exact name or address.")
    return cert


def check_trust(server, host):
    """Validate the actual served chain against OS or operator-supplied roots, offline."""
    trust = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ca = os.getenv("LOOM_MOBILE_CA")
    if ca:
        trust.load_verify_locations(cafile=ca)
    else:
        trust.load_default_certs()
    client_in, client_out = ssl.MemoryBIO(), ssl.MemoryBIO()
    server_in, server_out = ssl.MemoryBIO(), ssl.MemoryBIO()
    client = trust.wrap_bio(client_in, client_out, server_hostname=host)
    peer = server.wrap_bio(server_in, server_out, server_side=True)
    for _ in range(12):
        try:
            client.do_handshake()
            return
        except ssl.SSLWantReadError:
            server_in.write(client_out.read())
        try:
            peer.do_handshake()
        except ssl.SSLWantReadError:
            pass
        client_in.write(server_out.read())
    raise ValueError("Could not validate the phone certificate chain.")


def identity(ip, *, remote=False, public=False):
    """Never make a root CA. Public traffic requires a verifiable certificate chain."""
    from cryptography.hazmat.primitives import hashes

    address = ipaddress.ip_address(ip)
    host = os.getenv("LOOM_MOBILE_NAME") or ip
    host = network.validate_host(host).lower()
    configured = os.getenv("LOOM_MOBILE_CERT"), os.getenv("LOOM_MOBILE_KEY")
    if public:
        _check(
            all(configured) and os.getenv("LOOM_MOBILE_NAME"),
            "Public phone access requires a trusted HTTPS name, certificate and key.",
        )
    if any(configured) or host != ip:
        _check(all(configured), "Set both LOOM_MOBILE_CERT and LOOM_MOBILE_KEY.")
        pem, key_file = map(Path, configured)
        cert = check_certificate(pem, host)
    else:
        from . import mesh as m

        pem, key_file = m.ROOT / "phone.pem", m.ROOT / "phone.key"
        try:
            cert = check_certificate(pem, ip)
            if not key_file.is_file():
                raise FileNotFoundError()
        except (FileNotFoundError, ValueError):
            cert = generate(address, pem, key_file)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    # A hub started from a desktop must never open an interactive passphrase prompt.
    ctx.load_cert_chain(pem, key_file, password=b"")
    if public:
        _check(
            cert.issuer != cert.subject,
            "Public access requires an issued HTTPS certificate.",
        )
        check_trust(ctx, host)
    external = public_port() if remote else port()
    authority = (f"[{host}]" if ":" in host else host) + (
        f":{external}" if external != 443 else ""
    )
    fingerprint = cert.fingerprint(hashes.SHA256()).hex(":").upper()
    return ctx, dict(
        address=ip,
        remote=remote,
        public=public,
        host=authority,
        url=f"https://{authority}/",
        fingerprint=fingerprint,
        custom=all(configured),
    )


def qr(url):
    import segno

    # A phone URL or short-lived WebRTC offer. Never a login or admin key.
    return segno.make_qr(url, error="m").png_data_uri(scale=6, border=4)
