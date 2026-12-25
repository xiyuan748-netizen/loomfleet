"""Project capabilities, immutable content blocks and isolated staged edits."""

import ast
import base64
import datetime
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

from . import filepolicy, limits, worker_policy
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
    now = datetime.datetime.now(datetime.UTC)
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
    m.check(filepolicy.portable(p), "Blocked or private path.")
    return p


def member(root, p):
    x = filepolicy.project_root(root)
    filepolicy.enforce(x, p)
    for n in relative(p).split("/"):
        x = x / n
        m.check(not filepolicy.linked(x), "Links are not supported.")
    m.check(x.resolve() == x and x.is_file(), "Expected a regular file.")
    return x


def block(d, cache_root=None):
    m.check(isinstance(d, str) and re.fullmatch("[a-f0-9]{64}", d), "bad digest")
    return (m.ROOT / "blocks" if cache_root is None else cache_root) / d[:2] / d


def cache(data, d, cache_root=None):
    path = block(d, cache_root)
    if (
        not path.exists()
        or path.stat().st_size != len(data)
        or m.sha(path.read_bytes()) != d
    ):
        m.atomic(path, data)
    return path


def checked_block(d):
    path = block(d)
    m.check(path.stat().st_size <= CHUNK, "Damaged block. Resubmit the original file.")
    data = path.read_bytes()
    m.check(m.sha(data) == d, "Damaged block. Resubmit the original file.")
    return data


def validate_manifest(manifest, *, max_files=10000, max_blocks=32768):
    m.check(
        isinstance(manifest, dict) and len(manifest) <= max_files,
        "File count exceeds limit.",
    )
    seen = set()
    count = 0
    for p, ds in manifest.items():
        k = filepolicy.normalize(relative(p))
        m.check(k not in seen, "Colliding filenames.")
        seen.add(k)
        m.check(isinstance(ds, list), "Invalid file manifest.")
        count += len(ds)
        m.check(count <= max_blocks, "Bundle exceeds block limit.")
        for digest in ds:
            block(digest)
    return count


def pack(root, paths, *, max_files=10000, max_blocks=32768, cache_root=None):
    manifest = {}
    seen = set()
    count = 0
    m.check(len(paths) <= max_files, "Too many files in one bundle.")
    for p in sorted(paths):
        k = filepolicy.normalize(relative(p))
        m.check(k not in seen, "Colliding filenames.")
        seen.add(k)
        f = member(root, p)
        before = f.stat()
        m.check(
            before.st_size <= CHUNK * (max_blocks - count),
            "Bundle exceeds block limit.",
        )
        ds = []
        with f.open("rb") as src:
            while data := src.read(CHUNK):
                count += 1
                m.check(count <= max_blocks, "Bundle exceeds block limit.")
                d = m.sha(data)
                cache(data, d, cache_root)
                ds.append(d)
        after = f.stat()
        m.check(
            (before.st_ino, before.st_mtime_ns, before.st_size)
            == (after.st_ino, after.st_mtime_ns, after.st_size),
            "Input changed during preparation. Resubmit the task.",
        )
        manifest[p] = ds
    m.check(
        len(m.dump(manifest).encode()) < 12 * m.LIMIT,
        "Split this bundle into smaller tasks.",
    )
    return manifest


@lru_cache(maxsize=8)
def _allowed_blocks(path, signature):
    manifest = json.loads(path.read_text(encoding="utf-8"))
    return frozenset(d for ds in manifest.values() for d in ds)


def allowed_blocks(run):
    path = m.folder(run) / "manifest.json"
    st = path.stat()
    return _allowed_blocks(
        path, (st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    )


def project_files(root):
    root = filepolicy.project_root(root)
    patterns = filepolicy.rules(root)

    def onerror(err):
        raise err

    for d, dirs, files in os.walk(root, onerror=onerror):
        rel = Path(d).relative_to(root)
        dirs[:] = [
            n
            for n in sorted(dirs)
            if filepolicy.portable((rel / n).as_posix())
            and not filepolicy.excluded((rel / n).as_posix(), patterns)
            and not filepolicy.linked(Path(d) / n)
        ]
        for name in sorted(files):
            p = (rel / name).as_posix()
            f = Path(d) / name
            if (
                filepolicy.portable(p)
                and not filepolicy.excluded(p, patterns)
                and not filepolicy.linked(f)
                and f.is_file()
            ):
                yield p


def prepare_data(root, a):
    from .recipes import BUILTINS

    m.check(names([a.get("recipe")]), "Choose a valid tool.")
    paths = list(project_files(root)) if a.get("clone") else a.get("files", [])
    m.check(
        isinstance(paths, list) and all(isinstance(p, str) for p in paths),
        "Invalid list of files.",
    )
    if a["recipe"] == "lookup":
        from . import lookup

        lookup.check(a, paths)
    m.check(
        paths or a["recipe"] not in BUILTINS,
        "Select input files before running this tool.",
    )
    return root, paths, pack(root, paths)


def prepare(r, a, prepared=None):
    root, paths, manifest = (
        prepared if prepared is not None else prepare_data(r["root"], a)
    )
    m.check(
        root == r["root"], "Project changed during preparation. Resubmit this task."
    )
    r.update(recipe=a["recipe"], files=paths, clone=bool(a.get("clone")))
    if r["recipe"] == "lookup":
        r.update(lookup=a["lookup"], sum_values=a.get("sum_values", False))
    m.storefiles(r, "manifest", manifest)


def transfer(r, j, a):
    d = a["digest"]
    block(d)
    if a["op"] == "download":
        m.check(d in allowed_blocks(r), "out of scope")
        return {"data": base64.b64encode(checked_block(d)).decode()}
    data = base64.b64decode(a["data"], validate=True)
    m.check(len(data) <= CHUNK and m.sha(data) == d, "damaged block")
    known = j.setdefault("uploaded", {})
    m.check(d in known or len(known) < 8192, "output block limit")
    cache(data, d)
    known[d] = len(data)
    return {}


def materialize(root, manifest, get):
    validate_manifest(manifest)
    for p, ds in manifest.items():
        f = root / relative(p)
        f.parent.mkdir(parents=True, exist_ok=True)
        with f.open("xb") as dst:
            for d in ds:
                data = get(d)
                m.check(len(data) <= CHUNK and m.sha(data) == d, "bad checksum")
                dst.write(data)


def finish(r, j, x):
    manifest = x["manifest"]
    authorized = j.get("uploaded", {})
    validate_manifest(manifest, max_files=1000, max_blocks=8192)
    m.check(
        all(d in authorized for ds in manifest.values() for d in ds), "Invalid output."
    )
    summary = str(x["summary"])[:4096]
    location = m.folder(r) / ("result-" + j["lease"])
    tmp = m.folder(r) / (".receiving-" + m.uid())
    tmp.mkdir()
    try:
        materialize(tmp, manifest, lambda d: block(d).read_bytes())
        tmp.replace(location)
    finally:
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)
    m.storefiles(r, "output", manifest)
    r.update(
        status="done",
        summary=summary,
        artifacts=list(manifest),
        result_dir=location.name,
    )
    j.pop("uploaded", None)


def grant(a):
    node = a["node"]
    m.check(
        node in m.S["nodes"] and not m.S["nodes"][node].get("revoked"), "unknown node"
    )
    policy = limits.current(m.S)
    permanent = a.get("permanent", False)
    m.check(type(permanent) is bool, "Choose an explicit grant duration.")
    if permanent:
        m.check(
            "ttl" not in a and not policy["grant_hours"],
            "Enable permanent grants in Permissions & limits first.",
        )
        expiry = None
    else:
        ttl = a.get("ttl", 3600)
        maximum = (policy["grant_hours"] or limits.DATE_HOURS) * 3600
        m.check(
            type(ttl) is int and 1 <= ttl <= maximum,
            "Grant duration exceeds the configured range.",
        )
        expiry = m.now() + ttl
    resources = a.get("resources", [])
    m.check(
        isinstance(resources, list)
        and all(
            rid in m.S["runs"] and m.S["runs"].peek(rid)["root"] == m.S["project"]
            for rid in resources
        ),
        "Only runs belonging to this project can be shared.",
    )
    m.check(
        not a.get("test") or (a["test"] != "lookup" and names([a["test"]])),
        "Unknown test.",
    )
    files = a["files"]
    m.check(
        isinstance(files, list)
        and all(isinstance(p, str) for p in files)
        and len(files) == len(set(files)),
        "Choose distinct files.",
    )
    m.readset(m.S["project"], files)
    writes = a.get("write", [])
    m.check(
        isinstance(writes, list) and all(isinstance(p, str) for p in writes),
        "Invalid write targets.",
    )
    m.check(
        limits.permits(len(set(files + writes)), policy["files"]),
        "Too many grant paths.",
    )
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
        expires=expiry,
        permanent=permanent,
        input_limits=limits.effective_files(m.S, policy),
        runs=[],
        resources=a.get("resources", []),
        test=a.get("test"),
    )
    return {"grant": grant_id}


def access(a, node):
    g = m.S.get("grants", {}).get(a.get("grant"))
    m.check(
        g
        and node in m.S["nodes"]
        and not m.S["nodes"][node].get("revoked")
        and g["node"] == node
        and limits.grant_active(g, m.now())
        and g["root"] == m.S["project"],
        "missing or expired grant",
    )
    tool = a["tool"]
    m.check(
        worker_policy.permits(
            m.S["nodes"][node], "mcp:" + tool.removeprefix("remote_")
        ),
        "Tool disabled by hub policy",
    )
    root = g["root"]
    paths = g["files"]
    scope = limits.effective_files(m.S, g.get("input_limits"))
    m.check(
        limits.permits(len(set(paths + g["write"])), scope["files"]),
        "Grant exceeds file limit.",
    )
    if tool == "remote_list_files":
        return paths
    if tool == "remote_get_structure":
        return {p: m.safe(root, p).stat().st_size for p in paths}
    if tool == "remote_read_file":
        p = a["path"]
        m.check(p in paths, "not granted")
        text = m.readset(root, [p], scope)[p]
        return {"text": text, "sha256": m.sha(text.encode())}
    if tool == "remote_search_code":
        q = a["query"].casefold()
        m.check(q, "empty search")
        policy = limits.current(m.S)
        matches = []
        size = 0
        for p, text in m.readset(root, paths, scope).items():
            for i, line in enumerate(text.splitlines(), 1):
                if q in line.casefold():
                    item = dict(
                        path=p, line=i, text=line[: policy["search_chars"] or None]
                    )
                    size += len(m.dump(item).encode()) + 1
                    m.check(
                        size < 16 * m.LIMIT,
                        "Search response too large. Narrow the query.",
                    )
                    matches.append(item)
                    if len(matches) == policy["search_hits"]:
                        return matches
        return matches
    if tool == "remote_apply_patch":
        from . import autodelivery

        if autodelivery.enabled():
            owner = m.S["nodes"][node]
            m.check(
                worker_policy.permits(owner, "automatic")
                and (
                    not g.get("test") or worker_policy.permits(owner, "mcp:run_tests")
                ),
                "Automatic patch delivery disabled by hub policy",
            )
        # Compare and swap a whole text file into a proposal, never write directly.
        edits = a["edits"]
        m.check(edits and set(edits) <= set(g["write"]), "write not granted")
        base = m.readset(root, paths, scope)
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
        autodelivery.enqueue_patch(r, a["grant"], g, edits, base)
        m.S["runs"][r["id"]] = r
        g["runs"].append(r["id"])
        return {"run": r["id"]}
    rid = a["run"]
    m.check(rid in g["runs"] + g["resources"], "not in grant")
    r = m.S["runs"][rid]
    if tool == "remote_preview":
        from .artifacts import handle

        return handle({"op": "preview", "id": rid, "path": a["path"]})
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
            "png": base64.b64encode(b"".join(checked_block(d) for d in ds)).decode()
        }
    if tool == "remote_run_tests" and g.get("test"):
        if r.get("autonomous") and rid in g["runs"]:
            # The signed-off patch already has a verification step attached.
            return {"run": rid, "status": r["status"], "recipe": g["test"]}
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
