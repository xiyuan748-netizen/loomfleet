"""Launch the same engine and keep the distribution's Python isolation flags."""

import sys


def command():
    if getattr(sys, "frozen", False):
        return [sys.executable]
    options = []
    if sys.flags.isolated:
        options.append("-I")
    if sys.dont_write_bytecode:
        options.append("-B")
    if sys.flags.utf8_mode:
        options.extend(["-X", "utf8"])
    return [sys.executable, *options, "-m", "loomfleet"]
