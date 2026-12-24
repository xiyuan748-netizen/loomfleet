"""Check hub settings, consent and sizes with synthetic files on loopback.

This command starts one temporary hub, no workers and no model. It never opens
an existing profile or project. A Mac app can be substituted for the checkout.
"""

import argparse
import contextlib
import json
import signal
import sys
import tempfile
from pathlib import Path

from check_team import HOST, Lab, require

MIB = 1024**2
MINIMUM = {
    "grant_hours": 0,
    "phone_hours": 0,
    "invite_hours": 1,
    "phones": 0,
    "workers": 0,
    "parallel": 0,
    "queue_seconds": 0,
    "files": 0,
    "file_bytes": 0,
    "total_bytes": 0,
    "proposal_files": 0,
    "proposal_bytes": 0,
    "catalog": 0,
    "search_hits": 0,
    "search_chars": 0,
}


class Permissions(Lab):
    def settings(self):
        defaults = self.hub("limits", defaults=True)
        require(self.hub("limits") == defaults, "Expected a fresh profile")
        require(defaults.keys() == MINIMUM.keys(), "Review the list of settings")
        maximum = {
            k: 50_000_000 if k.endswith("_hours") else 2**31 - 1 for k in MINIMUM
        }
        self.hub("limits", previous=defaults, values=maximum)
        rejected = 0
        for key, high in maximum.items():
            for value in (high + 1, MINIMUM[key] - 1, True, 1.25, None):
                self.hub("limits", expected=400, values={key: value})
                rejected += 1
        self.hub("limits", expected=400, previous=defaults, values=MINIMUM)
        require(self.hub("limits") == maximum, "An invalid or stale edit took effect")
        self.hub("limits", previous=maximum, values=MINIMUM)
        require(self.hub("board")["limits"] == MINIMUM, "Unexpected saved limits")
        print(
            f"{len(maximum)} settings. Rejected {rejected} invalid edits and a stale save."
        )
        return defaults

    def files(self):
        first, second = self.project / "one.md", self.project / "two.md"
        for path in (first, second):
            path.write_bytes("甲乙丙\n".encode())
        selection = {"node": self.local, "files": [first.name, second.name]}
        self.hub("limits", values={"files": 2, "file_bytes": 10, "total_bytes": 20})
        grant = self.hub("grant", **selection)["grant"]
        for policy in (
            {"total_bytes": 19},
            {"total_bytes": 20, "file_bytes": 9},
            {"file_bytes": 10, "files": 1},
        ):
            self.hub("limits", values=policy)
            self.hub("grant", expected=400, **selection)
        self.hub("workspace", expected=400, grant=grant, tool="remote_list_files")
        self.hub("limits", values=MINIMUM)
        first.write_bytes("甲乙丙丁\n".encode())
        read = {"tool": "remote_read_file", "path": first.name}
        self.hub("workspace", expected=400, grant=grant, **read)
        fresh = self.hub("grant", **selection)["grant"]
        response = self.hub("workspace", grant=fresh, **read)
        require(response["text"] == "甲乙丙丁\n", "Unexpected authorized text")
        for ref in (grant, fresh):
            self.hub("drop", grant=ref)
        print(
            "UTF-8 byte counts, immediate tightening and explicit reauthorization passed."
        )

        snapshot = self.project / "snapshot.txt"
        snapshot.write_bytes(b"x" * (16 * MIB))
        scope = {"node": self.local, "files": [snapshot.name]}
        ref = self.hub("grant", **scope)["grant"]
        self.hub("drop", grant=ref)
        with snapshot.open("ab") as stream:
            stream.write(b"!")
        self.hub("grant", expected=400, **scope)
        snapshot.unlink()
        print("Accepted a 16 MiB text snapshot. Refused one extra byte.")

    def search(self):
        names = [f"sample{i:03d}.txt" for i in range(200)]
        line = "有数量" * 180
        for name in names:
            (self.project / name).write_bytes((line + "\n").encode())
        ref = self.hub("grant", node=self.local, files=names, permanent=True)["grant"]
        search = {"tool": "remote_search_code", "grant": ref, "query": "有数量"}
        full = self.hub("workspace", **search)
        require(
            len(full) == 200 and all(r["text"] == line for r in full), "Missing hits"
        )
        self.hub("limits", values={"search_chars": 9, "search_hits": 11, "catalog": 7})
        subset = self.hub("workspace", **search)
        require(
            len(subset) == 11 and all(r["text"] == line[:9] for r in subset),
            "Search caps",
        )
        require(len(self.hub("catalog")) == 7, "File picker cap")
        self.hub("limits", values=MINIMUM)
        require(set(names) <= set(self.hub("catalog")), "Missing files")
        self.hub("drop", grant=ref)
        self.hub("workspace", expected=400, **search)
        print(
            "Checked 200 files, search results, the file picker and grant revocation."
        )

    def proposals(self):
        paths = [f"new{i}.md" for i in range(31)]
        ref = self.hub("grant", node=self.local, files=[], write=paths)["grant"]

        def submit(size, expected=200, *, full_request=False):
            edits = dict.fromkeys(paths, "")
            params = {
                "grant": ref,
                "tool": "remote_apply_patch",
                "edits": edits,
                "base": dict.fromkeys(paths, "new"),
            }

            def byte_count():
                if full_request:
                    # The full HTTP body uses the Lab client's JSON encoding.
                    return len(self.request_body("workspace", **params))
                # Policy counts only the compact serialized edits.
                return len(json.dumps(edits, separators=(",", ":")).encode())

            edits[paths[0]] = "x" * (size - byte_count())
            require(byte_count() == size, "Incorrect fixture length")
            result = self.hub("workspace", expected=expected, **params)
            if expected == 200:
                run = result["run"]
                require(self.hub("inspect", id=run)["status"] == "ready", "Not staged")
                self.hub("cancel", id=run)

        self.hub("limits", values={"proposal_files": 30, "proposal_bytes": 1000})
        submit(1000, 400)
        self.hub("limits", values={"proposal_files": 31})
        submit(1000)
        submit(1001, 400)
        self.hub("limits", values=MINIMUM)
        submit(4 * MIB, full_request=True)
        submit(4 * MIB + 1, 413, full_request=True)
        require(not any((self.project / p).exists() for p in paths), "Unexpected write")
        self.hub("drop", grant=ref)
        print(
            "Checked proposal counts and sizes, 4 MiB requests and staging without writes."
        )

    def exercise(self):
        self.spawn(
            "hub",
            "hub",
            "--headless",
            "--no-worker",
            "--host",
            HOST,
            "--project",
            str(self.project),
        )
        state = self.wait(lambda s: True, "startup")
        self.local = state["local"]
        defaults = self.settings()
        self.files()
        self.search()
        self.proposals()
        require(self.hub("budget")["total"] == 0, "Unexpected model dispatch")
        require(not self.hub("grants"), "Outstanding grant")
        require(
            self.hub("limits", values=defaults) == defaults, "Cannot restore defaults"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--app", type=Path, help="Use a trusted extracted Loomfleet.app on macOS"
    )
    args = parser.parse_args()
    command = [sys.executable, "-B", "-m", "loomfleet"]
    if args.app:
        exe = args.app.resolve() / "Contents/MacOS/Loomfleet"
        if sys.platform != "darwin" or not exe.is_file():
            parser.error("Choose an extracted Loomfleet.app on macOS.")
        command = [str(exe), "--cli"]

    def interrupt(*_):
        raise SystemExit(1)

    signal.signal(signal.SIGTERM, interrupt)
    with (
        tempfile.TemporaryDirectory(prefix="loomfleet-permissions-") as tmp,
        contextlib.ExitStack() as stack,
    ):
        Permissions(Path(tmp).resolve(), command, stack).exercise()
    print("PASS · No model calls. Temporary profile removed.")


if __name__ == "__main__":
    main()
