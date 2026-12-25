# Loomfleet

[简体中文](README.zh-CN.md) · **[Try in your browser](https://xiyuan748-netizen.github.io/loomfleet/)** · [30s video](https://xiyuan748-netizen.github.io/loomfleet/pair/#watch) · [Try two computers](https://xiyuan748-netizen.github.io/loomfleet/pair/) · [Downloads](https://xiyuan748-netizen.github.io/loomfleet/#download) · [First run feedback](https://github.com/xiyuan748-netizen/loomfleet/discussions/1) · [Guide](docs/operations.md) · [MIT](LICENSE)

**Keep a project on one computer and put the others to work.** Send a draft to OpenCode on a second Mac or check a table on a Linux box. Share selected files, route each task to the right tool, and bring the results back to one dashboard. Review diffs yourself or opt in to Agent review and automatic delivery.

[![Find two order errors with three checks in your browser](site/preview.png)](https://xiyuan748-netizen.github.io/loomfleet/)

## Try the four-order challenge

- **In a browser** · [Run the checks](https://xiyuan748-netizen.github.io/loomfleet/), then try the corrected sample. Three web workers process the example locally.
- **With a desktop download** · [Choose macOS, Windows or Linux](https://xiyuan748-netizen.github.io/loomfleet/#cli) for the command to run in the extracted folder. The desktop archives include the runtime.
- **With [uv](https://docs.astral.sh/uv/)** · The command below downloads the preview and its dependencies on the first run. Both methods start three isolated workers on one computer without a model account.

```sh
uvx --from https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.8/loomfleet-0.5.8-py3-none-any.whl loomfleet demo --orders
```

Look for `PASS`. Order **1002** has an empty quantity on line 3. Order **1003** has no region field on line 4. A third worker checks the file digest. The temporary project is removed on exit.

**[Try two computers with sample files](https://xiyuan748-netizen.github.io/loomfleet/pair/)**. Leave the project on A, send just `orders.csv` to B, and check that B returned `1002`. [Watch the 30-second walkthrough](https://xiyuan748-netizen.github.io/loomfleet/pair/#watch) with two profiles on one Mac. The optional second task asks OpenCode or Codex to quote one line from a brief.

**[How far did you get?](https://github.com/xiyuan748-netizen/loomfleet/discussions/1)** A one-line report with your OS, version and last successful step helps us fix the first run. Keep files, addresses and invitations private.

**Use OpenCode on another computer.** Enable it in that computer’s worker settings. On the hub, choose **Workers → Use OpenCode** to keep every step on that machine. [Setup and older hubs](docs/operations.md#run-opencode-on-one-worker)

<details>
<summary>See the desktop hub with sample data</summary>

![Three connected workers, five completed file checks and a shipment file waiting for approval](docs/console.png)

*The 0.3.0 console with sample data. One Mac hosted three worker processes. Two ran a local model for drafting and review. The other checks used no model.*

</details>

## Start on one computer

Download the archive for your OS and extract the whole folder. These builds include the runtime. No separate Python install, model account, SSH access or external coordination service is needed for the demo.

| System | Download | Start |
| --- | --- | --- |
| macOS 13+ | [Apple silicon and Intel · 0.5.9](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.9/loomfleet-0.5.9-macos-universal.zip) | Open **Loomfleet.app** |
| Windows | [x64](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.8/loomfleet-0.5.8-windows-x64.zip) · [ARM64](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.8/loomfleet-0.5.8-windows-arm64.zip) | Open **Start.cmd** |
| Linux with glibc | [x64](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.8/loomfleet-0.5.8-linux-x64.tar.gz) · [ARM64](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.8/loomfleet-0.5.8-linux-arm64.tar.gz) | Run `./Start.sh` |
| Linux with musl | [x64](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.8/loomfleet-0.5.8-linux-x64-musl.tar.gz) · [ARM64](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.8/loomfleet-0.5.8-linux-arm64-musl.tar.gz) | Run `./Start.sh` |
| Android 8+ | [Signed preview APK](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.8/loomfleet-0.5.8-android.apk) | [Connect to a running hub](docs/phone.md) |

**Early access for trusted computers.** Check the SHA-256 list for [Mac 0.5.9](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.9/SHA256SUMS.txt) or [Windows, Linux, Android and the Python wheel 0.5.8](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.8/SHA256SUMS). The Mac bundle is ad hoc signed and has no Apple notarization. Windows packages are unsigned. OpenCode integration was tested on macOS. If your system blocks a build, use the [source option](#from-source) within your organization's policy. [Upgrading from 0.2?](docs/operations.md#upgrade-from-02)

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

**Reconnect after a network change or app restart.** Use the 0.5.8 Android app, matching hub and an [owner-configured encrypted relay](cloudflare/README.md). Choose the relay under **Phone control** and approve **Trust this phone** on the computer. The phone keeps only its approved scope. Phone changes require desktop confirmation unless the hub owner separately enables automatic delivery for that phone. Revoking trust or switching projects ends access.

**Temporary direct access.** Open **Overview → Phone control → Android direct**. Scan the private invitation, return the response, and start the connection on both screens. Enter the eight digits shown on the phone. Pick a worker, file and duration. Try looking up an order before allowing model calls. The project and model accounts stay on your computers.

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
| Deliver changes | Review a staged diff yourself or enable [autonomous delivery](docs/operations.md#review-and-delivery) for desktop Agent assignments, approved phone sessions and scoped MCP patches. |
| Build on another OS | Explicitly request a filtered temporary clone. Workers reuse cached blocks and return the selected tool's outputs. |

[Eight built-in tools](docs/operations.md#built-in-tools) work without a model. The hub can route work to Codex CLI, Claude Code, OpenCode, local Ollama or your own adapter. In team mode, a planner can split work into up to 32 parts. Workers can request help and a reviewer can request repairs. A model can still make mistakes. Use exact lookups for exact answers.

## Control access

Under **Settings → Permissions & limits**, set 15 policies for grants, phone sessions, inputs, output proposals, workers, dispatch and search. Most accept zero to remove a business limit. Permanent file grants and open-ended phone access each require explicit approval. [See the defaults and safeguards](docs/operations.md#permissions-and-limits)

## Model access and costs

On a 0.5.9 hub, open **Workers → Worker permissions** and choose what each paired worker can do or apply the same selection to the fleet. [Configure assignments, MCP operations and optional web search](docs/operations.md#worker-permissions).

Models are off on fresh workers. Each computer's owner selects its adapters. A cloud provider may receive selected content and charge the account on that machine.

On a fresh hub, compatible local Ollama workers can run without a daily limit. Other models share 60 steps per day by default. **Overview → Model steps today → Limits** lets you choose a different number, pause model dispatch or remove the limit altogether. Planning, work, review and retries count separately. File tools are exempt. [How counting works](docs/operations.md#model-limits)

## From source

These instructions use the [0.5.9 source](https://github.com/xiyuan748-netizen/loomfleet/tree/v0.5.9). The [Android build](android/README.md) is separate.

With Git and Python 3.11+ in an active virtual environment, run the following. The initial dependency install needs internet access.

```sh
git clone --branch v0.5.9 --depth 1 https://github.com/xiyuan748-netizen/loomfleet.git
cd loomfleet
python -m pip install .
loomfleet demo --orders
loomfleet open
```

The Python wheel supports the HTTPS phone page. For Android direct, [build the peer helper](android/README.md) or choose a desktop release above.

Prefer a terminal? Run `loomfleet hub --project ./examples` from the checkout. In a second terminal with the same environment, try this query.

```sh
loomfleet run "Which orders need a quantity?" --files orders.csv --lookup units "" order_id --wait
```

Open the result in the console. In the sample sheet, **order 1002 on line 3** has no quantity. No model call is involved.

[Setup and troubleshooting](docs/operations.md) · [Trust boundaries](SECURITY.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md)
