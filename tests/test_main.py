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


def test_low_hunger_does_not_automatically_eat_rotten_or_raw_chicken():
    state = {"food": 8, "inventory": {"rotten_flesh": 2, "chicken": 1}}
    assert bot_main.choose_action(state) == {"name": "explore"}


def test_low_hunger_can_use_raw_beef_as_safe_fallback():
    state = {"food": 8, "inventory": {"beef": 1}}
    assert bot_main.choose_action(state) == {"name": "eat", "item": "beef"}


def test_low_health_stops_dangerous_tasks_but_allows_safe_food():
    state = {"health": 6, "food": 20, "inventory": {}, "nearby_wood": True}
    assert bot_main.choose_action(state) is None

    state["food"] = 16
    state["inventory"] = {"bread": 1}
    assert bot_main.choose_action(state) == {"name": "eat", "item": "bread"}

    state["food"] = 8
    assert bot_main.choose_action(state) == {"name": "eat", "item": "bread"}


def test_critical_health_cancels_risky_active_actions_only_once():
    critical = {"health": 5.5}
    assert bot_main.should_cancel_for_critical_health(critical, "collect_iron") is True
    assert bot_main.should_cancel_for_critical_health(critical, "explore", True) is False
    assert bot_main.should_cancel_for_critical_health(critical, "eat") is False
    assert bot_main.should_cancel_for_critical_health({"health": 6.1}, "collect_wood") is False


def test_low_hunger_hunts_only_when_an_animal_is_nearby():
    state = {"food": 8, "inventory": {}, "nearby_passive_animal": True}
    assert bot_main.choose_action(state) == {"name": "hunt_food"}


def test_empty_start_collects_visible_wood():
    state = {"food": 20, "inventory": {}, "nearby_wood": True}
    assert bot_main.choose_action(state) == {"name": "collect_wood"}


def test_missing_wood_in_loaded_chunks_triggers_exploration():
    state = {"food": 20, "inventory": {}, "nearby_wood": False}
    assert bot_main.choose_action(state) == {"name": "explore"}


def test_logs_are_turned_into_planks():
    state = {"food": 20, "inventory": {"oak_log": 2}}
    assert bot_main.choose_action(state) == {"name": "craft", "item": "planks"}


def test_stripped_logs_are_not_treated_as_plank_recipe_ingredients():
    state = {"food": 20, "inventory": {"stripped_oak_log": 2}, "nearby_wood": True}
    assert bot_main.choose_action(state) == {"name": "collect_wood"}


def test_enough_planks_crafts_table_before_tools():
    state = {"food": 20, "inventory": {"oak_planks": 4}}
    assert bot_main.choose_action(state) == {"name": "craft", "item": "crafting_table"}


def test_mining_starts_after_wooden_pickaxe():
    state = {
        "food": 20,
        "inventory": {"wooden_pickaxe": 1, "oak_planks": 4, "stick": 2},
        "nearby_stone": True,
    }
    assert bot_main.choose_action(state) == {"name": "collect_stone"}


def test_cobbled_deepslate_counts_as_stone_progress():
    state = {
        "food": 20,
        "inventory": {"wooden_pickaxe": 1, "cobbled_deepslate": 3, "stick": 2},
        "nearby_stone": True,
    }
    assert bot_main.choose_action(state) == {"name": "craft", "item": "stone_pickaxe"}


def test_iron_ore_is_mined_after_stone_pickaxe():
    state = {
        "food": 20,
        "inventory": {"stone_pickaxe": 1, "stick": 2},
        "nearby_iron_ore": True,
    }
    assert bot_main.choose_action(state) == {"name": "collect_iron"}


def test_raw_iron_requires_furnace_before_smelting():
    state = {
        "food": 20,
        "inventory": {"stone_pickaxe": 1, "stick": 2, "raw_iron": 3, "coal": 1, "cobblestone": 8},
        "has_furnace_nearby": False,
    }
    assert bot_main.choose_action(state) == {"name": "craft", "item": "furnace"}


def test_furnace_smelts_raw_iron_when_fuel_exists():
    state = {
        "food": 20,
        "inventory": {"stone_pickaxe": 1, "raw_iron": 3, "coal": 1, "furnace": 1},
        "has_furnace_nearby": False,
    }
    assert bot_main.choose_action(state) == {"name": "smelt_iron", "count": 3}


def test_furnace_only_smelts_the_remaining_ingot_needed():
    state = {
        "food": 20,
        "inventory": {"stone_pickaxe": 1, "raw_iron": 2, "iron_ingot": 2, "coal": 1, "furnace": 1},
    }
    assert bot_main.choose_action(state) == {"name": "smelt_iron", "count": 1}


def test_advanced_pickaxe_skips_unneeded_iron_smelting():
    state = {
        "food": 20,
        "inventory": {"netherite_pickaxe": 1, "raw_iron": 1, "cobblestone": 23},
    }
    assert bot_main.choose_action(state) == {"name": "explore"}


def test_failed_craft_item_does_not_block_other_craft():
    state = {"food": 20, "inventory": {"oak_log": 1}}
    assert bot_main.choose_action(state, {"craft:stick"}) == {"name": "craft", "item": "planks"}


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
