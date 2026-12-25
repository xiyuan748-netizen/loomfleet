# Operator guide

[Get started](../README.md) · [中文指南](getting-started.zh-CN.md) · [Trust boundaries](../SECURITY.md) · [Verification](verification.md)

**New to this?** [Try one lookup on a second computer](https://xiyuan748-netizen.github.io/loomfleet/pair/). The sample contains one order sheet and one short brief. Keep them in a separate scratch workspace.

## Lifecycle

Keep the app, private profile and dedicated project in separate directories. Only the hub needs the main working copy. Pick a small project with no sensitive data first. Do not use a home folder as the project.

The examples use the installed `loomfleet` command. Portable equivalents are `./loomfleet` in the extracted Linux directory, `.\loomfleet.cmd` on Windows and `./Loomfleet.app/Contents/MacOS/Loomfleet --cli` on macOS. The CLI on macOS can also be used from a persistent install location. Run CLI commands from a directory you trust.

| Task | Command |
| --- | --- |
| Open the browser launcher | `loomfleet open` |
| Use a terminal menu | `loomfleet menu` |
| Identify the role of this profile | `loomfleet identity` |
| Check this install | `loomfleet doctor` |
| Start the project computer | `loomfleet hub --project ./examples` |
| Reopen the local console | `loomfleet panel` |
| Check an active hub or its workers | `loomfleet health` or `loomfleet status` |
| Test the connected workers | `loomfleet run "Check workers" --mode probe --wait` |

Substitute the path to your project for `./examples`. To run without launching a browser use `--headless`. To stop the hub from handling assignments itself, add `--no-worker`. One hub owns a profile. Restart the same hub without `--project` to keep the saved location. The console only listens on the hub's loopback interface. Its launch link is single-use. Lock the console when you leave and use `panel` to open a new session.

The default private profile is `~/.loomfleet`. To relocate it, set `LOOM_HOME` before starting or put `--home PATH` before the subcommand on every invocation. This directory contains credentials, history, staged outputs and cache. The default worker directory is `LOOM_HOME/local`. A separate worker identity requires a fresh `LOOM_NODE` or a fresh profile and consistent use of that location. Never run two processes with the same worker identity.

### Pairing

On the hub, use **Invite** and select the number of computers. For one computer, download the JSON file. For 2–64 computers, download the ZIP, extract it on the hub and privately send **one different JSON file to each owner**. The ZIP contains every invitation. Keep it private and outside your project. Issue another batch for a larger team.

<img src="invite.png" alt="Invite two workers and download the ZIP. Sample address and hub code obscured." width="420">

To issue one invitation from the terminal, change to a private directory outside the project and run the following.

```sh
loomfleet invite studio.invite.json
```

For two workers, use the batch command. The second command shows references and expiration times without exposing the credentials.

```sh
loomfleet invite studio.invites.zip --count 2
loomfleet invitations
```

For each handoff, record which owner received which filename. A reference identifies the invitation that was used. It cannot prove that the intended recipient opened it. On the worker, inspect the address and compare the displayed hub code with the owner by a separate trusted channel **before** joining. Substitute the actual JSON filename below. The CLI join command accepts the invitation without an extra prompt.

```sh
loomfleet inspect-invite studio.invite.json
loomfleet join studio.invite.json
```

The default enrollment window is 24 hours. Each invitation allows one first pairing. After joining, delete the invitation from both ends. Delete the ZIP after distribution. Leave the worker running. Use `loomfleet worker` to reconnect after quitting. In the dashboard, **Workers → Check connections** runs a probe. Each machine needs a network path to the hub. See [networks](#networks).

**If a file is lost**, open **Invite → Manage invitations**, search by number or original filename and expire the unused invitation. The CLI equivalent is `loomfleet expire-invite REFERENCE`, using a reference from `loomfleet invitations`. If the whole ZIP was exposed, expire all affected invitations. Check **Workers** for unexpected enrollments and revoke those devices separately. Expiring invitations has no effect on existing connections. Older unnumbered invitations can be expired with the entire pending list.

For an optional per-user worker at login, pair once with `loomfleet join studio.invite.json --once`, then run `loomfleet autostart` from a persistent installation. Run `loomfleet stop-service` to remove the login entry. Windows starts on the next sign-in, Linux requires user systemd, and macOS uses launchd. Stop the foreground worker first. Do not also start a GUI worker with the same identity. Remove the entry before changing the install path or migrating a profile.

## Update one worker at a time

Leave the hub running. A pairing lets the computer request assignments. It gives the hub no permission to install software or change a Mac's power settings.

1. Start with an idle computer. In **Workers → Manage**, record the worker ID and pause new assignments. Let the last result reach the hub and check the worker for pending results. Queue deadlines still apply. Keep the pairing. A new identity cannot collect work restricted to the original ID.
2. Stop the old program on that computer, back up the profile and open the new build under the same account. For a [portable 0.2 Mac worker](#upgrade-from-02), choose **Import the worker** and review local tools and model permissions again. Use the same profile for 0.3 and later.
3. Check the returning ID, version and allowed adapters. On a Mac, check **Keep Display On While Hosting or Working** in the app menu. The hub can show the worker's request to macOS. It cannot measure the physical screen. Resume only the workers you paused for this update. Test a connection before moving on.

In 0.5.8 and 0.5.9 the status and version filters work together. **Version not reported** means the worker supplied no version. A **different** version may be newer or older than the hub. Offline rows show the last version received. **Check Mac display** shows online Macs with missing, disabled or unsuccessful display requests. A paused worker can still have an assignment in flight and will appear under both **Paused** and **Busy** until the result arrives or the lease ends. The original 0.5.2 download shows individual details under **Manage**.

## Upgrade from 0.3.0

Finish queued work, back up the project and profile, then quit the old program. If a login entry launches the old worker, remove it before changing installation paths. Reopen the updated app with the same profile, project, address and ports. There is no import step for this update. Never start both copies with the same identity. Verify the device list, history and model policy. Older outstanding invitations remain usable until first use, expiry or cancellation. They have no searchable reference.

The hub can be upgraded first. The same profile-based approach applies to 0.3.1, 0.4.x and earlier 0.5 builds. Update workers individually for current limits and Mac display controls. Pair temporary phones again after restarting. From 0.5.7, a trusted Android phone reconnects to its original hub profile and project. Reopen paired workers with their existing profiles and use **Check connections**. Recreate login entries as needed.

## Upgrade from 0.2

Finish or cancel active work, make a separate project backup, stop the previous program and prevent any old login item from restarting it. Closing a browser tab does not stop a terminal process. On a fresh Mac install, the app recognizes profiles created by the old Loomfleet desktop wrapper. Choose **Import the hub** or **Import the worker**. Existing users of a custom profile can use the CLI.

```sh
loomfleet --home ./new-profile import-profile ./previous-profile --check
loomfleet --home ./new-profile import-profile ./previous-profile
loomfleet --home ./new-profile hub
```

Use absolute paths for ongoing operation. For an imported worker, replace the final `hub` with `worker`. The check stages a temporary copy and performs validation without installing a profile. The actual destination must be fresh and separate. Allow free space for the copied profile. The old profile stays in place. **Never run the original and the copy at the same time.**

A hub import keeps the existing project path, worker identities, saved limits, task history and referenced file blocks. It resets automatic changes, grants, outstanding invitations and local operator sessions. Re-enable local adapters explicitly. An imported worker keeps its pairing. Custom local recipes and model access need to be configured again. Other machines keep their own permissions. Upgrade those too, especially before using newer tools. A legacy worker may lack the local-model indicator and will consume the shared limit.

If using a 0.2 profile in place, the first 0.3 database upgrade saves its previous database in `pre-v3.sqlite`. This covers the database only. Before going back, stop the new instance and use the old complete profile with a matching copy of the project. Check for identities that were revoked since that backup. Prior AgentMesh installations and invitations use a separate format.

## Model limits

A model step is charged to the hub counter when it assigns work. A plan, two independent jobs and one review add four steps. A retry counts again. The provider may bill several requests, one request or none for a step. File checks, direct MCP reads and connection probes do not consume model steps. A custom recipe that itself calls a paid service is outside this counter.

Use **Overview → Model steps today → Limits**, or run one of the following on the active hub.

| Policy | Example |
| --- | --- |
| Inspect today's total, remaining steps and adapter counts | `loomfleet budget` |
| Exempt compatible local Ollama workers and cap all other adapters, the fresh-profile default | `loomfleet budget --limit 60 --except-local` |
| Share one limit, including Ollama | `loomfleet budget --limit 3000` |
| Remove the daily limit for all enabled adapters | `loomfleet budget --unlimited` |
| Stop assigning model steps and keep file tools available | `loomfleet budget --pause` |

Limits apply across workers. A zero limit pauses model dispatch even on local workers. A lower limit will leave already assigned work running. Raising or removing a limit can allow queued work to start immediately. A policy change recomputes usage from the day's counters and does not reset them. Counts reset at midnight on the hub's local clock. Provider fees and throttling still apply. Configure spending controls with the account owner.

## Worker permissions

On a 0.5.9 hub, go to **Workers**, open a paired worker and choose **Worker permissions**. A fresh pairing accepts locally offered capabilities with public search off. Saving creates an explicit allowlist for that worker ID. New capabilities then require a new selection. A worker cannot change this list by polling. Re-pairing creates a different identity.

- Select analysis, solo editing, team work and MCP patch review per adapter. For review and repair, allow file input because those steps receive proposed changes. Jobs containing project notes need permission for those notes. File verification needs file input, verification and the specific file tool.
- Phone and automatic jobs also require their respective permissions. The phone scope, agent budget and project delivery settings still apply. MCP actions require a separate active workspace grant. Each switch controls an operation. Other allowed operations such as code search and diffs may still show file contents.
- Use **Replace permissions on all paired workers** to overwrite the lists on all current workers, including offline ones. Each retains only selected capabilities that it last advertised. This excludes the hub. Names of custom tools and skills may refer to different commands on different machines. Check them before applying to all.
- Revoking access cancels affected running assignments and invalidates their leases. The worker learns at its next check. This cannot recall data already sent, undo earlier work or guarantee termination of a provider request. Queued jobs wait for an eligible worker. If another operator changes permissions, reopen the panel before saving.

### Public web search

Update the worker and allow search delegation once in its Agent settings or run `loomfleet agents --delegate-search` there. After the next poll, select **Public web search** for each desired adapter on the hub. To withdraw delegation on the worker use `loomfleet agents --no-delegate-search`. Older workers still honor hub scheduling restrictions because the hub filters assignments before sending them.

The setting requests [Codex live search](https://developers.openai.com/codex/config-reference/), [Claude Code WebSearch](https://code.claude.com/docs/en/cli-reference) or [OpenCode websearch](https://opencode.ai/docs/permissions/) on every new job assigned to the selected adapter. Support depends on the local CLI, provider and account. Queries may disclose task data to external search providers and may incur charges. Keep search off for sensitive tasks. No general shell, arbitrary URL fetching or remote installation is granted. Model API traffic remains separate. Custom adapters and file tools run with their own local permissions. These controls govern Loomfleet dispatch and do not act as an operating system firewall.

## Run OpenCode on one worker

1. On the chosen worker, install the [OpenCode CLI](https://opencode.ai/v1/docs/cli/) and configure a working model under the account running Loomfleet. Keep the worker's existing pairing when [upgrading](#update-one-worker-at-a-time).
2. Open **Worker settings**, turn on **OpenCode** and save. Leave the model blank for the local default or supply a specific `provider/model`. The hub sees `opencode` once the worker next polls. Discovery checks for an executable only. It cannot verify sign-in.
3. On the hub, open **Workers**, find the computer and choose **Use OpenCode**. Pick analysis, a single assignment or a team task. Review the files and submit. The shortcut restricts every step to this computer. With an older compatible hub use **New task → Routing and verification**, select `opencode`, choose the first worker and check only that worker under **Restrict every step**.

For the command line, these are separate worker and hub commands. On the hub, replace both occurrences of `WORKER_ID` with the same ID from `loomfleet status`.

```sh
loomfleet agents --allow codex opencode
loomfleet run "Summarize this brief" --mode report --files brief.md --engine opencode --target WORKER_ID --workers WORKER_ID --wait
```

The first command replaces the allowed list. To allow only OpenCode use `loomfleet agents --allow opencode`. To select a model on the worker use `loomfleet agents --opencode-model provider/model` or pass `""` to clear the override. Both adapters can stay enabled. Explicit OpenCode tasks never fall back to Codex. **Automatic** can select any allowed agent. Disabling an adapter on a worker prevents future calls and leaves already running calls alone.

The built-in adapter uses a new task database, passes the prompt on standard input and requests a text-only reply with [tools denied](https://opencode.ai/docs/permissions/) by default. The optional [public web search](#public-web-search) setting permits only websearch. It imports model and provider settings from the worker's global JSON or JSONC files. OpenCode handles authentication locally. The hub receives the proposed result, not the provider settings, login or previous sessions. Selected text and project notes may go to the provider. Review, retries and work count separately against [model limits](#model-limits).

Tested with OpenCode CLI 1.18.12 and 1.19.6. Project instructions, MCP configuration and external plugins are excluded. A GUI launcher may lack shell-only variables. Use a working provider configuration that does not require those plugins. If `tools.json` already defines a custom `opencode` adapter, that command and its own permissions take precedence. Rename it locally to use the built-in adapter. Only run trusted executables and providers. These controls do not provide an OS sandbox.

### Check OpenCode on the worker

In **Worker settings → OpenCode**, choose **Check CLI**, or run `loomfleet opencode-check` locally. This explicit check reads the version and available command options in a temporary profile. It makes no model request, tests no credentials and leaves the allowed list unchanged. Compare the displayed version with `opencode --version` in your usual terminal if the two launch methods behave differently.

On a failed model task, the built-in adapter can return a short error category and, when available, the numeric CLI version. It keeps diagnostic output on the worker. `FLAGS` means the command rejected an option. `MODEL` or `PROVIDER` points to model selection or provider availability. For `AUTH_401` check the account running the worker. `DENIED_403` indicates an access denial, `BILLING_402` a payment requirement and `LIMIT_429` a rate or quota limit. `FAILED` means the cause could not be classified. Avoid sending raw provider logs, credentials or configuration to the hub.

## Assign work

Models are opt-in on each fresh worker. Install the CLI and log in locally for Codex or Claude Code. For Ollama, start your local service and prepare a model before using Loomfleet. **Find models** reads the local inventory without pulling anything. Choose one and explicitly allow the adapter. The local adapter accepts a loopback HTTP endpoint only and rejects advertised cloud models. Check the model service and its own settings before relying on offline operation.

```sh
loomfleet agents
loomfleet local-models
loomfleet agents --model MODEL_NAME --allow ollama
loomfleet agents --disable-all
```

Treat the lines as separate examples. `--allow` replaces the complete ordered list, for example `--allow codex claude`. `--disable-all` affects future model calls on this worker. Inspect the state on the machine you changed. Tool detection does not validate credentials or subscription status.

Use `--workers ID1 ID2` to restrict **all** stages, including review. `--target ID` pins only the first assignment. The default mode is `team`. A planner may request 1–32 parallel tasks. A worker can request advice, and review can lead to bounded repairs. A second assignment may run on the same physical computer. A separate review is no guarantee of independent judgment.

```sh
loomfleet run "List unclear instructions" --mode report --files brief.md --wait
loomfleet run "Quote the first sentence exactly" --mode report --files brief.md --extract --wait
loomfleet run "Draft a short summary in review.md" --mode single --files brief.md --deliver review.md --wait
```

A model task can use selected text or just a brief and shared project notes. `--extract` requires a verbatim passage in the input. `--deliver` defines the exact list of required nonempty text files. `--contains` requires a literal in the output. Repeat the last two options to specify multiple requirements. Use `--verify syntax` for Python or JSON, or specify another suitable verification recipe. The exit status is the check. A successful diagnostic report can still describe data errors.

Each queued step inherits the hub’s queue policy at submission, initially 24 hours. Set its default with `loomfleet limits --queue-seconds SECONDS`. Override one run with `--queue-timeout SECONDS`. Zero removes the deadline. A CLI `--wait` has its own timeout, 1,800 seconds by default. CLI exit 124 leaves the task active. Find the ID with `loomfleet history`, then use `loomfleet inspect RUN_ID` or `loomfleet cancel RUN_ID`. Use `loomfleet again RUN_ID` to submit a fresh run only when repeating the work is safe.

## Queue status

On a 0.5.8 or 0.5.9 hub, select **Overview → View queue** or **Task history → In queue**. The overview lists reasons by step. A task may have an active step and several waiting steps. It appears once in the queue. Select the task to inspect each step and its worker, if one was selected.

```sh
loomfleet queue
loomfleet history --filter queued --limit 10
loomfleet history --filter queued --q "orders"
```

The first command returns only counts and times, the concurrency setting and reason codes. It omits task names, IDs, device names, addresses, and project paths. `oldest_since` and `next_deadline` are Unix seconds. A null deadline means no queued step has a deadline. History contains local task details, including the oldest queued step for each task. It lists the earliest deadlines first, then tasks with no deadline. The phone has a separate, scoped view.

| Reason | What to check |
| --- | --- |
| `offline` | A selected worker needs to reconnect. On that computer, reopen the existing worker profile and check the route to the hub. Other online computers can be outside the task’s selection. |
| `busy` | Every eligible worker is occupied. Raising concurrency alone will not free a worker. |
| `parallel_limit` | An eligible worker is idle and the hub has reached its concurrency setting. Wait for an active step, or review **Settings → Permissions & limits**. |
| `daily_limit` | Model dispatch is paused or the applicable budget is exhausted. Check **Model steps today**. Built-in tools are exempt. |
| `task_paused`, `fleet_paused`, `worker_paused` | Check the task, the hub queue, or the selected workers. Pausing does not stop the queue timer. |
| `missing_model`, `missing_tool`, `missing_skill` | Check capabilities and permissions on the selected workers. Keep the selection as narrow as the task requires. |
| `no_workers` | No enrolled worker remains in scope. Check for a removed device. |
| `retry_delay`, `dispatching` | Waiting for the next attempt or for an eligible worker to poll. |

Queue views never change the selection, retry a task, extend a deadline or grant permissions. A retry starts a new queue timer using the timeout saved with that task.

## Review and delivery

By default, the hub stages changes for inspection. To delegate delivery, select **Settings → Workspace → Autonomous delivery for all Agent tasks**, save the workspace, and approve automatic writes once. This also enables **Apply approved model changes automatically**. The latter setting by itself covers desktop model assignments only. The policy does not apply older staged proposals retroactively.

| New work with autonomy enabled | How it finishes |
| --- | --- |
| Single assignment or team | A review step checks the proposed files. The hub applies approved changes after required checks succeed. |
| Phone assignment | Choose workers and files. The desktop owner must separately select **Allow Agent tasks** and **Allow automatic delivery for this phone** during pairing. Revoked or expired sessions cannot auto-apply pending changes. |
| MCP patch | The hub queues an Agent review within the hub and original worker pool, runs the grant's configured test and checks that the grant still covers the files. Existing grants can submit new patches. |
| Reports, probes and read-only tools | Results appear in history without changing project files. |

Rejected work, failed verification and recoverable changes to selected text inputs share a maximum of two repair rounds. Each repair needs fresh review. The hub preserves a different file that appears at a new output path. An identical delivery already present on disk needs no second write and gets no undo rights. A revoked grant prevents a pending autonomous MCP patch from being applied. The review and repair steps consume model budget and may incur provider charges.

**Task details** shows the review and delivery result. Use **Undo delivery** to reverse an applied change while the delivered bytes still match. In manual mode, use the workflow below.

The hub stages proposed changes by run. Check the evidence and `loomfleet diff RUN_ID` before using `loomfleet merge RUN_ID`. Existing text must match the version the proposal used. Changing the project, modifying files, or narrowing the file policy can prevent delivery. Use `loomfleet undo RUN_ID --confirm` only after review. Undo checks that the delivered bytes still match before reverting. Individual file replacements are atomic. An entire multi-file change can still be interrupted. Check the project and delivery history after a crash. Keep independent versioned backups.

By default, model inputs are limited to 50 UTF-8 files of up to 256,000 bytes each and 1 MiB combined. By default, a proposal can include up to 30 text files with a 1 MiB serialized limit. The controller parses Python and JSON changes before accepting them. A syntactically valid proposal can still be wrong. Keep automatic delivery off for unfamiliar work.

## Permissions and limits

Open **Settings → Permissions & limits** on the hub. Reset fills in defaults for review. Save, check the changes, then select **Apply**. If another window has changed the policy, a stale save is rejected. Reopen the form to review the current values.

In 0.5.8 and 0.5.9, the form shows human-readable equivalents while you type. The confirmation lists each change, including the exact integer that will be saved. In this example, 168 hours is seven days. Zero removes the queue deadline for new tasks and makes a phone session until disconnect available for separate approval. An existing phone session keeps its original expiration.

<img src="permission-review.png" alt="The confirmation compares five saved and new limits, including a 512 KiB file size and a 4 MiB total." width="420">

The CLI updates only named fields. For instance, to permit week-long grants and up to 200 input files with 512 KiB per file and 4 MiB total, run

```sh
loomfleet limits
loomfleet limits --grant-hours 168 --files 200 --file-bytes 524288 --total-bytes 4194304
loomfleet limits --help
```

Zero disables that policy ceiling, except worker invitations require at least one hour. `--grant-hours 0` allows explicit `loomfleet grant WORKER_ID --files README.md --permanent`. Omitting the duration still gives one hour. A permanent grant survives restart and ends on revocation, worker removal or project change. Increasing file limits does not expand an existing grant. Recreate the grant if necessary. A zero phone maximum allows a temporary session until disconnect, project change, revocation or hub restart. On the encrypted relay, a trusted phone requires a separate explicit approval and keeps that scope across hub restarts. Browser session cookies can outlive a tab. Explicitly disconnect to revoke.

Worker count includes the controller. Reducing device caps does not remove existing devices. Parallelism caps simultaneous steps across the fleet. Each worker still takes one step at a time. Queue changes affect new tasks. `--queue-timeout 0` disables the queue deadline for a single run. Adjust local execution with `loomfleet agents --agent-seconds 720 --max-input-mib 8192` on each worker. Zero Agent seconds removes the local deadline and can increase costs. The separate model budget counts dispatches, not currency.

Transport and resource boundaries still apply. Text snapshots allow up to 16 MiB before encoding. Worker requests including proposals must fit within 4 MiB, and adapters can return less. Large inputs can exceed model context or encoded message limits. Use smaller batches or the block-based file tools. File protection, consent, token rotation and revocation remain enforced.

## Workspace grants

Find an enrolled worker ID with `loomfleet status`. On the hub, grant a small set of paths for a limited time. This example assumes a project containing `README.md`.

```sh
loomfleet grant WORKER_ID --files README.md --write notes.md --ttl 1800
```

On that worker, configure an MCP client to run the following stdio server with the returned grant ID. Keep the worker running separately.

```sh
loomfleet mcp --grant GRANT_ID
```

A grant is bound to a worker identity, project and expiry. Revoke it on the hub with `loomfleet drop GRANT_ID`. Existing edit targets must also be readable. Add `--resources RUN_ID` only to share that run's logs, diffs and rendered outputs. Add `--test syntax` to allow a specific check. Bare `loomfleet mcp` is the hub operator interface and has wider access. Never export that interface as a remote service.

| Tool | Contract |
| --- | --- |
| `remote_list_files` and `remote_get_structure` | Granted paths and sizes |
| `remote_read_file` and `remote_search_code` | UTF-8 text with SHA-256, or literal search |
| `remote_apply_patch` | Full new texts in `edits`, matching SHA-256 values or the string `new` in `base`. Returns a staged run ID. |
| `remote_get_diff` and `remote_get_logs` | Differences and run summaries for allowed resources |
| `remote_run_tests` | Runs an explicitly granted test recipe. Autonomous patches already include that check, so a repeated request does not start a duplicate. Without that permission it only parses staged Python and JSON. |
| `remote_screenshot` | Retrieves an existing PNG artifact up to 4 MiB. It cannot capture the desktop. |

## Built-in tools

Use **New task** on the dashboard or issue the following commands on a hub started with `--project ./examples`. Each runs without a model account. The empty argument in the lookup example must reach the CLI as an empty string. Use the dashboard if your shell removes empty arguments.

```sh
loomfleet run "Find incomplete rows" --recipe table-audit --files orders.csv --wait
loomfleet run "Which orders need a quantity?" --files orders.csv --lookup units "" order_id --wait
loomfleet run "Total units in the East" --files orders.csv --lookup region East units --sum-values --wait
loomfleet run "Flag draft text" --recipe editorial --files brief.md --wait
```

| Tool | Inputs and output |
| --- | --- |
| `table-audit` | CSV/TSV uneven widths, missing values by column and line samples. XLSX counts by sheet without evaluating formulas. |
| `lookup` | One CSV/TSV with distinct headers. Case-sensitive match after trimming surrounding spaces. Return one column with original line numbers and optional decimal sum. |
| `editorial` | UTF-8 or DOCX. Flags repeated lines, long lines and TODO markers. |
| `sources` | Text or DOCX. Indexes URLs and DOI patterns by file without fetching them. |
| `duplicates` | Identical file groups by SHA-256. No deletion. |
| `locales` | Missing top-level keys across JSON dictionaries. |
| `syntax` | Parses Python and JSON. Other formats are skipped. Fails when no file can be checked. |
| `inventory` | Byte size and SHA-256 for each file. |

For this dataset, the lookup returns order 1002 on line 3. The East total is 3. Missing trailing cells count as empty. Blank lines do not match. Multiline records use the ending line. Summation requires plain decimal values on every matched row. The preview shows at most 100 matches. `matches.jsonl` contains the full list up to 128 MiB. Split larger inputs.

Use the result panel or issue `loomfleet preview RUN_ID --path lookup.json`. To save the complete matches to a new file, run `loomfleet export RUN_ID ./matches.jsonl --path matches.jsonl`. Text previews are limited to 256 KiB, and managed exports to 32 MiB. For larger outputs use the hub's local results folder under `runs/RUN_ID/result-*`. Review output files before opening them in external tools.

## Recipes

On a trusted worker, put `tools.json` in its local worker directory. See the [example](../examples/tools.json). Install required applications separately and use absolute paths. Test commands in a disposable environment first.

```json
{
  "name": "Data worker",
  "enabled_agents": [],
  "cache_mib": 512,
  "max_input_mib": 8192,
  "agents": {"internal": ["/opt/company/agent", "--json"]},
  "skills": {"review": "Trace the reported figures to the input data."},
  "recipes": {"check": {"argv": ["/opt/company/check", "{input}", "{output}"], "timeout": 300}}
}
```

An empty `enabled_agents` list leaves model adapters off. A local recipe in `recipes` is callable as soon as it is registered. Standard input for a custom model adapter is the requested prompt. Return a JSON object on stdout using the requested format. Enable the adapter locally with `loomfleet agents --allow internal`, then select it on the hub with `--engine internal`. Older manually configured adapters without an explicit allowlist may already be enabled. Review permissions after upgrading. A skill is a local instruction that the planner can reference with an `@name` prefix.

A recipe runs locally defined arguments in a temporary directory. The job description is never evaluated as a shell command. The configured tool receives input and output paths and may have broad local permissions. Keep both the tool and input trusted. Applications may execute embedded code. Use a restricted OS account and separate project backups. Some programs require licenses and drivers.

```sh
loomfleet run "Check the order export" --recipe check --files orders.csv --wait
loomfleet run "Render frame 1" --recipe blender-render --files scene.blend --wait
loomfleet run "Check a trusted workspace" --recipe unity-check --clone --wait
```

The last two examples require the separate example recipes and installed programs. A job waits if no permitted worker advertises the requested capability. Workers report available tools, CPU count, OS and load where available. Scheduling can favor less busy machines but does not reserve GPUs.

### File scope and cache

Workers download missing 256 KiB blocks, verify them, reconstruct the supplied files and return output blocks and a manifest. By default an input manifest can contain up to 10,000 files and 32,768 blocks, roughly 8 GiB for full blocks. Manifests have a separate serialized size limit. Output is limited to 1,000 files and 8,192 blocks. No automatic binary writeback occurs.

Select files whenever possible. `--clone` creates an explicit filtered working copy. It omits links, dot paths, common build folders, sensitive names, unsupported paths and Git history. It may omit dependencies. Add exclusions in the project root's UTF-8 `.loomignore`. Use forward slashes and one pattern per line. No negations are supported.

```text
# These never need to leave this project.
raw-data/
*.bak
/reports/drafts/
```

Simple names match components. Patterns containing a slash are relative to the project root. Exclusions can only narrow access. They cannot retract files previously sent, staged, or included in a checkpoint. Check your project for secrets manually.

The default remote block cache budget is 512 MiB. On a worker, use `loomfleet agents --cache-mib 0` for temporary storage on new file tasks. Local tools, interrupted jobs and an offline outbox may leave other data. On the hub, use `loomfleet storage` and `loomfleet cleanup --older-than 14` to estimate unreferenced blocks. When all active work finishes, repeat the latter command with `--confirm` to remove eligible blocks. This leaves project files and referenced artifacts in place.

## Phones and Mac displays

[Android and browser guide](phone.md) · [中文说明](phone.zh-CN.md)

The hub supports one [trusted Android phone](phone.md#trusted-android-phones-in-058) using the encrypted relay, one temporary WebRTC peer or a set of HTTPS browser sessions. WebRTC on Android uses an offline invitation and a response. It is separate from the optional worker signaling service below. The desktop approves each phone with an eight-digit code. Phone requests keep the worker and input scope, disable automatic changes, and check permissions on every action. Review model use separately from permission to see and control existing project tasks.

On macOS, each running hub or worker requests that the system and display stay awake. `loomfleet awake` reports the local preference. Change it with `loomfleet awake off` or `loomfleet awake on`. This setting is local to the profile and leaves OS locking policies in effect.

## Networks

The local console uses `127.0.0.1:48335`. Workers use TCP 48336 with TLS and a certificate pinned by the private invitation. Set `LOOM_UI` and `LOOM_PORT` to change those ports. `LOOM_BIND` selects a listening interface. Without an override the hub uses IPv4 and attempts IPv6 where available. Keep the console local. Limit worker traffic to trusted networks and devices.

The hub reads its own interfaces to offer addresses. Workers try nearby addresses first. Check the addresses in the invitation dialog. A configured worker address or `--host ADDRESS` overrides the advertised list for new invitations. Supply one reachable IP or DNS name without a scheme or port. This does not open a firewall or make a private address publicly routable. Keep the advertised address stable for paired workers.

For a remote office, a worker can connect directly when the hub is reachable. If both sides are isolated and no third machine is reachable, automatic connectivity cannot be guaranteed.

### Optional signaling

This experimental path needs the source installation with `python -m pip install ".[rtc]"` on each participating machine. It is not part of the portable builds. Test with `loomfleet demo --workers 2 --rtc`. The loopback test cannot establish internet reachability.

Use `loomfleet signal` on an owner-controlled reachable computer. It defaults to loopback port 48337. Keep it private. For different networks, put it behind your own authenticated infrastructure with WebSocket support. Before creating invitations, set `LOOM_SIGNAL` on the hub to its reachable WebSocket base URL. For local testing only, use `ws://127.0.0.1:48337`. Set `LOOM_STUN` on both sides to your own STUN URL if available.

Direct TLS is tried first. The optional path can attempt an ICE data channel. Large requests and fallback traffic can use the signaling broker. It sees routing metadata and carries encrypted envelopes. To test the optional path, set `LOOM_RTC_ONLY=1` on the worker. Add `LOOM_RELAY_ONLY=1` to skip direct data channels. Do not expose the experimental broker directly to the public internet.

**Keep the signaling service running for the entire session.** In 0.3.1, an open WebRTC data channel can close when the signaling connection drops. After restarting the service, check that workers return with their existing identities and inspect the jobs assigned to them before submitting anything again. The normal direct TLS connection on a reachable LAN needs no signaling service. See the [isolated network test](verification.md#optional-network-test).

## Recovery

While a hub is offline, new work and reads that depend on it wait. A running worker may finish a job whose inputs have already arrived. The worker can retain results in an outbox and retry. A lease can expire and cause a repeated attempt. Make recipes idempotent. Avoid irreversible side effects.

### Checkpoints

Keep backups and keys outside the project and profile. The examples assume separate private directories. Use paths appropriate for the machine.

```sh
loomfleet backup /vault/hub.sealed --key /keys/hub.key
loomfleet backup-check /vault/hub.sealed --key /keys/hub.key
loomfleet --home ./restored-profile restore /vault/hub.sealed --key /keys/hub.key
```

The backup command creates a new key if needed. Protect it separately. To replace an existing checkpoint deliberately, add `--replace`. The check decrypts and stages a validation copy without installing it. Restore requires a fresh profile and enough temporary space. It recreates the filtered project inside the new profile. Verify it before bringing the replacement online. Keep the former hub stopped.

A checkpoint includes hub identity, state, staged runs, referenced blocks and filtered project files. It excludes worker tools and local model credentials. Current streaming checkpoints allow up to 16 GiB of input data and 100,000 entries. Older encrypted snapshots can be read within the legacy size limit. Restore disables automatic application, drops invitations and grants, and requeues interrupted work where possible. Check permissions and revocations before accepting traffic. Use independent full backups for the original project.

### Experimental standby

This requires shared storage with reliable inter-host exclusive file locking and a client address that follows the active hub. Do not use a folder synchronized by a cloud client.

1. Stop the normal hub. On the initialized primary, use a new archive path and run `loomfleet standby SHARED_ARCHIVE --key LOCAL_KEY`. Wait until the checkpoint is ready.
2. Transfer the key privately to a second machine with an empty profile. Run the same command pointing at the same archive with its own copy of the key.
3. The second process waits for the lock, restores the latest checkpoint on acquisition and serves the same hub identity. The active process aims to checkpoint every 30 seconds. There is no embedded worker in this mode.
4. Once the replacement has taken over, do not start the old primary independently. Rebuild it in a fresh profile before using it as a standby.

This is a single-writer design. A network partition, stale lock, unavailable archive, missing key or address that fails to move may prevent recovery or lose recent work. There is no quorum or automatic fencing.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Cannot start | Run `loomfleet doctor`. Check install architecture, profile ownership and port conflicts. |
| Console locked or link expired | Use `loomfleet panel` on the hub. Never paste a console URL into a public issue. |
| Worker offline | Verify hub uptime, trusted address, network path and a matching identity. Do not share profile folders. |
| Job waiting | Inspect the reported reason, eligible workers, queue pause, capabilities, model limits and worker permissions. |
| File missing from picker | Check project location, filters, format, exclusions, links and file size. |
| Merge blocked | Review the fresh project state. Do not bypass a conflicting or missing base file. |
| Large report will not download | Open the local result folder on the hub. |

See [verification notes](verification.md) for tested scenarios and limitations.
