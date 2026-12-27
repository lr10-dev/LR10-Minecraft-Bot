"""Controlador Python de uma única conexão de teste Minecraft."""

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
    run_seconds = _positive_int("MC_RUN_SECONDS", 90, 900)

    if not host or not username:
        raise SystemExit("MC_HOST e MC_USERNAME não podem ficar vazios.")
    if len(username) > 16:
        raise SystemExit("MC_USERNAME deve ter no máximo 16 caracteres.")

    env = os.environ.copy()
    env.update({"MC_HOST": host, "MC_PORT": str(port), "MC_USERNAME": username})

    print(f"Iniciando 1 bot em {host}:{port} por até {run_seconds}s.", flush=True)
    process = subprocess.Popen(
        ["node", str(BRIDGE)],
        cwd=PROJECT_ROOT,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )

    events: queue.Queue[str | None] = queue.Queue()

    def read_output() -> None:
        assert process.stdout is not None
        for output_line in process.stdout:
            events.put(output_line)
        events.put(None)

    reader = threading.Thread(target=read_output, daemon=True)
    reader.start()
    deadline = time.monotonic() + run_seconds

    try:
        while process.poll() is None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                print("Prazo de teste atingido; encerrando o bot.", flush=True)
                break
            try:
                line = events.get(timeout=min(0.2, remaining))
            except queue.Empty:
                continue
            if line is None:
                break
            try:
                event = json.loads(line)
                print(f"[{event.get('type', 'event')}] {event.get('message', event)}", flush=True)
            except json.JSONDecodeError:
                print(line.rstrip(), flush=True)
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

    return 0 if process.returncode in (0, None) else process.returncode


if __name__ == "__main__":
    sys.exit(main())
