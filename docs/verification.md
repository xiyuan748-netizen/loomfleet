# Verification notes for 0.3.0

These are observations from a single Apple silicon host, its virtual machines and isolated test profiles. Each test used synthetic projects. The release has no independent audit, native Windows desktop certification, real internet traversal test or multi-site availability guarantee.

## Release checks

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

### Restart a test hub

The [recovery check](../tools/check_recovery.py) was added to `main` after the 0.3.0 tag. It creates a private temporary project with three worker processes and loopback ports. It checks each input snapshot, table audit, binary digest, targeted decimal lookup or JSON parse. It stops on a mismatch and removes its temporary profiles on exit.

```sh
python tools/check_recovery.py
```

For a trusted, extracted Mac release on Apple silicon with Rosetta installed, run the same test from the checkout with the following options. Replace the path with the extracted app’s location.

```sh
python tools/check_recovery.py --app /path/to/Loomfleet.app --rosetta
```

The default run has 36 cycles. Each block of 36 forcibly restarts one worker before cycle 12 and the hub before cycle 24. Use `--cycles 120 --interval 60` to spread 120 tasks over about two hours. Each successful cycle prints a JSON line with elapsed seconds. The measurements include polling, validation and any restart delays.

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

## Operational limits

No release test grants access to arbitrary applications, manages third-party subscription costs or guarantees that a reviewer is independent. Test your actual adapters, firewalls, sleep behavior, file sizes, update path and recovery procedure before relying on unattended operation. Check the [trust boundaries](../SECURITY.md) and [operator guide](operations.md).
