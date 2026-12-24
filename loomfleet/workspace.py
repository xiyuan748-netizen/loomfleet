"""Project capabilities, immutable content blocks and isolated staged edits."""

import ast
import base64
import datetime
import json
import os
import re
import secrets
import subprocess
import sys
import unicodedata
from pathlib import Path

from . import mesh as m

CHUNK = 256 * 1024


def names(items):
    return [
        s
        for s in items
        if isinstance(s, str) and re.fullmatch("[A-Za-z0-9_-]{1,64}", s)
    ][:128]


def show(path):
    if sys.platform == "win32":
        os.startfile(str(path))
    else:
        subprocess.Popen(
            ["open" if sys.platform == "darwin" else "xdg-open", str(path)]
        )


def certificate():
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "loomfleet.local")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=10))
        .not_valid_after(now + datetime.timedelta(days=730))
        .add_extension(
            x509.SubjectAlternativeName([x509.DNSName("loomfleet.local")]), False
        )
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
        .sign(key, hashes.SHA256())
    )
    m.atomic(m.ROOT / "hub.pem", cert.public_bytes(serialization.Encoding.PEM))
    m.atomic(
        m.ROOT / "hub.key",
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ),
    )


def channel():
    f = m.ROOT / "channel"
    if not f.exists():
        m.atomic(f, secrets.token_urlsafe(32))
    return f.read_text()


def relative(p):
    m.check(
        isinstance(p, str)
        and m.valid(p + ".txt")
        and len(p) < 235
        and all(not n.endswith((" ", ".")) for n in p.split("/")),
        "blocked path",
    )
    m.check(
        Path(p).suffix.lower()
        not in {
            ".pfx",
            ".key",
            ".pem",
            ".p12",
            ".kdbx",
            ".der",
            ".jks",
            ".db",
            ".sqlite",
        },
        "private format",
    )
    return p


def member(root, p):
    x = Path(root)
    for n in relative(p).split("/"):
        x = x / n
        m.check(
            not x.is_symlink() and not getattr(x, "is_junction", lambda: False)(),
            "links forbidden",
        )
    m.check(x.resolve() == x and x.is_file(), "expected plain file")
    return x


def block(d):
    m.check(isinstance(d, str) and re.fullmatch("[a-f0-9]{64}", d), "bad digest")
    return m.ROOT / "blocks" / d[:2] / d


def pack(root, paths):
    manifest = {}
    seen = set()
    for p in sorted(paths):
        k = unicodedata.normalize("NFC", p).casefold()
        m.check(k not in seen, "colliding filenames")
        seen.add(k)
        f = member(root, p)
        ds = []
        with f.open("rb") as src:
            while data := src.read(CHUNK):
                d = m.sha(data)
                if not block(d).exists():
                    m.atomic(block(d), data)
                ds.append(d)
        manifest[p] = ds
    m.check(
        len(m.dump(manifest).encode()) < 12 * m.LIMIT,
        "split this bundle into smaller tasks",
    )
    return manifest


def project_files(root):
    for d, dirs, files in os.walk(root):
        rel = Path(d).relative_to(root)
        dirs[:] = [
            n
            for n in dirs
            if m.valid((rel / n / "x.txt").as_posix())
            and not (Path(d) / n).is_symlink()
            and not getattr(Path(d) / n, "is_junction", lambda: False)()
        ]
        for name in files:
            p = (rel / name).as_posix()
            try:
                member(root, p)
            except ValueError:
                continue
            yield p


def prepare(r, a):
    m.check(names([a["recipe"]]), "invalid recipe")
    paths = list(project_files(r["root"])) if a.get("clone") else a.get("files", [])
    manifest = pack(r["root"], paths)
    r.update(recipe=a["recipe"], files=paths, clone=bool(a.get("clone")))
    m.storefiles(r, "manifest", manifest)


def transfer(r, j, a):
    d = a["digest"]
    path = block(d)
    if a["op"] == "download":
        m.check(
            any(d in ds for ds in m.loadfiles(r, "manifest").values()), "out of scope"
        )
        return {"data": base64.b64encode(path.read_bytes()).decode()}
    data = base64.b64decode(a["data"], validate=True)
    m.check(len(data) <= CHUNK and m.sha(data) == d, "damaged block")
    known = j.setdefault("uploaded", {})
    m.check(len(known) < 8192, "output block limit")
    if not path.exists():
        m.atomic(path, data)
    known[d] = len(data)
    return {}


def materialize(root, manifest, get):
    for p, ds in manifest.items():
        f = root / relative(p)
        f.parent.mkdir(parents=True, exist_ok=True)
        with f.open("xb") as dst:
            for d in ds:
                data = get(d)
                m.check(m.sha(data) == d, "bad checksum")
                dst.write(data)


def finish(r, j, x):
    manifest = x["manifest"]
    authorized = j.get("uploaded", {})
    m.check(
        len(manifest) <= 1000
        and sum(len(ds) for ds in manifest.values()) <= 8192
        and all(d in authorized for ds in manifest.values() for d in ds),
        "invalid output",
    )
    location = m.folder(r) / ("result-" + j["lease"])
    materialize(location, manifest, lambda d: block(d).read_bytes())
    m.storefiles(r, "output", manifest)
    r.update(status="done", summary=str(x["summary"])[:4096], artifacts=list(manifest))
    j.pop("uploaded", None)


def grant(a):
    node = a["node"]
    m.check(
        node in m.S["nodes"] and not m.S["nodes"][node].get("revoked"), "unknown node"
    )
    files = a["files"]
    m.readset(m.S["project"], files)
    writes = a.get("write", [])
    for p in writes:
        f = m.safe(m.S["project"], p)
        m.check(
            not f.exists() or p in files, "include existing write targets in --files"
        )
    grant_id = m.uid()
    m.S.setdefault("grants", {})[grant_id] = dict(
        node=node,
        files=files,
        write=writes,
        root=m.S["project"],
        expires=m.now() + min(86400, int(a.get("ttl", 3600))),
        runs=[],
        resources=a.get("resources", []),
        test=a.get("test"),
    )
    return {"grant": grant_id}


def access(a, node):
    g = m.S.get("grants", {}).get(a.get("grant"))
    m.check(
        g
        and g["node"] == node
        and g["expires"] > m.now()
        and g["root"] == m.S["project"],
        "missing or expired grant",
    )
    tool = a["tool"]
    root = g["root"]
    paths = g["files"]
    if tool == "remote_list_files":
        return paths
    if tool == "remote_get_structure":
        return {p: m.safe(root, p).stat().st_size for p in paths}
    if tool == "remote_read_file":
        p = a["path"]
        m.check(p in paths, "not granted")
        text = m.readset(root, [p])[p]
        return {"text": text, "sha256": m.sha(text.encode())}
    if tool == "remote_search_code":
        q = a["query"].casefold()
        m.check(q, "empty search")
        return [
            dict(path=p, line=i, text=line[:500])
            for p, text in m.readset(root, paths).items()
            for i, line in enumerate(text.splitlines(), 1)
            if q in line.casefold()
        ][:100]
    if tool == "remote_apply_patch":
        # Compare and swap a whole text file into a proposal, never write directly.
        edits = a["edits"]
        m.check(edits and set(edits) <= set(g["write"]), "write not granted")
        base = m.readset(root, paths)
        for p in edits:
            expected = m.sha(base[p].encode()) if p in base else "new"
            m.check(
                a["base"][p] == expected
                and (p in base or not m.safe(root, p).exists()),
                "stale base",
            )
        r = dict(
            id=m.uid(),
            goal="Patch · " + str(a.get("note", "workspace"))[:120],
            root=root,
            status="ready",
            created=m.now(),
            mode="proposal",
            engine="MCP",
            files=paths,
            parts=[],
            summary="Awaiting owner merge",
            error="",
            auto=False,
            round=0,
        )
        m.storefiles(r, "base", base)
        m.deliver(r, edits)
        m.S["runs"][r["id"]] = r
        g["runs"].append(r["id"])
        return {"run": r["id"]}
    rid = a["run"]
    m.check(rid in g["runs"] + g["resources"], "not in grant")
    r = m.S["runs"][rid]
    if tool == "remote_get_diff":
        return m.admin({"op": "diff", "id": rid})
    if tool == "remote_get_logs":
        return {
            "status": r["status"],
            "parts": r["parts"],
            "summary": r["summary"],
            "error": r["error"],
        }
    if tool == "remote_screenshot":
        path = a["path"]
        ds = m.loadfiles(r, "output")[path]
        m.check(
            path.lower().endswith(".png") and len(ds) <= 16,
            "only PNG artifacts <= 4 MiB",
        )
        return {
            "png": base64.b64encode(
                b"".join(block(d).read_bytes() for d in ds)
            ).decode()
        }
    if tool == "remote_run_tests" and g.get("test"):
        m.check(
            rid in g["runs"] and r["status"] == "ready" and not r.get("verify"),
            "only one test request per fresh proposal",
        )
        stage_test(r, g["test"])
        r.update(review="MCP proposal", verify=g["test"], status="working")
        return {"queued": rid, "recipe": g["test"]}
    if tool == "remote_run_tests":
        files = m.loadfiles(r, "base")
        files.update(m.loadfiles(r, "edits"))
        checked = []
        for p, s in files.items():
            if p.endswith(".py"):
                ast.parse(s)
                checked.append(p)
            if p.endswith(".json"):
                json.loads(s)
                checked.append(p)
        return {
            "type": "syntax",
            "checked": checked,
            "skipped": sorted(set(files) - set(checked)),
        }
    raise ValueError("unknown workspace operation")


def stage_test(r, name):
    m.check(names([name]), "invalid test name")
    snapshot = m.loadfiles(r, "base")
    snapshot.update(m.loadfiles(r, "edits"))
    stage = m.folder(r) / ("check-" + m.uid())
    stage.mkdir()
    for p, body in snapshot.items():
        m.atomic(m.safe(stage, p), body)
    m.storefiles(r, "manifest", pack(stage, snapshot))
    r["recipe"] = name
    m.schedule(r, "recipe", "Verify staged files", engine="builtin")
