# Public demo

From the repository root, run the following with Python 3.11 or later.

```sh
python site/build.py build/site
python -m http.server 8080 --bind 127.0.0.1 --directory build/site
```

Open [the English page](http://127.0.0.1:8080/) or [中文版](http://127.0.0.1:8080/zh/). The static host needs HTTPS or loopback for the file digest. The published site contains only the generated files.

The four sample orders come from [examples/orders.csv](../examples/orders.csv). Three browser workers check quantities, row width and the SHA-256 digest of the received text. Try the corrected data, reset, and check that the original errors return. No uploads, model calls or analytics scripts are used. This parser accepts the two fixed samples only.

[Pair two computers](https://xiyuan748-netizen.github.io/loomfleet/pair/) or [查看中文版](https://xiyuan748-netizen.github.io/loomfleet/zh/pair/). The build makes a reproducible ZIP with exactly `examples/orders.csv` and `examples/brief.md`, and includes its digest on both pages. The feedback picker works locally and never sends a report. Verify the sample can be downloaded with scripting disabled.

Release assets may differ by platform. Update the published versions in `build.py` only after checking the filenames and checksum links on GitHub. The source version alone cannot tell which binaries are available.

The [30-second walkthrough](https://xiyuan748-netizen.github.io/loomfleet/pair/#watch) is optional. MP4, WebM and poster files live on `gh-pages` to keep source downloads small. To include them in a clean build, pass `--recordings PATH_TO_GH_PAGES`. Only the six named recording assets are copied. Rebuilding into the existing Pages checkout preserves them. A build without recordings uses the full written instructions. For chapter seeking use a static server that accepts byte ranges.

To test the actual hub and worker protocol on one machine, use `loomfleet demo --orders`. For real data, use the desktop application and share only the files and tools the task needs.
