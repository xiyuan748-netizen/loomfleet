# Loomfleet for Android

[Pairing and access](../docs/phone.md) · [中文配对说明](../docs/phone.zh-CN.md)

The app packages local WebView assets and a camera scanner. A recent Android System WebView supplies WebRTC and compression streams. The manifest requires API 26+ and targets 36. No model credentials, system VPN profile or audio permission are needed. Camera access is optional. Paste works without it.

## Build

Use Python 3.11+, JDK 21, Android SDK platform 36 and Build Tools 36.0.0. Ensure `java` and `javac` are on PATH. Run the following from the repository root.

```sh
python android/build.py --sdk "$ANDROID_HOME" --out build/phone-unsigned.apk
```

The build fetches [ZXing Core 3.5.4](https://github.com/zxing/zxing) from Maven Central and checks its SHA-256 digest. To build offline with an existing copy, add `--zxing /path/to/core-3.5.4.jar`. The [Apache 2.0 license](ZXING.LICENSE) accompanies the app. Local UI sources come from `android/assets` and `loomfleet/static`.

Use a private signing key outside the repository. The signing password comes from `LOOM_APK_PASSWORD` in the build environment. Supply it through your own secret manager. Do not include it in a build log, shell history or source.

```sh
python android/build.py --sdk "$ANDROID_HOME" \
  --keystore /path/to/private.keystore --alias loomfleet \
  --out build/loomfleet-0.5.2-android.apk
"$ANDROID_HOME/build-tools/36.0.0/apksigner" verify --verbose --print-certs \
  build/loomfleet-0.5.2-android.apk
```

A separately signed build cannot replace an installed preview with a different signing key. The 0.5.2 preview signing certificate SHA-256 is `b1310a6c99a7104f58623959e4b968339cddc69b801d09f15788264a884942cb`. The APK file digest is a separate value in the [release manifest](https://github.com/xiyuan748-netizen/loomfleet/releases/download/v0.5.2/SHA256SUMS).

`--qa` creates a separate lab package with test hooks. Never distribute it. For the desktop side, release archives already contain the helper. From a checkout with the Go toolchain specified in [go.mod](../direct/go.mod), run the following in a POSIX shell.

```sh
mkdir -p build
(cd direct && go test ./... && go build -mod=readonly -trimpath -o ../build/loomfleet-peer .)
export LOOM_PEER_BIN="$PWD/build/loomfleet-peer"
loomfleet hub --project ./examples
```

Set the variable to an absolute, trusted executable path before starting the hub. The Python wheel does not include this platform-specific helper. Android direct uses [Pion WebRTC](https://github.com/pion/webrtc) and the desktop scanner uses [jsQR](https://github.com/cozmo/jsQR). See the notices shipped with the desktop archive.
