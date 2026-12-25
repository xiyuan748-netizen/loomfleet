"""Local consent for models and executable recipes.

Only the machine owner can install executables or change command arguments.
The console can enable already detected engines on the controller itself.
"""

import json
import os
import re
import shutil
from pathlib import Path

from . import filepolicy, opencode, recipes
from . import mesh as m
from .workspace import names

STANDARD = ("codex", "claude", "ollama", "opencode")
MODEL_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/-]{0,159}")


def valid_command(argv):
    return (
        isinstance(argv, list)
        and 0 < len(argv) <= 128
        and all(isinstance(v, str) and "\0" not in v for v in argv)
        and bool(argv[0])
    )


def validate(config):
    m.check(isinstance(config, dict), "tools.json must be an object.")
    for section in ("agents", "recipes", "skills"):
        entries = config.get(section, {})
        m.check(
            isinstance(entries, dict)
            and len(entries) <= 100
            and list(entries) == names(entries),
            f"Invalid {section} in tools.json.",
        )
    for name, cmd in config.get("agents", {}).items():
        m.check(
            # A worker could already have an adapter with this name before
            # native support. Never change the command it consented to run.
            (name == "opencode" or name not in (*STANDARD, "builtin", "auto"))
            and valid_command(cmd),
            "Use a distinct name and argv array for each agent.",
        )
    for name, opts in config.get("recipes", {}).items():
        m.check(
            name not in recipes.BUILTINS
            and isinstance(opts, dict)
            and valid_command(opts.get("argv")),
            "Each custom tool requires a distinct name and argv array.",
        )
        timeout = opts.get("timeout", 720)
        m.check(
            type(timeout) is int and 1 <= timeout <= 86400,
            "Tool timeout must be 1–86400 seconds.",
        )
    for text in config.get("skills", {}).values():
        m.check(
            isinstance(text, str) and 0 < len(text) <= 16000,
            "Use a short instruction string for each skill.",
        )
    model = config.get("model")
    if model is not None:
        m.check(
            isinstance(model, str) and MODEL_NAME.fullmatch(model),
            "Invalid Ollama model name.",
        )
    if "opencode_model" in config:
        m.check(
            opencode.valid_model(config["opencode_model"]),
            "Use provider/model for OpenCode, or leave it blank for the local default.",
        )
    if "name" in config:
        name = config["name"]
        m.check(
            isinstance(name, str)
            and name.isprintable()
            and 1 <= len(name.strip()) <= 80,
            "Set a short worker name.",
        )
    m.check(
        type(config.get("delegate_search", False)) is bool, "Invalid search delegation"
    )
    seconds = config.get("agent_seconds", 720)
    m.check(
        type(seconds) is int and 0 <= seconds <= 2**31 - 1, "Invalid Agent timeout."
    )
    cache = config.get("cache_mib", 512)
    m.check(
        type(cache) is int and 0 <= cache <= 65536, "Worker cache must be 0–65536 MiB."
    )
    cap = config.get("max_input_mib", 8192)
    m.check(
        type(cap) is int and 0 < cap <= 8192,
        "Input limit must be between 1 and 8192 MiB.",
    )
    enabled = config.get("enabled_agents", [])
    m.check(
        isinstance(enabled, list)
        and enabled == names(enabled)
        and all(s in (*STANDARD, *config.get("agents", {})) for s in enabled),
        "Unknown engine. Install the local adapter first.",
    )
    return config


def load(folder):
    path = folder / "tools.json"
    m.check(not filepolicy.linked(path), "tools.json must not be a link.")
    if not path.exists():
        return {}
    m.check(
        path.is_file() and path.stat().st_size <= m.LIMIT,
        "Expected a small tools.json file.",
    )
    return validate(json.loads(path.read_text(encoding="utf-8-sig")))


def installed(cmd):
    if cmd == "opencode":
        return opencode.executable() is not None
    return bool(shutil.which(cmd) or (os.path.isabs(cmd) and Path(cmd).is_file()))


def inventory(config):
    custom = config.get("agents", {})
    detected = [k for k in STANDARD if k not in custom and installed(k)]
    if config.get("model") and "ollama" not in detected:
        # Ollama uses only the loopback API and may run without a CLI on PATH.
        detected.append("ollama")
    detected.extend(k for k, cmd in custom.items() if installed(cmd[0]))
    # A manually configured adapter or local model was already an explicit choice in 0.2.
    previous = [*custom] + (["ollama"] if config.get("model") else [])
    allowed = config.get("enabled_agents", previous)
    active = [
        k for k in allowed if k in detected and (k != "ollama" or config.get("model"))
    ]
    return dict(
        name=config.get("name", ""),
        cache_mib=config.get("cache_mib", 512),
        delegate_search=config.get("delegate_search", False),
        agent_seconds=config.get("agent_seconds", 720),
        max_input_mib=config.get("max_input_mib", 8192),
        model=config.get("model", ""),
        opencode_model=config.get("opencode_model", ""),
        detected=detected,
        allowed=allowed,
        active=active,
        custom=list(custom),
    )


def update(folder, changes):
    config = load(folder)
    for key in ("cache_mib", "max_input_mib", "agent_seconds", "delegate_search"):
        if changes.get(key) is not None:
            config[key] = changes[key]
    if changes.get("name") is not None:
        if changes["name"] == "":
            config.pop("name", None)
        else:
            config["name"] = changes["name"]
    if changes.get("model") is not None:
        config.setdefault("enabled_agents", inventory(config)["allowed"])
        config["model"] = changes["model"]
    if changes.get("opencode_model") is not None:
        if changes["opencode_model"] == "":
            config.pop("opencode_model", None)
        else:
            config["opencode_model"] = changes["opencode_model"]
    if changes.get("allow") is not None:
        requested = changes["allow"]
        m.check(
            isinstance(requested, list) and requested == names(requested),
            "Expected a list of engine names.",
        )
        config["enabled_agents"] = list(dict.fromkeys(requested))
    validate(config)
    result = inventory(config)
    if changes.get("allow") is not None:
        m.check(
            not set(result["allowed"]) - set(result["detected"]),
            "Install missing adapters before enabling them.",
        )
        m.check(
            "ollama" not in result["allowed"] or result["model"],
            "Set a local Ollama model first.",
        )
    if "ollama" in result["allowed"] and result["model"]:
        from . import localmodel

        m.check(
            localmodel.local_tag(result["model"]),
            "Only local Ollama models can be enabled.",
        )
        localmodel.endpoint()
    m.atomic(
        folder / "tools.json", json.dumps(config, ensure_ascii=False, indent=2) + "\n"
    )
    return result
