"""Build the public two-language preview from the exact sample shipped with the CLI."""

import argparse
import hashlib
import json
import shutil
import tomllib
from html import escape
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
VER = PROJECT["version"]
REPO = PROJECT["urls"]["Repository"]
SITE = "https://xiyuan748-netizen.github.io/loomfleet/"
RELEASE = f"{REPO}/releases/tag/v{VER}"
DOWNLOAD = f"{REPO}/releases/download/v{VER}/"
FEEDBACK = REPO + "/discussions/1"
CMD = f"uvx --from {DOWNLOAD}loomfleet-{VER}-py3-none-any.whl loomfleet demo --orders"
PATHS = {
    "arrow": "M5 12h14m-6-6 6 6-6 6",
    "back": "M3 10a9 9 0 1 1 2 8M3 4v6h6",
    "external": "M6 18 18 6M7 6h11v11",
    "download": "M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5",
    "terminal": "m4 6 6 6-6 6m9 0h7",
    "copy": "M9 9h11v12H9zM5 16H3V3h11v2",
    "lookup": "M15 15l5 5M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0Z",
    "audit": "M3 4h18v16H3zM3 10h18M9 10v10m6-10v10",
    "hash": "M10 3 6 21M18 3l-4 18M4 9h17M3 15h17",
    "file": "M5 3h9l5 5v13H5zM14 3v6h5M9 13h6M9 17h4",
    "play": "M6 4v16l13-8L6 4Z",
    "hub": "M3 4h18v13H3zM12 17v4m-5 0h10M6 8h4m-4 4h9",
    "worker": "M4 4h16v12H4zM2 20h20M9 8l2 2-2 2m5 0h2",
    "phone": "M7 2h10a1 1 0 0 1 1 1v18a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V3a1 1 0 0 1 1-1ZM11 18h2",
    "check": "M4 12l5 5L20 6",
}


def icon(name):
    return f'<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="{PATHS[name]}"/></svg>'


def page(zh=False):
    def t(a, b):
        return b if zh else a

    prefix = "../" if zh else "./"
    language = t("en", "zh-CN")
    url = SITE + t("", "zh/")
    alt_lang = t("zh-CN", "en")
    guide = REPO + "/blob/main/docs/" + t("operations.md", "getting-started.zh-CN.md")
    title = t(
        "Loomfleet · One project across your computers",
        "Loomfleet · 一份项目，多台电脑协作",
    )
    intro = t(
        "Keep the project on one computer. Send selected files to another machine running OpenCode, Codex, Claude Code or Ollama. Review results back at your desk.",
        "项目放在一台电脑上，按需把文件交给其他电脑上的 OpenCode、Codex、Claude Code 或 Ollama。结果统一回到总控。",
    )
    sample = [
        ("lookup", t("Lookup", "查数量"), t("Missing units", "检查数量空值")),
        ("audit", t("Audit", "查列数"), t("Uneven rows", "检查行宽")),
        ("hash", t("Verify", "核原件"), t("Source digest", "核对原文件")),
    ]
    workers = "".join(
        f'<li id="w{i}"><span class="jobicon">{icon(k)}</span><div><strong>{label}</strong><small>{detail}</small></div></li>'
        for i, (k, label, detail) in enumerate(sample)
    )
    route = t("How it works", "协作方式")
    guide_text = t("Guide", "文档")
    talk = t("Give feedback", "反馈体验")
    meaning = [
        (
            "hub",
            t("Choose what leaves", "只分享需要的文件"),
            t(
                "Pick the inputs on the project computer. The hub sends a snapshot to the workers you allow. A full project copy is optional.",
                "在项目电脑上选好输入文件和执行设备。总控只发送选中的快照，完整项目副本另行选择。",
            ),
        ),
        (
            "worker",
            t("Route work by tool", "按工具分配任务"),
            t(
                "Send a job to the computer with OpenCode, or use built-in tools to check tables and translations. Model access stays under each worker’s control.",
                "指定装有 OpenCode 的电脑接单，或用内置工具检查表格和翻译文件。每台执行设备独立管理模型权限。",
            ),
        ),
        (
            "check",
            t("Check the result", "复核后再写入"),
            t(
                "Inspect a diff or opt in to Agent review and automatic delivery. A changed input can trigger a repair. Revert an applied change while its contents still match.",
                "查看文件差异，或让 Agent 复核、修正并自动合并。若已写入的内容没有后续变化，可直接撤销。",
            ),
        ),
    ]
    steps = "".join(
        f'<article><span class="step">{icon(art)}</span><h3>{h}</h3><p>{p}</p></article>'
        for art, h, p in meaning
    )
    systems = [
        (
            "macOS 13+",
            t("Open Loomfleet.app after extracting", "解压后打开 Loomfleet.app"),
            [(t("Universal", "通用版"), "macos-universal.zip")],
        ),
        (
            "Windows",
            t("Extract the folder and open Start.cmd", "完整解压后打开 Start.cmd"),
            [("x64", "windows-x64.zip"), ("Arm64", "windows-arm64.zip")],
        ),
        (
            "Linux · glibc",
            t("Extract and run ./Start.sh", "解压后运行 ./Start.sh"),
            [("x64", "linux-x64.tar.gz"), ("Arm64", "linux-arm64.tar.gz")],
        ),
        (
            "Linux · musl",
            t("For Alpine and other musl systems", "适用于 Alpine 等 musl 系统"),
            [("x64", "linux-x64-musl.tar.gz"), ("Arm64", "linux-arm64-musl.tar.gz")],
        ),
        (
            "Android 8+",
            t("Pair with a running desktop hub", "配对正在运行的电脑总控"),
            [("APK", "android.apk")],
        ),
    ]
    packages = ""
    for name, note, options in systems:
        links = "".join(
            f'<a href="{DOWNLOAD}loomfleet-{VER}-{file}" aria-label="{name} {label}">{label}{icon("download")}</a>'
            for label, file in options
        )
        packages += f'<li><div><h3>{name}</h3><p>{note}</p></div><div class="options">{links}</div></li>'
    return f"""<!doctype html>
<html lang="{language}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="description" content="{intro}">
<meta name="referrer" content="strict-origin-when-cross-origin">
<meta http-equiv="Content-Security-Policy" content="default-src 'self'; object-src 'none'; frame-src 'none'; base-uri 'none'; form-action 'none'; worker-src 'self'">
<title>{title}</title>
<link rel="canonical" href="{url}">
<link rel="alternate" hreflang="en" href="{SITE}">
<link rel="alternate" hreflang="zh-CN" href="{SITE}zh/">
<meta property="og:type" content="website">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{intro}">
<meta property="og:image" content="{SITE}preview{t("", "-zh")}.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:url" content="{url}">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="{prefix}mark.svg">
<link rel="stylesheet" href="{prefix}style.css">
<script defer src="{prefix}orders.js"></script>
<script defer src="{prefix}app.js"></script>
</head>
<body><a class="skip" href="#main">{t("Skip to content", "跳到正文")}</a>
<header><nav class="wrap" aria-label="{t("Main", "主导航")}">
<a class="brand" href="{prefix}{t("", "zh/")}"><img src="{prefix}mark.svg" width="36" height="36" alt="">Loomfleet</a>
<div class="links"><a class="wide" href="#how">{route}</a><a class="wide" href="{guide}">{guide_text}</a>
<a lang="{alt_lang}" hreflang="{alt_lang}" href="{prefix}{t("zh/", "")}">{t("中文", "EN")}</a>
<a class="repo" href="{REPO}">GitHub {icon("external")}</a></div></nav></header>
<main id="main">
<section class="hero wrap">
<div class="copy"><div class="kicker"><span></span>{t("Open source", "开源项目")} <b>·</b> MIT <b>·</b> v{VER}</div>
<h1>{t("One project.", "一份项目，")}<br><em>{t("Many machines.", "多台电脑。")}</em></h1>
<p class="dek">{intro}</p>
<div class="actions"><a class="button primary" href="#download">{icon("download")}{t("Get Loomfleet", "下载 Loomfleet")}</a>
<a class="button plain" href="#lab">{t("Try the sample", "体验示例")}{icon("arrow")}</a></div>
<p class="platform">macOS <b>·</b> Windows <b>·</b> Linux <b>·</b> Android</p>
</div>
<section id="lab" class="lab" aria-labelledby="title-demo">
<div class="lab-top"><h2 id="title-demo">{t("Find two order errors", "找出两处订单错误")}</h2><span>{t("Browser demo", "浏览器演示")}</span></div>
<p class="caption">{t("Three local web workers check four sample rows. No files are uploaded.", "三个浏览器线程检查四条示例订单，全程在本页计算，不上传文件。")}</p>
<div class="graph"><div class="source">{icon("file")}orders.csv</div>
<svg viewBox="0 0 300 28" preserveAspectRatio="none" aria-hidden="true"><path d="M150 0V29M50 29V21Q50 14 58 14H242Q250 14 250 21V29"/></svg>
<ol class="jobs">{workers}</ol></div>
<table><caption class="sr">{t("Sample orders", "示例订单")}</caption><thead><tr>
<th scope="col">order_id</th><th scope="col">product</th><th scope="col">units</th><th scope="col">region</th></tr></thead><tbody id="rows"></tbody></table>
<p id="answer" aria-live="polite" role="status">{t("Run the checks to see the source lines.", "点击运行，查看异常订单和对应行号。")}</p>
<div class="run"><button id="run" class="button" type="button" disabled>{icon("play")}<span>{t("Run checks", "运行检查")}</span></button>
<button class="reset" id="reset" type="button" hidden>{icon("back")}{t("Reset", "重置")}</button>
<a href="#cli" id="local">{icon("terminal")}{t("Try on desktop", "在电脑上运行")}</a></div>
<noscript>{t("JavaScript powers this sample. The desktop download works without it.", "网页示例需要 JavaScript。仍可直接下载桌面版。")}</noscript>
</section></section>
<section id="cli" class="terminal wrap"><div>
<h2>{t("Run the real workers", "启动真实执行进程")}</h2>
<p>{t("With uv installed, run this command on one computer. Three isolated processes find order 1002’s empty quantity, catch the short row for 1003 and check the file digest. No model account required.", "已安装 uv 时，在一台电脑上运行下方命令。三个独立进程会定位 1002 的数量空值、1003 的缺列，再核对文件摘要。无需模型账号。")}</p>
</div><div class="term-box"><div class="term-head"><span>{icon("terminal")}{t("Terminal", "终端")}</span><button type="button" id="copy">{icon("copy")}<span>{t("Copy", "复制命令")}</span></button></div>
<code id="command">{escape(CMD)}</code>
<p id="clip" role="status">{t("Downloads the preview and its dependencies. Uses a temporary project.", "首次下载预览版和依赖，演示项目用完自动清理。")}</p></div></section>
<section id="how" class="section wrap"><h2>{route}</h2><div class="steps">{steps}</div></section>
<section id="download" class="section wrap downloads"><div>
<div class="overline">LOOMFLEET / {VER}</div><h2>{t("Start with one computer", "一台电脑就能开始")}</h2>
<p>{t("Run the built-in demo first. To add a computer on your LAN, create a private invitation on the hub and open it on the worker.", "先试本机演示。加入同一局域网的其他电脑时，在总控创建邀请，单独发给对应的执行端打开。")}</p>
<p class="small">{t("Early preview for trusted computers. The Mac app is ad hoc signed and not notarized. Windows builds are unsigned. Android is a companion to the desktop hub.", "仅在可信设备上试用。Mac 版使用临时签名，未经 Apple 公证。Windows 版未签名。安卓端用于控制电脑上的总控。")}</p>
<div class="textlinks"><a href="{RELEASE}">{t("Release notes", "发布说明")}</a><a href="{DOWNLOAD}SHA256SUMS">SHA-256</a><a href="{guide}">{guide_text}</a></div></div>
<ul class="packages">{packages}</ul></section>
<section class="invite wrap"><div><h2>{t("Did your first run work?", "第一次跑通了吗？")}</h2>
<p>{t("Tell us your OS and the last step you reached. Keep private files and pairing codes out of the public thread.", "在公开讨论区留下一行系统版本和最后完成的步骤。请勿上传私人文件或配对码。")}</p></div>
<a class="button primary" href="{FEEDBACK}">{talk}{icon("external")}</a></section></main>
<footer class="wrap"><span>Loomfleet · MIT</span><div><a href="{REPO}">{t("Source", "源码")}</a><a href="{REPO}/blob/main/SECURITY.md">{t("Security", "安全说明")}</a><a href="{FEEDBACK}">{talk}</a></div></footer>
</body></html>"""


def build(dest):
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "zh").mkdir(exist_ok=True)
    for zh in (False, True):
        loc = dest / ("zh" if zh else "") / "index.html"
        loc.write_text(page(zh), encoding="utf-8")
    text = (ROOT / "examples/orders.csv").read_text(encoding="utf-8")
    fixed = text.replace("lamp,,", "lamp,2,").replace(
        "1003,chair,4\n", "1003,chair,4,South\n"
    )
    for f in ("style.css", "app.js", "worker.js", "checks.js"):
        shutil.copyfile(HERE / f, dest / f)
    shutil.copyfile(ROOT / "loomfleet/static/mark.svg", dest / "mark.svg")
    for suffix in ("", "-zh"):
        fn = f"preview{suffix}.png"
        if (HERE / fn).is_file():
            shutil.copyfile(HERE / fn, dest / fn)
    examples = [
        dict(text=s, expected=hashlib.sha256(s.encode()).hexdigest())
        for s in [text, fixed]
    ]
    (dest / "orders.js").write_text(
        "const samples = " + json.dumps(examples) + ";\n", encoding="utf-8"
    )
    (dest / ".nojekyll").touch()
    (dest / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\nSitemap: {SITE}sitemap.xml\n"
    )
    (dest / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + "".join(f"<url><loc>{url}</loc></url>" for url in [SITE, SITE + "zh/"])
        + "</urlset>\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    build(parser.parse_args().out.resolve())
