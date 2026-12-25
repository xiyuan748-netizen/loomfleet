"""Build the Loomfleet APK with the official Android build tools and JDK 21."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from native import TARGETS, build_native

APP = Path(__file__).resolve().parent
BASE = APP.parent
LIBRARY = (
    "https://repo.maven.apache.org/maven2/com/google/zxing/core/3.5.4/core-3.5.4.jar"
)
SHA = "71de5d89341b5fcf5dd89da7f44e84d825d0e084cdf3ec77c9abe26b0f0ceb13"


def run(*args):
    subprocess.run([os.fspath(v) for v in args], check=True)


def assets(dest, notices_extra=""):
    static = BASE / "loomfleet/static"
    dest.mkdir()
    for item in ("ui.js", "phone.js", "phone.css", "app.css", "mark.svg"):
        shutil.copyfile(static / item, dest / item)
    for item in ("android.js", "android.css", "transport.js", "native.js"):
        shutil.copyfile(APP / "assets" / item, dest / item)
    page = (static / "phone.html").read_text(encoding="utf-8")
    page = page.replace(
        '<script type="module" src="/phone.js"></script>',
        '<link rel="stylesheet" href="/android.css" />\n'
        '    <script src="/licenses.js"></script>\n'
        '    <script type="module" src="/android.js"></script>',
    )
    if "android.js" not in page:
        raise SystemExit("Check the phone page entry point.")
    (dest / "android.html").write_text(page, encoding="utf-8")
    notices = (
        (BASE / "LICENSE").read_text(encoding="utf-8")
        + (
            "\n\nZXing Core 3.5.4\nCopyright ZXing authors\nhttps://github.com/zxing/zxing\n\n"
        )
        + (APP / "ZXING.LICENSE").read_text(encoding="utf-8")
        + "\n\n"
        + notices_extra
    )
    (dest / "licenses.js").write_text(
        "window.loomfleetNotices=" + json.dumps(notices) + ";\n", encoding="utf-8"
    )


def build(opts, tmp):
    sdk = opts.sdk.resolve()
    bt = sdk / "build-tools" / "36.0.0"
    jar = sdk / "platforms/android-36/android.jar"
    lib = opts.zxing or tmp / "zxing.jar"
    if not opts.zxing:
        with urllib.request.urlopen(LIBRARY, timeout=60) as r:
            lib.write_bytes(r.read(2**20))
    if hashlib.sha256(lib.read_bytes()).hexdigest() != SHA:
        raise SystemExit("Unexpected ZXing Core digest.")
    manifest = (APP / "AndroidManifest.xml").read_text(encoding="utf-8")
    if opts.qa:
        # The lab application uses a separate package and synthetic test data.
        manifest = manifest.replace(
            'android:name=".', 'android:name="dev.loomfleet.phone.'
        )
        manifest = manifest.replace(
            'package="dev.loomfleet.phone"', 'package="dev.loomfleet.phone.lab"'
        )
    (tmp / "AndroidManifest.xml").write_text(manifest, encoding="utf-8")
    libraries, extra = {}, ""
    if opts.ndk:
        libraries, extra = build_native(opts.ndk, tmp, opts.abi or list(TARGETS))
    assets(tmp / "assets", extra)
    run(bt / "aapt2", "compile", "--dir", APP / "res", "-o", tmp / "res.zip")
    run(
        bt / "aapt2",
        "link",
        "-o",
        tmp / "base.apk",
        "--manifest",
        tmp / "AndroidManifest.xml",
        "-I",
        jar,
        "-A",
        tmp / "assets",
        tmp / "res.zip",
    )
    sources = []
    for p in sorted((APP / "app").rglob("*.java")):
        dest = tmp / p.name
        text = p.read_text(encoding="utf-8")
        if opts.qa:
            text = text.replace(
                "getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);", ""
            )
            text = text.replace(
                "WebView.setWebContentsDebuggingEnabled(false);",
                "WebView.setWebContentsDebuggingEnabled(true);",
            )
        dest.write_text(text, encoding="utf-8")
        sources.append(dest)
    (tmp / "classes").mkdir()
    run(
        "javac",
        "-encoding",
        "UTF-8",
        "-g:none",
        "--release",
        "11",
        "-classpath",
        os.pathsep.join(map(str, (jar, lib))),
        "-d",
        tmp / "classes",
        *sources,
    )
    (tmp / "dex").mkdir()
    run(
        bt / "d8",
        "--release",
        "--min-api",
        "26",
        "--lib",
        jar,
        "--output",
        tmp / "dex",
        *sorted((tmp / "classes").rglob("*.class")),
        lib,
    )
    with zipfile.ZipFile(
        tmp / "base.apk", "a", compression=zipfile.ZIP_DEFLATED
    ) as archive:
        for name, libfile in sorted(libraries.items()):
            archive.writestr(
                zipfile.ZipInfo(name, (2025, 1, 1, 0, 0, 0)),
                libfile.read_bytes(),
                compress_type=zipfile.ZIP_DEFLATED,
            )
        for path in sorted((tmp / "dex").glob("classes*.dex")):
            info = zipfile.ZipInfo(path.name, (2025, 1, 1, 0, 0, 0))
            archive.writestr(
                info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED
            )
    run(bt / "zipalign", "-f", "4", tmp / "base.apk", tmp / "aligned.apk")
    if opts.keystore:
        run(
            bt / "apksigner",
            "sign",
            "--ks",
            opts.keystore,
            "--ks-key-alias",
            opts.alias,
            "--ks-pass",
            "env:LOOM_APK_PASSWORD",
            "--v4-signing-enabled",
            "false",
            "--out",
            tmp / "final.apk",
            tmp / "aligned.apk",
        )
        run(bt / "apksigner", "verify", "--verbose", "--print-certs", tmp / "final.apk")
    else:
        shutil.copyfile(tmp / "aligned.apk", tmp / "final.apk")
        print("Unsigned APK. Sign it before installing.")
    run(bt / "zipalign", "-c", "4", tmp / "final.apk")
    opts.out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(tmp / "final.apk", opts.out)
    print(hashlib.sha256(opts.out.read_bytes()).hexdigest(), opts.out.name)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sdk", type=Path, required=True)
    p.add_argument("--ndk", type=Path, help="Android NDK for native STUN and WebRTC")
    p.add_argument(
        "--abi",
        choices=TARGETS,
        action="append",
        help="Native ABI for single-device tests",
    )
    p.add_argument("--zxing", type=Path, help="Verified local ZXing Core 3.5.4 jar")
    p.add_argument("--keystore", type=Path)
    p.add_argument("--alias", default="loomfleet")
    p.add_argument(
        "--qa", action="store_true", help="Local test build only. Never distribute."
    )
    p.add_argument("--out", type=Path, required=True)
    opts = p.parse_args()
    if opts.abi and (not opts.qa or not opts.ndk):
        p.error("Choose an ABI only with --qa and --ndk.")
    if opts.qa and not opts.out.name.endswith("-lab.apk"):
        p.error("A test file must end in -lab.apk.")
    with tempfile.TemporaryDirectory() as t:
        build(opts, Path(t))


if __name__ == "__main__":
    main()
