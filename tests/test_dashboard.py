import http.client
import json
import queue
import threading

import pytest

from src.lr10_minecraft_bot.dashboard import create_dashboard_server, sanitize_chat_message


def test_sanitize_chat_message_accepts_plain_text():
    assert sanitize_chat_message("  Oi, mundo!  ") == "Oi, mundo!"
    assert sanitize_chat_message("Olá, bot") == "Olá, bot"


@pytest.mark.parametrize("message", ["", "   ", "/op alguém", "olá\nfoo", "x" * 201, None])
def test_sanitize_chat_message_rejects_empty_commands_and_invalid_text(message):
    with pytest.raises(ValueError):
        sanitize_chat_message(message)


@pytest.fixture
def panel():
    shared = {
        "connected": True,
        "state": {"health": 20, "food": 18, "inventory": {"oak_log": 2}},
        "state_updated_at": 123.0,
        "automation_enabled": True,
        "current_action": None,
        "pending_action": False,
        "stopping": False,
        "logs": [],
    }
    lock = threading.RLock()
    commands = queue.Queue(maxsize=16)
    server = create_dashboard_server(0, shared, lock, commands)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server, shared, commands
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def _request(server, method, path, payload=None, origin=True):
    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
    headers = {}
    body = None
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
        headers["Content-Length"] = str(len(body))
        if origin:
            headers["Origin"] = f"http://127.0.0.1:{server.server_port}"
    connection.request(method, path, body=body, headers=headers)
    response = connection.getresponse()
    result = response.read()
    status = response.status
    content_type = response.getheader("Content-Type")
    connection.close()
    return status, content_type, result


def test_dashboard_serves_page_and_status(panel):
    server, _, _ = panel
    status, content_type, body = _request(server, "GET", "/")
    assert status == 200
    assert content_type.startswith("text/html")
    assert b"LR10" in body
    page_headers = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
    page_headers.request("GET", "/")
    page_response = page_headers.getresponse()
    assert page_response.getheader("X-Frame-Options") == "DENY"
    assert "frame-ancestors 'none'" in page_response.getheader("Content-Security-Policy")
    page_response.read()
    page_headers.close()

    status, _, body = _request(server, "GET", "/api/status")
    assert status == 200
    snapshot = json.loads(body)
    assert snapshot["connected"] is True
    assert snapshot["state_updated_at"] == 123.0


def test_chat_endpoint_queues_plain_chat(panel):
    server, _, commands = panel
    status, _, body = _request(server, "POST", "/api/chat", {"text": "Oi do Termux"})
    assert status == 202
    assert json.loads(body)["queued"] is True
    assert commands.get_nowait() == {"kind": "say", "text": "Oi do Termux"}
    status, _, body = _request(server, "POST", "/api/chat", {"text": "Outra mensagem"})
    assert status == 429
    assert "Aguarde" in json.loads(body)["error"]


def test_manual_action_pauses_automation_and_rejects_unsupported_action(panel):
    server, shared, commands = panel
    status, _, body = _request(server, "POST", "/api/action", {"action": "explore"})
    assert status == 202
    assert json.loads(body)["queued"] is True
    assert shared["automation_enabled"] is False
    assert shared["pending_action"] is True
    assert commands.get_nowait() == {"kind": "action", "action": {"name": "explore"}}

    status, _, body = _request(server, "POST", "/api/action", {"action": "shell"})
    assert status == 400
    assert "não permitida" in json.loads(body)["error"]
    status, _, body = _request(server, "POST", "/api/action", {"action": []})
    assert status == 400
    assert "não permitida" in json.loads(body)["error"]


def test_cross_origin_post_is_rejected(panel):
    server, _, _ = panel
    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
    body = json.dumps({"text": "não enviar"}).encode("utf-8")
    connection.request("POST", "/api/chat", body=body, headers={
        "Content-Type": "application/json",
        "Content-Length": str(len(body)),
        "Origin": "https://example.invalid",
    })
    response = connection.getresponse()
    assert response.status == 403
    connection.close()


def test_post_without_origin_is_rejected(panel):
    server, _, commands = panel
    status, _, body = _request(server, "POST", "/api/chat", {"text": "não enviar"}, origin=False)
    assert status == 403
    assert "origem não local" in json.loads(body)["error"]
    assert commands.empty()


def test_cancel_requires_active_action_then_queues_once(panel):
    server, shared, commands = panel
    status, _, body = _request(server, "POST", "/api/cancel", {})
    assert status == 409
    assert "Não há ação ativa" in json.loads(body)["error"]
    assert commands.empty()

    shared["current_action"] = "collect_wood"
    status, _, body = _request(server, "POST", "/api/cancel", {})
    assert status == 202
    assert json.loads(body)["queued"] is True
    assert commands.get_nowait() == {"kind": "cancel"}
