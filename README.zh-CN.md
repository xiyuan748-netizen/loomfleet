# Loomfleet

在一台电脑上保管项目，其他电脑按需领取任务。执行端可以只收到几份文件，也可以在临时目录重建经筛选的工作副本。

[English](README.md) · [操作手册](docs/operations.md) · [安全边界](SECURITY.md)

![工作台示例数据](docs/console.png)

## 不写代码也能先试

下载[源码包](https://github.com/xiyuan748-netizen/loomfleet/archive/refs/heads/main.zip)，解压。Windows 打开 Start.cmd，macOS 打开 Start.command，Linux 执行 `python3 start.py`。需要 Python 3.11+ 和 venv，首次安装依赖需要联网。选 4 运行演示，选 1 打开总控。

想检查实际数据，可把项目切到源码中的 examples 文件夹，在「本地工具」选择「检查表格」，勾选 orders.csv，提交后在交付目录查看报告。第 3 条记录缺一列，另外一条记录缺销量。可换成自己的非敏感样例。

内置七个工具可做 CSV 数据质量检查和 Excel 结构统计、Word 文档初检、研究资料链接索引、素材查重、翻译键对照、代码语法检查及文件清单。专业软件通过固定命令接入。表格工具不计算公式，文档工具不判断事实真伪。

## 先用一台电脑体验

支持 Python 3.11 及以上。已安装 uv 时可运行以下命令。

```sh
uvx --from git+https://github.com/xiyuan748-netizen/loomfleet loomfleet demo
```

也可在虚拟环境中下载源码安装。

```sh
git clone https://github.com/xiyuan748-netizen/loomfleet
cd loomfleet
python -m pip install .
loomfleet demo
```

演示会在本机运行总控和三个独立执行进程，完成配对、校验和成果回传，再清理测试目录。无需模型账号。

## 让另一台电脑加入

两边安装同一版本。项目电脑运行以下命令，把地址替换成实际内网 IP。控制台只在这台电脑打开。

```sh
loomfleet hub --project ./your-project --host YOUR_LAN_IP
```

点击「下载配对包」，或另开终端执行 `loomfleet invite studio.invite.json`。每台电脑用一份邀请，24 小时内完成首次配对。请私下传输，切勿公开。

在执行电脑上运行 `loomfleet join studio.invite.json`，保持运行。以后可用 `loomfleet worker` 重连。若需登录启动，先用 `loomfleet join studio.invite.json --once`，再运行 `loomfleet autostart`。不要同时运行两个相同身份的执行进程。

总控点「全员自检」。检查真实在线数量。打开「项目与设置」选择专用项目目录。模型任务需要在执行端登录 Codex CLI、Claude Code 或配置本地模型。默认手动合并。没有选择文件时，模型只收到任务说明和共享记忆。固定首个执行节点不限制后续复核节点。

## 使用范围

- 远程 MCP 授权有时限，可按文件授权阅读和提出修改。代码合并前会检查版本冲突。
- 工具任务需要执行端事先配置固定命令。支持二进制分块缓存、临时克隆和独立交付。不要在有秘密的电脑上运行不可信项目。
- 网络默认使用 TLS 直连。可选自建信令与中继。跨网能否直连取决于路由和防火墙。
- 备份和接管需要额外配置。备用机模式依赖支持可靠排他锁的共享存储。默认关闭。
- 这是早期版本。原 AgentMesh 的旧邀请不能用于此版本。暂未提供 Apple 公证或 Windows 签名。当前安装方式以 Python 包为准。

