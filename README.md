# Loomfleet

**Run a team of AI agents and file tools on computers you own.** Keep the main project on one machine. Let a second Mac review a draft, a Linux box check data, or a Windows workstation run a tool it already has.

[简体中文](README.zh-CN.md) · [OpenCode preview](https://github.com/xiyuan748-netizen/loomfleet/releases/tag/v0.5.5-opencode.1) · [Android APK](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.2/loomfleet-0.5.2-android.apk) · [Operator guide](docs/operations.md) · [Verified scenarios](docs/verification.md) · [MIT](LICENSE)

**Use OpenCode on another computer.** Enable it in that computer’s worker settings. On the hub, choose **Workers → Use OpenCode** to keep every step on that machine. [Setup and older hubs](docs/operations.md#run-opencode-on-one-worker)

![Three connected workers, five completed file checks and a shipment file waiting for approval](docs/console.png)

*The 0.3.0 console with sample data. One Mac hosted three worker processes. Two ran a local model for drafting and review. The other checks used no model.*

## Start on one computer

Download the archive for your OS and extract the whole folder. These builds include the runtime. No separate Python install, model account, SSH access or external coordination service is needed for the demo.

| System | Download | Start |
| --- | --- | --- |
| macOS 13+ | [Apple silicon and Intel](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.5-opencode.1/loomfleet-0.5.5-macos-universal.zip) | Open **Loomfleet.app** |
| Windows | [x64](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.5-opencode.1/loomfleet-0.5.5-windows-x64.zip) · [ARM64](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.5-opencode.1/loomfleet-0.5.5-windows-arm64.zip) | Open **Start.cmd** |
| Linux with glibc | [x64](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.5-opencode.1/loomfleet-0.5.5-linux-x64.tar.gz) · [ARM64](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.5-opencode.1/loomfleet-0.5.5-linux-arm64.tar.gz) | Run `./Start.sh` |
| Linux with musl | [x64](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.5-opencode.1/loomfleet-0.5.5-linux-x64-musl.tar.gz) · [ARM64](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.5-opencode.1/loomfleet-0.5.5-linux-arm64-musl.tar.gz) | Run `./Start.sh` |
| Android 8+ | [Signed preview APK](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.2/loomfleet-0.5.2-android.apk) | [Connect to a running hub](docs/phone.md) |

**Early access for trusted computers.** Check the [desktop SHA-256 sums](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.5-opencode.1/SHA256SUMS). The Mac bundle is ad hoc signed and has no Apple notarization. Windows packages are unsigned. OpenCode integration was tested on macOS. If your system blocks a build, use the [source option](#from-source) within your organization's policy. [Upgrading from 0.2?](docs/operations.md#upgrade-from-02)

1. Choose the **local demo**. Three isolated workers verify the same file and send back reports. The temporary project is removed afterward.
2. Start a **hub** on the computer with your project. Run the sample check on its dashboard to see missing values and inconsistent rows in four example orders.
3. Open **Settings** and select a dedicated project folder. Leave automatic changes off while you try it.

## Add two more computers

1. On the hub, click **Invite**, choose **2** and download the ZIP. Extract it on the hub, outside your project. Send each owner **only their own numbered JSON** in private. Keep the ZIP on the hub.
2. On each worker, choose **Join**. Open the JSON file, compare the hub code through a separate trusted channel and confirm. Keep the apps running.
3. On the hub, open **Workers** and choose **Check connections**. Search by invitation number to tell computers with the same name apart.

One worker gets a single JSON file. For larger teams, issue up to 64 files per batch. Each expires after 24 hours by default or on first use. **Invite → Manage invitations** lets you expire one unused file if a handoff goes wrong. [Pairing and upgrades](docs/operations.md#pairing)

Want to see agents pass work to each other first? [Try the offline team rehearsal](docs/verification.md#offline-team-rehearsal). Two scripted workers check an order, ask for help, submit files and catch a conflicting edit. It runs on one computer with no model account.

The project computer hosts the queue and console. On a LAN, workers connect directly to it. Across networks you need a reachable address or your own signaling and forwarding setup. [Network options and limitations](docs/operations.md#networks)

## Send a task from your phone

Open **Overview → Phone control → Android direct**. Scan the private invitation, return the response, and start the connection on both screens. Enter the eight digits shown on the phone. Pick a worker, file and duration. Try looking up an order before allowing model calls. The project and model accounts stay on your computers.

[Pair Android or a browser](docs/phone.md) · [Build from source](android/README.md)

Direct connections need a usable network path. Cross-network pairing may require a self-hosted or approved STUN server. No public server is configured by default. If direct connectivity fails, the app stops without using a relay.

## What can the team do?

| Request | How it works |
| --- | --- |
| Which orders have no quantity? | Look up an empty `units` field, return `order_id` with source line numbers, export the matches. |
| Check a report before handoff | Flag repeated lines and TODOs in Word or text, or index links and DOIs without fetching them. |
| Check a creative asset folder | Group identical files by hash. Run an installed renderer through a locally defined recipe. |
| Compare translations | Find missing top-level keys across JSON files. |
| Ask for two design proposals | Share only a brief and project notes. Select the workers allowed to participate. |
| Deliver changes | Review a staged diff yourself or enable [autonomous delivery](docs/operations.md#review-and-delivery) for Agent assignments, approved phone sessions and scoped MCP patches. |
| Build on another OS | Explicitly request a filtered temporary clone. Workers reuse cached blocks and return the selected tool's outputs. |

[Eight built-in tools](docs/operations.md#built-in-tools) work without a model. The hub can route work to Codex CLI, Claude Code, OpenCode, local Ollama or your own adapter. In team mode, a planner can split work into up to 32 parts. Workers can request help and a reviewer can request repairs. A model can still make mistakes. Use exact lookups for exact answers.

## Control access

Under **Settings → Permissions & limits**, set 15 policies for grants, phone sessions, inputs, output proposals, workers, dispatch and search. Most accept zero to remove a business limit. Permanent file grants and open-ended phone access each require explicit approval. [See the defaults and safeguards](docs/operations.md#permissions-and-limits)

## Model access and costs

Models are off on fresh workers. Each computer's owner selects its adapters. A cloud provider may receive selected content and charge the account on that machine.

On a fresh hub, compatible local Ollama workers can run without a daily limit. Other models share 60 steps per day by default. **Overview → Model steps today → Limits** lets you choose a different number, pause model dispatch or remove the limit altogether. Planning, work, review and retries count separately. File tools are exempt. [How counting works](docs/operations.md#model-limits)

## From source

The commands below install the OpenCode desktop preview. The [Android client](android/README.md) stays on the 0.5.2 preview.

With Git and Python 3.11+ in an active virtual environment, run the following. The initial dependency install needs internet access.

```sh
git clone --branch v0.5.5-opencode.1 --depth 1 https://github.com/xiyuan748-netizen/loomfleet.git
cd loomfleet
python -m pip install .
loomfleet demo
loomfleet open
```

The Python wheel supports the HTTPS phone page. For Android direct, [build the peer helper](android/README.md) or choose a desktop release above.

Prefer a terminal? Run `loomfleet hub --project ./examples` from the checkout. In a second terminal with the same environment, try this query.

```sh
loomfleet run "Which orders need a quantity?" --files orders.csv --lookup units "" order_id --wait
```

Open the result in the console. In the sample sheet, **order 1002 on line 3** has no quantity. No model call is involved.

[Setup and troubleshooting](docs/operations.md) · [Trust boundaries](SECURITY.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md)
