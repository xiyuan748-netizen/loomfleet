# Optional encrypted phone relay

This preview supports one owner-provisioned Cloudflare Worker and one SQLite-backed Durable Object namespace. The Worker uses one named object and hibernating WebSockets. No incoming port is opened on the hub. The computer team still runs on its existing LAN. The relay carries only the phone protocol between two outbound clients.

## Pair a phone

Use the 0.5.7 desktop and APK with the matching Worker. The existing SQLite Durable Object binding, host and signing key stay unchanged. When updating, upload and deploy a Worker version using the same private deployment configuration and public key. Keep the original custom domain. The protocol retains lf1 invitation support.

Open **Phone control → Encrypted relay**. Compare the invitation ID and hostname, scan both codes, start the encrypted connection on the computer and confirm on the phone. Enter the eight digits on the computer. Choose **Trust this phone** or select temporary access. Review the exact computers, files, model access and task-management scope. Mobile file changes require approval on the computer.

A trusted phone signs a fresh short-lived routing proof for a single phone role in a single random room. The Worker checks both the controller's delegation and that proof. It has no task credentials. Endpoints separately require pinned mutual TLS 1.3 inside WSS. A relay can interrupt delivery and observe source addresses, room ID, public routing key, timing and traffic sizes. This Worker does not log or queue commands. Never export the controller's signing seed or Android device keys.

The Android app wraps the device keys with Android Keystore and writes an app-private file excluded from backups. The controller keeps an owner-only `phone-trust.json` and a corresponding database marker. Both are needed after a restart. Removing access, turning off phone control or changing projects revokes the record. A phone that is offline at revocation can clear its stale local record with **Forget this computer**. For a lost phone always revoke access on the computer.

The trusted controller waits on an outbound WebSocket while the phone is absent. Keep it online. App relaunch and network changes reconnect to the same scope without replaying commands. Temporary pairings keep the previous two-minute recovery window. Use a new invitation to switch between WebRTC and the encrypted relay.

## Configure a separate instance

Use only a network and account you are authorized to use. Confirm the **current** plan under Workers plans and review the [Workers pricing](https://developers.cloudflare.com/workers/platform/pricing/) and [Durable Objects pricing](https://developers.cloudflare.com/durable-objects/platform/pricing/). Free quotas are shared with other services on that account. Exhausting them can disrupt the relay and other Workers. This implementation does not automatically upgrade the plan or purchase TURN. Never change an existing deployment or DNS record to set up this preview.

1. Choose a new independent Worker name beginning with `loomfleet-`. Choose its existing account subdomain, or a new dedicated host like `loomfleet.example.com`. The final URL must use WSS and the single `/v1` path. A custom domain requires an authorized, unused hostname. Cloudflare creates DNS records and issues a public certificate for it. Never override a conflict.
2. With Loomfleet's dependencies installed, generate the owner-only file outside the source checkout. Set `LOOM_HOME` to the hub's existing private profile if you use a nondefault profile. Run this from the checkout after replacing the example URL. The function refuses to overwrite an existing key.

```sh
python - <<'PY'
from loomfleet import mesh, mobile_relay
mesh.ROOT.mkdir(exist_ok=True, parents=True, mode=0o700)
print(mobile_relay.provision(mesh.ROOT / "phone-relay.json",
    "wss://loomfleet-unique.your-account.workers.dev/v1"))
PY
```

3. In a separate staging directory copy `worker.js` and `wrangler.example.jsonc`. Rename the example to `wrangler.jsonc`. Set the new name and set `ACCESS_PUBLIC_KEY` to the public value printed above. No owner file, seed, account token, project or signing key belongs in this directory or APK. Review `wrangler deploy --dry-run`. Deploy to the verified account only after confirming the name is unused. Use the SQLite migration in the example. Keep preview URLs and observability off. Use the dashboard to attach a dedicated custom domain if required. Never enable billing as a fallback.
4. Reopen the phone panel on the owner computer. Loopback-restricted hubs do not offer outbound relay mode. Use direct mode if you do not want relay traffic. The relay is never selected automatically for a direct invitation.

## Operations

- DNS failure means the device could not look up the hostname. Newly created names can be absent from resolver caches for a while. A successful STUN diagnostic does not test HTTPS.
- HTTPS certificate failure means the endpoint is unverified. Check the clock, hostname and certificate issuance. Do not disable verification.
- Waiting for the other device means this client reached the Worker. Confirm that the other device started its connection before the invitation expired.
- A failed peer identity check calls for a new invitation and fresh response.
- To retire the installation, revoke access on the computer, remove the dedicated custom domain binding, then remove this Worker using the owner's Cloudflare account. Remove the local owner file only when it is no longer needed. Avoid deleting shared DNS records or unrelated Workers.

## Local verification

With Wrangler on PATH and the Python dependencies installed, run `python -m cloudflare.check_local` from the checkout. It uses a temporary verification key and a loopback-only development Worker on ports 49957 and 49958. It checks ticket scope, expiry, room isolation, reconnection and frame bounds. It never deploys the Worker. For the endpoint tests run `go test -race ./...` from `direct` and run `python -m pytest` at the project root.
