# Dispatch work from a phone

[简体中文](phone.zh-CN.md) · [Android 0.5.2 preview](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.2/loomfleet-0.5.2-android.apk) · [Checksums](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.2/SHA256SUMS) · [Install the desktop hub](../README.md)

Your phone can start tasks, check progress and preview results. Keep the hub running on the computer that holds the project. The phone needs no model account. One direct phone connection can use a team of workers that stay on the LAN.

<p>
  <img src="phone-start.en.png" alt="Scan or paste a hub invitation on Android" width="285">
  <img src="phone-review.en.png" alt="Sample dispatch note waiting for review on the computer" width="285">
</p>

*Android emulator with synthetic orders and two scripted workers.*

## First connection

1. On the 0.5.2 hub, open **Overview → Phone control → Android direct**. Only switch modes when it is safe to disconnect existing phones. Have both screens ready. The pairing window lasts **three minutes**.
2. Install the matching preview APK on Android 8 or later with a current System WebView that supports WebRTC and compression streams. Scan the invitation on the computer or paste its full `LF1.` text. Camera access is optional. Check the issuing computer, reference and any STUN address, then start the attempt on the phone.
3. The phone shows a response. On the hub choose **Scan response** or paste the entire `LFA1.` text, then choose **Connect**. If the response is still visible on Android, immediately tap **Hub started · Connect** there. Keep the app in the foreground and exchange the codes promptly. This step exchanges connection details.
4. Once a path opens, the phone shows **eight digits**. Enter them on the hub. Pick a duration, workers and files. Select **Connect phone**. Keep both QR codes, their text and the digits private.
5. Try a file lookup before enabling models. With `examples` as the hub project, allow `orders.csv` and one worker. Choose a table lookup on your phone. Match a blank `units` value and return `order_id`. You should see **1002 on line 3**.

### Scope and lifetime

The phone initially manages tasks it submitted in this session. The hub owner can separately allow models already enabled by workers or grant access to other tasks in this project, including results, pause and cancellation. Providers may receive data and charge the worker's account. Settings, invitations, new grants and the policy for applying changes remain under desktop control.

For one-tap dispatch, enable [autonomous delivery](operations.md#review-and-delivery) on the hub before pairing with model permission. A matching phone client sends the request without a second cost prompt. The hub checks and applies approved changes and reports the result in task details. Previously paired sessions keep their original scope. With autonomy off, the desktop operator reviews and applies phone proposals.

**Settings → Permissions & limits** sets the phone count and maximum duration. Setting the maximum duration to zero lets you explicitly choose **until disconnected** during approval. One Android peer can connect directly at a time. Use the HTTPS mode below for multiple browser sessions. Revocation, project changes and hub restarts invalidate phone sessions. Tasks may continue after a disconnection. Check the desktop history before trying again.

## Separate networks

Android direct uses a WebRTC data channel and an offline exchange of two QR codes. The app has no default address discovery service, online signaling service, system VPN or TURN relay. The invitation and response can contain network addresses. A working UDP path between the endpoints is essential. Registering a domain alone cannot provide that path.

For a self-hosted or approved STUN server, set `LOOM_MOBILE_STUN` in the hub process environment **before launch**. Replace the reserved example address with your own. Changing a shell variable will not update an existing process.

```sh
LOOM_MOBILE_STUN=stun:stun.example.org:3478 loomfleet hub --project ./examples
```

This service can observe source IPs, ports and the time of each request. It provides address discovery. Task traffic goes between the endpoints. Even with mapped addresses, network policy, changing address mappings and carrier networks can prevent direct connectivity. Use only routes you have permission to use. Keep the operator console private.

| What you see | Next step |
| --- | --- |
| A public download QR code | Install the APK. Generate the private invitation separately on the hub. |
| Invitation rejected | Check the time on both devices and paste the complete text. Generate a new invitation after expiry or a restart. |
| Response on the phone | Return it to the computer and press **Connect**. If still waiting, tap **Hub started · Connect** on the phone. The approval digits come later. |
| Hub or phone shows no mapping | That endpoint did not supply a STUN mapping. Check the selected discovery service and network. A mapping on both sides still does not guarantee a path. |
| Connecting, then closed | No usable path was established. Check both networks and the configured STUN service. Create a new invitation after changing networks. |
| Eight digits on the phone | Approve the desired scope on the computer. Keep those digits private. |
| Task waiting | Check worker availability, allowed files, pause state, capabilities and the model budget. |

## Browser access over HTTPS

For an existing approved route, open a separate HTTPS page from the hub. This is an alternative to the APK. On a trusted LAN, verify the certificate fingerprint independently or use a certificate trusted by the phone. Stop on mismatch. Public mode requires a trusted chain matching the configured host. The app makes no DNS, router or certificate provisioning changes.

| Hub environment | Effect |
| --- | --- |
| `LOOM_BIND` | Bind workers to a specific local address, e.g. your LAN interface. Loopback restricts external connections. |
| `LOOM_MOBILE_BIND` | Choose a specific local interface for remote phone HTTPS, independently of the worker address. |
| `LOOM_MOBILE_ALLOW` | Comma-separated phone source CIDRs. Use narrow ranges. Default routes are rejected. |
| `LOOM_MOBILE_NAME` | Hostname the phone connects to and checks against the certificate. |
| `LOOM_MOBILE_CERT` and `LOOM_MOBILE_KEY` | Paths to the PEM certificate chain and private key. Keep the key on the hub. |
| `LOOM_MOBILE_CA` | Optional CA file for validation by the hub. The phone must still trust the chain independently. |
| `LOOM_MOBILE_PORT` and `LOOM_MOBILE_PUBLIC_PORT` | Local phone port, default 48338, and optional published port for an existing mapping. |

Run `loomfleet phone-check` in the same environment to check configuration offline. It opens no listener and cannot test the route from a carrier. Open a pairing window from the hub when ready. Keep the local operator interface (48335) and worker service (48336) separate. Closing a browser tab can leave a session cookie behind. Disconnect explicitly or revoke on the hub.

## Mac displays

On each updated Mac, a running hub or worker requests that the display and system stay awake by default. Check `loomfleet awake`, opt out with `loomfleet awake off`, or restore it with `loomfleet awake on` on that Mac. Exiting releases the request. macOS retains control of screen lock, lid, battery and management policies. Keeping a display on increases power use.

[Verification](verification.md) · [Trust boundaries](../SECURITY.md) · [Build the APK](../android/README.md)
