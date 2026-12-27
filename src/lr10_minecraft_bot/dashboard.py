"""Painel HTTP local para controlar uma sessão única do bot."""

from __future__ import annotations

import json
import queue
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

WEB_PAGE = Path(__file__).resolve().parents[2] / "web" / "index.html"
MAX_BODY_BYTES = 4096
MANUAL_ACTIONS = frozenset({"explore", "collect_wood", "collect_stone", "collect_iron", "collect_coal", "hunt_food"})
LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost"})


def sanitize_chat_message(value: object) -> str:
    """Accept one plain in-game chat line, never a slash command."""
    if not isinstance(value, str):
        raise ValueError("A mensagem precisa ser texto.")
    message = value.strip()
    if not message:
        raise ValueError("Digite uma mensagem antes de enviar.")
    if message.startswith("/"):
        raise ValueError("Comandos iniciados por / não são permitidos pelo painel.")
    if any(ord(char) < 32 or ord(char) == 127 for char in message):
        raise ValueError("A mensagem não pode conter quebras de linha ou caracteres de controle.")
    if len(message) > 200:
        raise ValueError("A mensagem deve ter no máximo 200 caracteres.")
    return message


def _snapshot(shared: dict, lock) -> dict:
    with lock:
        return json.loads(json.dumps(shared, ensure_ascii=False))


def create_dashboard_server(port: int, shared: dict, lock, command_queue: queue.Queue) -> ThreadingHTTPServer:
    """Bind only to loopback; same-origin browser requests control the bridge."""

    class DashboardHandler(BaseHTTPRequestHandler):
        server_version = "LR10Dashboard/1.0"

        def log_message(self, _format: str, *_args) -> None:
            return

        def _send(self, status: int, payload: dict | bytes, content_type: str = "application/json; charset=utf-8") -> None:
            if isinstance(payload, bytes):
                body = payload
            else:
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; img-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
            self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
            self.end_headers()
            self.wfile.write(body)

        def _local_request(self, check_origin: bool = False) -> bool:
            try:
                host = urlsplit("//" + self.headers.get("Host", "")).hostname
                host_port = urlsplit("//" + self.headers.get("Host", "")).port
            except ValueError:
                return False
            if host not in LOCAL_HOSTS or host_port != self.server.server_port:
                return False
            if check_origin:
                origin = self.headers.get("Origin")
                if not origin:
                    return False
                try:
                    parsed = urlsplit(origin)
                    origin_port = parsed.port or (80 if parsed.scheme == "http" else 443)
                except ValueError:
                    return False
                if parsed.scheme != "http" or parsed.hostname not in LOCAL_HOSTS or origin_port != self.server.server_port:
                    return False
            return True

        def _read_json(self) -> dict | None:
            if self.headers.get_content_type() != "application/json":
                self._send(415, {"error": "Use Content-Type: application/json."})
                return None
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send(400, {"error": "Content-Length inválido."})
                return None
            if length < 1 or length > MAX_BODY_BYTES:
                self._send(413, {"error": "Corpo vazio ou maior que 4 KB."})
                return None
            try:
                data = json.loads(self.rfile.read(length))
            except (json.JSONDecodeError, UnicodeDecodeError):
                self._send(400, {"error": "JSON inválido."})
                return None
            if not isinstance(data, dict):
                self._send(400, {"error": "O corpo precisa ser um objeto JSON."})
                return None
            return data

        def do_GET(self) -> None:
            if not self._local_request():
                self._send(403, {"error": "Acesso local permitido somente por localhost."})
                return
            path = urlsplit(self.path).path
            if path == "/api/status":
                self._send(200, _snapshot(shared, lock))
            elif path in {"/", "/index.html"}:
                try:
                    page = WEB_PAGE.read_bytes()
                except OSError:
                    self._send(500, {"error": "Arquivo da interface não encontrado."})
                    return
                self._send(200, page, "text/html; charset=utf-8")
            else:
                self._send(404, {"error": "Rota não encontrada."})

        def do_POST(self) -> None:
            if not self._local_request(check_origin=True):
                self._send(403, {"error": "Requisição bloqueada: origem não local."})
                return
            path = urlsplit(self.path).path
            data = self._read_json()
            if data is None:
                return

            with lock:
                connected = bool(shared.get("connected"))
                stopping = bool(shared.get("stopping"))
                current_action = shared.get("current_action")
                pending_action = bool(shared.get("pending_action"))

            if stopping and path != "/api/status":
                self._send(409, {"error": "A sessão está sendo encerrada."})
                return

            if path == "/api/chat":
                try:
                    message = sanitize_chat_message(data.get("text"))
                except ValueError as error:
                    self._send(400, {"error": str(error)})
                    return
                with lock:
                    if not shared.get("connected"):
                        self._send(409, {"error": "O bot ainda não está conectado."})
                        return
                    now = time.monotonic()
                    if now - float(shared.get("last_chat_enqueued", 0)) < 1.4:
                        self._send(429, {"error": "Aguarde antes de enviar outra mensagem."})
                        return
                    try:
                        command_queue.put_nowait({"kind": "say", "text": message})
                    except queue.Full:
                        self._send(503, {"error": "Fila cheia; tente novamente em instantes."})
                        return
                    shared["last_chat_enqueued"] = now
                self._send(202, {"queued": True, "message": message})
                return

            if path == "/api/automation":
                enabled = data.get("enabled")
                if not isinstance(enabled, bool):
                    self._send(400, {"error": "enabled precisa ser true ou false."})
                    return
                with lock:
                    shared["automation_enabled"] = enabled
                self._send(200, {"automation_enabled": enabled})
                return

            if path == "/api/action":
                action_name = data.get("action")
                if not isinstance(action_name, str) or action_name not in MANUAL_ACTIONS:
                    self._send(400, {"error": "Ação manual não permitida."})
                    return
                with lock:
                    if not shared.get("connected"):
                        self._send(409, {"error": "O bot ainda não está conectado."})
                        return
                    if shared.get("stopping"):
                        self._send(409, {"error": "A sessão está sendo encerrada."})
                        return
                    if shared.get("current_action") or shared.get("pending_action"):
                        self._send(409, {"error": "Há uma ação em andamento. Cancele ou aguarde antes de enviar outra."})
                        return
                    shared["pending_action"] = True
                    shared["automation_enabled"] = False
                    try:
                        command_queue.put_nowait({"kind": "action", "action": {"name": action_name}})
                    except queue.Full:
                        shared["pending_action"] = False
                        self._send(503, {"error": "Fila cheia; tente novamente em instantes."})
                        return
                self._send(202, {"queued": True, "action": action_name})
                return

            if path == "/api/cancel":
                with lock:
                    if not shared.get("connected") or not shared.get("current_action"):
                        self._send(409, {"error": "Não há ação ativa para cancelar."})
                        return
                    try:
                        command_queue.put_nowait({"kind": "cancel"})
                    except queue.Full:
                        self._send(503, {"error": "Fila cheia; tente novamente em instantes."})
                        return
                self._send(202, {"queued": True})
                return

            if path == "/api/shutdown":
                with lock:
                    if shared.get("stopping"):
                        self._send(409, {"error": "A sessão já está sendo encerrada."})
                        return
                    shared["stopping"] = True
                    try:
                        command_queue.put_nowait({"kind": "shutdown"})
                    except queue.Full:
                        shared["stopping"] = False
                        self._send(503, {"error": "Fila cheia; feche a sessão pelo Termux."})
                        return
                self._send(202, {"stopping": True})
                return

            self._send(404, {"error": "Rota não encontrada."})

    class LocalOnlyServer(ThreadingHTTPServer):
        allow_reuse_address = True
        daemon_threads = True

    return LocalOnlyServer(("127.0.0.1", port), DashboardHandler)
