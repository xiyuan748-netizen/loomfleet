"""Test what a visitor can reach without model accounts or private files."""

import csv
import hashlib
import io
import re
import subprocess
import sys
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[1]


class Page(HTMLParser):
    def __init__(self, filename):
        super().__init__()
        self.links = []
        self.ids = set()
        self.feed(filename.read_text(encoding="utf-8"))

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            assert attrs["id"] not in self.ids
            self.ids.add(attrs["id"])
        if tag in ("a", "script", "link", "img"):
            self.links.append(attrs.get("href") or attrs["src"])


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    root = tmp_path_factory.mktemp("trial").resolve()
    subprocess.run(
        [sys.executable, str(ROOT / "site/build.py"), str(root)],
        check=True,
        cwd=root,
    )
    return root


def test_trial_download_is_only_the_two_public_samples(site):
    kit = site / "loomfleet-samples.zip"
    digest = hashlib.sha256(kit.read_bytes()).hexdigest()
    with zipfile.ZipFile(kit) as archive:
        assert sorted(archive.namelist()) == [
            "Loomfleet-sample/brief.md",
            "Loomfleet-sample/orders.csv",
        ]
        for path in archive.namelist():
            original = (ROOT / "examples" / Path(path).name).read_text(encoding="utf-8")
            assert archive.read(path) == original.encode()
        rows = archive.read("Loomfleet-sample/orders.csv").decode()
        brief = archive.read("Loomfleet-sample/brief.md").decode()
    missing = [
        (line, row["order_id"])
        for line, row in enumerate(csv.DictReader(io.StringIO(rows)), start=2)
        if not row["units"]
    ]
    assert missing == [(3, "1002")]
    quote = brief.splitlines()[3]
    assert quote.startswith("TODO:")
    for language in ("", "zh"):
        guide = (site / language / "pair/index.html").read_text(encoding="utf-8")
        assert digest in guide and quote in guide and "1002" in guide
        assert "loomfleet-samples.zip" in guide and "discussions/1" in guide


def test_both_locales_link_to_real_files_and_anchors(site):
    pages = {path: Page(path) for path in site.rglob("index.html")}
    for language in ("", "zh"):
        home = site / language / "index.html"
        assert "pair/" in pages[home].links
        assert site / language / "pair/index.html" in pages
    for path, page in pages.items():
        for link in page.links:
            url = urlsplit(link)
            if url.netloc or url.scheme:
                assert url.scheme == "https"
                continue
            target = (path.parent / url.path).resolve() if url.path else path
            if target.is_dir():
                target /= "index.html"
            assert target.is_relative_to(site) and target.is_file(), link
            if url.fragment:
                assert url.fragment in pages[target].ids


def test_packages_match_their_release_and_have_a_checksum_link(site):
    for language in ("", "zh"):
        text = (site / language / "index.html").read_text(encoding="utf-8")
        packages = re.findall(r"/download/v([\d.]+)/loomfleet-([^\"<\s]+)", text)
        assert len(packages) == 9  # 7 desktop archives, an Android APK and a wheel
        for version, filename in packages:
            assert filename.startswith(version + "-")
            assert f"/download/v{version}/SHA256SUMS" in text


def test_pages_reference_the_current_scripts_and_styles(site):
    for index in site.rglob("index.html"):
        files = ["style.css"]
        files += (
            ["trial.js", "trial.css"] if index.parent.name == "pair" else ["app.js"]
        )
        for name in files:
            digest = hashlib.sha256((site / name).read_bytes()).hexdigest()[:12]
            assert any(
                link.endswith(f"/{name}?v={digest}") for link in Page(index).links
            )


@pytest.mark.parametrize("language", ["", "zh"])
def test_desktop_commands_are_available_before_javascript(site, language):
    home = (site / language / "index.html").read_text(encoding="utf-8")
    assert re.findall(r"<option>([^<]+)</option>", home) == [
        "uv",
        "macOS",
        "Windows",
        "Linux",
    ]
    commands = re.findall(
        r'<div class="snippet"><h3>([^<]+)</h3><code>([^<]+)</code>', home
    )
    assert len(commands) == 4
    assert commands[0][0] == "uv"
    assert commands[0][1].startswith("uvx --from https://github.com/")
    assert commands[0][1].endswith(".whl loomfleet demo --orders")
    assert commands[1:] == [
        ("macOS", "./Loomfleet.app/Contents/MacOS/Loomfleet --cli demo --orders"),
        ("Windows", r".\loomfleet.cmd demo --orders"),
        ("Linux", "./loomfleet demo --orders"),
    ]
    assert 'id="command-tools" hidden' in home
    assert 'href="pair/#watch"' not in home


def test_optional_walkthrough_is_local_and_copies_only_public_files(tmp_path, site):
    assert "<video " not in (site / "pair/index.html").read_text(encoding="utf-8")
    source = tmp_path / "recordings"
    source.mkdir()
    files = {
        f"handoff-{lang}.{ext}"
        for lang in ("en", "zh")
        for ext in ("webm", "mp4", "jpg")
    }
    for name in files | {"private.webm"}:
        (source / name).write_bytes(b"fixture")
    out = tmp_path / "web"
    cmd = [sys.executable, str(ROOT / "site/build.py"), str(out)]
    subprocess.run([*cmd, "--recordings", str(source)], check=True)
    subprocess.run(cmd, check=True)
    assert not (out / "private.webm").exists()
    assert all((out / f).read_bytes() == b"fixture" for f in files)
    for lang, folder in (("zh", "zh"), ("en", "")):
        home = Page(out / folder / "index.html")
        assert "pair/#watch" in home.links
        text = (out / folder / "pair/index.html").read_text(encoding="utf-8")
        assert 'id="watch"' in text and 'preload="none"' in text
        assert "autoplay" not in text and "https://www.youtube" not in text
        for ext in ("mp4", "webm", "jpg"):
            assert f"handoff-{lang}.{ext}" in text
