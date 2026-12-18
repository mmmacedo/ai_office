"""Fixtures compartilhadas. Testes NUNCA dependem de GPU, Docker ou serviços reais."""
from __future__ import annotations

import socket
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
FIXTURES = Path(__file__).parent / "fixtures"


def _closed_port() -> int:
    """Porta local livre (nada escutando) -> conexão recusada imediatamente."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def sample_config(tmp_path: Path) -> dict:
    """Config mínimo com URLs em portas fechadas (tudo offline)."""
    port = _closed_port()
    base = f"http://127.0.0.1:{port}"
    return {
        "server": {"host": "127.0.0.1", "port": 8000, "poll_interval_seconds": 1.5,
                   "logs_dir": tmp_path / "logs", "http_timeout_seconds": 0.5,
                   "stop_grace_seconds": 1},
        "services": {
            "claude_code": {"enabled": True, "projects_dir": tmp_path / "no_projects",
                            "idle_timeout_seconds": 15},
            "ollama": {"enabled": True, "url": base, "unload_endpoint": "/api/generate",
                       "start_command": "ollama serve", "working_dir": None,
                       "process_match": ["__nao_existe_ollama__"], "extra_stop_processes": []},
            "llamacpp": {"enabled": True, "url": base, "start_command": None,
                         "working_dir": None, "process_match": ["__nao_existe_llama__"]},
            "comfyui": {"enabled": False, "url": base, "process_match": []},
            "docker": {"enabled": False, "monitor_all": True, "watched_containers": [],
                       "allow_control_from_ui": False},
            "gpu": {"enabled": True, "nvidia_smi_path": "__nvidia_smi_inexistente__",
                    "allow_kill_from_ui": False},
        },
    }


@pytest.fixture(autouse=True)
def _clean_globals():
    """Estado em memória do painel não passa de um teste para outro."""
    from app.notices import NOTICES
    from app.starts import STARTS

    yield
    STARTS._items.clear()
    NOTICES.load(None)
    NOTICES.listeners.clear()
