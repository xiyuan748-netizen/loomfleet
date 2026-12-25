# Dispatch work from a phone

[简体中文](phone.zh-CN.md) · [Android 0.5.8 preview](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.8/loomfleet-0.5.8-android.apk) · [Checksums](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.8/SHA256SUMS) · [Install the desktop hub](../README.md)

Your phone can start tasks, check progress and preview results. Keep the hub running on the computer that holds the project. The phone needs no model account. One direct phone connection can use a team of workers that stay on the LAN.

<p>
  <img src="phone-start.en.png" alt="Scan or paste a hub invitation on Android" width="285">
  <img src="phone-review.en.png" alt="Sample dispatch note waiting for review on the computer" width="285">
</p>

*Android emulator with synthetic orders and two scripted workers.*

## Trusted Android phones in 0.5.8

Use the matching local APK, desktop and [encrypted relay](../cloudflare/README.md). If you previously used a temporary pairing, pair again to grant durable access.

1. Choose **Phone control → Encrypted relay**. Scan the invitation and check the ID and host. Return the response to the computer. Select **Connect securely** there, then confirm on the phone.
2. Enter the eight digits on the computer. Keep **Trust this phone** selected or choose a temporary duration. Choose workers and files. Allow Agent tasks for free-form requests. Access to other project tasks is a separate choice.
3. Wait for the dashboard. On subsequent launches, the Android app authenticates automatically with the same scope. Mobile data and Wi-Fi changes may cause a brief interruption. Offline controls cannot send requests. A running view shows its last update. After reconnecting, check task history before submitting anything again.
4. **Revoke trust** on the computer immediately removes access. Turning off phone access or changing projects also removes it. The phone can forget the computer under Devices. If the computer is offline or access has already ended, forget the local identity from the reconnect screen.

Protect the phone with a screen lock. Anyone who unlocks it can use the approved scope. Clearing app data or reinstalling requires a new pairing. One trusted Android phone is supported per hub. Browser and direct WebRTC sessions remain temporary.

If reconnection takes longer than expected, check both networks, the hub and both clocks. On Android 10 or later the app can refresh a failed hostname lookup through the current network’s own resolver. It discards the result on a network change. A trusted phone has no session timer. The underlying device certificates last ten years, after which both devices must pair again.

## First connection using temporary direct access

1. On the hub, open **Overview → Phone control → Android direct**. Only switch modes when it is safe to disconnect existing phones. Have both screens ready. The pairing window lasts **three minutes**.
2. Install the matching preview APK on Android 8 or later with a current System WebView that supports WebRTC and compression streams. Scan the invitation on the computer or paste its full `LF1.` text. Camera access is optional. Check the issuing computer, reference and any STUN address, then start the attempt on the phone.
3. The phone shows a response. On the hub choose **Scan response** or paste the entire `LFA1.` text, then choose **Connect**. If the response is still visible on Android, immediately tap **Hub started · Connect** there. Keep the app in the foreground and exchange the codes promptly. This step exchanges connection details.
4. Once a path opens, the phone shows **eight digits**. Enter them on the hub. Pick a duration, workers and files. Select **Connect phone**. Keep both QR codes, their text and the digits private.
5. Try a file lookup before enabling models. With `examples` as the hub project, allow `orders.csv` and one worker. Choose a table lookup on your phone. Match a blank `units` value and return `order_id`. You should see **1002 on line 3**.

### Scope and lifetime

The phone initially manages tasks it submitted in this session. The hub owner can separately allow models already enabled by workers or grant access to other tasks in this project, including results, pause and cancellation. Providers may receive data and charge the worker's account. Settings, invitations, new grants and the policy for applying changes remain under desktop control.

File changes requested from a phone normally wait for desktop review. To delegate a specific phone, enable **Settings → Workspace → Autonomous delivery for all Agent tasks**, then pair and select both **Allow Agent tasks** and **Allow automatic delivery for this phone**. Trust and model access alone grant no write authority. The phone can now dispatch without a second cost prompt. Single and team changes can create new files or update selected text after Agent review. Revocation or session expiry prevents pending automatic writes. Old phone grants keep their original scope.

**Settings → Permissions & limits** controls temporary session limits. Temporary access ends on expiry, revocation, project change or hub restart. The separate trusted device grant remains active until revocation or project change. Use the HTTPS mode below for multiple browser sessions.

## Direct access on separate networks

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
