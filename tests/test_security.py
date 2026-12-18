"""Pedidos de outros sites não podem controlar o painel."""
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import server
from app import lifecycle
from app.security import rejection_reason

BASE = "http://127.0.0.1:8765"
WS = "ws://127.0.0.1:8765/ws"
EVIL = [
    {"origin": "https://evil.example"},
    {"origin": "null"},
    {"origin": "http://127.0.0.1:3000"},  # outro app local também é outra origem
    {"host": "evil.example:8765"},  # DNS rebinding
    {"host": "evil.example:8765", "origin": "http://evil.example:8765"},
]


@pytest.fixture
def started(sample_config, monkeypatch):
    calls = []

    async def fake(name, cfg, logs_dir):
        calls.append(name)
        return {"ok": True, "result": "started", "detail": ""}

    monkeypatch.setattr(server.app.state, "config", sample_config, raising=False)
    monkeypatch.setattr(lifecycle, "start_service", fake)
    server.broadcaster.latest = {"type": "snapshot"}
    return calls


@pytest.mark.parametrize("headers", EVIL + [{"sec-fetch-site": "cross-site"}, {"sec-fetch-site": "same-site"}])
def test_foreign_post_never_reaches_lifecycle(started, headers):
    r = TestClient(server.app, base_url=BASE).post("/api/control/ollama/start", headers=headers)
    assert r.status_code == 403
    assert r.json()["ok"] is False and r.json()["result"] == "forbidden"
    assert started == []


@pytest.mark.parametrize("headers", [{}, {"origin": BASE, "sec-fetch-site": "same-origin"}])
def test_own_page_and_scripts_allowed(started, headers):
    r = TestClient(server.app, base_url=BASE).post("/api/control/ollama/start", headers=headers)
    assert r.json()["result"] == "started" and started == ["ollama"]


@pytest.mark.parametrize("headers", EVIL)
def test_foreign_websocket_rejected(started, headers):
    with pytest.raises(WebSocketDisconnect):
        with TestClient(server.app, base_url=BASE).websocket_connect(WS, headers=headers) as ws:
            ws.receive_json()


def test_own_websocket_allowed(started):
    with TestClient(server.app, base_url=BASE).websocket_connect(WS, headers={"origin": BASE}) as ws:
        assert ws.receive_json() == {"type": "snapshot"}


def test_page_cannot_be_framed(started):
    r = TestClient(server.app, base_url=BASE).get("/")
    assert r.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]


def test_host_variants():
    assert rejection_reason("GET", {"host": "localhost:8765"}) is None
    assert rejection_reason("GET", {"host": "[::1]:8765"}) is None
    assert rejection_reason("GET", {}) is not None
    assert rejection_reason("GET", {"host": "meu-pc:8765"}) is not None
    assert rejection_reason("GET", {"host": "meu-pc:8765"}, ["Meu-PC"]) is None
