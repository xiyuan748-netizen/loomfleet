# Changelog

## 0.5.9 · 2026-12-25 · macOS and source preview

- Set [worker permissions](docs/operations.md#worker-permissions) for individual devices or apply a selection to all paired workers. Review task types, file tools, project notes, skills, phone jobs, automatic delivery and MCP access.
- Delegate public web search on updated workers, then enable it for individual native Codex, Claude Code or OpenCode adapters. Search is off by default.
- Existing workers can stay paired. The hub filters assignments and rejects late results from revoked assignments. Update each worker before enabling search.

## 0.5.8 · 2026-12-25 · Public preview

- [Check four orders in a browser](https://xiyuan748-netizen.github.io/loomfleet/) or run `loomfleet demo --orders` for a local three-worker exercise. Find blank quantities and short rows and check the transferred file digest.
- Opt in to [autonomous delivery](docs/operations.md#review-and-delivery) for desktop Agent work and new patches submitted under existing MCP grants. Review, verify, repair, then apply approved changes. Undo checks the current file first.
- Reconnect a trusted Android device via an operator-configured relay. Phone delivery now requires **separate** desktop permission at pairing. Older pairings stay in manual mode.
- Diagnose OpenCode command support on a worker. Share a short failure category without forwarding the provider’s raw output.

The public preview follows the OpenCode desktop build. The 0.5.6 and 0.5.7 milestones were local builds.

## 0.5.7 · Trusted Android devices

- Approve one trusted Android phone on the encrypted relay. Reopen the app or switch between mobile data and Wi-Fi without repeating the invitation.
- Revoke trust on the computer or by switching projects. Keep the original worker and file scope across restarts. Phone changes require a desktop review.
- Retain task receipts across reconnects. The Android app refreshes the dashboard after an interruption and never resubmits a mutation automatically.

## 0.5.6 · Agent delivery

- Added automatic review and repair for desktop tasks and scoped MCP patches. Kept delivery and undo records on the project computer.

## 0.5.5 · OpenCode desktop preview

- [Route a task to one computer's OpenCode CLI](docs/operations.md#run-opencode-on-one-worker). The worker chooses its model and grants local access. The shortcut pins planning, work and review to the selected computer even when Codex is also available.
- Keep custom adapters with the name `opencode` on their configured command. This preview requires no change to the existing Android client.

- Review [permission changes](docs/operations.md#permissions-and-limits) side by side. See the duration, file size, and meaning of zero while editing, including separate consent for open-ended grants and phone sessions.
- See [why a task is waiting](docs/operations.md#queue-status) and when its next step will time out. The local queue separates busy workers from a full concurrency limit. Use `loomfleet queue` for counts or `loomfleet history --filter queued` to find tasks by deadline.
- Reproduce the [Android handshake](docs/verification.md#android-direct-connection-on-loopback) with a delayed response, one scoped lookup, a duplicate submission and revocation on loopback.

## 0.5.2 · 2026-12-24 · Preview

- Keep connection checks available while the user returns the Android response. Show address discovery results for both endpoints and the handshake wait, with a separate confirmation on the phone.
- [Pair an Android phone](docs/phone.md) with two offline QR codes, or use a separate HTTPS browser page. Choose the files, workers and duration on the hub. Allow models or existing-task controls separately. Project changes await desktop review.
- Keep workers on the LAN while the phone uses a different approved route. Direct mode uses a bundled WebRTC helper and an optional operator-selected STUN server. No automatic relay fallback. Phone HTTPS has independent binding, source ranges and an offline `phone-check`.
- Adjust [15 hub policies](docs/operations.md#permissions-and-limits), including grant duration, input sizes, device counts, dispatch and queue defaults. Permanent MCP grants and open-ended phone sessions require explicit approval. Agent runtime can be unlimited on an individual worker. New console tasks inherit the exact queue policy unless overridden.
- Keep the display and system awake while a hub or worker runs on macOS. Each Mac can opt out with `loomfleet awake off`.
- Upgrade with the same profile. Review worker permissions and pair phones again after restarting. This preview consolidates the intervening local builds since 0.3.1.

## 0.3.1 · 2026-12-24 · Preview

- Invite 2–64 workers in a single download. Extract the ZIP on the hub and give each owner one numbered JSON file. The single-invitation flow is still available.
- List unused invitations and expire one by reference. A paired worker stays connected. Older unnumbered invitations can still be expired together.
- Search workers by invitation filename, name, platform, version, adapter or tool. Filter by status. Distinguish same-name workers when assigning a task.
- Keep hub-generated invitation filenames out of project snapshots. The CLI refuses to write invitations into the active project.
- Keep existing 0.3.0 pairings, history and daily policy when reopening the same profile. See [upgrade steps](docs/operations.md#upgrade-from-030).

## 0.3.0 · 2026-12-24 · Preview

### Start and connect

- Open a universal macOS desktop launcher or use a portable Windows or Linux folder. The terminal menu and source installation remain available.
- Try three local workers without accounts. Enroll a computer with a private invitation, compare the hub code and resume after a network interruption.
- Bring over an offline 0.2 profile without overwriting the original. Review [migration details](docs/operations.md#upgrade-from-02) before starting the new app.

### Delegate and verify

- Use a bilingual console with searchable history, queue explanations, worker permissions, task evidence and verified downloads.
- Look up CSV or TSV rows with line numbers and optional decimal sums. Find missing cells, duplicate headers and uneven records. Download the complete match list.
- Require specific deliverable files, literal text or an exact excerpt. Inspect review evidence and test output separately. Preview changes and undo an unchanged delivery.
- Restrict every stage to selected worker IDs, apply a project `.loomignore` and use a temporary cache for new worker file tasks.

### Control cost and data

- Set a shared daily limit above 500, pause new model dispatch, exempt compatible local Ollama workers or remove the daily cap. Show used, excluded and remaining steps.
- Fresh workers require explicit model permission. Compatible local Ollama steps are unlimited by default on new hubs. Existing limits survive upgrades. Review previously enabled adapters before reconnecting.
- Separate local console sessions from worker TLS. Use one-time browser links, lock the dashboard and revoke invitations.
- Store run and job records incrementally. Stream encrypted checkpoints, verify restores before publication and retain support for older backups.

[Validation and limitations](docs/verification.md) · [Operator guide](docs/operations.md)

## 0.2.0 · 2026-12-24 · Preview

Initial public MIT release with a Python CLI, LAN pairing, agent assignments, scoped workspace grants, file recipes, an experimental forwarding path and recovery tools.
