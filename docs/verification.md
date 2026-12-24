# Verification notes for 0.2.0

Reproduce with Python 3.11 or later. Test results below are from one Apple Silicon Mac. All project folders used in tests were disposable.

| Check | Evidence on this host | Does not establish |
| --- | --- | --- |
| Python versions | Eight unit tests plus three-worker demo on 3.11, 3.12 and 3.13 | Native Windows or Linux behavior |
| TLS fan-out | 30 authenticated worker processes returned matching file digests | Throughput across 30 physical machines |
| Browser | Selecting the example CSV from the console caught missing units and an inconsistent row width | Accounting correctness |
| Agent | Codex produced a JSON proposal, a separate review accepted it and a syntax recipe passed before manual merge | Compatibility with every model or environment |
| Workspace | All nine MCP operations called through stdio with a scoped grant. Requested a syntax job and retrieved a PNG. | Arbitrary screen capture |
| Recipes | Blender background render returned a PNG. Unity created a temporary project and exited batch mode successfully. | Production build or a Unity project test suite |
| Network | Loopback WebRTC-enabled path with an owner-run signaling service and forwarding fallback | Public NAT traversal |
| Recovery | Second process waited for the filesystem lock, then restored the encrypted snapshot and served the saved job | Distributed election under partitions |

The terminal demo is a reproducible test, while the README dashboard picture uses sample data. Review the [security boundaries](../SECURITY.md) before deploying.
