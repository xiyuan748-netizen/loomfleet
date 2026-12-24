import pytest


@pytest.fixture()
def hub(tmp_path, monkeypatch):
    root = (tmp_path / "hub").resolve()
    monkeypatch.setenv("LOOM_HOME", str(root))
    monkeypatch.setenv("LOOM_NODE", str(root / "local"))
    from loomfleet import mesh as m

    root.mkdir(exist_ok=True)
    monkeypatch.setattr(m, "ROOT", root)
    monkeypatch.setattr(m, "CFG", root / "settings.json")
    m.setup()
    yield m
    m.DB.close()
