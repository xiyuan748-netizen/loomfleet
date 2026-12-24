"""Keep a participating Mac awake without changing system power or lock settings."""

import contextlib
import ctypes
import sys
import threading

from . import mesh as m

_guard = threading.RLock()
_owners = []
_status = ""
_assertions = None


class MacAssertions:
    """Process-owned IOKit assertions. macOS also drops these on a hard exit."""

    def __init__(self):
        cf = ctypes.CDLL(
            "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"
        )
        io = ctypes.CDLL("/System/Library/Frameworks/IOKit.framework/IOKit")
        ptr, word = ctypes.c_void_p, ctypes.c_uint32
        self.string = cf.CFStringCreateWithCString
        self.string.argtypes = [ptr, ctypes.c_char_p, word]
        self.string.restype = ptr
        self.free = cf.CFRelease
        self.free.argtypes = [ptr]
        self.free.restype = None
        self.create = io.IOPMAssertionCreateWithName
        self.create.argtypes = [ptr, word, ptr, ctypes.POINTER(word)]
        self.create.restype = ctypes.c_int32
        self.release = io.IOPMAssertionRelease
        self.release.argtypes = [word]
        self.release.restype = ctypes.c_int32
        self.ids = []

    @contextlib.contextmanager
    def text(self, value):
        # kCFStringEncodingUTF8
        ref = self.string(None, value.encode(), 0x08000100)
        if not ref:
            raise OSError("Cannot create power assertion label.")
        try:
            yield ref
        finally:
            self.free(ref)

    def acquire(self, role):
        try:
            with self.text(f"Loomfleet {role} is running") as label:
                for name in (
                    "PreventUserIdleSystemSleep",
                    "PreventUserIdleDisplaySleep",
                ):
                    handle = ctypes.c_uint32()
                    with self.text(name) as kind:
                        # kIOPMAssertionLevelOn
                        code = self.create(kind, 255, label, ctypes.byref(handle))
                    if code:
                        raise OSError(f"macOS rejected power assertion ({code})")
                    self.ids.append(handle.value)
        except BaseException:
            self.close()
            raise

    def close(self):
        while self.ids:
            self.release(self.ids.pop())


def configure(setting=None):
    """Profile-local preference. Only commands on this Mac can change it."""
    flag = m.ROOT / ".allow-display-sleep"
    if setting is not None:
        m.check(sys.platform == "darwin", "Display controls require macOS.")
        m.check(setting in ("on", "off"), "Expected on or off.")
        if setting == "off":
            m.atomic(flag, "Allow macOS to sleep normally.\n")
        else:
            flag.unlink(missing_ok=True)
    supported = sys.platform == "darwin"
    return dict(supported=supported, enabled=supported and not flag.exists())


def refresh():
    global _assertions, _status
    if sys.platform != "darwin":
        return ""
    with _guard:
        try:
            if not _owners or not configure()["enabled"]:
                if _assertions:
                    _assertions.close()
                    _assertions = None
                _status = "off" if _owners else ""
            elif not _assertions:
                handle = MacAssertions()
                handle.acquire(_owners[0])
                _assertions = handle
                _status = "on"
        except (OSError, AttributeError):
            if _status != "unavailable":
                print(
                    "Loomfleet could not keep the display awake.",
                    file=sys.stderr,
                    flush=True,
                )
            _status = "unavailable"
        return _status


@contextlib.contextmanager
def running(role):
    """The hub and its embedded worker share a single pair of assertions."""
    if sys.platform != "darwin":
        yield
        return
    with _guard:
        _owners.append(role)
        refresh()
    try:
        yield
    finally:
        with _guard:
            _owners.remove(role)
            refresh()
