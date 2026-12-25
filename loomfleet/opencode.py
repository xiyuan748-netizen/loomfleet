"""One-shot, text-only OpenCode CLI adapter for a consenting worker."""

import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

from .opencode_errors import OpenCodeError, classify, version_number

_MODEL = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}/[A-Za-z0-9][A-Za-z0-9_.:/-]{0,159}"
)
_SETTINGS = (
    "model",
    "small_model",
    "provider",
    "enabled_providers",
    "disabled_providers",
)
_QUOTED = r'"(?:[^"\\]|\\.)*"'
_COMMENTS = re.compile(_QUOTED + r"|//[^\r\n]*|/\*[\s\S]*?\*/")
_COMMAS = re.compile(_QUOTED + r"|,(?=\s*[\]}])")


def valid_model(value):
    return isinstance(value, str) and bool(_MODEL.fullmatch(value))


def executable():
    """Discovery never starts the CLI or inspects its account/configuration."""
    home = Path.home()
    paths = [Path(p) for p in os.get_exec_path() if os.path.isabs(p)]
    paths.extend((home / ".opencode/bin", home / ".local/bin"))
    names = (
        ("opencode.exe", "opencode.cmd", "opencode.bat")
        if os.name == "nt"
        else ("opencode",)
    )
    for directory in dict.fromkeys(paths):
        # An explicit path also avoids implicit current-directory search on Windows.
        for name in names:
            found = shutil.which(str(directory / name))
            if found:
                return found
    if sys.platform == "darwin":
        for root in (home / "Applications", Path("/Applications")):
            found = shutil.which(str(root / "OpenCode.app/Contents/MacOS/opencode-cli"))
            if found:
                return found
    return None


def _settings(raw):
    """Read the provider subset of the worker's JSON/JSONC configuration."""

    def clean(match):
        token = match.group()
        return token if token.startswith('"') else " "

    data = json.loads(_COMMAS.sub(clean, _COMMENTS.sub(clean, raw)))
    if not isinstance(data, dict):
        raise TypeError
    return {key: data[key] for key in _SETTINGS if key in data}


def _merge(dst, src):
    for key, value in src.items():
        if isinstance(value, dict) and isinstance(dst.get(key), dict):
            _merge(dst[key], value)
        else:
            dst[key] = value


def _worker_settings(home):
    root = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / "opencode"
    files = [root / name for name in ("config.json", "opencode.json", "opencode.jsonc")]
    explicit = os.environ.get("OPENCODE_CONFIG")
    if explicit:
        path = Path(explicit).expanduser()
        if not path.is_absolute() or not path.is_file():
            raise ValueError
        files.append(path)
    custom = os.environ.get("OPENCODE_CONFIG_DIR")
    if custom:
        directory = Path(custom).expanduser()
        if not directory.is_absolute() or not directory.is_dir():
            raise ValueError
        files.extend(directory / name for name in ("opencode.json", "opencode.jsonc"))
    config = {}
    for path in dict.fromkeys(files):
        if not path.exists():
            continue
        if (
            not path.is_absolute()
            or not path.is_file()
            or path.stat().st_size > 1048576
        ):
            raise ValueError
        _merge(config, _settings(path.read_text(encoding="utf-8-sig")))
    inline = os.environ.get("OPENCODE_CONFIG_CONTENT")
    if inline:
        _merge(config, _settings(inline))
    return config


def environment(tmp, model="", *, probe=False, web_search=False):
    """Keep native provider auth on this worker, but start a clean task profile."""
    home = Path.home()
    config = {} if probe else _worker_settings(home)
    if model:
        if not valid_model(model):
            raise ValueError
        config["model"] = model
    deny = {"*": "deny"}
    if web_search and not probe:
        deny["websearch"] = "allow"
    config.update(
        autoupdate=False,
        snapshot=False,
        share="disabled",
        permission=deny,
        formatter=False,
        lsp=False,
        agent={
            "loomfleet": {
                "mode": "primary",
                "permission": deny,
                "prompt": "Only use websearch. Return only the requested JSON object."
                if web_search and not probe
                else "Return only the requested JSON object. Do not use tools.",
            }
        },
    )
    # No inherited session/attach flags, global MCP servers, project instructions
    # or external plugins. OpenCode itself handles credentials and provider env.
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("OPENCODE_", "LOOM_"))
        or k in ("OPENCODE_API_KEY", "OPENCODE_AUTH_CONTENT")
    }
    private = tmp / "profile"
    private.mkdir(mode=0o700)
    if probe:
        # Version and help need neither the operator's data nor provider keys.
        env = {
            k: v
            for k, v in env.items()
            if k.upper()
            in (
                "PATH",
                "PATHEXT",
                "SYSTEMROOT",
                "WINDIR",
                "COMSPEC",
                "LANG",
                "TMP",
                "TEMP",
                "TMPDIR",
                "LC_ALL",
            )
        }
        env.update(
            XDG_DATA_HOME=str(private / "data"),
            XDG_STATE_HOME=str(private / "state"),
            XDG_CACHE_HOME=str(private / "cache"),
        )
    env.update(
        HOME=str(private),
        USERPROFILE=str(private),
        XDG_CONFIG_HOME=str(private / ".config"),
        XDG_DATA_HOME=env.get("XDG_DATA_HOME") or str(home / ".local/share"),
        XDG_STATE_HOME=env.get("XDG_STATE_HOME") or str(home / ".local/state"),
        XDG_CACHE_HOME=env.get("XDG_CACHE_HOME") or str(home / ".cache"),
        OPENCODE_DB=str(private / "task.db"),
        OPENCODE_CONFIG_CONTENT=json.dumps(
            config, ensure_ascii=False, separators=(",", ":")
        ),
        OPENCODE_PERMISSION=json.dumps(deny),
        OPENCODE_PURE="true",
        OPENCODE_DISABLE_AUTOUPDATE="true",
        OPENCODE_DISABLE_MODELS_FETCH="true",
        OPENCODE_DISABLE_PROJECT_CONFIG="true",
        OPENCODE_DISABLE_CLAUDE_CODE="true",
        OPENCODE_DISABLE_EXTERNAL_SKILLS="true",
        OPENCODE_DISABLE_LSP_DOWNLOAD="true",
        OPENCODE_DISABLE_AUTOCOMPACT="true",
        OPENCODE_DISABLE_PRUNE="true",
        OPENCODE_DISABLE_SHARE="true",
        OPENCODE_EXPERIMENTAL_DISABLE_FILEWATCHER="true",
    )
    if web_search and not probe:
        env["OPENCODE_ENABLE_EXA"] = "true"
    return env


def answer(stream, *, web_search=False):
    """Only return a finished assistant reply. Never forward the event stream."""
    invalid = OpenCodeError("INCOMPLETE")
    parts = []
    finished = False
    for line in stream.split("\n"):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except (ValueError, RecursionError):
            raise invalid from None
        if not isinstance(event, dict) or not event:
            raise invalid
        kind = event.get("type")
        part = event.get("part")
        if kind == "error" or "error" in event:
            raise OpenCodeError(classify(line, ""))
        if (
            web_search
            and not finished
            and kind == "tool_use"
            and isinstance(part, dict)
            and part.get("tool") == "websearch"
        ):
            continue
        if kind in ("tool_use", "tool_call", "permission", "question"):
            raise OpenCodeError("TOOLS")
        if kind == "reasoning":
            continue
        if finished or not isinstance(part, dict):
            raise invalid
        if kind == "text" and isinstance(part.get("text"), str):
            parts.append(part["text"])
        elif kind == "step_finish" and part.get("reason") == "stop":
            finished = True
        elif (
            web_search and kind == "step_finish" and part.get("reason") == "tool-calls"
        ):
            parts.clear()
        elif kind != "step_start":
            raise invalid
    if not finished or not parts:
        raise invalid
    text = "".join(parts).strip()
    if text.startswith("```") and text.endswith("```"):
        text = text[3:-3].removeprefix("json").strip()
    try:
        result = json.loads(text)
        if not isinstance(result, dict) or not result:
            raise ValueError
    except (ValueError, RecursionError):
        raise invalid from None
    return text


def _prepare(tmp, model, *, probe=False, web_search=False):
    cli = executable()
    if not cli:
        raise OpenCodeError("MISSING")
    try:
        return cli, environment(tmp, model, probe=probe, web_search=web_search)
    except (OSError, TypeError, ValueError, RuntimeError):
        raise OpenCodeError("CONFIG") from None


def _version(cli, tmp, stop, env, timeout=6):
    from . import node

    raw = node.run_process(
        [cli, "--version"], tmp, "", stop, timeout, env=env, read_limit=1024
    )
    return version_number(raw)


def check_cli():
    """Explicit local action. Never run detection on the hub or during polling."""
    from . import node

    version = ""
    try:
        with tempfile.TemporaryDirectory() as directory:
            tmp = Path(directory)
            stop = threading.Event()
            cli, env = _prepare(tmp, "", probe=True)
            version = _version(cli, tmp, stop, env)
            if not version:
                raise OpenCodeError("VERSION")
            # OpenCode 1.19 writes the successful help screen to stderr.
            help_text = node.run_process(
                [cli, "run", "--help"],
                tmp,
                "",
                stop,
                8,
                env=env,
                read_limit=65536,
                merge_stderr=True,
            )
            if not _REQUIRED_FLAGS.issubset(re.findall(r"--[\w-]+", help_text)):
                raise OpenCodeError("FLAGS", version)
    except OpenCodeError as error:
        return {"ok": False, "message": str(error)}
    except (OSError, ValueError):
        return {"ok": False, "message": str(OpenCodeError("START", version))}
    return {"ok": True, "message": "OpenCode " + version}


_RUN_ARGS = (
    "run",
    "--pure",
    "--agent",
    "loomfleet",
    "--format",
    "json",
    "--title",
    "Loomfleet",
    # Some versions return only UnknownError on stdout. Route their error
    # log to our private stderr sink instead of reading personal log files.
    "--print-logs",
    "--log-level",
    "ERROR",
)
_REQUIRED_FLAGS = frozenset(x for x in _RUN_ARGS if x.startswith("--"))


def infer(prompt, tmp, stop, timeout, model, *, web_search=False):
    from . import mesh, node

    cli, env = _prepare(tmp, model, web_search=web_search)
    started = time.monotonic()

    def on_error(rc, stdout, stderr):
        code = classify(stdout, stderr)
        if code == "FAILED" and rc in (126, 127):
            code = "START"
        return OpenCodeError(code)

    try:
        stream = node.run_process(
            [cli, *_RUN_ARGS],
            tmp,
            prompt,
            stop,
            timeout,
            env=env,
            read_limit=16 * mesh.LIMIT,
            on_error=on_error,
        )
        return answer(stream, web_search=web_search)
    except OpenCodeError as error:
        if stop.is_set():
            raise OpenCodeError("STOPPED") from None
        # Probe only on failure. A version problem must not hide the real error.
        remaining = min(6, timeout - (time.monotonic() - started)) if timeout else 6
        if remaining < 1:
            raise
        try:
            with tempfile.TemporaryDirectory(dir=tmp) as directory:
                probe = Path(directory)
                version = _version(
                    cli, probe, stop, environment(probe, probe=True), remaining
                )
        except (OSError, ValueError):
            version = ""
        raise OpenCodeError(error.code, version) from None
    except node.ToolTimeout:
        raise OpenCodeError("TIMEOUT") from None
    except node.ToolLogLimit:
        raise OpenCodeError("OUTPUT") from None
    except (OSError, ValueError):
        raise OpenCodeError("STOPPED" if stop.is_set() else "START") from None
