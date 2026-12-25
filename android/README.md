# Loomfleet for Android

[Pairing and access](../docs/phone.md) · [中文配对说明](../docs/phone.zh-CN.md)

The app packages local WebView assets and a camera scanner. A recent Android System WebView supplies compression streams and a compatibility WebRTC implementation. The manifest requires API 26+ and targets 36. No model credentials, system VPN profile or audio permission are needed. Camera access is optional. Paste works without it.

## Optional encrypted relay in 0.5.8

For networks where UDP checks fail, use an owner-configured [encrypted phone relay](../cloudflare/README.md). Choose **Encrypted relay** on the computer before creating a new invitation. A direct invitation never switches to a relay. The app connects using outbound WSS and mutually authenticated end-to-end TLS 1.3, without a VPN service. The standalone STUN check only applies to the direct path.

The 0.5.8 encrypted relay supports one trusted phone per hub. The computer approves the scoped device grant on first pairing. Reopening the app or switching networks reuses that identity. Revoke it on the computer if the phone is lost. Task edits still require computer confirmation.

## Phone network check in the Android preview

The APK stays compatible with a 0.5.2 hub. Use **Check phone network → Run check** on the network you will use to pair. This explicit test asks the Android system resolver for `stun.cloudflare.com` and makes bounded UDP binding requests to port 3478. Cloudflare sees the source address and port. The result panel shows network type and outcomes only. It closes the test sockets before pairing.

A Cloudflare STUN invitation uses a fresh, invitation-scoped Pion data channel. IPv4 and IPv6 run independently. Discovery and connectivity checks share the same bound socket per family. The client refreshes confirmed mappings while the response is on screen and stops those requests on connection, cancellation or expiry. A changed mapping invalidates that response. Hold the network steady while returning the QR and tap **Hub started · Connect** when the computer begins connecting.

If the phone and hub map different IP versions, the app shows both. Having a mapped address does not guarantee a working end-to-end path. The app uses no TURN relay. Keep the hub's approval window private. An established channel still needs the hub operator's scoped approval.

LAN-only invitations and other configured discovery services continue to use WebView. For a Cloudflare STUN invitation, expand **Connection mode** to use WebView for that attempt. The standalone check always uses native discovery. The Android-only adapter under `direct/handset/routed` deliberately returns no interface list to Pion. Explicitly bound UDP sockets follow Android's normal route selection.

## Build

Use Python 3.11+, JDK 21, Android SDK platform 36 and Build Tools 36.0.0. For native mode, install the Go version from [go.mod](../direct/go.mod) and Android NDK r27c or a compatible release. Ensure `java`, `javac` and `go` are on PATH. Run the following from the repository root.

```sh
python android/build.py --sdk "$ANDROID_HOME" --ndk "$ANDROID_NDK_HOME" --out build/phone-unsigned.apk
```

The native build packages arm64-v8a, armeabi-v7a, x86_64 and x86 and includes dependency notices in the app. Omitting `--ndk` produces a WebView-only build. Run `(cd direct && go test -race ./...)` on a supported desktop host. The native tests use loopback responders, cover delayed checks, address matching and cancellation, and exchange a multi-chunk payload. For an emulator build, add `--qa --abi arm64-v8a` and a separate lab key, and choose an output name ending in `-lab.apk`.

The build fetches [ZXing Core 3.5.4](https://github.com/zxing/zxing) from Maven Central and checks its SHA-256 digest. To build offline with an existing copy, add `--zxing /path/to/core-3.5.4.jar`. The [Apache 2.0 license](ZXING.LICENSE) accompanies the app. Local UI sources come from `android/assets` and `loomfleet/static`.

Use a private signing key outside the repository. The signing password comes from `LOOM_APK_PASSWORD` in the build environment. Supply it through your own secret manager. Do not include it in a build log, shell history or source.

```sh
python android/build.py --sdk "$ANDROID_HOME" --ndk "$ANDROID_NDK_HOME" \
  --keystore /path/to/private.keystore --alias loomfleet \
  --out build/loomfleet-0.5.8-android.apk
"$ANDROID_HOME/build-tools/36.0.0/apksigner" verify --verbose --print-certs \
  build/loomfleet-0.5.8-android.apk
```

A separately signed build cannot replace an installed preview with a different signing key. The 0.5.2 through 0.5.8 preview signing certificate SHA-256 is `b1310a6c99a7104f58623959e4b968339cddc69b801d09f15788264a884942cb`. Verify the APK digest against its accompanying `SHA256SUMS`.

`--qa` creates a separate lab package with test hooks. Never distribute it. For the desktop side, release archives already contain the helper. From a checkout with the Go toolchain specified in [go.mod](../direct/go.mod), run the following in a POSIX shell.

```sh
mkdir -p build
(cd direct && go test ./... && go build -mod=readonly -trimpath -o ../build/loomfleet-peer .)
export LOOM_PEER_BIN="$PWD/build/loomfleet-peer"
loomfleet hub --project ./examples
```

Set the variable to an absolute, trusted executable path before starting the hub. The Python wheel does not include this platform-specific helper. Android direct uses [Pion WebRTC](https://github.com/pion/webrtc) and the desktop scanner uses [jsQR](https://github.com/cozmo/jsQR). See the notices shipped with the desktop archive.
