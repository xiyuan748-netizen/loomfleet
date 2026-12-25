# Loomfleet

[English](README.md) · **[免安装体验](https://xiyuan748-netizen.github.io/loomfleet/zh/)** · [30 秒录屏](https://xiyuan748-netizen.github.io/loomfleet/zh/pair/#watch) · [双机试用](https://xiyuan748-netizen.github.io/loomfleet/zh/pair/) · [下载](https://xiyuan748-netizen.github.io/loomfleet/zh/#download) · [首批试用反馈](https://github.com/xiyuan748-netizen/loomfleet/discussions/1) · [中文指南](docs/getting-started.zh-CN.md) · [MIT](LICENSE)

**把项目留在一台电脑，让其他电脑上的 Agent 和工具接单。** 比如，在笔记本上选一份文稿，交给另一台 Mac 上的 OpenCode 复核，再让 Linux 主机核对表格。执行端只需接收你选择的文件。你可以查看差异后写入，也可以授权 Agent 自主交付。

[![在浏览器里查四行示例订单，定位数量空值和缺列](site/preview-zh.png)](https://xiyuan748-netizen.github.io/loomfleet/zh/)

## 第一次用，先试一笔订单

- **浏览器里试**。打开[交互示例](https://xiyuan748-netizen.github.io/loomfleet/zh/)，点击「运行检查」，再试一次修正后的表格。示例数据由浏览器本地处理。
- **已下载桌面版**。在[运行方式](https://xiyuan748-netizen.github.io/loomfleet/zh/#cli)中选择 macOS、Windows 或 Linux，在解压目录执行对应命令。安装包已包含运行环境。
- **已安装 [uv](https://docs.astral.sh/uv/)**。在终端执行下方命令。首次运行会下载预览版和依赖。两种本机运行方式都会启动三个独立执行进程，无需模型账号和第二台电脑。

```sh
uvx --from https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.8/loomfleet-0.5.8-py3-none-any.whl loomfleet demo --orders
```

运行成功会显示 `PASS`。订单 **1002** 在第 3 行缺少数量，订单 **1003** 在第 4 行少了地区列。第三个进程核对文件摘要，结束后清理演示目录。

**[用两台电脑试一单](https://xiyuan748-netizen.github.io/loomfleet/zh/pair/)**。示例资料放在 A，只把 `orders.csv` 发给 B，检查是否由 B 查出了订单 `1002`。[看 30 秒操作录屏](https://xiyuan748-netizen.github.io/loomfleet/zh/pair/#watch)，用同一台 Mac 上的两个独立配置演示。第二个示例可选用 OpenCode 或 Codex 从文稿中摘录指定的一行。

**[告诉我们你跑到哪一步](https://github.com/xiyuan748-netizen/loomfleet/discussions/1)**。只需系统、版本和最后完成的步骤。欢迎使用虚构数据描述你的实际需求。请勿上传私人文件、设备地址或邀请。

**想用另一台电脑的 OpenCode？** 在那台电脑的「执行端设置」勾选 OpenCode。总控打开「设备 → 交给 OpenCode」，执行和复核就会留在这台电脑。[设置步骤和旧总控用法](docs/getting-started.zh-CN.md#指定另一台电脑的-opencode)

<details>
<summary>查看电脑总控界面和示例项目</summary>

![三台执行设备在线，五项文件任务已完成，一份发货文件待确认](docs/console.zh-CN.png)

*截图来自 0.3.0 的示例项目。三个执行进程在同一台 Mac 上运行，两个进程用本地模型完成生成和复核，另外五项文件任务无需模型。*

</details>

## 先用一台电脑试

下载对应系统的压缩包，完整解压到本机磁盘。便携版已包含运行环境，无需另装 Python。演示不需要模型账号、SSH 或外部协调服务。

| 操作系统 | 下载 | 启动方式 |
| --- | --- | --- |
| macOS 13 及以上 | [Apple 芯片和 Intel 通用版 · 0.5.9](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.9/loomfleet-0.5.9-macos-universal.zip) | 打开 **Loomfleet.app** |
| Windows | [x64](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.8/loomfleet-0.5.8-windows-x64.zip) · [ARM64](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.8/loomfleet-0.5.8-windows-arm64.zip) | 双击 **Start.cmd** |
| Linux，glibc | [x64](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.8/loomfleet-0.5.8-linux-x64.tar.gz) · [ARM64](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.8/loomfleet-0.5.8-linux-arm64.tar.gz) | 运行 `./Start.sh` |
| Linux，musl | [x64](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.8/loomfleet-0.5.8-linux-x64-musl.tar.gz) · [ARM64](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.8/loomfleet-0.5.8-linux-arm64-musl.tar.gz) | 运行 `./Start.sh` |
| Android 8 及以上 | [安卓签名预览版 APK](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.8/loomfleet-0.5.8-android.apk) | [连接已运行的电脑总控](docs/phone.zh-CN.md) |

这是供可信设备试用的预发布版。请按版本核对 SHA-256 校验值，分别见 [Mac 0.5.9](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.9/SHA256SUMS.txt) 和 [Windows、Linux、安卓及 Python 包 0.5.8](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.8/SHA256SUMS)。Mac 版仅做了本地临时签名，尚未通过 Apple 公证。Windows 版未签名。OpenCode 的实际调用在 macOS 上验证。若系统阻止打开，请遵循所在组织的安全要求，也可选择[源码安装](#从源码运行)。

1. 首次打开选「体验本机演示」。三个独立进程会收到同一份示例文件、核对内容并回传结果。演示退出时清理临时目录。
2. 选择这台电脑做总控，在工作台点击「运行示例质检」。先看四条示例订单中哪些有空值、哪些缺列。
3. 打开「设置」，选择专用项目目录并保存。初次使用时建议保留手动确认。

**旧版用户**先阅读[旧总控升级步骤](docs/getting-started.zh-CN.md#从旧版升级)，保留原设备配对和历史记录。

## 接入另外两台电脑

1. 在总控点击「邀请」，数量选 **2**，下载 ZIP 到项目目录以外。在总控解压，**每台电脑只私发一份不同编号的 JSON**，不要发送整个 ZIP。
2. 在另外两台电脑上选择「加入」，打开各自的 JSON 文件。通过独立可信渠道核对总控识别码，确认连接后保持程序运行。
3. 在总控打开「设备」，点「检查连接」。设备重名时，可以按邀请编号查找。需要使用模型时，再由每台电脑的机主选择允许的 Agent。

邀请一台时直接下载 JSON，多台时每批最多 64 份。每份只能首次配对一次，默认 24 小时后过期。发错了可以在「邀请 → 管理邀请」里单独作废未用的那一份。[三台电脑接入指南](docs/getting-started.zh-CN.md#三台电脑接入)

还没有第二台电脑，也可以[在本机演练协作](docs/getting-started.zh-CN.md#在一台电脑上演练协作)。两个脚本模拟文稿和数据岗位，从销量为空的订单开始，演示分工、求助、交付、冲突保护和撤销。无需模型账号。

项目电脑同时负责调度，无需另买服务器。局域网可直连，跨网需要可访问的地址或自己的信令与转发节点。总控关机时，依赖它的新任务会等待。[网络条件与常见问题](docs/getting-started.zh-CN.md#连接不上时)

## 从手机派单

**切网和重开应用后免扫码**。使用配套的 0.5.8 总控、APK 和[专用加密中转](cloudflare/README.md)。在「工作台 → 手机控制 → Cloudflare 加密连接」配对，电脑选择「信任此手机」。只授予需要的设备、文件和功能。手机默认只提交修改。电脑可以在配对时单独允许此手机自主交付。撤销信任或切换项目后，原授权失效。

**临时直连**。打开「工作台 → 手机控制 → 安卓直连」，用手机扫电脑邀请，电脑再扫手机回执并开始直连。如果手机还在等待，点「电脑已开始，立即连接」。等手机显示 8 位码，在电脑输入并选择允许使用的设备、文件和时长。先试一次无需模型的查表任务。手机上无需安装 Agent，执行和审核留在电脑上。

[安卓和浏览器配对指南](docs/phone.zh-CN.md) · [自行构建 APK](android/README.md)

跨网连接需要可用的网络路径，有时需要自建或获准使用的 STUN 服务查询地址。默认没有配置外部服务，打洞失败不会自动改走中转。

## 适合哪些工作

| 需求 | 处理方式 |
| --- | --- |
| 找出哪些订单没填销量 | 表格查找，筛选 `units` 为空的记录，返回 `order_id`、原始行号和完整明细 |
| 交稿前初检 | 标出 Word 或文本中的重复行与待办项，按文档整理链接和 DOI |
| 整理设计素材 | 按文件内容查重，或调用已配置的本地渲染工具 |
| 多语言校对 | 比较不同语言的 JSON 顶层键，找出缺少的条目 |
| 讨论方案 | 仅提供任务描述和共享备注，指定可以参与的设备 |
| 修改代码或文档 | 选择输入文件或发放限时 MCP 授权，验收文件清单、检查差异后写回 |
| 跨平台构建 | 明确选择临时克隆，通过缓存只传缺少的数据块，回传指定工具的产物 |

内置[八个文件工具](docs/operations.md#built-in-tools)。如需模型，可以接入 Codex CLI、Claude Code、OpenCode、本机 Ollama 或自定义适配器。团队模式最多拆成 32 个并行分工，执行端可向同伴求助，复核后可要求返工。涉及精确数值或查表时优先用内置工具。

## 自定义权限

0.5.9 总控可在「设备 → 设备权限」里分别控制各台电脑的任务类型、文件工具、MCP 操作及网页搜索。搜索默认关闭。启用前需要更新对应的执行端，并在该设备上允许委托搜索。[设备权限与搜索](docs/getting-started.zh-CN.md#设备权限与搜索)

「设置 → 权限与限制 → 调整限制」提供 15 项配置，涵盖文件、设备、手机、授权、并发、排队和搜索。多数业务上限可填 0 取消。永久授权和手机直至断开仍需逐次确认。[设置示例和安全边界](docs/getting-started.zh-CN.md#权限与限制)

## 一天能用多少次

新设备默认关闭模型。首次创建的总控默认允许兼容的本地 Ollama 不限次数，其他模型全队每天共享 60 步。升级保留旧配置。

在 **工作台 → 今日模型步骤 → 调整上限** 可选择所有模型不限次数、只让本地 Ollama 不限、设置共享上限或暂停模型派发。规划、执行、复核和重试分别计数，文件工具不占用额度。云模型仍可能收到所选内容并按账号计费。详见[计数与费用](docs/getting-started.zh-CN.md#计数与费用)。

## 从源码运行

以下命令安装 0.5.9。手机可直接安装 0.5.8 版 APK，也可[单独构建安卓端](android/README.md)。

准备 Git、Python 3.11 及以上版本，激活虚拟环境后运行以下命令。首次安装依赖需要联网。

```sh
git clone --branch v0.5.9 --depth 1 https://github.com/xiyuan748-netizen/loomfleet.git
cd loomfleet
python -m pip install .
loomfleet demo --orders
loomfleet open
```

Python 安装包支持手机 HTTPS 页面。安卓直连还需要[编译配套程序](android/README.md)，也可以使用上方已包含它的桌面发行版。

如果使用命令行，可在源码目录执行 `loomfleet hub --project ./examples`，另开同一环境的终端执行以下查询。

```sh
loomfleet run "哪些订单没填销量" --files orders.csv --lookup units "" order_id --wait
```

在总控查看结果。示例表的第 3 行缺少销量，对应订单号 **1002**，无需调用模型。

[运行手册](docs/operations.md) · [使用边界](SECURITY.md) · [更新记录](CHANGELOG.md) · [参与贡献](CONTRIBUTING.md)
