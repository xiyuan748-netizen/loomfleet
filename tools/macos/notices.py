"""Keep third-party license files in the distributable beside the frozen code."""

import importlib.metadata
import sys
from pathlib import Path

ROOT = Path(sys.argv[1])
MODULES = (
    "aiohttp aiohappyeyeballs aiosignal attrs cffi cryptography defusedxml "
    "frozenlist idna ifaddr multidict portalocker propcache pycparser "
    "pyinstaller segno typing_extensions yarl"
)
for package in MODULES.split():
    dist = importlib.metadata.distribution(package)
    out = ROOT / (package + "-" + dist.version)
    out.mkdir(parents=True, exist_ok=True)
    for item in dist.files:
        if item.name.upper().startswith(("LICENSE", "COPYING", "NOTICE", "AUTHORS")):
            (out / item.name).write_bytes(dist.locate_file(item).read_bytes())
    if not any(out.iterdir()):
        raise ValueError(f"Review license for {package}.")
stdlib = (
    Path(sys.base_prefix)
    / "lib"
    / f"python{sys.version_info.major}.{sys.version_info.minor}"
)
(ROOT / "CPython.txt").write_bytes((stdlib / "LICENSE.txt").read_bytes())
