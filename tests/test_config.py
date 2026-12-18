"""Testes de app.config."""
import json
from pathlib import Path

from app.config import PROJECT_ROOT, expand_path, load_config, service_port


def test_expand_path_none_and_empty():
    assert expand_path(None) is None
    assert expand_path("") is None


def test_expand_path_home_and_env(monkeypatch, tmp_path):
    monkeypatch.setenv("OFFICE_TEST_DIR", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    assert expand_path("$OFFICE_TEST_DIR/a") == (tmp_path / "a").resolve()
    assert expand_path("~/b") == (tmp_path / "b").resolve()


def test_expand_path_relative_goes_to_project_root():
    assert expand_path("logs") == (PROJECT_ROOT / "logs").resolve()


def test_expand_path_backslashes(tmp_path):
    p = expand_path(str(tmp_path) + "\\sub\\dir")
    assert p.parts[-2:] == ("sub", "dir")


def test_service_port():
    assert service_port("http://127.0.0.1:8188") == 8188
    assert service_port("http://localhost") == 80
    assert service_port("") is None


def test_load_config_defaults_and_expansion(tmp_path):
    cfg_file = tmp_path / "config.json"
    cfg_file.write_text(json.dumps({
        "server": {"port": 9000},
        "services": {"comfyui": {"working_dir": "~/ComfyUI", "process_match": "main.py"}},
    }), encoding="utf-8")
    cfg = load_config(cfg_file)
    assert cfg["server"]["port"] == 9000
    assert cfg["server"]["poll_interval_seconds"] == 1.5
    assert isinstance(cfg["server"]["logs_dir"], Path)
    comfy = cfg["services"]["comfyui"]
    assert comfy["enabled"] is True
    assert comfy["process_match"] == ["main.py"]
    assert comfy["working_dir"].is_absolute()
    assert cfg["services"]["ollama"]["process_match"] == []
    assert cfg["services"]["claude_code"]["projects_dir"].is_absolute()


def test_load_real_config_file():
    cfg = load_config()
    assert cfg["server"]["host"] == "127.0.0.1"
    assert set(cfg["services"]) >= {"claude_code", "ollama", "llamacpp", "comfyui", "docker", "gpu"}
