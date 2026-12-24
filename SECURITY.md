# Trust and disclosure

Loomfleet is experimental software for machines under one trust boundary. It has not undergone an independent security audit.

- A paired device can receive project content, influence model output, and spend local model quota. A compromised controller can dispatch any enabled recipe with adversarial file inputs. Run workers under a restricted OS user or disposable environment. Do not run as administrator.
- The attached file filters are a convenience, not secret detection. Inspect the project before cloning. A prompt is not a sandbox. Disable cloud agents if inputs must remain local. Local changes to symlinks or directories during an operation are outside the threat model.
- Use the local dashboard only on a trusted workstation. Invitations, console launch URLs, backup keys, service files, local credentials, database, caches and model logs are private. Worker TLS uses the certificate distributed in the private invitation. Plan fresh enrollment before certificate expiry. The relay is experimental. Use private infrastructure.
- Revoke devices on the hub. Delete local caches separately when retiring hardware. Revocation cannot recall files already seen by a peer. Reusing an old backup can restore revoked identities.
- Keep manual merge enabled for unfamiliar work. Long or repeated tasks can incur fees. The call limit counts scheduled model jobs and is not a spending limit.

For sensitive issues, use GitHub private vulnerability reporting if available. Otherwise open a minimal issue requesting a private channel, without exploit details, credentials, data or active addresses.

