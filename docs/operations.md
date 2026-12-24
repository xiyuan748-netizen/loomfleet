# Operator guide

## Lifecycle

Start the project computer with `loomfleet hub --project /absolute/path --host ADDRESS`. A second invocation against a running hub is unsupported. Use one dedicated project directory. Its working files stay in place. Controller state, private keys, snapshots, logs and results live under `~/.loomfleet`. Set `LOOM_HOME` before starting to relocate this directory. Keep it outside the project. Do not point a hub at your home directory.

`loomfleet panel` opens the local dashboard. Use **Invite worker** or `loomfleet invite NAME.invite.json` on the hub. The enrollment window is 24 hours. On the worker run `loomfleet join NAME.invite.json --once`, then delete the invitation. Run `loomfleet worker` in the foreground or use `loomfleet autostart` with the installed package. Remove the user login entry with `loomfleet stop-service`. Windows uses Startup at next login, Linux needs user systemd, and macOS uses launchd. Never share a node directory between processes. A controller starts a local worker unless passed `--no-worker`.

The default worker directory is `LOOM_HOME/local`. To join another hub from the same computer, select a fresh `LOOM_NODE` before joining and use it for every command on that identity. In PowerShell use `$env:LOOM_NODE = "C:\Fleet\second"`. In a POSIX shell use `export LOOM_NODE="$HOME/fleet-second"`.

## Workspace grants

1. Find the enrolled worker ID with `loomfleet status`. On the hub, run the following example against a project containing README.md.
2. On the worker, give its MCP client the command below, replacing GRANT_ID with the returned ID. Use a separate terminal from the worker loop.

```sh
loomfleet grant WORKER_ID --files README.md --write notes.md --ttl 1800
loomfleet mcp --grant GRANT_ID
```

A grant is bound to a worker identity, project path and expiry. Revoke on the hub with `loomfleet drop GRANT_ID`. Existing edit targets must also be listed as readable. Add `--resources RUN_ID` only to share that run's logs, diffs and rendered outputs. Bare `loomfleet mcp` is the hub operator interface and has wider access. Never export it as a remote service.

| Tool | Contract |
| --- | --- |
| remote_list_files / remote_get_structure | Granted paths and sizes only |
| remote_read_file / remote_search_code | UTF-8 bytes as text with SHA-256, or literal search |
| remote_apply_patch | Full new texts in edits, matching SHA-256 values or the string new in base. Returns a staged run ID. |
| remote_get_diff / remote_get_logs | Staged differences and run summaries |
| remote_run_tests | Runs an explicitly granted test recipe once per proposal. Otherwise only parses Python and JSON. |
| remote_screenshot | Existing PNG artifact up to 4 MiB. No desktop capture. |

A normal agent task sees up to 50 selected UTF-8 files, each up to 256,000 bytes and 1 MiB combined. A proposal can include up to 30 text files. Each run stages changes independently. Conflicting versions block merge. File replacement is atomic per path. The entire merge is not a transaction. There is no automatic asset-level lock in Unity. Keep versioned backups.

## Built-in tools

Select **Local tools** in the dashboard or run the following on a hub started with `--project ./examples`. Open **Artifacts** to see the JSON report. All these tools are deterministic and do not use a model.

```sh
loomfleet run "Find incomplete rows" --recipe table-audit --files orders.csv --wait
loomfleet run "Flag draft text" --recipe editorial --files brief.md --wait
```

| Recipe | Inputs and output |
| --- | --- |
| table-audit | CSV/TSV row lengths and missing values by column. XLSX stores counts per sheet, including formula cells, without evaluating formulas. |
| editorial | UTF-8 or DOCX. Lists duplicate paragraphs, long lines and TODO markers. No semantic proofreading. |
| sources | Text or DOCX. Groups URLs and DOI patterns by file. No network lookups. |
| duplicates | Files of any allowed type. Lists identical SHA-256 groups. |
| locales | JSON dictionaries. Compares top-level keys, without interpreting values. |
| syntax | Python and JSON parse check. Marks other files skipped and fails if none can be checked. |
| inventory | Byte size and SHA-256 for each file. |

Use `--verify syntax` on a model task to withhold merge until the staged inputs plus proposed edits pass the recipe. A failed check retries, then feeds back into bounded repair. Other recipe names work too. Test exit status is the gate, not the contents of a report. On a workspace grant, specify `--test syntax` to let the worker enqueue one test per proposal through MCP. Select a test recipe only if you trust it with the granted files.

## Recipes

A worker owner creates `tools.json` in the worker directory. See [examples/tools.json](../examples/tools.json). Use absolute executable paths when they are not on PATH. Standard input for custom model adapters is the task prompt. Return one JSON object on stdout in the format requested by the prompt. Example keys:

```json
{
  "model": "your-local-ollama-model",
  "agents": {"internal": ["/opt/my-agent", "--json"]},
  "skills": {"review": "Trace data flow before proposing a fix."},
  "recipes": {"check": {"argv": ["/opt/trusted/check-project", "{input}", "{output}"], "timeout": 300}}
}
```

Select a custom model with `--engine internal`. Skills are short local prompt instructions, never uploaded executable plugins. The planner can route to a named skill with an @name task prefix. Missing capabilities stay queued. The worker reports CPU count, OS, load where available and configured tools. Dispatch favors available workers and has a short load preference, without GPU reservation.

```sh
loomfleet run "Render frame 1" --recipe blender-render --files scene.blend --wait
loomfleet run "Check trusted project" --recipe unity-check --clone --wait
```

A recipe always runs fixed local argv in a temporary directory. Only the owner's configuration determines the command. The task description never becomes a shell command. Programs receive paths for input and output. Each worker downloads missing 256 KiB blocks after hashing, reconstructs inputs, uploads output blocks and returns a manifest. Look under `runs/RUN_ID/result-*` on the hub. The default upper estimate for input is 8 GiB counted in whole blocks per file. Outputs are capped at 8,192 blocks and 1,000 files. Blocks persist for reuse. Project cloning skips dot paths, links, common build folders, sensitive names and unsupported paths. Inspect inputs before using clone. Never use it on a directory containing credentials. This is a filtered working copy without Git history. No automatic writeback of binary artifacts.

Only run tools you trust on trusted files. Unity may execute editor code. Rendering and testing can require separately installed software, licenses and device drivers. For an offline model, install Ollama and prepare the chosen model before starting. The default inventory recipe needs no external program.

## Networks

Default TLS worker port 48336, local HTTP console 48335. Override with LOOM_PORT and LOOM_UI. Bind to one interface using LOOM_BIND. An invitation includes an explicitly supplied host, hostname, a best-effort local IP and a trust anchor. Use a reachable IP or DNS name for different networks. Allow the worker port only on trusted networks. Do not expose the console.

Optional WebRTC uses `python -m pip install ".[rtc]"` on each participating machine. Run `loomfleet signal` on an owner-controlled reachable machine. It binds loopback port 48337 by default. Put a private authenticated reverse proxy with WebSocket support in front of it for WAN use. Do not expose the experimental broker to the public internet. On the hub set LOOM_SIGNAL to the reachable WebSocket base URL before launching and generating invites. For example, for local testing use `ws://127.0.0.1:48337`. Set LOOM_STUN on both ends to your own STUN URL if available. The broker is an in-memory forwarder and sees routing metadata. Per-invitation Fernet envelopes protect content. ICE attempts a direct data channel. Larger RPCs and fallback traffic use the broker. Standard TLS is tried first. LOOM_RTC_ONLY=1 on the worker forces the optional path. LOOM_RELAY_ONLY=1 in addition skips the direct channel. Test with `python -c "from loomfleet.demo import demo; demo(2, True)"`. No third-party relay is required. Connectivity is not guaranteed.

## Recovery

Strict storage uses the owner directory. Normal tasks send input only to assigned nodes. Completed work may remain in a worker outbox while disconnected. An expired lease can result in repeated work. Recipes should be idempotent.

```sh
loomfleet backup /private/checkpoint.sealed --key /private/offline.key
loomfleet restore /private/checkpoint.sealed --key /private/offline.key
```

Use a separate fresh LOOM_HOME to restore. Keep the generated key private and separate. Snapshots include the hub identity, database, staged runs, cached blocks and filtered project files. They exclude workstation tools and local model credentials. The in-memory snapshot limit is 128 MiB before compression. Never treat a filtered checkpoint as your only backup. Restore disables auto-merge, drops grants and requeues interrupted leases.

For a controlled standby experiment, stop the hub, then run `loomfleet standby SHARED_ARCHIVE --key LOCAL_KEY` on the initialized hub. Wait for a successful checkpoint. Copy the key privately to a second computer, use an empty LOOM_HOME there and run the same command pointing at the exact same archive with its local key. The second process waits for an exclusive filesystem lock. On release it restores the latest checkpoint and serves the same hub identity. The hub has no embedded worker in standby mode. Reconnection requires an address that follows the active host, for example an operator-managed floating address. Rebuild a former primary in an empty directory before rejoining. The interval is 30 seconds. This assumes reliable inter-host locks, no network partition and only one writer. There is no quorum, stale-owner fencing or guaranteed zero-loss failover. Do not use cloud-synced folders.

