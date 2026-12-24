# Contributing to Loomfleet

A useful first contribution is a reproducible example on an untested system, a better error message for a failed connection or a regression test for a lost worker. Real examples from operations, research, writing, design and engineering are welcome.

## Reproduce first

Use a trusted checkout with Python 3.11+ in a new virtual environment. Keep test data separate from real projects. The fast path requires no model credentials.

```sh
python -m pip install -e ".[test]"
python -m pytest -q
loomfleet demo --burst
```

To use the locked dependency set, run `uv sync --locked --extra test` followed by `uv run --locked --extra test python -m pytest -q`. For the optional transport, install `.[rtc]` and run `loomfleet demo --workers 2 --rtc`.

## Make the change easy to verify

- State the task, how to reproduce it and what should happen. Keep unrelated changes in separate pull requests.
- Cover success, failure and recovery for queue or storage changes. Document compatibility, expiry and ownership when changing a protocol.
- For UI changes, check English and Simplified Chinese, wide and narrow layouts, keyboard focus, light and dark modes. Attach only synthetic data. The [test guide](docs/verification.md) includes browser commands.
- For packaging changes, follow the [release checklist](docs/releasing.md). Report the OS and CPU, and distinguish real hardware from virtual machines and compatibility layers.
- Never post an invitation, project file, worker name, address, launch URL, token, model log or diagnostic dump. Report sensitive problems through [private disclosure](SECURITY.md).

Please follow the [community guidelines](CODE_OF_CONDUCT.md). Contributions to this repository use the [MIT license](LICENSE).
