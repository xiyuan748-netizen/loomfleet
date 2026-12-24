"""Issue one-time worker invitations and manage them by non-secret references."""

import io
import os
import secrets
import zipfile

from . import mesh as m

MAX_BATCH = 64


def pending():
    """Never return ticket digests, signaling credentials or raw invitations."""
    now = m.now()
    labels = m.S.get("invite_labels", {})
    items = []
    legacy = 0
    for ticket, expires in m.S["tickets"].items():
        if expires <= now:
            continue
        if ticket in labels:
            items.append(dict(reference=labels[ticket], expires=expires))
        else:
            legacy += 1
    items.sort(key=lambda item: (-item["expires"], item["reference"]))
    return dict(items=items, legacy=legacy)


def prune():
    """Drop unused transport keys with their invitations. Keep enrolled peers."""
    now = m.now()
    valid = {k: ttl for k, ttl in m.S["tickets"].items() if ttl > now}
    m.S["tickets"] = valid
    m.S["invite_labels"] = {
        k: v for k, v in m.S.get("invite_labels", {}).items() if k in valid
    }
    if "rtc_keys" in m.S:
        m.S["rtc_keys"] = {
            k: cfg
            for k, cfg in m.S["rtc_keys"].items()
            if cfg.get("node") or cfg["ticket"] in valid
        }


def invalidate(reference):
    m.check(isinstance(reference, str) and reference, "Choose an unused invitation.")
    prune()
    for ticket, label in m.S["invite_labels"].items():
        if label == reference:
            del m.S["tickets"][ticket]
            prune()
            m.event("Invitation expired · " + label)
            return dict(expired=True)
    # A worker can join while the operator is looking at the confirmation.
    return dict(expired=False)


def issue(count=1):
    m.check(type(count) is int and 1 <= count <= MAX_BATCH, "Choose 1–64 invitations.")
    hours = m.limits.current(m.S)["invite_hours"]
    expires = m.now() + hours * 3600
    common = dict(
        hosts=m.network.hosts(m.S["endpoint"]),
        port=m.PORT,
        expires=expires,
        format="loomfleet-invitation-v1",
        cert=(m.ROOT / "hub.pem").read_text(encoding="ascii"),
    )
    signal = os.getenv("LOOM_SIGNAL")
    if signal:
        from cryptography.fernet import Fernet

        common.update(signal=signal, channel=m.ws.channel())

    # References are independent of the credentials. The hub stores a digest
    # for each unused ticket. Prepare the whole archive before changing state.
    prefix = secrets.token_hex(6)
    current = set(m.S.get("invite_labels", {}).values())
    current.update(n.get("invitation") for n in m.S["nodes"].values())
    labels, rtc, files = {}, {}, {}
    for index in range(1, count + 1):
        label = prefix if count == 1 else f"{prefix}-{index:02d}"
        ticket = secrets.token_urlsafe(32)
        digest = m.sha(ticket.encode())
        m.check(
            label not in current
            and digest not in labels
            and digest not in m.S["tickets"],
            "Please create the invitations again.",
        )
        labels[digest] = label
        item = dict(common, ticket=ticket, reference=label)
        if signal:
            key = Fernet.generate_key().decode()
            token = m.uid()
            m.check(
                token not in rtc and token not in m.S.get("rtc_keys", {}),
                "Please try again.",
            )
            rtc[token] = dict(key=key, ticket=digest)
            item.update(rtc_id=token, rtc_key=key)
        files[f"loomfleet-{label}.invite.json"] = m.dump(item).encode()
    if count == 1:
        payload = next(iter(files.values()))
    else:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as archive:
            for name, data in files.items():
                archive.writestr(name, data)
        payload = buf.getvalue()

    prune()
    m.S["tickets"].update(dict.fromkeys(labels, expires))
    m.S["invite_labels"].update(labels)
    if rtc:
        m.S.setdefault("rtc_keys", {}).update(rtc)
    m.event(f"Invitations created · {count} · expire in {hours} h")
    m.save()
    return payload
