# Public demo

From the repository root, run the following with Python 3.11 or later.

```sh
python site/build.py build/site
python -m http.server 8080 --bind 127.0.0.1 --directory build/site
```

Open [the English page](http://127.0.0.1:8080/) or [中文版](http://127.0.0.1:8080/zh/). The static host needs HTTPS or loopback for the file digest. The published site contains only the generated files.

The four sample orders come from [examples/orders.csv](../examples/orders.csv). Three browser workers check quantities, row width and the SHA-256 digest of the received text. Try the corrected data, reset, and check that the original errors return. No uploads, model calls or analytics scripts are used. This parser accepts the two fixed samples only.

To test the actual hub and worker protocol on one machine, use `loomfleet demo --orders`. For real data, use the desktop application and share only the files and tools the task needs.
