"""Make an ad-hoc signed Universal Mac app from two matching engine builds."""

import argparse
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bundle import ROOT, VERSION, runtime_notices
from peer import build_peer

HERE = Path(__file__).resolve().parent
ARCH = ("arm64", "x86_64")
NETWORK = "Connect to the computers you choose for sharing tasks and selected files."
NETWORK_ZH = "连接你选择的电脑，用于分发任务和传输所选文件。"


def run(*args):
    subprocess.run(list(args), check=True, cwd=ROOT)


def icon(temp, resources):
    icons = temp / "AppIcon.iconset"
    icons.mkdir()
    for size in (16, 32, 128, 256, 512):
        for scale in (1, 2):
            pixel = str(size * scale)
            suffix = "@2x" if scale == 2 else ""
            name = f"icon_{size}x{size}{suffix}.png"
            run(
                "sips",
                "-s",
                "format",
                "png",
                "-z",
                pixel,
                pixel,
                ROOT / "loomfleet/static/mark.svg",
                "--out",
                icons / name,
            )
    run("iconutil", "-c", "icns", icons, "-o", resources / "AppIcon.icns")


def make_app(temp, args):
    app = temp / "Loomfleet.app"
    contents = app / "Contents"
    mac = contents / "MacOS"
    mac.mkdir(parents=True)
    resources = contents / "Resources"
    resources.mkdir()
    icon(temp, resources)
    runtime_notices(args.cache, resources / "THIRD_PARTY/runtime")
    shutil.copyfile(ROOT / "LICENSE", resources / "LICENSE.txt")
    slices = []
    for arch in ARCH:
        source = args.engines / arch / "loomfleet"
        run("lipo", source / "loomfleet", "-verify_arch", arch)
        shutil.copytree(source, resources / ("engine-" + arch), symlinks=True)
        peer = build_peer(
            "macos",
            arch,
            resources / ("engine-" + arch),
            resources / "THIRD_PARTY/direct",
        )
        run("lipo", peer, "-verify_arch", arch)
        run("codesign", "--force", "--sign", "-", peer)
        shutil.copytree(
            args.engines / ("notices-" + arch),
            resources / ("THIRD_PARTY/" + arch),
        )
        binary = temp / ("Loomfleet-" + arch)
        run(
            "xcrun",
            "swiftc",
            "-swift-version",
            "5",
            "-target",
            arch + "-apple-macosx13.0",
            "-parse-as-library",
            *(["-DQA"] if args.qa else ["-O"]),
            *sorted(HERE.glob("*.swift")),
            "-o",
            binary,
        )
        slices.append(binary)
    launcher = mac / "Loomfleet"
    run("lipo", *slices, "-create", "-output", launcher)
    (contents / "Info.plist").write_bytes(
        plistlib.dumps(
            dict(
                CFBundleIdentifier="org.loomfleet.desktop",
                CFBundleName="Loomfleet",
                CFBundleDisplayName="Loomfleet",
                CFBundleExecutable="Loomfleet",
                CFBundleIconFile="AppIcon.icns",
                CFBundleInfoDictionaryVersion="6.0",
                CFBundlePackageType="APPL",
                CFBundleShortVersionString=VERSION,
                CFBundleVersion=VERSION,
                LSMinimumSystemVersion="13.0",
                NSHighResolutionCapable=True,
                NSLocalNetworkUsageDescription=NETWORK,
                CFBundleDevelopmentRegion="en",
                CFBundleLocalizations=["en", "zh-Hans"],
            )
        )
    )
    for lang, reason in (("en", NETWORK), ("zh-Hans", NETWORK_ZH)):
        path = resources / (lang + ".lproj")
        path.mkdir()
        (path / "InfoPlist.strings").write_text(
            f'"NSLocalNetworkUsageDescription" = "{reason}";\n', encoding="utf-8"
        )
    run("codesign", "--force", "--sign", "-", app)
    run("codesign", "--verify", "--deep", "--strict", app)
    run(launcher, "--cli", "--version")
    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engines", type=Path, default=ROOT / "build/mac")
    parser.add_argument("--cache", type=Path, default=ROOT / "build/cache")
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    parser.add_argument(
        "--qa", action="store_true", help="Test app only, never distributed."
    )
    args = parser.parse_args()
    for key in ("engines", "cache", "out"):
        setattr(args, key, getattr(args, key).resolve())
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.out) as tmp:
        temp = Path(tmp)
        app = make_app(temp, args)
        if args.qa:
            os.rename(app, args.out / "Loomfleet.app")
        else:
            name = "loomfleet-" + VERSION + "-macos-universal.zip"
            run("ditto", "-c", "-k", "--keepParent", "--norsrc", app, temp / name)
            os.replace(temp / name, args.out / name)


if __name__ == "__main__":
    main()
