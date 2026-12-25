"""Build the public two-language preview from the exact sample shipped with the CLI."""

import argparse
import hashlib
import json
import shutil
import tomllib
import zipfile
from html import escape
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
# Release assets can be published on different schedules. Bumping the
# development version alone must never change a public download URL.
PORTABLE = "0.5.8"  # Windows, Linux, Android, Python wheel
MAC = "0.5.9"
REPO = PROJECT["urls"]["Repository"]
SITE = "https://xiyuan748-netizen.github.io/loomfleet/"
RELEASE = f"{REPO}/releases"
DOWNLOAD = f"{RELEASE}/download"
FEEDBACK = REPO + "/discussions/1"
CMD = f"uvx --from {DOWNLOAD}/v{PORTABLE}/loomfleet-{PORTABLE}-py3-none-any.whl loomfleet demo --orders"
TRIAL_ZIP = "loomfleet-samples.zip"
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


def asset(name):
    """Keep the controls and their scripts in sync across cached page updates."""
    digest = hashlib.sha256((HERE / name).read_bytes()).hexdigest()[:12]
    return f"{name}?v={digest}"


def page(zh=False, *, recorded=False):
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
    watch = ""
    if recorded:
        watch = f'<a class="next-pair video-link" href="pair/#watch">{icon("play")}{t("Watch a worker take a task · 30s", "看任务如何派给指定设备 · 30 秒录屏")}</a>'
    commands = [
        (
            "uv",
            CMD,
            t(
                "Requires uv. The first run downloads Loomfleet and its dependencies.",
                "需要安装 uv。首次运行会下载 Loomfleet 和依赖。",
            ),
        ),
        (
            "macOS",
            "./Loomfleet.app/Contents/MacOS/Loomfleet --cli demo --orders",
            t(
                "In Terminal, run from the folder containing the verified Loomfleet.app.",
                "在终端中进入已校验的 Loomfleet.app 所在文件夹后运行。",
            ),
        ),
        (
            "Windows",
            r".\loomfleet.cmd demo --orders",
            t(
                "In PowerShell, run from the verified, extracted folder containing Start.cmd.",
                "校验并完整解压后，在有 Start.cmd 的文件夹里打开 PowerShell 运行。",
            ),
        ),
        (
            "Linux",
            "./loomfleet demo --orders",
            t(
                "Run from the verified, extracted folder containing Start.sh.",
                "校验并完整解压后，在有 Start.sh 的文件夹里打开终端运行。",
            ),
        ),
    ]
    choices = "".join(f"<option>{name}</option>" for name, _, _ in commands)
    snippets = "".join(
        f'<div class="snippet"><h3>{name}</h3><code>{escape(cmd)}</code><p>{escape(hint)}</p></div>'
        for name, cmd, hint in commands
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
        version = MAC if options[0][1].startswith("macos-") else PORTABLE
        links = "".join(
            f'<a href="{DOWNLOAD}/v{version}/loomfleet-{version}-{file}" aria-label="{name} {label} {version}">{label}{icon("download")}</a>'
            for label, file in options
        )
        packages += f'<li><div><h3>{name} <small>· {version}</small></h3><p>{note}</p></div><div class="options">{links}</div></li>'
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
<link rel="stylesheet" href="{prefix}{asset("style.css")}">
<script defer src="{prefix}orders.js"></script>
<script defer src="{prefix}{asset("app.js")}"></script>
</head>
<body><a class="skip" href="#main">{t("Skip to content", "跳到正文")}</a>
<header><nav class="wrap" aria-label="{t("Main", "主导航")}">
<a class="brand" href="{prefix}{t("", "zh/")}"><img src="{prefix}mark.svg" width="36" height="36" alt="">Loomfleet</a>
<div class="links"><a class="wide" href="pair/">{t("Try two computers", "双机试用")}</a><a class="wide" href="#how">{route}</a><a class="wide" href="{guide}">{guide_text}</a>
<a lang="{alt_lang}" hreflang="{alt_lang}" href="{prefix}{t("zh/", "")}">{t("中文", "EN")}</a>
<a class="repo" href="{REPO}">GitHub {icon("external")}</a></div></nav></header>
<main id="main">
<section class="hero wrap">
<div class="copy"><div class="kicker"><span></span>{t("Open source", "开源项目")} <b>·</b> MIT <b>·</b> {t("Preview", "预览版")}</div>
<h1>{t("One project.", "一份项目，")}<br><em>{t("Many machines.", "多台电脑。")}</em></h1>
<p class="dek">{intro}</p>
<div class="actions"><a class="button primary" href="#download">{icon("download")}{t("Get Loomfleet", "下载 Loomfleet")}</a>
<a class="button plain" href="#lab">{t("Try the sample", "体验示例")}{icon("arrow")}</a></div>
<p class="platform">macOS <b>·</b> Windows <b>·</b> Linux <b>·</b> Android</p>
{watch}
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
<a id="next-pair" class="next-pair" href="pair/" hidden>{t("Try a task on a second computer", "试着把任务交给第二台电脑")}{icon("arrow")}</a>
<noscript>{t("JavaScript powers this sample. The desktop download works without it.", "网页示例需要 JavaScript。仍可直接下载桌面版。")}</noscript>
</section></section>
<section id="cli" class="terminal wrap"><div>
<h2>{t("Run three workers locally", "在本机启动三个执行端")}</h2>
<p>{t("Use uv or choose your downloaded desktop version. Three local processes check orders 1002 and 1003 and verify the file digest. Look for PASS. The temporary project is removed afterward. No model account needed.", "用 uv 或已下载的桌面版试跑。三个本地进程会查出订单 1002 的数量空值、1003 的缺列，再核对文件摘要。通过后显示 PASS，临时项目会自动清理。无需模型账号。")}</p>
</div><div class="term-box">
<div class="term-head" id="command-tools" hidden><label>{icon("terminal")}<span class="sr">{t("Run with", "选择运行方式")}</span><select id="runtime" aria-controls="snippets">{choices}</select></label><button type="button" id="copy">{icon("copy")}<span>{t("Copy", "复制命令")}</span></button></div>
<div id="snippets">{snippets}</div>
<p id="clip" role="status"></p></div></section>
<section id="how" class="section wrap"><h2>{route}</h2><div class="steps">{steps}</div>
<a href="pair/" class="next-pair">{t("Get the two-computer guide and sample files", "双机试用指南与示例文件")}{icon("arrow")}</a></section>
<section id="download" class="section wrap downloads"><div>
<div class="overline">LOOMFLEET / {t("Downloads", "下载")}</div><h2>{t("Start with one computer", "一台电脑就能开始")}</h2>
<p>{t("Run the built-in demo first. To add a computer on your LAN, create a private invitation on the hub and open it on the worker.", "先试本机演示。加入同一局域网的其他电脑时，在总控创建邀请，单独发给对应的执行端打开。")}</p>
<p class="small">{t("Early preview for trusted computers. The Mac app is ad hoc signed and not notarized. Windows builds are unsigned. Android is a companion to the desktop hub.", "仅在可信设备上试用。Mac 版使用临时签名，未经 Apple 公证。Windows 版未签名。安卓端用于控制电脑上的总控。")}</p>
<div class="textlinks"><a href="{RELEASE}">{t("Release notes", "发布说明")}</a><a href="{DOWNLOAD}/v{MAC}/SHA256SUMS.txt">SHA-256 · {MAC}</a><a href="{DOWNLOAD}/v{PORTABLE}/SHA256SUMS">SHA-256 · {PORTABLE}</a><a href="{guide}">{guide_text}</a></div></div>
<ul class="packages">{packages}</ul></section>
<section class="invite wrap"><div><h2>{t("Did your first run work?", "第一次跑通了吗？")}</h2>
<p>{t("Tell us your OS and the last step you reached. Keep private files and pairing codes out of the public thread.", "在公开讨论区留下一行系统版本和最后完成的步骤。请勿上传私人文件或配对码。")}</p></div>
<a class="button primary" href="{FEEDBACK}">{talk}{icon("external")}</a></section></main>
<footer class="wrap"><span>Loomfleet · MIT</span><div><a href="{REPO}">{t("Source", "源码")}</a><a href="{REPO}/blob/main/SECURITY.md">{t("Security", "安全说明")}</a><a href="{FEEDBACK}">{talk}</a></div></footer>
</body></html>"""


def trial(zh, digest, *, recorded=False):
    """A static handoff guide. Real invitations are created on the desktop only."""

    def t(en, cn):
        return cn if zh else en

    root = t("../", "../../")
    alt = t("../zh/pair/", "../../pair/")
    language = t("en", "zh-CN")
    guide = (
        REPO
        + "/blob/main/docs/"
        + t("operations.md#pairing", "getting-started.zh-CN.md#三台电脑接入")
    )
    title = t("Give your second computer a task", "给第二台电脑派个任务")
    description = t(
        "Try a private handoff on a trusted LAN with two small sample files. No terminal or model account needed for the first lookup.",
        "在可信局域网里用两份虚构资料试一次跨电脑协作。第一次查表无需终端或模型账号。",
    )
    statuses = [
        t("I got stuck opening the app", "打开应用时遇到问题"),
        t("I got stuck creating the invitation", "创建邀请时遇到问题"),
        t("The worker couldn’t join", "执行端未能加入"),
        t("The worker joined but the task didn’t run", "已加入，但未能接单"),
        t("The lookup ran but the result differed", "查表已完成，但结果不符"),
        t("The second computer returned order 1002", "第二台电脑查到了订单 1002"),
        t("I tried the optional Agent report", "我试了可选的 Agent 分析"),
    ]
    choices = "".join(f"<option>{s}</option>" for s in statuses)
    watch = clip = ""
    if recorded:
        video = root + "handoff-" + t("en", "zh")
        watch = f'<a class="help" href="#watch">{icon("play")}{t("Watch the 30-second walkthrough", "看 30 秒操作录屏")}</a>'
        clip = f"""
<section class="guide walkthrough" id="watch" aria-labelledby="watch-title">
<div>
<h2 id="watch-title">{t("Follow a task from A to B", "看一单任务从 A 到 B")}</h2>
<p id="about-video">{t("A real console recording with two isolated profiles on one Mac. The workers are already paired. The silent clip uses sample orders, with the local path hidden and controls highlighted.", "真实控制台录屏。同一台 Mac 上的两个独立配置已配对，使用虚构订单。视频无声，已隐藏本机路径并标出操作位置。")}</p>
<div id="chapters" hidden>
<button type="button" data-time="0"><span>00:00</span>{t("Start the lookup", "选择文件与工具")}</button>
<button type="button" data-time="13.5"><span>00:13</span>{t("Choose worker B", "只让 B 接单")}</button>
<button type="button" data-time="25.9"><span>00:26</span>{t("Check who ran it", "确认执行设备")}</button>
</div>
<a class="help" download href="{video}.mp4">{icon("download")}{t("Save video", "保存视频")} · MP4</a>
</div>
<video controls playsinline preload="none" width="1280" height="976"
 aria-labelledby="watch-title" aria-describedby="about-video" poster="{video}.jpg">
<source src="{video}.mp4" type="video/mp4">
<source src="{video}.webm" type="video/webm">
{t("The written steps below cover the full recording.", "下方文字包含录屏里的全部操作步骤。")}
</video>
</section>"""
    return f"""<!doctype html>
<html lang="{language}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="description" content="{description}">
<meta name="referrer" content="strict-origin-when-cross-origin">
<meta http-equiv="Content-Security-Policy" content="default-src 'self'; object-src 'none'; frame-src 'none'; base-uri 'none'; form-action 'none'; connect-src 'none'">
<title>{title} · Loomfleet</title>
<link rel="canonical" href="{SITE}{t("pair/", "zh/pair/")}">
<link rel="alternate" hreflang="en" href="{SITE}pair/">
<link rel="alternate" hreflang="zh-CN" href="{SITE}zh/pair/">
<meta property="og:title" content="{title} · Loomfleet">
<meta property="og:description" content="{description}">
<meta property="og:image" content="{SITE}preview{t("", "-zh")}.png">
<meta property="og:url" content="{SITE}{t("pair/", "zh/pair/")}">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="{root}mark.svg">
<link rel="stylesheet" href="{root}{asset("style.css")}">
<link rel="stylesheet" href="{root}{asset("trial.css")}">
<script defer src="{root}{asset("trial.js")}"></script>
</head>
<body>
<a class="skip" href="#main">{t("Skip to content", "跳到正文")}</a>
<header><nav class="wrap" aria-label="{t("Main", "主导航")}">
<a class="brand" href="../"><img src="{root}mark.svg" width="36" height="36" alt="">Loomfleet</a>
<div class="links">
<a class="wide" href="../#lab">{t("Browser demo", "网页体验")}</a>
<a class="wide" href="#feedback">{t("Give feedback", "反馈体验")}</a>
<a lang="{t("zh-CN", "en")}" hreflang="{t("zh-CN", "en")}" href="{alt}">{t("中文", "EN")}</a>
<a class="repo" href="{REPO}">GitHub {icon("external")}</a>
</div></nav></header>
<main class="wrap" id="main">
<div class="intro"><div class="copy">
<div class="kicker"><span></span>{t("Two computers", "双机试用")} <b>·</b> LAN</div>
<h1>{title}</h1><p class="dek">{description}</p>
<div class="actions">
<a class="button primary" download href="{root}{TRIAL_ZIP}">{icon("download")}{t("Sample files · ZIP", "下载示例文件 · ZIP")}</a>
<a class="button plain" href="../#download">{t("Get the app", "下载桌面版")}{icon("arrow")}</a>
</div>
{watch}
<details class="checksum"><summary>{t("What’s in the ZIP?", "压缩包里有什么？")}</summary>
<p>{t("Two text files only. Install Loomfleet separately. Anyone can use this sample. Keep the invitation you create later private.", "只有两份文本文件，应用需单独下载。示例可公开分享。稍后创建的配对邀请请单独保密。")}</p>
<code>SHA-256 · {digest}</code>
</details></div>
<div class="diagram">
<div class="machine">{icon("hub")}<div><strong>A · {t("Project computer", "项目电脑")}</strong><small>{t("Keeps the original files", "保留两份原件")}</small></div></div>
<div class="files"><span>{icon("file")} brief.md</span><span class="sent">{icon("file")} orders.csv</span></div>
<div class="path"><span>orders.csv ↓</span><span>↑ 1002</span></div>
<div class="machine">{icon("worker")}<div><strong>B · {t("Worker", "执行电脑")}</strong><small>{t("Finds the order with no quantity", "查出哪笔订单没填数量")}</small></div></div>
</div></div>

{clip}
<section class="guide" id="connect"><h2>{t("Connect the two computers", "先让两台电脑连上")}</h2>
<p>{t("Start with two fresh installations on a trusted LAN. Keep both apps open. If you already have an active project, leave its workspace and permissions intact and use a separate test profile.", "在可信局域网内从两份新安装开始，保持两台电脑的应用开启。如果已有正在工作的项目，请用独立测试配置，保留原来的工作区和授权。")}</p>
<ol class="route">
<li><h3>{t("A · Start the hub", "A · 启动总控")}</h3>
<p>{t("Extract the sample ZIP on A. Start a hub and choose the folder containing orders.csv and brief.md in Settings. Save the workspace.", "只在 A 解压示例 ZIP，启动总控。在「设置」里选中直接包含 orders.csv 和 brief.md 的文件夹，保存工作区。")}</p></li>
<li><h3>{t("A · Invite one worker", "A · 邀请一台设备")}</h3>
<p>{t("Choose Invite and set the count to 1. Save the private JSON outside the sample folder. Send only that invitation to B over a trusted channel.", "在「邀请」中把数量设为 1，私密 JSON 存到示例目录之外。通过可信渠道把这份邀请单独交给 B。")}</p></li>
<li><h3>{t("B · Join the hub", "B · 加入团队")}</h3>
<p>{t("Join as a worker and open the JSON. Compare the hub code with A through a separate trusted channel before accepting. On A, open Workers and check connections.", "选「加入团队接单」或「用邀请文件加入」，打开 JSON。通过另一条可信渠道与 A 核对总控识别码再确认。回到 A，在「设备」中点「检查连接」。")}</p></li>
</ol>
<a class="help" href="{guide}">{t("See the full pairing guide", "查看配对与排查说明")}{icon("external")}</a>
</section>

<section class="guide" id="try"><h2>{t("Send the first task from A", "回到 A，派出第一单")}</h2>
<div class="task"><div class="instructions">
<h3>{t("Which order has no quantity?", "哪笔订单没有填数量？")}</h3>
<ol>
<li>{t("Choose New task → Local tool → Look up rows. Add only", "点「新建任务 → 本地工具 → 查表与汇总」，只选")} <code>orders.csv</code>{t(".", "。")}</li>
<li>{t("Set Filter column to", "「筛选列」选")} <code>units</code>{t(", leave Equals empty and set Return column to", "，把「等于」留空，「返回列」选")} <code>order_id</code>{t(".", "。")}</li>
<li>{t("Open Routing and verification. Restrict every step to B alone and choose Run task.", "展开「派单范围与验收」，在「将所有步骤限制在以下设备」中只勾选 B，点「提交任务」。")}</li>
</ol></div>
<div class="expected"><strong>{icon("check")}{t("Expected result", "预期结果")}</strong>
<code>1002</code><p>{t("One match on line 3. Open the task details and check that B ran the lookup. A can also take jobs if you leave the worker list empty.", "第 3 行，只有一条匹配。打开任务详情，确认是 B 执行了查询。设备列表留空时，A 也可能接单。")}</p></div>
</div>
<details class="extra" id="agent"><summary>{t("Optional · Use OpenCode or Codex on B", "可选 · 让 B 上的 OpenCode 或 Codex 处理文稿")}</summary>
<p>{t("Only try this if B’s owner has a working CLI and explicitly enables it in Worker settings. Review and execution can send the selected text and shared notes to a model provider and incur charges.", "B 的机主确认命令行工具可用，并在「执行端设置」中主动启用后再试。执行和复核可能把选中的文字和共享备注发送给模型服务并产生费用。")}</p>
<ol>
<li>{t("On A, open New task → Analysis only and add just", "在 A 点「新建任务 → 仅分析」，只选")} <code>brief.md</code>{t(".", "。")}</li>
<li>{t("Use this instruction", "把下面一句填入任务要求")}
<blockquote>{t("Quote the full line that begins with TODO, including the prefix.", "逐字摘录以 TODO 开头的完整一行，保留前缀，不要翻译。")}</blockquote></li>
<li>{t("Under Routing and verification choose OpenCode or Codex, restrict all steps to B and require an exact excerpt. Enter", "在「派单范围与验收」里指定 OpenCode 或 Codex，只勾选 B，启用「只接受能定位到原文行号的回答」。「必须包含的文字」填写")} <code>TODO:</code> {t("as required text, then run.", "后提交。")}</li>
</ol>
<p>{t("Look for line 4. A matching quote proves the text is present. A single worker also reviews its own result.", "预期定位到第 4 行。逐字匹配只能证明文字在原文中出现。只选一台设备时，它也负责复核。")}</p>
<blockquote lang="en">TODO: assign a reviewer for the translated version.</blockquote>
</details></section>

<section class="guide" id="feedback"><h2>{t("How far did you get?", "你跑到了哪一步？")}</h2>
<p>{t("Prepare one line here, then paste it in the public GitHub discussion if you choose. Keep addresses, files and pairing details private.", "可以在本页生成一行反馈，自行粘贴到公开的 GitHub 讨论区。请勿附上地址、真实文件或配对信息。")}</p>
<div id="composer" hidden>
<label for="stage">{t("Last step", "最后一步")}</label>
<select id="stage"><option value="">{t("Choose a step", "选择试用进度")}</option>{choices}</select>
<div id="response" hidden><p id="line"></p><button type="button" class="button plain" id="copy-status">{icon("copy")}{t("Copy feedback", "复制反馈")}</button></div>
<p role="status" id="result"></p>
</div>
<a class="button primary" href="{FEEDBACK}">{t("Open discussion", "前往讨论区")}{icon("external")}</a>
</section></main>
<footer class="wrap"><span>Loomfleet · MIT</span><div><a href="../">{t("Home", "首页")}</a><a href="{REPO}">{t("Source", "源码")}</a><a href="{REPO}/blob/main/SECURITY.md">{t("Security", "安全说明")}</a></div></footer>
</body></html>"""


def build(dest, recordings=None):
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "zh").mkdir(exist_ok=True)
    # Keep optional recordings in the Pages branch, outside the source archives.
    media = [
        f"handoff-{lang}.{ext}"
        for lang in ("en", "zh")
        for ext in ("mp4", "webm", "jpg")
    ]
    if recordings:
        for name in media:
            src = (recordings / name).resolve()
            if not src.is_file():
                raise FileNotFoundError(src)
            if src != dest / name:
                shutil.copyfile(src, dest / name)
    recorded = all((dest / name).is_file() for name in media)
    # Only the two public fixtures, never a project directory or a pairing file.
    with zipfile.ZipFile(dest / TRIAL_ZIP, "w") as kit:
        for name in ("orders.csv", "brief.md"):
            data = (ROOT / "examples" / name).read_text(encoding="utf-8")
            kit.writestr(zipfile.ZipInfo(f"Loomfleet-sample/{name}"), data.encode())
    digest = hashlib.sha256((dest / TRIAL_ZIP).read_bytes()).hexdigest()
    for zh in (False, True):
        loc = dest / ("zh" if zh else "") / "index.html"
        loc.write_text(page(zh, recorded=recorded), encoding="utf-8")
        pair = loc.parent / "pair"
        pair.mkdir(exist_ok=True)
        (pair / "index.html").write_text(
            trial(zh, digest, recorded=recorded), encoding="utf-8"
        )
    text = (ROOT / "examples/orders.csv").read_text(encoding="utf-8")
    fixed = text.replace("lamp,,", "lamp,2,").replace(
        "1003,chair,4\n", "1003,chair,4,South\n"
    )
    for f in ("style.css", "app.js", "worker.js", "checks.js", "trial.css", "trial.js"):
        shutil.copyfile(HERE / f, dest / f)
    shutil.copyfile(ROOT / "loomfleet/static/mark.svg", dest / "mark.svg")
    for suffix in ("", "-zh"):
        fn = f"preview{suffix}.png"
        if (HERE / fn).is_file():
            shutil.copyfile(HERE / fn, dest / fn)
    examples = [
        {"text": s, "expected": hashlib.sha256(s.encode()).hexdigest()}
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
        + "".join(
            f"<url><loc>{SITE}{path}</loc></url>"
            for path in ("", "zh/", "pair/", "zh/pair/")
        )
        + "</urlset>\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument(
        "--recordings", type=Path, help="Optional local recordings from gh-pages"
    )
    args = parser.parse_args()
    build(args.out.resolve(), args.recordings)
