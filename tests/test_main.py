import importlib.util
from pathlib import Path


MODULE_PATH = Path(__file__).parents[1] / "src" / "lr10_minecraft_bot" / "main.py"
SPEC = importlib.util.spec_from_file_location("bot_main", MODULE_PATH)
assert SPEC and SPEC.loader
bot_main = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bot_main)


def test_low_hunger_uses_available_food_first():
    state = {"food": 8, "inventory": {"bread": 2}}
    assert bot_main.choose_action(state) == {"name": "eat", "item": "bread"}


def test_empty_start_collects_wood():
    state = {"food": 20, "inventory": {}}
    assert bot_main.choose_action(state) == {"name": "collect_wood"}


def test_logs_are_turned_into_planks():
    state = {"food": 20, "inventory": {"oak_log": 2}}
    assert bot_main.choose_action(state) == {"name": "craft", "item": "planks"}


def test_enough_planks_crafts_table_before_sticks():
    state = {"food": 20, "inventory": {"oak_planks": 4}}
    assert bot_main.choose_action(state) == {"name": "craft", "item": "crafting_table"}


def test_mining_starts_after_wooden_pickaxe():
    state = {
        "food": 20,
        "inventory": {"wooden_pickaxe": 1, "oak_planks": 4, "stick": 2},
    }
    assert bot_main.choose_action(state) == {"name": "collect_stone"}


def test_failed_action_can_be_temporarily_blocked():
    state = {"food": 20, "inventory": {}}
    assert bot_main.choose_action(state, {"collect_wood"}) == {"name": "explore"}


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
