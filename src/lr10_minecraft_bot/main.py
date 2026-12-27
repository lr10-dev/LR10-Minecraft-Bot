"""Agente Python de uma única conexão Minecraft, com ações de início de jogo."""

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
)


def amount(inventory: dict[str, int], *names: str) -> int:
    return sum(int(inventory.get(name, 0)) for name in names)


def count_ending(inventory: dict[str, int], endings: tuple[str, ...]) -> int:
    return sum(int(count) for name, count in inventory.items() if name.endswith(endings))


def choose_action(state: dict, blocked: set[str] | None = None) -> dict | None:
    """Choose one low-risk survival action from the current bot state."""
    blocked = blocked or set()
    inventory = state.get("inventory", {})
    food_level = int(state.get("food", 20))

    if food_level <= 13:
        for item in FOOD_PRIORITY:
            if amount(inventory, item) > 0 and "eat" not in blocked:
                return {"name": "eat", "item": item}

    logs = count_ending(inventory, ("_log", "_stem"))
    planks = count_ending(inventory, ("_planks",))
    sticks = amount(inventory, "stick")
    cobblestone = amount(inventory, "cobblestone")
    has_table = bool(state.get("has_crafting_table_nearby")) or amount(inventory, "crafting_table") > 0

    if amount(inventory, "wooden_pickaxe", "stone_pickaxe", "iron_pickaxe", "diamond_pickaxe", "netherite_pickaxe") == 0:
        if planks < 4 and logs > 0 and "craft" not in blocked:
            return {"name": "craft", "item": "planks"}
        if planks >= 4 and not has_table and amount(inventory, "crafting_table") == 0 and "craft" not in blocked:
            return {"name": "craft", "item": "crafting_table"}
        if planks >= 2 and sticks < 2 and "craft" not in blocked:
            return {"name": "craft", "item": "stick"}
        if planks >= 3 and sticks >= 2 and "craft" not in blocked:
            return {"name": "craft", "item": "wooden_pickaxe"}
        if logs == 0 and planks < 4 and "collect_wood" not in blocked:
            return {"name": "collect_wood"}
        if logs == 0 and planks < 4 and "explore" not in blocked:
            return {"name": "explore"}

    if amount(inventory, "wooden_pickaxe", "stone_pickaxe", "iron_pickaxe", "diamond_pickaxe", "netherite_pickaxe") > 0:
        if cobblestone < 11 and "collect_stone" not in blocked:
            return {"name": "collect_stone"}
        if sticks < 2 and planks >= 2 and "craft" not in blocked:
            return {"name": "craft", "item": "stick"}
        if cobblestone >= 3 and sticks >= 2 and amount(inventory, "stone_pickaxe", "iron_pickaxe", "diamond_pickaxe", "netherite_pickaxe") == 0 and "craft" not in blocked:
            return {"name": "craft", "item": "stone_pickaxe"}
        if cobblestone >= 3 and sticks >= 2 and amount(inventory, "stone_axe", "iron_axe", "diamond_axe", "netherite_axe") == 0 and "craft" not in blocked:
            return {"name": "craft", "item": "stone_axe"}
        if cobblestone >= 2 and sticks >= 1 and amount(inventory, "stone_sword", "iron_sword", "diamond_sword", "netherite_sword") == 0 and "craft" not in blocked:
            return {"name": "craft", "item": "stone_sword"}
        if bool(state.get("nearby_iron_ore")) and amount(inventory, "raw_iron", "iron_ore") < 3 and "collect_iron" not in blocked:
            return {"name": "collect_iron"}
        if "explore" not in blocked:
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
                    blocked = {name for name, until in blocked_until.items() if until > time.monotonic()}
                    action = choose_action(last_state, blocked)
                    if action:
                        send_action(action)
                    else:
                        print(
                            f"[estado] vida={last_state.get('health')} fome={last_state.get('food')} "
                            f"inventário={last_state.get('inventory', {})}",
                            flush=True,
                        )
            elif event_type == "action_start":
                print(f"[ação] iniciando {event.get('action')} {event.get('item', '')}".strip(), flush=True)
            elif event_type == "action_done":
                action_active = False
                print(f"[ação] concluída: {event.get('action')} {event.get('item', '')}".strip(), flush=True)
            elif event_type == "action_failed":
                action_active = False
                blocked_until[str(event.get("action"))] = time.monotonic() + 12
                print(f"[ação] falhou: {event.get('message')}", flush=True)
            else:
                message = event.get("message", event)
                print(f"[{event_type or 'event'}] {message}", flush=True)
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
