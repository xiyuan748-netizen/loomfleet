"""Keep local interpreter and source checkout paths out of the redistributable."""

import importlib
import json
import re
import sys
import sysconfig
from pathlib import Path


def config(target):
    name = sysconfig._get_sysconfigdata_name()
    values = importlib.import_module(name).build_time_vars
    neutral = {
        k: v.replace(sys.base_prefix, "/usr/local") if isinstance(v, str) else v
        for k, v in values.items()
    }
    target.mkdir(parents=True, exist_ok=True)
    (target / (name + ".py")).write_text(
        f"build_time_vars = {neutral!r}\n", encoding="utf-8"
    )


def clean(target):
    # The bundled subset is not an installed wheel. Its installation receipts
    # and the full wheel's RECORD are not applicable to the frozen files.
    for package in target.glob("*.dist-info"):
        for name in (
            "direct_url.json",
            "uv_cache.json",
            "RECORD",
            "REQUESTED",
            "INSTALLER",
        ):
            (package / name).unlink(missing_ok=True)
        for bom in (package / "sboms").glob("*.cyclonedx.json"):
            # Keep dependency references consistent for locally built Rust crates.
            raw = bom.read_text(encoding="utf-8")
            sanitized = re.sub(
                r'path\+file://[^"]*?/src/rust(?=[/#"])',
                "path+file:///src/rust",
                raw,
            )
            if sanitized != raw:
                json.loads(sanitized)
                bom.write_text(sanitized, encoding="utf-8")


if __name__ == "__main__":
    {"config": config, "clean": clean}[sys.argv[1]](Path(sys.argv[2]))
