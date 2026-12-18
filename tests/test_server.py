"""Testes das rotas HTTP (sem serviços reais; lifecycle mockado)."""
import pytest
from fastapi.testclient import TestClient

import server
from app import lifecycle

BASE = "http://127.0.0.1:8765"


@pytest.fixture
def client(sample_config, monkeypatch):
    sample_config["services"]["docker"]["allow_control_from_ui"] = False
    monkeypatch.setattr(server.app.state, "config", sample_config, raising=False)
    server.broadcaster.latest = None
    return TestClient(server.app, base_url=BASE)  # sem `with`: não inicia o polling loop


def test_index(client):
    assert client.get("/").status_code == 200


def test_status_snapshot(client):
    snap = client.get("/api/status").json()
    assert snap["type"] == "snapshot"
    assert snap["agents"]["ollama"]["agent_state"] == "OFFLINE"


def test_unknown_service_404(client):
    r = client.post("/api/control/naoexiste/start")
    assert r.status_code == 404
    assert r.json()["ok"] is False


def test_start_calls_lifecycle(client, monkeypatch):
    async def fake(name, cfg, logs_dir):
        assert cfg["http_timeout_seconds"] == 0.5
        return {"ok": True, "result": "already_running", "detail": name}

    monkeypatch.setattr(lifecycle, "start_service", fake)
    assert client.post("/api/control/ollama/start").json()["result"] == "already_running"


def test_disabled_service_rejected(client):
    r = client.post("/api/control/comfyui/start")
    assert r.status_code == 409 and r.json()["result"] == "error"


def test_ollama_unload_route_not_captured_by_generic(client, monkeypatch):
    async def fake(cfg):
        return {"ok": True, "result": "unloaded", "detail": ""}

    monkeypatch.setattr(lifecycle, "ollama_unload", fake)
    assert client.post("/api/control/ollama/unload").json()["result"] == "unloaded"


def test_docker_control_forbidden(client, sample_config):
    sample_config["services"]["docker"]["enabled"] = True
    r = client.post("/api/control/docker/abc/start")
    assert r.status_code == 403
    assert r.json() == {"ok": False, "result": "forbidden",
                        "detail": "controle do Docker desabilitado no config"}


def test_gpu_kill_forbidden_by_config(client):
    r = client.post("/api/gpu/kill/123")
    assert r.status_code == 403 and r.json()["result"] == "forbidden"


def test_gpu_kill_pid_not_listed(client, sample_config, monkeypatch):
    sample_config["services"]["gpu"]["allow_kill_from_ui"] = True

    async def fake_collect(cfg):
        return {"status": "ok", "gpus": [], "processes": [{"pid": 1, "name": "x", "vram_mb": 1}]}

    monkeypatch.setattr(server.gpu, "collect", fake_collect)
    r = client.post("/api/gpu/kill/999")
    assert r.status_code == 403 and r.json()["result"] == "forbidden"


def test_gpu_processes(client):
    data = client.get("/api/gpu/processes").json()
    assert data["status"] == "unavailable" and data["processes"] == []


def test_websocket_receives_snapshot(client):
    server.broadcaster.latest = {"type": "snapshot", "x": 1}
    with client.websocket_connect("ws://127.0.0.1:8765/ws") as ws:
        assert ws.receive_json() == {"type": "snapshot", "x": 1}


# ---------- /api/comfyui/last-output ----------

def _fake_comfy(monkeypatch, response):
    real = server.httpx.AsyncClient
    seen = []

    def handler(req):
        seen.append(str(req.url))
        return response

    monkeypatch.setattr(server.httpx, "AsyncClient",
                        lambda **k: real(transport=server.httpx.MockTransport(handler)))
    url = "http://127.0.0.1:8188/view?filename=r.png"
    server.broadcaster.latest = {"agents": {"comfyui": {"detail": {"last_output": {
        "kind": "image", "filename": "r.png", "url": url}}}}}
    return seen, url


def test_last_output_proxied(client, monkeypatch):
    seen, url = _fake_comfy(monkeypatch, server.httpx.Response(
        200, content=b"png", headers={"content-type": "image/png"}))
    r = client.get("/api/comfyui/last-output")
    assert (r.status_code, r.content, r.headers["content-type"]) == (200, b"png", "image/png")
    assert seen == [url]


def test_last_output_never_serves_html(client, monkeypatch):
    _fake_comfy(monkeypatch, server.httpx.Response(200, html="<script>1</script>"))
    assert client.get("/api/comfyui/last-output").status_code == 502


def test_last_output_missing(client):
    assert client.get("/api/comfyui/last-output").status_code == 404


def test_refusal_is_409_and_force_is_forwarded(client, monkeypatch):
    seen = []

    async def stop(config, name, force=False):
        seen.append((name, force))
        return {"ok": force, "result": "stopped" if force else "busy", "detail": "x"}

    monkeypatch.setattr(server.control, "stop", stop)
    r = client.post("/api/control/llamacpp/stop")
    assert r.status_code == 409 and r.json()["result"] == "busy"
    assert client.post("/api/control/llamacpp/stop?force=true").json()["result"] == "stopped"
    assert seen == [("llamacpp", False), ("llamacpp", True)]


def test_mode_route(client, sample_config, monkeypatch):
    sample_config["modes"] = {"imagem": {}}

    async def apply(config, mode_id, force=False):
        return {"ok": True, "result": "applied", "detail": mode_id}

    monkeypatch.setattr(server.control, "apply_mode", apply)
    assert client.post("/api/control/mode/imagem").json()["result"] == "applied"
    assert client.post("/api/control/mode/outro").status_code == 404


def test_docker_project_forbidden(client):
    r = client.post("/api/control/docker-project/gaia/stop")
    assert r.status_code in (403, 409) and r.json()["ok"] is False


def test_history_and_claude_event(client):
    assert set(client.get("/api/history").json()) == {"window_s", "interval_s", "samples", "events"}
    assert client.post("/api/claude/event", json={"session_id": "x"}).json() == {"ok": False}
    r = client.post("/api/claude/event", json={}, headers={"Origin": "http://mau.example"})
    assert r.status_code == 403
