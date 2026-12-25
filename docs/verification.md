# Verification notes

These are observations from a single Apple silicon host, its virtual machines and isolated test profiles. Each test used synthetic projects. The release has no independent audit, native Windows desktop certification, real internet traversal test or multi-site availability guarantee.

## First-run walkthrough

The [two-computer trial](https://xiyuan748-netizen.github.io/loomfleet/pair/) was checked with two isolated profiles on one Mac. A packaged 0.5.9 hub sent only `orders.csv` to a packaged 0.5.8 worker. The reverse pairing used a 0.5.8 hub and a 0.5.9 worker. The console displayed one match, order `1002` on line 3. The assigned worker completed the task in both directions. Both files at the hub stayed unchanged and zero model steps were recorded.

The recordings start after pairing. The Chinese recording uses the 0.5.9 Mac hub. The English one uses the same version from source with corrected singular labels. Both use the 0.5.8 Mac worker. Captions, focus highlights and a redacted project path help identify the steps. No physical LAN or model service was involved in these recordings.

## 0.5.8 preview

- 258 Python tests passed in each of five macOS environments. Apple silicon ran CPython 3.11 through 3.14, and Rosetta ran x86-64 CPython 3.12. The Go peer, Android bridge, network and channel packages passed their unit tests.
- Both packaged Mac architectures completed `demo --orders`. Three temporary workers returned separate lookup, table quality and inventory reports. The checks assert both line numbers and the source digest.
- A packaged Mac exercised a team handoff using scripted adapters, a check, merge, undo, scoped MCP access, conflict protection and revocation. Phone fixtures covered both reconnects and separately granted delivery. These tests use synthetic inputs.
- Chromium and WebKit each passed eight checks of the bilingual [browser sample](https://xiyuan748-netizen.github.io/loomfleet/), including narrow phone and landscape viewports. It uses web workers. The CLI starts processes and uses the actual hub protocol.
- The Android preview carries four native ABIs and the same signing certificate as the previous public APK. Windows and Linux packages are cross-built. Packaging and signature verification do not establish behavior on every target OS or network.

## OpenCode desktop preview

- 194 tests passed on CPython 3.11, 3.12, 3.13 and 3.14 on Apple silicon, and on CPython 3.12 under Rosetta. The Go peer passed module verification, tests and vet.
- OpenCode 1.18.12 and 1.19.6 each processed a request against a loopback model with a disposable login. The provider received the test prompt without tools or personal instructions. The session database was temporary. No production model account was used.
- With both Codex and OpenCode available, each Mac worker architecture completed seven steps across analysis, single and team assignments. The Codex test executable was never invoked. The Intel worker ran under Rosetta. The real CLI test was limited to macOS. Windows and Linux packages have separate archive checks.
- Chromium and WebKit submitted tasks using manual routing on an older hub and the new worker shortcut. Both the original task and its review ran on the selected worker. Two 0.2 workers also retained their identities across a separate upgrade test with 27 queued file lookups.

To reproduce the isolated CLI check with a trusted OpenCode 1.x installation, run this from a checkout with Loomfleet dependencies installed.

```sh
python tools/check_opencode.py --cli "$(command -v opencode)"
```

The test supplies its own home, provider configuration and synthetic token. It never requests a real provider key. It does not establish compatibility with every provider, account plugin or CLI version.

## Source checks after 0.5.2

The [worker checks](operations.md#update-one-worker-at-a-time), [operator queue](operations.md#queue-status) and additional test commands live on `main`. The published 0.5.2 downloads have their original interface.

- All 169 tests passed with the five Python configurations listed below. The queue checks distinguish idle capacity, occupied workers, scoped offline targets, blocked models, paused tasks and independent step deadlines. The operator’s queue is unavailable through the phone API.
- Chromium and WebKit exercised worker filters and details in English and Chinese. All 64 views passed the selected automated accessibility and horizontal overflow checks. In a two-window test, pausing a busy worker left its result valid. The second window kept its original pause control disabled until the operator reopened the worker. The next targeted task waited for an explicit resume.
- Two local copies of the original 0.2.0 Mac executable took turns upgrading against the source hub. Each worker imported its profile into the 0.5.2 Mac preview and reconnected under its original ID. The open details updated while the other worker continued accepting work. The browser check in `tools/check_console.py` reproduces the identity and display transition with a simulated TLS worker.
- Chromium and WebKit exercised queue search, pagination, details and refresh on synthetic data. The test used English and Chinese, light and dark themes, and widths of 320, 390, 990 and 1360 pixels. All 24 views passed the selected automated accessibility checks and horizontal overflow checks.
- Both browsers exercised all 15 permission fields, invalid numbers, zero values, cancellation, confirmation, keyboard scrolling, reset and conflicting updates. The 48 additional views of the permission form and review dialog passed the selected automated accessibility and overflow checks. Tests used temporary profiles and did not grant access to a real project.
- A local comparison covered 140,000 generated combinations of permissions, capabilities, activity and worker selection. The only reason that changed was `busy` becoming `parallel_limit` when an eligible worker was idle and the concurrency setting blocked dispatch.
- The [direct check](#android-direct-connection-on-loopback) passed immediately and after a 60-second delay with the Android transport in Chromium. The separate Android 15 lab build reached approval after a 58-second response delay and another eight seconds before phone confirmation.

## 0.5.2 preview

The tests below used isolated profiles. The phone UI test and the two-router test are separate. Neither establishes connectivity on any particular carrier or company network.

| Check | Observed result | Scope |
| --- | --- | --- |
| Source | 159 tests passed on CPython 3.11.15, 3.12.13, 3.13.14 and 3.14.6 on Apple silicon, plus 3.12.13 under Rosetta. Go module verification, vet and the direct transport tests passed. | The wheel was installed in a separate environment. Its three-worker demo, lookup and recovery examples passed. |
| Upgrade | A 0.5.1 test hub reopened on 0.5.2 with two existing workers. All 15 policies, including a zero queue deadline, worker identities, paused state and budget were retained. After resuming, all 32 queued lookups completed. | Temporary Mac profiles. No model calls. |
| Offline worker | After a missed heartbeat and a forced hub restart, 32 lookups waited for one selected worker. One extra lookup hit its four-second deadline. The original worker completed the 32 remaining lookups once each. Separate tests covered a 0.3.1 worker returning on 0.3.1 and upgrading to 0.5.2 with the same profile. | Local Mac processes, including an Intel worker via Rosetta. The test restarts its own worker program. A powered-off computer must still come online. |
| Permissions | Chromium and WebKit exercised 51-file grants, explicit permanent access, reset, revoke, a custom phone duration and explicit access until disconnect. New tasks inherited 73 seconds or no deadline. Explicit six-hour and zero overrides took precedence. | Mac release engine, synthetic inputs. Transport bounds remain independent. |
| Android | The signed preview installed over 0.5.1 and launched with camera permission denied. All 14 unsigned APK entries matched an independent rebuild. A lab build exercised QR exchange, delayed phone confirmation, eight-digit approval, a single-file lookup, team dispatch, pause, resume, preview and revocation with Chromium and WebKit desktops. | Android 15 virtual device. The lab used a loopback alias, synthetic QR images, two scripted workers and six simulated model steps. No cellular network or physical camera. |
| HTTPS | Both desktop browser engines completed phone browser and scoped team checks in English and Chinese. The team exercise left two proposals on the hub without applying them. | Loopback profiles and a test certificate. |
| Direct across networks | Both endpoints reported server-reflexive candidates and the data channel opened. After stopping the test STUN process, a lookup on the LAN worker still returned order 1002, line 3. Retrying with the same receipt created no duplicate. Revocation ended access. Without usable addresses the endpoints timed out with zero sessions and zero jobs. | Six isolated ARM64 Linux VMs. Two separate NATs, one routing guest with a STUN responder, a hub, a LAN worker and a Pion test client. No external route, relay or Android runtime in this check. |
| 64 workers | A batch of 64 invitations included one manually expired and replaced ticket. All 64 workers reconnected with the same identities after a forced restart. Two rounds produced 256 verified worker results across 130 runs with zero model steps. | 60 ARM64 and four Rosetta processes on one Mac. This measures local coordination, not throughput across 64 physical hosts. |
| Mac recovery | Both architecture slices passed the three-worker demo. The signed-for-local-use bundle passed 36 recovery cycles, median 1.803 s, 95th percentile 2.237 s. A separate QA launcher reconnected in both architectures. | Includes deliberate restarts, tiny inputs and polling. Intel via Rosetta. No Apple notarization. |

See the [phone setup guide](phone.md), [Android build](../android/README.md), [permission controls](operations.md#permissions-and-limits) and [release checks](releasing.md) to reproduce individual steps.

### Long runs and permission lifetimes

All runs used disposable profiles on one Apple silicon Mac. Each test hub had two native ARM64 workers and one Intel worker under Rosetta. A separate test harness started one check per minute, cycling through input verification, table checks, binary inventory, a targeted lookup and JSON syntax. The [recovery check](#restart-a-test-hub) runs a shorter version of this exercise.

| Mac build | Elapsed | Verified cycles | Worker restarts | Hub restarts | Median | P95 |
| --- | --- | --- | --- | --- | --- | --- |
| 0.5.2 | 12 h 02 min | 723/723 | 20 | 20 | 1.109 s | 2.232 s |
| 0.3.1 | 18 h 18 min | 1,098/1,098 | 31 | 30 | 1.114 s | 2.257 s |
| 0.3.0 candidate | 20 h 36 min | 1,236/1,236 | 35 | 34 | 1.107 s | 2.239 s |

Restarts took place between tasks. Cycle times include the relevant restart, polling and output checks. These tiny local inputs measure the behavior of this fixture. They cannot predict throughput on a fleet of physical computers.

The following tests used the 0.5.2 Mac preview. Each ran in its own temporary profile without provider access.

- **Permissions.** The [file and policy checks](#permissions-files-and-transfer-sizes) passed on the Mac bundle and the five Python configurations above. Raising the byte cap alone did not let an existing grant read a larger file.
- **Worker upgrades.** Two original 0.2.0 Mac worker processes were paused and migrated to 0.5.2 on a disposable 0.5.2 hub. Both retained their identities. The importer refused a pending result and a duplicate import and left local model access disabled. All 27 queued lookups ran once on the assigned worker. macOS confirmed that the upgraded processes held system and display assertions, released them on exit and acquired them again after restart.
- **HTTPS.** Four clients completed 111 scoped lookups. Submitting each request twice with the same receipt created only one task. One-hour and nine-hour sessions expired. Two sessions approved until disconnect still worked after nine hours, including a client that had been idle. Explicit disconnect and hub restart both invalidated the previous sessions. A permanent MCP grant survived the restart and was then revoked.
- **Direct phone.** Chromium loaded the same transport script as the signed APK and connected to the bundled peer on loopback. One approval expired after an hour. A new session approved until disconnect completed a lookup after five hours of inactivity and another at 8 h 15 min. The two sessions completed 19 lookups in total. The hub released access after an explicit disconnect and after a separate page-close test. No external STUN, relay, phone hardware or carrier network participated.
- **Worker timeout.** Two synthetic adapters each attempted a 741-second delay. The default worker stopped its first attempt at the 720-second timeout. A worker set to zero finished on its first attempt. We cancelled a separate open-ended task. The adapter exited after 11.9 seconds and the worker accepted another task.
- **Daily budget.** Thirty simulated reports and their reviews consumed 60 steps. The next report waited while a file-only job finished. At local midnight the report and review completed automatically. Restarting the test hub preserved the new day's two used steps and 58 remaining. The 0.3.1 test hub also passed this check.

## 0.3.1 release checks

| Area | Observed result | Scope |
| --- | --- | --- |
| Source | All 108 tests passed on CPython 3.11.15, 3.12.13, 3.13.14 and 3.14.6 on Apple silicon, 3.12.13 under Rosetta, and 3.12 in an ARM64 Alpine Linux guest. | Separate runs. |
| First pairing | A hub issued 64 unique invitations in one ZIP. Two workers from the 0.3.0 release joined with separate files from a new batch. A revoked file was rejected. | Temporary loopback profiles. The hub owns the ZIP. Each worker only needs one JSON. |
| Finding workers | A local hub listed 65 entries after 64 synthetic enrollments, including duplicated names and a paused device. Search by invitation, name and capabilities survived refresh. | One local worker and 64 simulated identities. |
| Browser | Both Mac engines passed the Chromium console script. Batch downloads and expiry passed in Chromium and WebKit at 320, 390 and 1300 pixels. No overflow or selected axe-core violations in 18 Chromium views of invitations and workers. | Automated checks cannot establish full accessibility conformance. |
| Upgrade | An isolated 0.3.0 hub was reopened on 0.3.1. History, identities, project path, a limit of 500 and two unnumbered invitations survived. A worker joined with one, the other was expired. Upgrading the original worker kept its identity. | The older 0.2 offline import, backup verification, 192 MiB restore and local standby handoff were also repeated. |
| Mac | Both slices of the downloadable app completed the three-worker demo. A separate QA launcher paired and reconnected after a hub restart on each architecture. | Intel via Rosetta. No Apple notarization. |
| Recovery | Both source and Mac app completed 36 of 36 cycles with `--batch`. The packaged run had a median of 1.443 s and 95th percentile of 2.213 s. All three invitation references survived both forced restarts. | Tiny loopback inputs with polling and deliberate restart delays. One Intel worker under Rosetta. |
| Linux and Windows | Four Linux downloads passed the three-worker checks. Both Windows downloads passed the CLI demo in Wine, using three ARM64 workers or one x64 worker. | ARM virtualization, x64 emulation. Windows desktop and startup behavior need native testing. |
| Mixed workers | A Mac hub issued four invitations and expired one. Three guest workers joined with the rest. The local worker and those guests returned all 20 expected results across a hub restart. | Same [mixed workload](#mixed-worker-checks) as 0.3.0. A separate Linux guest also passed a table audit and two binary inventory checks. |
| Parallel file checks | All workers returned correct snapshot and inventory results in three rounds with 32 workers and two with 64. | Loopback processes with a small file. Physical fleet capacity will vary. |
| Daily limits | Eight simulated workers stopped at 500 assignments. Lifting the limit completed 320 reports and 320 reviews. An interrupted assignment counted once, its retry waited for quota and a late duplicate had no effect. | Simulated model responses. No paid requests. |
| Day change | Thirty reports and reviews used all 60 steps. File work completed, report 31 waited and then completed after the test day changed. A restart preserved 2 steps used and 58 remaining. | Process-specific time zone fixture. The system clock was unchanged. |
| Optional transport | Both the three-worker RTC check and the forced forwarding check completed. | Local signaling and forwarding only. No claim of universal NAT traversal. |

### Additional checks on the published 0.3.1 packages

**Batch handoff and recovery.** The Mac CLI issued a ZIP with 64 single-use invitations. We expired one, checked that it could no longer pair, and issued one replacement. Sixty ARM64 and four Intel processes under Rosetta paired. Both before and after forcing the hub and one Intel worker to stop and restart, all 64 returned snapshot checks and individually targeted binary digests. We changed one byte of the 131,073-byte input between rounds. The hub kept all 64 invitation references and recorded 130 runs, 256 worker results and zero model steps. The processes shared one Mac.

**Routed links.** Four isolated ARM64 Linux virtual machines ran a hub, two workers and a router. Each had a separate filesystem. Only the hub had the project. The hub and one worker ran the glibc archive on an IPv4 subnet. The musl worker reached the hub over two IPv6 subnets. The virtual network had no host bridge, NAT or public route. A separate test channel delivered individual invitations and synchronized the experiment. Loomfleet traffic used direct TLS.

Both workers returned the expected CSV lookup and the digest of a 1,280,006-byte file. We removed the IPv6 route, waited for the worker to go offline, and pinned a lookup to it. That task stayed queued while the IPv4 worker finished a different lookup. When the route returned, the original worker completed its task. After a forced hub restart both workers returned the correct updated digest. This establishes direct routing under those conditions. It leaves public NAT traversal untested.

**Agent handoff and workspace.** Two deterministic adapters in the same topology took different skills. The writer asked for help, used the analyst’s answer and submitted a note. The analyst submitted JSON. Both files passed review and a syntax check before a test operator merged and undid them. Six simulated model steps were recorded. Each worker then used its own MCP grant to stage a change from the same base. The hub rejected access outside the grant, reads after revocation and an overwrite of the newer file. Undo restored the original bytes. These checks exercised scheduling and delivery. They do not assess an LLM.

### Optional network test

We installed the 0.3.1 wheel with its locked `rtc` dependencies in isolated ARM64 Linux guests. This check used a hub, two workers and an owner-run signaling and forwarding service. The service could reach both sides, with IP forwarding disabled. Every link was virtual, with no host bridge, Internet connection, external STUN service or third-party relay.

- One worker used `LOOM_RTC_ONLY=1`. We observed the WebRTC data channel open. The separate direct interface transmitted 37,412 bytes during a 25,120-byte snapshot check. The signaling service had its own links.
- The second worker had no IP route to the hub. With the default worker transport selection, it connected through the configured broker. Both workers returned the expected snapshot, CSV lookup and 1,280,006-byte binary digest.
- We stopped the broker and observed **both** workers lose connectivity, including the worker with an open data channel. We pinned a lookup to the offline second worker. After the broker restarted, both identities reconnected, the first data channel reopened, and the queued lookup finished on the original second worker.

These results exercise application forwarding and recovery under controlled routing. Public NAT traversal, residential routers and Internet reliability remain unverified. The [portable builds](operations.md#optional-signaling) omit the optional transport.

## 0.3.0 release checks

| Area | Observed result | Scope |
| --- | --- | --- |
| Source | 94 tests passed on CPython 3.11.15, 3.12.13, 3.13.14 and 3.14.6 on Apple silicon. The suite also passed on 3.12 under Rosetta and in an ARM64 Alpine Linux guest. | Separate runs on each interpreter. |
| Mac desktop | Both architectures completed the packaged three-worker demo. The QA launcher enrolled a worker, checked invitation handling and reconnected after a hub restart. | Intel via Rosetta. Ad hoc signed, no Apple notarization. |
| Linux downloads | ARM64 and x64 packages for glibc and musl ran version, identity, diagnostics, terminal menu and three-worker burst checks. | ARM virtualization and x64 emulation, no physical Linux fleet. |
| Windows downloads | Embedded CPython, command wrapper, terminal menu, diagnostics and worker demo passed in a Wine 10 guest. | ARM64 with three workers and x64 with one. Desktop integration and login startup remain unverified on native Windows. |
| Cross-OS | A macOS hub exchanged TLS messages with an ARM64 Linux guest and checked a table and two binary inventories, each over 1 MiB. | Separate kernels linked by a local VM socket bridge. No public network. |
| Mixed workers | One Mac worker, two ARM64 Linux workers (glibc and musl), and the Windows ARM64 CLI under Wine returned 20 checked results. The four identities reconnected after a forced hub restart. | The guest needed a UTF-8 locale for Chinese filenames. See [mixed worker checks](#mixed-worker-checks). |
| Fan-out | Two rounds with 64 workers, then three rounds with 32. Every worker returned the expected input digest and inventory report each round. | Local processes using loopback TLS and a small sample file. This does not predict throughput on 64 computers. |
| Limits | Eight simulated workers submitted 320 report results plus 320 reviews. The controller stopped granting at 500, completed all 640 after switching to unlimited and preserved settings and counts after restart. | No paid model calls. Counts represent assignments. |
| Browser | The packaged ARM and Intel engines passed English desktop and Chinese mobile runs. 42 browser states passed the selected automated axe-core 4.14.1 checks and overflow check, including two-table reports and model review. | Chromium. No claim of full accessibility conformance. |
| Agents | Two deterministic adapters exercised planning, skills, advice, review, file verification, manual merge and undo. A local Ollama 0.40.25 run using Qwen3 1.7B staged a shipment file for review. | This release pass did not invoke paid Codex or Claude accounts. Small local models sometimes gave incorrect row counts. Use the built-in lookup when exact values matter. |
| Migration | A 0.2 hub with two paired 0.2 workers was imported after shutdown. Workers reconnected, another inventory succeeded, the original database digest was unchanged and the limit of 500 was retained. | Isolated copies and synthetic tasks. |
| Recovery | A legacy checkpoint validated. A new checkpoint containing a 192 MiB random file passed check, restore and byte verification. A second process took the storage lock and served the recovered project. | Shared local disk. No partition or multi-host fencing test. |
| Process restarts | The source checkout and the Mac bundle each passed 36 tasks with a forced worker restart and a forced hub restart. The same three identities returned results and the model counter stayed at zero. | Loopback. The packaged run included one Intel worker under Rosetta. The forced exits occurred between tasks. |
| Interrupted assignment | An interrupted first attempt still counted after a forced hub restart. Its retry waited at the daily limit. Once the test limit was lifted, a second worker completed the assignment and a third reviewed it. Late and duplicate results were ignored. | The packaged Mac hub recorded one completed report and three assignments across two restarts. Workers simulated the model responses. No provider requests. |
| Optional transport | The three-worker RTC demo and forced forwarding demo completed with an owner-run loopback broker. | A successful fallback alone does not prove direct ICE connectivity. |

## Mixed worker checks

The four workers ran concurrently. Each checked the same input snapshot, calculated `0.10 + 0.20 = 0.30` from a filtered CSV, processed two filtered project copies and checked JSON syntax. Each copy included a 4,207,323-byte binary in a path with spaces and Chinese characters. Four bytes changed between copies. We restarted the test hub between transfers and compared the returned digests with the original bytes.

The first minimal Linux guest lacked a UTF-8 locale. Even a standalone Windows Python file operation under Wine failed on a Chinese path. Restoring the guest locale let the same unmodified archives pass. Native Windows behavior still needs testing.

## Reproduce on a checkout

Run in a fresh virtual environment. The core checks do not require model credentials. The higher worker counts need enough memory and process slots.

```sh
python -m pip install -e ".[test]"
python -m pytest -q
loomfleet demo --burst
python tools/check_limits.py
loomfleet demo --workers 32 --rounds 3 --burst
loomfleet demo --workers 64 --rounds 2 --burst
```

### Offline team rehearsal

The [team check](../tools/check_team.py) was added to `main` after the 0.3.1 tag. Run it from a trusted checkout of `main` with dependencies installed. It needs no model credentials and uses temporary profiles, loopback ports and a copy of the sample order table. A writer and an analyst use deterministic local adapters. They exchange a question, generate two files, review them, and run the syntax tool. The check applies and undoes the delivery only in the temporary project. It also tests MCP grants, revocation and conflicting proposals.

```sh
python tools/check_team.py
```

Look for order **1002** and a final `PASS`. To test a trusted 0.3.1 Mac app from the same checkout, use `python tools/check_team.py --app /path/to/Loomfleet.app`. The script has passed on Apple silicon with Python 3.11–3.14, Python 3.12 under Rosetta, the ARM64 Mac release, and an ARM64 Alpine guest. It reproduces the workflow locally. The routed virtual network was a separate lab test.

### Permissions, files and transfer sizes

The [permission check](../tools/check_permissions.py) on `main` starts a temporary local hub without any workers. It writes synthetic text files, stages proposals without merging them and removes the profile on exit. No model or browser is needed. Run one of the following commands from a trusted checkout.

```sh
python tools/check_permissions.py
python tools/check_permissions.py --app /path/to/Loomfleet.app
```

The second command runs a trusted extracted Mac app. Look for a final `PASS`. The check tries both ends of all 15 ranges, 75 invalid edits and one stale save. It verifies that tightening a file policy takes effect immediately and increasing it still requires a fresh grant to read more bytes.

The test searches 200 authorized files and checks the result count, line length, file picker and revocation. It stages a 31-file proposal and checks the exact serialized size. With business limits off, the hub must accept a 16 MiB text snapshot and a 4 MiB control request and refuse one extra byte in each case. The HTTP limit includes the full envelope. The snapshot check measures file selection only. Model prompts, responses and individual adapters have separate limits.

### Restart a test hub

The [recovery check](../tools/check_recovery.py) creates a private temporary project with three worker processes and loopback ports. It checks each input snapshot, table audit, binary digest, targeted decimal lookup or JSON parse. It stops on a mismatch and removes its temporary profiles on exit.

```sh
python tools/check_recovery.py
python tools/check_recovery.py --batch
```

For a trusted, extracted Mac release on Apple silicon with Rosetta installed, run the same test from the checkout with the following options. Replace the path with the extracted app’s location.

```sh
python tools/check_recovery.py --app /path/to/Loomfleet.app --rosetta --batch
```

Use `--batch` with 0.3.1 or newer to issue four invitations together, expire one and verify the other three references after each task. Omit this option for the 0.3.0 app.

The default run has 36 cycles. Each block of 36 forcibly restarts one worker before cycle 12 and the hub before cycle 24. Use `--cycles 120 --interval 60` to spread 120 tasks over about two hours. Each successful cycle prints a JSON line with elapsed seconds. The final line includes the median and 95th percentile. The measurements include polling, validation and any restart delays.

From `main`, run `python tools/check_recovery.py --batch --cycles 1 --offline` for the separate offline check. It stops a test worker, waits for the hub to mark it offline, submits 33 lookups scoped to that worker and restarts the test hub. One lookup should expire and 32 should finish on the same worker when it returns. The timing summary excludes this extra check. To exercise a trusted extracted 0.5.2 Mac app, append `--app /path/to/Loomfleet.app`.

### Transport and browser checks

For the optional source transport, install `.[rtc]` and run `loomfleet demo --workers 3 --rtc --burst`. On POSIX use `LOOM_RELAY_ONLY=1` before that command to exercise forwarding.

For real-browser checks, use a trusted Chromium installation. The default Playwright installation command downloads a browser. Pass `--chromium PATH` to each script to use an existing browser instead.

```sh
python -m pip install -e ".[browser]"
python -m playwright install chromium
python tools/check_welcome.py
python tools/check_console.py
```

The browser scripts use temporary data and local ports. They cover the welcome page, one-time console links, pairing, switching limits, multi-file reports, exact lookups and download contents. The broader accessibility pass was performed separately. See [release checks](releasing.md) for portable packaging.

### Android direct connection on loopback

The [direct check](../tools/check_direct.py) runs the Android transport JavaScript in Chromium against a real Pion peer. It is on `main` after the 0.5.2 tag. On a machine with the [required Go version](../direct/go.mod), run these commands from a trusted checkout in a fresh Python environment.

```sh
python -m pip install -e ".[browser,test]"
python -m playwright install chromium
mkdir -p build
(cd direct && go build -trimpath -mod=readonly -o ../build/loomfleet-peer .)
python tools/check_direct.py --peer build/loomfleet-peer --delay 60
```

First-time setup can download dependencies. The check uses temporary profiles and loopback, with no STUN, relay or model calls. It waits one minute between preparing the phone response and returning it to the hub. It checks the approval prompt, rejects an unapproved worker and file, retrieves order **1002** once even after resubmission and verifies that revocation closes the connection. Omit `--delay 60` for immediate handoff.

On macOS, substitute `--app /path/to/Loomfleet.app` for `--peer build/loomfleet-peer` to exercise a trusted, extracted 0.5.2 or newer bundle without building Go. Use `--chromium PATH` to select an existing browser. This test skips the camera, Android WebView, carrier network and routers.

## Operational limits

No release test grants access to arbitrary applications, manages third-party subscription costs or guarantees that a reviewer is independent. Test your actual adapters, firewalls, sleep behavior, file sizes, update path and recovery procedure before relying on unattended operation. Check the [trust boundaries](../SECURITY.md) and [operator guide](operations.md).
