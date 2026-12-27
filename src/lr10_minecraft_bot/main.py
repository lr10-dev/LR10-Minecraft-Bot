"""Agente Python de uma única conexão Minecraft, com progresso por fases."""

from __future__ import annotations

import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BRIDGE = PROJECT_ROOT / "bridge" / "index.js"
FOOD_PRIORITY = (
    "cooked_beef", "cooked_porkchop", "cooked_mutton", "cooked_chicken",
    "cooked_rabbit", "bread", "baked_potato", "cooked_cod", "cooked_salmon",
    "apple", "carrot", "potato", "sweet_berries", "melon_slice",
    "beef", "porkchop", "mutton", "chicken", "rotten_flesh",
)
PICKAXES = ("wooden_pickaxe", "stone_pickaxe", "iron_pickaxe", "diamond_pickaxe", "netherite_pickaxe")
STONE_ITEMS = ("cobblestone", "cobbled_deepslate", "blackstone")


def amount(inventory: dict[str, int], *names: str) -> int:
    return sum(int(inventory.get(name, 0)) for name in names)


def count_ending(inventory: dict[str, int], endings: tuple[str, ...]) -> int:
    return sum(int(count) for name, count in inventory.items() if name.endswith(endings))


def _is_blocked(blocked: set[str], name: str, item: str = "") -> bool:
    return name in blocked or (item and f"{name}:{item}" in blocked)


def choose_action(state: dict, blocked: set[str] | None = None) -> dict | None:
    """Select one action from current state; missing telemetry stays test-friendly."""
    blocked = blocked or set()
    inventory = state.get("inventory", {})
    food_level = int(state.get("food", 20))

    if food_level <= 13:
        for item in FOOD_PRIORITY:
            if amount(inventory, item) and not _is_blocked(blocked, "eat", item):
                return {"name": "eat", "item": item}
        if food_level <= 9:
            if state.get("nearby_passive_animal") and not _is_blocked(blocked, "hunt_food"):
                return {"name": "hunt_food"}
            if not _is_blocked(blocked, "explore"):
                return {"name": "explore"}

    logs = count_ending(inventory, ("_log", "_stem"))
    planks = count_ending(inventory, ("_planks",))
    sticks = amount(inventory, "stick")
    table_in_inventory = amount(inventory, "crafting_table") > 0
    has_table = bool(state.get("has_crafting_table_nearby")) or table_in_inventory
    has_pickaxe = amount(inventory, *PICKAXES) > 0

    if not has_pickaxe:
        if logs > 0 and planks < 4 and not _is_blocked(blocked, "craft", "planks"):
            return {"name": "craft", "item": "planks"}
        if planks >= 4 and not has_table and not _is_blocked(blocked, "craft", "crafting_table"):
            return {"name": "craft", "item": "crafting_table"}
        if planks >= 2 and sticks < 2 and not _is_blocked(blocked, "craft", "stick"):
            return {"name": "craft", "item": "stick"}
        if planks >= 3 and sticks >= 2 and has_table and not _is_blocked(blocked, "craft", "wooden_pickaxe"):
            return {"name": "craft", "item": "wooden_pickaxe"}
        if logs == 0 and planks < 4:
            if state.get("nearby_wood", True) and not _is_blocked(blocked, "collect_wood"):
                return {"name": "collect_wood"}
            if not _is_blocked(blocked, "explore"):
                return {"name": "explore"}
        if not _is_blocked(blocked, "explore"):
            return {"name": "explore"}

    cobble = amount(inventory, *STONE_ITEMS)
    has_stone_pickaxe = amount(inventory, "stone_pickaxe", "iron_pickaxe", "diamond_pickaxe", "netherite_pickaxe") > 0
    raw_iron = amount(inventory, "raw_iron")
    ingots = amount(inventory, "iron_ingot")
    has_furnace = bool(state.get("has_furnace_nearby")) or amount(inventory, "furnace") > 0

    if not has_stone_pickaxe:
        if cobble >= 3 and sticks >= 2 and not _is_blocked(blocked, "craft", "stone_pickaxe"):
            return {"name": "craft", "item": "stone_pickaxe"}
        if state.get("nearby_stone", True) and not _is_blocked(blocked, "collect_stone"):
            return {"name": "collect_stone"}
        if not _is_blocked(blocked, "explore"):
            return {"name": "explore"}

    if raw_iron > 0 and ingots < 3:
        if not has_furnace:
            if cobble >= 8 and not _is_blocked(blocked, "craft", "furnace"):
                return {"name": "craft", "item": "furnace"}
            if state.get("nearby_stone", True) and not _is_blocked(blocked, "collect_stone"):
                return {"name": "collect_stone"}
            if not _is_blocked(blocked, "explore"):
                return {"name": "explore"}
        has_fuel = any(
            count > 0 and (name in {"coal", "charcoal", "coal_block", "stick"} or name.endswith("_log") or name.endswith("_stem") or name.endswith("_planks"))
            for name, count in inventory.items()
        )
        if not has_fuel:
            if state.get("nearby_coal_ore") and not _is_blocked(blocked, "collect_coal"):
                return {"name": "collect_coal"}
            if state.get("nearby_wood", True) and not _is_blocked(blocked, "collect_wood"):
                return {"name": "collect_wood"}
            if not _is_blocked(blocked, "explore"):
                return {"name": "explore"}
        if not _is_blocked(blocked, "smelt_iron"):
            return {"name": "smelt_iron", "count": min(3 - ingots, raw_iron)}

    if ingots >= 3 and amount(inventory, "iron_pickaxe", "diamond_pickaxe", "netherite_pickaxe") == 0:
        if sticks < 2 and planks >= 2 and not _is_blocked(blocked, "craft", "stick"):
            return {"name": "craft", "item": "stick"}
        if sticks >= 2 and not _is_blocked(blocked, "craft", "iron_pickaxe"):
            return {"name": "craft", "item": "iron_pickaxe"}

    if ingots < 3:
        if state.get("nearby_iron_ore") and not _is_blocked(blocked, "collect_iron"):
            return {"name": "collect_iron"}
        if state.get("nearby_coal_ore") and not _is_blocked(blocked, "collect_coal") and not any(inventory.get(n, 0) for n in ("coal", "charcoal")):
            return {"name": "collect_coal"}
    if food_level <= 10 and state.get("nearby_passive_animal") and not _is_blocked(blocked, "hunt_food"):
        return {"name": "hunt_food"}
    if not _is_blocked(blocked, "explore"):
        return {"name": "explore"}
    return None


def _positive_int(name: str, default: int, maximum: int) -> int:
    raw = os.getenv(name, str(default))
    try:
        value = int(raw)
    except ValueError as exc:
        raise SystemExit(f"{name} deve ser um número inteiro.") from exc
    if value < 1:
        raise SystemExit(f"{name} deve ser maior que zero.")
    return min(value, maximum)


def main() -> int:
    if not BRIDGE.is_file():
        raise SystemExit(f"Bridge não encontrado: {BRIDGE}")
    host = os.getenv("MC_HOST", "lr10dev.aternos.me").strip()
    port = _positive_int("MC_PORT", 29648, 65535)
    username = os.getenv("MC_USERNAME", "LR10Bot").strip()
    run_seconds = _positive_int("MC_RUN_SECONDS", 300, 900)
    if not host or not username:
        raise SystemExit("MC_HOST e MC_USERNAME não podem ficar vazios.")
    if len(username) > 16:
        raise SystemExit("MC_USERNAME deve ter no máximo 16 caracteres.")

    env = os.environ.copy()
    env.update({"MC_HOST": host, "MC_PORT": str(port), "MC_USERNAME": username})
    print(f"Iniciando 1 bot em {host}:{port} por até {run_seconds}s.", flush=True)
    process = subprocess.Popen(
        ["node", str(BRIDGE)], cwd=PROJECT_ROOT, env=env,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, bufsize=1,
    )
    events: queue.Queue[str | None] = queue.Queue()

    def read_output() -> None:
        assert process.stdout is not None
        for output_line in process.stdout:
            events.put(output_line)
        events.put(None)

    threading.Thread(target=read_output, daemon=True).start()
    deadline = time.monotonic() + run_seconds
    action_active = False
    blocked_until: dict[str, float] = {}
    last_state: dict | None = None

    def send_action(action: dict) -> None:
        nonlocal action_active
        if process.stdin is None:
            return
        process.stdin.write(json.dumps({"type": "action", "action": action}) + "\n")
        process.stdin.flush()
        action_active = True
        print(f"[plano] {action}", flush=True)

    try:
        while process.poll() is None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                print("Limite de execução atingido; encerrando o bot.", flush=True)
                break
            try:
                line = events.get(timeout=min(0.25, remaining))
            except queue.Empty:
                continue
            if line is None:
                break
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                print(line.rstrip(), flush=True)
                continue

            event_type = event.get("type")
            if event_type == "state":
                last_state = event.get("state", {})
                if not action_active:
                    now = time.monotonic()
                    blocked = {key for key, until in blocked_until.items() if until > now}
                    action = choose_action(last_state, blocked)
                    if action:
                        send_action(action)
                    else:
                        print(
                            f"[estado] vida={last_state.get('health')} fome={last_state.get('food')} "
                            f"posição={last_state.get('position')} inventário={last_state.get('inventory', {})}",
                            flush=True,
                        )
            elif event_type == "action_start":
                print(f"[ação] iniciando {event.get('action')} {event.get('item', '')}".strip(), flush=True)
            elif event_type == "action_busy":
                action_active = True
            elif event_type == "action_done":
                action_active = False
                print(f"[ação] concluída: {event.get('action')} {event.get('item', '')}".strip(), flush=True)
            elif event_type == "action_failed":
                action_active = False
                name, item = str(event.get("action")), str(event.get("item", ""))
                key = f"{name}:{item}" if item else name
                blocked_until[key] = time.monotonic() + (20 if name == "explore" else 12)
                print(f"[ação] falhou: {event.get('message')}", flush=True)
            else:
                print(f"[{event_type or 'event'}] {event.get('message', event)}", flush=True)
    except KeyboardInterrupt:
        print("Interrupção recebida; encerrando o bot.", flush=True)
    finally:
        if process.poll() is None:
            try:
                assert process.stdin is not None
                process.stdin.write('{"type":"quit"}\n')
                process.stdin.flush()
                process.wait(timeout=5)
            except (BrokenPipeError, subprocess.TimeoutExpired):
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()

    if last_state:
        print(
            f"Estado final: vida={last_state.get('health')}, fome={last_state.get('food')}, "
            f"posição={last_state.get('position')}, inventário={last_state.get('inventory', {})}",
            flush=True,
        )
    return 0 if process.returncode in (0, None) else process.returncode


if __name__ == "__main__":
    sys.exit(main())
