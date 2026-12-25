# Maintaining the release

Use a clean checkout of the release commit. Keep private projects, invitations, caches and profiles outside the staging tree. Do not use an installation directory from an enrolled worker. The 0.5.5 OpenCode preview ships seven desktop archives, source and a Python wheel. The existing Android client stays on 0.5.2.

## Before building

1. Match the version in `pyproject.toml`, `loomfleet/__init__.py`, the download links and changelog. Check `git status --short` for accidental files.
2. Run the [source and browser checks](verification.md). Inspect `uv audit --locked` and the dependency lock changes. Audit the actual environments used to freeze Mac engines separately.
3. Prepare a fresh build cache and release directory. Review all dependency sources and licenses. Only package the listed outputs. Login files, private configuration and worker identities do not belong in a release.

## Peer helper

Install the Go toolchain in [go.mod](../direct/go.mod). Run `(cd direct && go mod verify && go test ./...)` before packaging. The Mac and portable builders cross-compile the peer for each target and collect dependency notices. Keep the source checkout free of native executables, signing keystores, test APKs and private profiles.

## Windows and Linux

Use Python 3.12+ and uv on a Unix build host. The build script verifies runtime hashes from [runtimes.toml](../tools/runtimes.toml), exports the locked index dependencies and installs only wheels for the selected platform, with hash checking. The target interpreters do not run during assembly.

```sh
python tools/bundle.py --cache build/cache --out dist
```

Pass `--target windows-x64` to build one target. The default is six archives. The Windows editions embed CPython 3.14.11. The Linux editions use matching python-build-standalone interpreters with separate glibc and musl platform wheels. The macOS packaging step also obtains the pinned runtime license bundle.

## macOS

Use macOS with Xcode command line tools, SwiftUI support and native or translated access to both architectures. Prepare two separate Python 3.12 environments matching ARM64 and x86_64. Install the project runtime dependencies and PyInstaller. The release used CPython 3.12.13 and PyInstaller 6.22.3. Confirm the runtime versions and architecture in each environment before freezing. On x86_64 this version of cryptography required a local source build with Rust and OpenSSL, using the pinned upstream source and remapped build paths. Do not silently downgrade a dependency to obtain a wheel.

```sh
bash tools/macos/engine.sh /path/to/arm64/bin/python build/mac
bash tools/macos/engine.sh /path/to/x86_64/bin/python build/mac
python tools/macos/package.py --engines build/mac --cache build/cache --out dist
```

The packaging step checks both architecture slices, compiles the SwiftUI launcher, bundles the engines and notices, and checks its ad hoc signature. A QA build with `--qa` includes test hooks and must stay in a separate output directory. Never publish it. Inspect the extracted release, including frozen Python metadata and third-party notices, for local paths before distribution.

```sh
ditto -x -k dist/loomfleet-0.5.2-macos-universal.zip build/unpacked
codesign --verify --deep --strict build/unpacked/Loomfleet.app
arch -arm64 build/unpacked/Loomfleet.app/Contents/MacOS/Loomfleet --self-test
arch -x86_64 build/unpacked/Loomfleet.app/Contents/MacOS/Loomfleet --self-test
```

An ad hoc signature does not meet Developer ID or notarization requirements. Document the actual signing and test status on the release page.

## Android

Follow the [Android build instructions](../android/README.md) with the release signing identity. Place only the signed production APK at `dist/loomfleet-0.5.2-android.apk`. Verify the signature, upgrade path, application ID, permissions and build flags independently. QA builds enable test hooks and use another package name.

## Source and verification

The wheel contains Loomfleet and its static console. It requires a compatible Python environment with dependencies. Use `git archive` to include only tracked material in the manual source ZIP.

```sh
uv build --wheel --out-dir dist
git archive --format=zip --prefix=loomfleet-0.5.5/ -o dist/loomfleet-0.5.5-source.zip HEAD
python tools/check_release.py dist --desktop-only > dist/SHA256SUMS
(cd dist && shasum -a 256 -c SHA256SUMS)
```

Omit `--desktop-only` for a full release that includes a newly signed Android APK. The check covers staging paths, common private metadata, license presence and the shipped application files against the checkout. On Mac, the source comparison covers the static console files in both engines. The frozen bytecode, signing checks and runtime behavior require separate inspection. A clean result cannot prove the absence of secrets.

Extract each archive on the relevant target. Run diagnostics and a model-free worker demo. Try paths with spaces, a new profile, a connection loss and a restart. Capture evidence for the exact files being released. Keep simulation, emulation, compatibility-layer and physical-host results distinct.

Publish only the explicitly listed archives and the manifest from the tested commit. Verify release asset sizes and SHA-256 values from the public endpoint. Record the supported platforms, known limits, upgrade steps and any remaining gaps. The templates in [ci](ci/) are inactive examples. They do not publish releases.
