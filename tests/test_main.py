import importlib.util
from pathlib import Path


MODULE_PATH = Path(__file__).parents[1] / "src" / "lr10_minecraft_bot" / "main.py"
SPEC = importlib.util.spec_from_file_location("bot_main", MODULE_PATH)
assert SPEC and SPEC.loader
bot_main = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bot_main)


def test_positive_int_clamps_to_limit(monkeypatch):
    monkeypatch.setenv("MC_RUN_SECONDS", "5000")
    assert bot_main._positive_int("MC_RUN_SECONDS", 90, 900) == 900


def test_positive_int_rejects_zero(monkeypatch):
    monkeypatch.setenv("MC_PORT", "0")
    try:
        bot_main._positive_int("MC_PORT", 29648, 65535)
    except SystemExit as exc:
        assert "maior que zero" in str(exc)
    else:
        raise AssertionError("zero deveria ser rejeitado")
