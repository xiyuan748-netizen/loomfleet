"""One-shot, text-only OpenCode CLI adapter for a consenting worker."""

import json
import os
import re
import shutil
import sys
from pathlib import Path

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


def environment(tmp, model=""):
    """Keep native provider auth on this worker, but start a clean task profile."""
    home = Path.home()
    config = _worker_settings(home)
    if model:
        if not valid_model(model):
            raise ValueError
        config["model"] = model
    deny = {"*": "deny"}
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
                "prompt": "Return only the requested JSON object. Do not use tools.",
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
    return env


def answer(stream):
    """Only return a finished assistant reply. Never forward the event stream."""
    invalid = "OpenCode returned an incomplete reply. Expected one JSON object."
    parts = []
    finished = False
    for line in stream.split("\n"):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except (ValueError, RecursionError):
            raise ValueError(invalid) from None
        if not isinstance(event, dict) or not event:
            raise ValueError(invalid)
        kind = event.get("type")
        part = event.get("part")
        if kind == "error" or "error" in event:
            raise ValueError("OpenCode failed. Check the worker's model and sign-in.")
        if kind in ("tool_use", "tool_call", "permission", "question"):
            raise ValueError("OpenCode tools are disabled for Loomfleet tasks.")
        if kind == "reasoning":
            continue
        if finished or not isinstance(part, dict):
            raise ValueError(invalid)
        if kind == "text" and isinstance(part.get("text"), str):
            parts.append(part["text"])
        elif kind == "step_finish" and part.get("reason") == "stop":
            finished = True
        elif kind != "step_start":
            raise ValueError(invalid)
    if not finished or not parts:
        raise ValueError(invalid)
    text = "".join(parts).strip()
    if text.startswith("```") and text.endswith("```"):
        text = text[3:-3].removeprefix("json").strip()
    try:
        result = json.loads(text)
        if not isinstance(result, dict) or not result:
            raise ValueError
    except (ValueError, RecursionError):
        raise ValueError(invalid) from None
    return text


def infer(prompt, tmp, stop, timeout, model):
    from . import mesh, node

    cli = executable()
    if not cli:
        raise ValueError("OpenCode CLI is missing on this worker.")
    try:
        env = environment(tmp, model)
    except (OSError, TypeError, ValueError, RuntimeError):
        raise ValueError(
            "Check the worker's OpenCode provider and model settings."
        ) from None
    argv = [
        cli,
        "run",
        "--pure",
        "--agent",
        "loomfleet",
        "--format",
        "json",
        "--title",
        "Loomfleet",
    ]
    try:
        stream = node.run_process(
            argv, tmp, prompt, stop, timeout, env=env, read_limit=16 * mesh.LIMIT
        )
    except (OSError, ValueError):
        if stop.is_set():
            raise ValueError("OpenCode stopped.") from None
        raise ValueError(
            "OpenCode failed or reached a limit. Check CLI support, sign-in, model and timeout on the worker."
        ) from None
    return answer(stream)
