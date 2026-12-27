"""Agente Python para uma única conexão Minecraft, com painel local opcional."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time

try:
    from .dashboard import create_dashboard_server
except ImportError:  # suporte a importação direta em testes e ferramentas
    from src.lr10_minecraft_bot.dashboard import create_dashboard_server

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BRIDGE = PROJECT_ROOT / "bridge" / "index.js"
FOOD_PRIORITY = (
    "cooked_beef", "cooked_porkchop", "cooked_mutton", "cooked_chicken",
    "cooked_rabbit", "bread", "baked_potato", "cooked_cod", "cooked_salmon",
    "apple", "carrot", "potato", "sweet_berries", "melon_slice",
    "beef", "porkchop", "mutton", "rabbit",
)
CRITICAL_HEALTH = 6
RISKY_ACTIONS = frozenset({"explore", "collect_wood", "collect_stone", "collect_iron", "collect_coal", "hunt_food"})
PICKAXES = ("wooden_pickaxe", "stone_pickaxe", "iron_pickaxe", "diamond_pickaxe", "netherite_pickaxe")
STONE_ITEMS = ("cobblestone", "cobbled_deepslate", "blackstone")


def amount(inventory: dict[str, int], *names: str) -> int:
    return sum(int(inventory.get(name, 0)) for name in names)


def count_ending(inventory: dict[str, int], endings: tuple[str, ...]) -> int:
    return sum(
        int(count)
        for name, count in inventory.items()
        if name.endswith(endings) and not name.startswith("stripped_")
    )


def _is_blocked(blocked: set[str], name: str, item: str = "") -> bool:
    return name in blocked or (item and f"{name}:{item}" in blocked)


def should_cancel_for_critical_health(state: dict, current_action: str | None, cancel_requested: bool = False) -> bool:
    """Cancel active movement/collection work at critical health, but leave safe actions alone."""
    health = state.get("health")
    return (
        not cancel_requested
        and current_action in RISKY_ACTIONS
        and health is not None
        and float(health) <= CRITICAL_HEALTH
    )


def choose_action(state: dict, blocked: set[str] | None = None) -> dict | None:
    """Select one action from current state; missing telemetry stays test-friendly."""
    blocked = blocked or set()
    inventory = state.get("inventory", {})
    food_level = int(state.get("food", 20))
    health = state.get("health")
    critical_health = health is not None and float(health) <= CRITICAL_HEALTH

    if food_level <= 13 or (critical_health and food_level < 18):
        for item in FOOD_PRIORITY:
            if amount(inventory, item) and not _is_blocked(blocked, "eat", item):
                return {"name": "eat", "item": item}
        if food_level <= 9 and not critical_health:
            if state.get("nearby_passive_animal") and not _is_blocked(blocked, "hunt_food"):
                return {"name": "hunt_food"}
            if not _is_blocked(blocked, "explore"):
                return {"name": "explore"}

    if critical_health:
        return None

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
    has_iron_tier_pickaxe = amount(inventory, "iron_pickaxe", "diamond_pickaxe", "netherite_pickaxe") > 0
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

    if raw_iron > 0 and ingots < 3 and not has_iron_tier_pickaxe:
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


def _action_label(action: dict) -> str:
    name = str(action.get("name", "ação"))
    item = str(action.get("item", ""))
    return f"{name}: {item}" if item else name


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Agente de sobrevivência Minecraft de um bot.")
    parser.add_argument("--web", action="store_true", help="inicia também o painel local em 127.0.0.1")
    args = parser.parse_args(argv)

    if not BRIDGE.is_file():
        raise SystemExit(f"Bridge não encontrado: {BRIDGE}")
    host = os.getenv("MC_HOST", "lr10dev.aternos.me").strip()
    port = _positive_int("MC_PORT", 29648, 65535)
    username = os.getenv("MC_USERNAME", "LR10Bot").strip()
    run_seconds = _positive_int("MC_RUN_SECONDS", 900 if args.web else 300, 900)
    web_port = _positive_int("MC_WEB_PORT", 8765, 65535) if args.web else None
    if not host or not username:
        raise SystemExit("MC_HOST e MC_USERNAME não podem ficar vazios.")
    if len(username) > 16:
        raise SystemExit("MC_USERNAME deve ter no máximo 16 caracteres.")

    env = os.environ.copy()
    env.update({"MC_HOST": host, "MC_PORT": str(port), "MC_USERNAME": username})
    shared = {
        "connected": False,
        "state": None,
        "state_updated_at": None,
        "automation_enabled": True,
        "current_action": None,
        "pending_action": False,
        "stopping": False,
        "logs": [],
    }
    state_lock = threading.RLock()
    web_commands: queue.Queue[dict] = queue.Queue(maxsize=32)
    dashboard = None
    if args.web:
        try:
            dashboard = create_dashboard_server(web_port, shared, state_lock, web_commands)
        except OSError as error:
            raise SystemExit(f"Não consegui abrir o painel em 127.0.0.1:{web_port}: {error}") from error

    print(f"Iniciando 1 bot em {host}:{port} por até {run_seconds}s.", flush=True)
    try:
        process = subprocess.Popen(
            ["node", str(BRIDGE)], cwd=PROJECT_ROOT, env=env,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, bufsize=1,
        )
    except OSError as error:
        if dashboard:
            dashboard.server_close()
        raise SystemExit(f"Não consegui iniciar Node.js: {error}") from error

    events: queue.Queue[str | None] = queue.Queue()

    def read_output() -> None:
        assert process.stdout is not None
        for output_line in process.stdout:
            events.put(output_line)
        events.put(None)

    threading.Thread(target=read_output, daemon=True).start()
    dashboard_thread = None
    if dashboard:
        dashboard_thread = threading.Thread(target=dashboard.serve_forever, daemon=True)
        dashboard_thread.start()
        print(f"Painel local: http://127.0.0.1:{web_port}", flush=True)
        print("No Android, abra esse endereço no navegador do mesmo aparelho.", flush=True)

    deadline = time.monotonic() + run_seconds
    action_active = False
    safety_cancel_requested = False
    blocked_until: dict[str, float] = {}
    last_state: dict | None = None

    def record_log(message: str) -> None:
        with state_lock:
            logs = shared.setdefault("logs", [])
            logs.append({"time": time.strftime("%H:%M:%S"), "message": str(message)[:240]})
            del logs[:-30]

    def write_bridge(command: dict) -> bool:
        if process.stdin is None or process.poll() is not None:
            return False
        try:
            process.stdin.write(json.dumps(command, ensure_ascii=False) + "\n")
            process.stdin.flush()
            return True
        except (BrokenPipeError, OSError):
            return False

    def send_action(action: dict) -> None:
        nonlocal action_active, safety_cancel_requested
        if write_bridge({"type": "action", "action": action}):
            action_active = True
            safety_cancel_requested = False
            with state_lock:
                shared["current_action"] = str(action.get("name", "ação"))
                shared["pending_action"] = False
            print(f"[plano] {action}", flush=True)
            record_log(f"Ação iniciada: {_action_label(action)}")

    def drain_web_commands() -> bool:
        nonlocal action_active
        should_stop = False
        for _ in range(8):
            try:
                command = web_commands.get_nowait()
            except queue.Empty:
                break
            kind = command.get("kind")
            if kind == "say":
                if not write_bridge({"type": "say", "text": command.get("text", "")}):
                    record_log("Não foi possível enviar a mensagem para a bridge.")
            elif kind == "action":
                action = command.get("action", {})
                with state_lock:
                    shared["pending_action"] = False
                if action_active:
                    record_log("Ação manual ignorada: já existe outra ação em andamento.")
                else:
                    send_action(action)
            elif kind == "cancel":
                write_bridge({"type": "cancel"})
                record_log("Cancelamento solicitado.")
            elif kind == "shutdown":
                should_stop = True
                record_log("Encerrando o bot e o painel.")
                break
        return should_stop

    try:
        while process.poll() is None:
            if dashboard and drain_web_commands():
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                print("Limite de execução atingido; encerrando o bot.", flush=True)
                break
            try:
                line = events.get(timeout=min(0.2, remaining))
            except queue.Empty:
                continue
            if line is None:
                break
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                message = line.rstrip()
                print(message, flush=True)
                record_log(message)
                continue

            event_type = event.get("type")
            if event_type == "state":
                last_state = event.get("state", {})
                with state_lock:
                    shared["state"] = last_state
                    shared["state_updated_at"] = time.time()
                    shared["connected"] = True
                    auto_enabled = bool(shared["automation_enabled"])
                    active_name = shared.get("current_action")
                if should_cancel_for_critical_health(last_state, active_name, safety_cancel_requested):
                    if write_bridge({"type": "cancel"}):
                        safety_cancel_requested = True
                        record_log("Vida crítica: cancelamento da ação de risco solicitado.")
                if auto_enabled and not action_active:
                    now = time.monotonic()
                    blocked = {key for key, until in blocked_until.items() if until > now}
                    action = choose_action(last_state, blocked)
                    if action:
                        send_action(action)
            elif event_type == "login":
                print(f"[login] {event.get('message', '')}", flush=True)
                record_log(event.get("message", "Bot autenticado."))
            elif event_type == "spawn":
                with state_lock:
                    shared["connected"] = True
                print(f"[spawn] {event.get('message', '')}", flush=True)
                record_log(event.get("message", "Bot entrou no mundo."))
            elif event_type == "action_start":
                action_active = True
                safety_cancel_requested = False
                with state_lock:
                    shared["current_action"] = str(event.get("action", "ação"))
                    shared["pending_action"] = False
                print(f"[ação] iniciando {_action_label(event)}", flush=True)
                record_log(f"Ação iniciada: {_action_label(event)}")
            elif event_type == "action_busy":
                action_active = True
            elif event_type == "action_done":
                action_active = False
                safety_cancel_requested = False
                with state_lock:
                    shared["current_action"] = None
                    shared["pending_action"] = False
                print(f"[ação] concluída: {_action_label(event)}", flush=True)
                record_log(f"Ação concluída: {_action_label(event)}")
            elif event_type == "action_failed":
                action_active = False
                safety_cancel_requested = False
                with state_lock:
                    shared["current_action"] = None
                    shared["pending_action"] = False
                name, item = str(event.get("action")), str(event.get("item", ""))
                key = f"{name}:{item}" if item else name
                blocked_until[key] = time.monotonic() + (20 if name == "explore" else 12)
                message = str(event.get("message", "ação falhou"))
                print(f"[ação] falhou: {message}", flush=True)
                record_log(f"Ação falhou: {message}")
            elif event_type == "chat_sent":
                message = str(event.get("text", ""))
                print(f"[chat] Bot disse: {message}", flush=True)
                record_log(f"Bot disse: {message}")
            elif event_type in {"chat_rejected", "action_cancel_ignored"}:
                if event_type == "action_cancel_ignored":
                    safety_cancel_requested = False
                message = str(event.get("message", event_type))
                print(f"[{event_type}] {message}", flush=True)
                record_log(message)
            elif event_type in {"kicked", "end"}:
                with state_lock:
                    shared["connected"] = False
                    shared["current_action"] = None
                message = str(event.get("message", event_type))
                print(f"[{event_type}] {message}", flush=True)
                record_log(f"Conexão encerrada: {message}")
            else:
                message = str(event.get("message", event))
                print(f"[{event_type or 'event'}] {message}", flush=True)
                if event_type == "error":
                    record_log(f"Erro: {message}")
    except KeyboardInterrupt:
        print("Interrupção recebida; encerrando o bot.", flush=True)
    finally:
        if process.poll() is None:
            try:
                assert process.stdin is not None
                process.stdin.write('{"type":"quit"}\n')
                process.stdin.flush()
                process.wait(timeout=5)
            except (BrokenPipeError, OSError, subprocess.TimeoutExpired):
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
        with state_lock:
            shared["connected"] = False
            shared["current_action"] = None
            shared["stopping"] = True
        if dashboard:
            dashboard.shutdown()
            dashboard.server_close()
            if dashboard_thread:
                dashboard_thread.join(timeout=2)

    if last_state:
        print(
            f"Estado final: vida={last_state.get('health')}, fome={last_state.get('food')}, "
            f"posição={last_state.get('position')}, inventário={last_state.get('inventory', {})}",
            flush=True,
        )
    return 0 if process.returncode in (0, None) else process.returncode


if __name__ == "__main__":
    sys.exit(main())
