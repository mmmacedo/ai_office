"""Testes da bandeja e do início com o Windows (sem ícone, atalho ou servidor reais)."""
import socket
import subprocess
from types import SimpleNamespace

import pytest

from app import autostart, tray


@pytest.fixture
def startup(tmp_path, monkeypatch):
    monkeypatch.setattr(autostart, "startup_dir", lambda: tmp_path)
    return tmp_path


def test_autostart_cycle(startup, monkeypatch):
    seen = {}

    def fake_run(args, env, **kwargs):
        seen.update(env)
        (startup / autostart.SHORTCUT_NAME).write_bytes(b"lnk")
        return SimpleNamespace(returncode=0, stderr=b"")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert autostart.is_enabled() is False
    autostart.enable()
    assert autostart.is_enabled() is True
    assert seen["OFFICE_ARGS"] == f'"{autostart.TRAY_SCRIPT}" --no-browser'
    assert autostart.TRAY_SCRIPT.is_file()
    autostart.disable()
    autostart.disable()  # idempotente
    assert autostart.is_enabled() is False


def test_autostart_reports_failure(startup, monkeypatch):
    monkeypatch.setattr(subprocess, "run",
                        lambda *a, **k: SimpleNamespace(returncode=1, stderr=b"negado"))
    with pytest.raises(OSError, match="negado"):
        autostart.enable()


def test_tooltip():
    snap = {"hardware": {"gpu": {"gpus": [{"vram_used_mb": 2048, "vram_total_mb": 16384}]}},
            "agents": {"claude_code": {"status": "online"}, "ollama": {"status": "offline"},
                       "comfyui": {"status": "online"}}}
    assert tray.tooltip(None) == tray.TITLE
    assert tray.tooltip(snap) == f"{tray.TITLE}\nVRAM 2.0 / 16.0 GB\nligados: comfyui"
    assert "ligados: nenhum" in tray.tooltip({"hardware": {"gpu": {"gpus": []}}, "agents": {}})


def test_port_in_use_is_reported_not_raised():
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        cfg = {"host": "127.0.0.1", "port": busy.getsockname()[1]}
        assert tray.panel_responds(tray.panel_url(cfg), timeout=0.2) is False
        assert tray.PanelServer(cfg).start(timeout=10) is False


def test_second_copy_only_opens_browser(sample_config, monkeypatch):
    opened = []
    monkeypatch.setattr(tray, "load_config", lambda: sample_config)
    monkeypatch.setattr(tray, "setup_logging", lambda d: d)
    monkeypatch.setattr(tray, "panel_responds", lambda url: True)
    monkeypatch.setattr(tray.webbrowser, "open", opened.append)
    monkeypatch.setattr(tray, "run_icon", lambda *a: pytest.fail("não deveria criar ícone"))
    assert tray.main([]) == 0
    assert opened == ["http://127.0.0.1:8000/"]
    assert tray.main(["--no-browser"]) == 0
    assert len(opened) == 1


def test_icon_is_square():
    assert tray.load_icon().size == (64, 64)
