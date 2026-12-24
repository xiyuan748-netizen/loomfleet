# Contribute

A useful first contribution is a reproducible example on a new OS or a test for lost connections.

1. Run `python -m pip install -e ".[test,rtc]"` in a fresh environment.
2. Run `python -m pytest -q` and `loomfleet demo`.
3. Include operating system, Python version and expected output. For UI changes, include a screenshot with synthetic data.
4. Never include a real invitation, worker name, private address or project file. See [security](SECURITY.md).

Use a small focused pull request. Changes to the wire protocol should document compatibility, expiry, retry and ownership rules.


## CI templates

The workflows in [docs/ci](docs/ci/) are inactive templates. Maintainers with workflow permission can place them in .github/workflows to activate the OS matrix and optional builds.
