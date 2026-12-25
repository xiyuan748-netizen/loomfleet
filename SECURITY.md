# Trust and disclosure

Loomfleet 0.5 is an early release for computers within one trust boundary. It has not had an independent security audit. Use a dedicated, least-privileged account and disposable inputs during evaluation. Do not rely on it for untrusted tenants, hostile projects or unattended high-impact decisions.

## Report privately

[Report a vulnerability to the maintainers](https://github.com/xiyuan748-netizen/loomfleet/security/advisories/new). Include the affected version, platform, impact and a minimal example using synthetic data. Please omit credentials, live addresses, invitation files and private documents. Do not disclose sensitive details in an issue, pull request, screenshot or public log.

## Before connecting a worker

- Download from the [project releases](https://github.com/xiyuan748-netizen/loomfleet/releases). Compare the file digest with the release manifest. A matching checksum can detect corruption. It does not independently authenticate the publisher. The macOS bundle lacks Developer ID signing and notarization. Windows packages are unsigned.
- Keep the dashboard on the hub. Its browser links, sessions and on-disk operator credential have administrative access. Use the lock control when leaving the console. A person with access to the OS account can still read the profile.
- Each invitation is a private, single-use enrollment credential with a default 24-hour window. Inspect it and compare the hub certificate code independently. Allow only expected worker traffic. Plan a new enrollment before the two-year hub certificate expires.
- The hub can send data to paired workers and run any enabled recipe with supplied inputs. Workers can affect results and consume resources. Use only machines, tools and projects you trust. The network and file scope controls do not isolate OS processes.
- **Model permissions are local to each machine.** Review old configurations and explicitly set the adapter list. Cloud agents may send selected content, project notes and outputs to a provider. A local service, proxy, plugin or tool can have its own network policy. Dispatch limits cannot enforce a billing ceiling. Set provider controls independently.
- Minimize shared paths. Use `--workers` to constrain every stage. A first-stage target alone does not restrict subsequent review. Scope grants to the specific worker, file set and time window needed. Keep the hub's operator MCP server private.
- **Autonomous delivery** allows Agent-approved output to change project files without another operator prompt. It covers phones separately approved for automatic delivery and new patches from existing write grants. Confirm the precise scope before granting this to a shared or trusted device. Review those grants before enabling it. A worker may perform both the original work and the review. Allow only trusted workers, use independent checks for critical changes, and keep a recoverable copy of the project.
- Treat all tool inputs, instructions, model output, archives and returned artifacts as untrusted until reviewed. A file name filter cannot identify every secret. A recipe may execute embedded project code. Do not change the project directory structure, links or mount points while an operation is running.
- Protect backups, keys, caches, worker state, diagnostic output and logs. The profile contains private credentials. Use OS permissions and encrypted storage. Keep backup keys separate from their archives. A restored backup may restore old permissions and revoked identities.

## Phone access and limits

- Keep invitations, responses, QR codes and pairing digits private. Only use a hub you trust. WebRTC connection details can include local and mapped IP addresses. An optional STUN server can see both clients’ address queries. No TURN fallback is configured for Android.
- An owner can provision a separate [Cloudflare phone relay](cloudflare/README.md). Its hostname and privacy notice must be confirmed before pairing. The relay can observe timing, addresses, random room identifiers and volume. The two QR codes pin temporary device certificates for mutual TLS inside WSS. Configuring a relay does not authorize a phone. Treat `phone-relay.json` as an owner secret. Keep it outside shared workspaces and builds.
- Verify the APK source and [certificate digest](android/README.md). A phone session can consume model budget or view other results if explicitly approved. Disable those permissions unless needed. Keep the local operator port off the public network.
- Review longer time limits and device counts against available resources. Zero can remove a business limit. A permanent MCP grant allows future reads from the selected paths until revoked. Keep a record of those grants. Revoke sessions on the hub or explicitly disconnect. Closing a browser tab can leave a session active.
- Before releasing diagnostics, remove project names, file paths, provider details, certificates, network addresses, QR codes, invitation contents and WebRTC session descriptions.

## If a device or invitation is lost

For a lost phone, revoke its session under **Phone control** or turn phone access off. Review tasks it submitted. Stop assigning sensitive work. In **Workers**, expire unused invitations, revoke the device and review active grants, previously shared files and pending proposals. Review and rotate any exposed credentials at their source. A lost hub profile may require a fresh identity and re-enrollment. Revocation cannot recall data already shared. Remove stale copies from equipment you control before reusing or retiring it.

See the [operator guide](docs/operations.md) for network, migration and recovery procedures.
