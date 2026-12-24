# Loomfleet

**One project. Many computers.** Keep the working copy on your laptop, ask another machine's agent for a patch, and send just the scene files to a render box.

[中文](README.zh-CN.md) · [Operator guide](docs/operations.md) · [Security](SECURITY.md) · [Checks](docs/ci/)

![Loomfleet dashboard with illustrative render, review and verification tasks](docs/console.png)

*Console preview with example data. Early access for trusted teams. The hub is an ordinary computer you own.*

## Pick a first task

| Team | Try it with no model account |
| --- | --- |
| Operations | Audit missing values and row widths in a CSV. Count formulas and populated cells in an XLSX. |
| Editorial | Flag repeated paragraphs and unfinished notes in Word or Markdown. |
| Research | Collect URLs and DOI references by source document, without fetching them. |
| Localization | Find missing top-level keys across JSON translation files. |
| Creative production | Group duplicate assets by file hash, or run a locally configured renderer. |
| Engineering | Parse Python and JSON before merging, or supply a trusted build recipe. |

[See the seven built-in tools and their limits](docs/operations.md#built-in-tools). Bring other tools through local recipes. There is no industry-specific software requirement.

## Run the three-worker demo

Prefer a menu? Download the [source ZIP](https://github.com/xiyuan748-netizen/loomfleet/archive/refs/heads/main.zip), extract it and open **Start.cmd** on Windows, **Start.command** on macOS or run `python3 start.py` on Linux. Choose **4**. This requires Python 3.11+ with venv and internet access for the initial dependency install. If a launch script is blocked, run `python3 start.py` from the extracted directory.

Python 3.11+ on macOS, Linux or Windows. With [uv](https://docs.astral.sh/uv/):

```sh
uvx --from git+https://github.com/xiyuan748-netizen/loomfleet loomfleet demo
```

Or clone and install in a virtual environment:

```sh
git clone https://github.com/xiyuan748-netizen/loomfleet
cd loomfleet
python -m pip install .
loomfleet demo
```

The demo starts a loopback hub and three real worker processes, checks that they received the same bytes, returns an inventory artifact, then removes the temporary fleet. It uses no model, credentials or external coordination service.

## Connect two computers

Install the same version on each. In one terminal on the computer that owns your project, start the hub. Pass the LAN address other computers can reach.

```sh
loomfleet hub --project ./your-project --host YOUR_LAN_IP
```

A local console opens. In another terminal, create a private invitation for one trusted worker. Give each worker its own file. Do not commit or post it.

```sh
loomfleet invite studio.invite.json
```

Transfer the file privately. On the second computer:

```sh
loomfleet join studio.invite.json
```

Leave the two processes running. Back on the hub:

```sh
loomfleet run "Check all online workers" --mode probe --wait
loomfleet run "Inventory this input" --recipe inventory --files README.md --wait
```

Use a filename that exists in your project. To pin the inventory to a particular worker, append `--target NODE_ID`. Find IDs with `loomfleet status`. After a restart, resume an enrolled device with `loomfleet worker`.

## Choose what leaves the project computer

| Use case | What the worker gets | What comes back |
| --- | --- | --- |
| Ask a question | Brief, shared notes and optional selected text | Report and review |
| Change code | Selected text or an expiring MCP grant | A diff against the original bytes |
| Run a local tool | A manifest of authorized files and missing blocks | Output artifacts and execution summary |
| Rebuild a workspace | An explicit filtered clone in a disposable directory | Outputs from an owner-configured recipe |

With a signed-in Codex or Claude Code CLI, try `loomfleet run "Review the installation instructions for missing steps" --mode report --files README.md --wait`. The default team mode asks a planner for up to 32 independent tasks. A worker can ask a peer for advice. A reviewer can request up to two repairs. Changes wait for owner approval by default. Model review is distinct from passing tests.

## Where to go next

- [Give a remote MCP client access to two files](docs/operations.md#workspace-grants)
- [Render with Blender, check a Unity project or register your own tool](docs/operations.md#recipes)
- [Use a network you control, WebRTC or a self-hosted relay](docs/operations.md#networks)
- [Run an encrypted checkpoint or a warm standby](docs/operations.md#recovery)

**Limits.** Trusted peers only. Workers see assigned input, and cloud models may process it. Keep credentials out of your workspace. No arbitrary remote shell API. Recipe programs can execute project code with the worker user's privileges. No automated WAN setup. One active project owner, no distributed consensus. See the [trust model](SECURITY.md) before enabling tools.

## Develop

```sh
python -m pip install -e ".[test,rtc]"
python -m pytest -q
python -c "from loomfleet.demo import demo; demo(30)"
```

The scale check exercises 30 processes on one host. It does not measure 30 physical machines, model throughput or internet latency. Pull requests that include a minimal reproducer and tests are especially useful. [Contributing](CONTRIBUTING.md) · [MIT](LICENSE)


[Verification notes](docs/verification.md) · [Inactive CI templates](docs/ci/)
