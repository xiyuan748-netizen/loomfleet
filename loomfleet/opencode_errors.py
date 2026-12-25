"""Reduce local OpenCode diagnostics to a closed set of safe worker messages."""

import json
import re

_VERSION = re.compile(r"v?([0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,6})(?:[-+][\w.-]{1,64})?")
_MESSAGES = {
    "MISSING": "CLI is missing. 请在执行端安装 OpenCode CLI。",
    "START": "CLI could not start. 检查执行端的安装、权限和运行环境。",
    "FLAGS": "Unsupported CLI options. 请更新执行端的 OpenCode 命令行版。",
    "VERSION": "Cannot verify the CLI version. 请检查 opencode --version。",
    "CONFIG": "Check worker settings. 检查全局配置文件、变量和模型设置。",
    "AUTH": "Check worker sign-in. 请检查执行端登录和凭据。",
    "AUTH_401": "Provider rejected authentication. 请检查执行端登录和凭据。",
    "BILLING_402": "Provider requires payment. 请检查服务商余额和计费设置。",
    "DENIED_403": "Provider denied access. 请检查账号和模型访问权限。",
    "LIMIT_429": "Provider rate or quota limit. 请稍后重试或检查服务商额度。",
    "SERVICE": "Provider unavailable. 服务商暂时不可用。",
    "PROVIDER": "No provider available. 检查执行端的服务商和登录配置。",
    "MODEL": "Model unavailable. 检查执行端的默认模型或指定的 provider/model。",
    "NETWORK": "Connection failed. 检查执行端网络、代理和证书。",
    "TIMEOUT": "Task timed out. 检查执行端的运行时限。",
    "STOPPED": "Task stopped. 执行端已停止本次任务。",
    "OUTPUT": "Output limit exceeded. 命令行输出超过限制。",
    "INCOMPLETE": "Expected a complete JSON object. 模型未返回完整的 JSON 对象。",
    "TOOLS": "Tools are disabled for this task. 本次任务不允许调用工具。",
    "FAILED": "CLI failed. 请在执行端检查 OpenCode 的本机日志。",
}
_HTTP = {401: "AUTH_401", 402: "BILLING_402", 403: "DENIED_403", 429: "LIMIT_429"}
_HINTS = {
    "FLAGS": ("unknown argument", "unknown option", "unrecognized option"),
    "CONFIG": ("configuration is invalid", "configinvaliderror", "bad file reference"),
    "MODEL": ("modelnotfound", "no such model", "model not found", "nomodelserror"),
    "PROVIDER": (
        "noproviderserror",
        "no providers are available",
        "provider not found",
    ),
    "AUTH": ("providerautherror", "loadapikeyerror", "invalid api key", "unauthorized"),
    "NETWORK": (
        "econnrefused",
        "econnreset",
        "enotfound",
        "eai_again",
        "etimedout",
        "unable to connect",
        "certificate verify failed",
        "fetch failed",
    ),
}


def version_number(value):
    match = _VERSION.fullmatch(value.strip())
    return match[1] if match else ""


class OpenCodeError(ValueError):
    def __init__(self, code, version=""):
        self.code = code if code in _MESSAGES else "FAILED"
        self.version = version_number(version)
        prefix = ("OpenCode " + self.version).rstrip()
        super().__init__(f"{prefix} [{self.code}] {_MESSAGES[self.code]}")


def classify(stdout, stderr):
    """Never stringify events, headers, response bodies, provider IDs or paths."""
    hints = [stderr[-131072:]]
    for line in reversed(stdout[-131072:].splitlines()):
        if line.lstrip().startswith("opencode run [message"):
            return "FLAGS"
        if '"error"' not in line:
            continue
        try:
            event = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if not isinstance(event, dict) or event.get("type") != "error":
            continue
        error = event.get("error")
        if not isinstance(error, dict):
            continue
        data = error.get("data")
        if not isinstance(data, dict):
            data = {}
        status = data.get("statusCode", error.get("statusCode"))
        if type(status) is int:
            if status in _HTTP:
                return _HTTP[status]
            if 500 <= status < 600:
                return "SERVICE"
        for item in (error.get("name"), data.get("message")):
            if isinstance(item, str):
                hints.append(item[:2048])
    text = "\n".join(hints).lower()
    return next(
        (k for k, terms in _HINTS.items() if any(t in text for t in terms)), "FAILED"
    )
