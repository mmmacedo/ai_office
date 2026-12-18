"""Carregamento e normalização do `config.json`.

Regras (CLAUDE.md): nada hardcoded; caminhos expandidos com expandvars + expanduser;
aceitar `/` e `\\`. Funciona igual em Windows e POSIX.
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

log = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config.json"

SERVER_DEFAULTS: dict[str, Any] = {
    "host": "127.0.0.1",
    "port": 8765,
    "poll_interval_seconds": 1.5,
    "logs_dir": "logs",
    "http_timeout_seconds": 1.0,
    "stop_grace_seconds": 5,
    "allowed_hosts": [],
    "state_file": "estado.json",
}

SERVICE_DEFAULTS: dict[str, dict[str, Any]] = {
    "claude_code": {"enabled": True, "projects_dir": "~/.claude/projects", "idle_timeout_seconds": 15,
                    "max_sessions": 4, "notify_done_min_seconds": 120},
    "ollama": {"enabled": True, "url": "http://127.0.0.1:11434", "unload_endpoint": "/api/generate",
               "start_command": None, "working_dir": None, "process_match": [],
               "extra_stop_processes": [], "vram_needed_mb": None},
    "llamacpp": {"enabled": True, "url": "http://127.0.0.1:8080", "start_command": None,
                 "working_dir": None, "process_match": [], "extra_stop_processes": [],
                 "vram_needed_mb": None},
    "comfyui": {"enabled": True, "url": "http://127.0.0.1:8188", "free_endpoint": "/free",
                "start_command": None, "working_dir": None, "process_match": [],
                "extra_stop_processes": [], "vram_needed_mb": None, "auto_free_minutes": 0,
                "notify_done_min_seconds": 30},
    "docker": {"enabled": True, "monitor_all": True, "watched_containers": [],
               "allow_control_from_ui": False},
    "gpu": {"enabled": True, "nvidia_smi_path": "nvidia-smi", "allow_kill_from_ui": False},
}

PATH_KEYS = ("projects_dir", "working_dir")
MODE_STEPS = {"start": ("ollama", "llamacpp", "comfyui"), "stop": ("ollama", "llamacpp", "comfyui"),
              "unload": ("ollama", "comfyui")}


def load_modes(raw: dict[str, Any], services: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Modos de GPU normalizados; serviços desconhecidos ou desabilitados são ignorados."""
    modes: dict[str, dict[str, Any]] = {}
    for mode_id, mode in raw.items():
        steps: dict[str, Any] = {"label": str(mode.get("label") or mode_id)}
        for step, allowed in MODE_STEPS.items():
            wanted = mode.get(step) or []
            for name in wanted:
                if name not in allowed:
                    log.warning("modo %s: %r não vale em %r", mode_id, name, step)
            steps[step] = [n for n in wanted if n in allowed and services[n].get("enabled", True)]
        if steps["start"]:
            modes[str(mode_id)] = steps
    return modes


def expand_path(value: str | None) -> Path | None:
    """Expande `~` e `%VAR%`/`$VAR` e retorna um Path absoluto (ou None).

    Caminhos relativos são resolvidos a partir de PROJECT_ROOT.
    """
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    text = os.path.expanduser(os.path.expandvars(text))
    path = Path(text.replace("\\", os.sep) if os.sep == "/" else text)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path.resolve()


def load_config(path: Path = DEFAULT_CONFIG_PATH) -> dict[str, Any]:
    """Lê o config.json e devolve um dict normalizado (defaults + caminhos expandidos)."""
    with open(path, encoding="utf-8") as fh:
        raw = json.load(fh)

    server = {**SERVER_DEFAULTS, **(raw.get("server") or {})}
    server["logs_dir"] = expand_path(server.get("logs_dir") or "logs")
    server["state_file"] = expand_path(server.get("state_file"))
    if server["host"] != "127.0.0.1":
        log.warning("server.host=%r: recomendado 127.0.0.1 (segurança local)", server["host"])

    services: dict[str, dict[str, Any]] = {}
    raw_services = raw.get("services") or {}
    for name in set(SERVICE_DEFAULTS) | set(raw_services):
        svc = {**SERVICE_DEFAULTS.get(name, {"enabled": True}), **(raw_services.get(name) or {})}
        for key in PATH_KEYS:
            if key in svc:
                svc[key] = expand_path(svc[key])
        for key in ("process_match", "extra_stop_processes", "watched_containers"):
            if key in svc and svc[key] is None:
                svc[key] = []
            elif key in svc and isinstance(svc[key], str):
                svc[key] = [svc[key]]
        services[name] = svc

    return {"server": server, "services": services,
            "modes": load_modes(raw.get("modes") or {}, services), "config_path": Path(path)}


def service_port(url: str) -> int | None:
    """Extrai a porta de uma URL (`http://127.0.0.1:8188` -> 8188)."""
    if not url:
        return None
    try:
        parsed = urlparse(url)
        if parsed.port is not None:
            return parsed.port
        return {"http": 80, "https": 443}.get(parsed.scheme)
    except ValueError:
        return None
