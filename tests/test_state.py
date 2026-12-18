"""Testes de app.state.map_to_agent_state."""
import pytest

from app.models import AgentState as S
from app.state import map_to_agent_state as m


@pytest.mark.parametrize("service", ["claude_code", "ollama", "llamacpp", "comfyui"])
@pytest.mark.parametrize("status", ["offline", "unavailable", "disabled"])
def test_not_online_is_offline(service, status):
    assert m(service, status, {"models": [{"name": "x"}]}) is S.OFFLINE


def test_claude_code():
    assert m("claude_code", "online", {"waiting_permission": True, "active": True}) is S.WAITING_USER
    assert m("claude_code", "online", {"active": True}) is S.WORKING
    assert m("claude_code", "online", {"active": False}) is S.IDLE


def test_ollama():
    assert m("ollama", "online", {"models": [{"name": "llama3", "vram_mb": 10}]}) is S.WORKING
    assert m("ollama", "online", {"models": []}) is S.IDLE


def test_llamacpp():
    assert m("llamacpp", "online", {"slots_busy": 1}) is S.WORKING
    assert m("llamacpp", "online", {"slots_busy": 0}) is S.IDLE
    assert m("llamacpp", "online", {"slots_busy": None}) is S.IDLE


def test_comfyui():
    assert m("comfyui", "online", {"queue_running": 1, "queue_pending": 0}) is S.WORKING
    assert m("comfyui", "online", {"queue_running": 0, "queue_pending": 2}) is S.WORKING
    assert m("comfyui", "online", {"queue_running": 0, "queue_pending": 0}) is S.IDLE


def test_garbage_never_raises():
    assert m("comfyui", "online", {"queue_running": "abc"}) is S.IDLE
    assert m("desconhecido", "online", None) is S.IDLE
    assert m("ollama", "offline", None) is S.OFFLINE
