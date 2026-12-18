"""Contrato de dados compartilhado entre back-end e front-end.

Este módulo é a FONTE DA VERDADE do JSON enviado em `WebSocket /ws` e em
`GET /api/status`. Qualquer mudança aqui deve ser refletida em `static/app.js`
e no exemplo de `ARCHITECTURE.md` (seção "Contrato do Snapshot").

Exemplo de snapshot:

    {
      "type": "snapshot",
      "timestamp": "2026-12-11T22:30:00Z",
      "hardware": {
        "gpu": {
          "status": "ok",
          "gpus": [{"index": 0, "name": "NVIDIA GeForce RTX 4090",
                    "vram_total_mb": 24564, "vram_used_mb": 9120,
                    "utilization_pct": 37, "temperature_c": 52}],
          "processes": [{"pid": 4321, "name": "ollama.exe", "vram_mb": 6100,
                         "system": false}]
        },
        "ram": {"total_mb": 65384, "used_mb": 21002, "percent": 32.1}
      },
      "agents": {
        "claude_code": {"service": "claude_code", "status": "online",
                        "agent_state": "WAITING_USER",
                        "detail": {"project": "office_ai", "last_activity_s": 3,
                                   "current_task": "Edit server.py",
                                   "waiting_permission": true, "active": true,
                                   "sessions_total": 1,
                                   "sessions": [{"id": "0b1c", "project": "office_ai",
                                                 "agent_state": "WAITING_USER",
                                                 "last_activity_s": 3,
                                                 "current_task": "Edit server.py",
                                                 "waiting_permission": true, "active": true,
                                                 "turn": "running",
                                                 "prompt_at": "2026-12-11T22:28:10.120Z"}]},
                        "error": null, "start": null},
        "ollama": {"service": "ollama", "status": "online", "agent_state": "WORKING",
                   "detail": {"url": "http://127.0.0.1:11434", "port": 11434,
                              "models": [{"name": "llama3.1:8b", "vram_mb": 6100}]},
                   "error": null, "start": null},
        "llamacpp": {"service": "llamacpp", "status": "offline", "agent_state": "OFFLINE",
                     "detail": {"url": "http://127.0.0.1:8080", "port": 8080},
                     "error": "connection refused",
                     "start": {"state": "failed",
                               "detail": "o processo terminou antes de responder (código 1)",
                               "log_tail": "error: failed to load model"}},
        "comfyui": {"service": "comfyui", "status": "online", "agent_state": "IDLE",
                    "detail": {"url": "http://127.0.0.1:8188", "port": 8188,
                               "queue_running": 0, "queue_pending": 0,
                               "vram_used_mb": 512, "vram_total_mb": 24564,
                               "progress": null, "progress_steps": null,
                               "last_output": {"filename": "ComfyUI_00042_.png",
                                               "subfolder": "", "type": "output",
                                               "kind": "image", "prompt_id": "a1b2",
                                               "url": "http://127.0.0.1:8188/view?filename=ComfyUI_00042_.png&subfolder=&type=output"}},
                    "error": null, "start": null}
      },
      "docker": {
        "status": "online",
        "allow_control": true,
        "containers": [{"name": "open-webui", "image": "ghcr.io/open-webui/open-webui:main",
                        "state": "running", "status": "Up 2 hours",
                        "ports": ["3000->8080/tcp"], "project": "chat"}]
      },
      "modes": [{"id": "imagem", "label": "Modo imagem",
                 "start": ["comfyui"], "active": false}],
      "notifications": {"muted": false}
    }
"""
from __future__ import annotations

from enum import Enum
from typing import Any, Literal, TypedDict


class AgentState(str, Enum):
    """Estado visual do personagem (ver ARCHITECTURE.md §1)."""

    WORKING = "WORKING"            # na estação da sala, trabalhando (VRAM ocupada / fila ativa)
    WAITING_USER = "WAITING_USER"  # em pé com "!" pulsante (Claude Code aguardando permissão)
    IDLE = "IDLE"                  # na Copa: serviço de pé, VRAM livre/descarregada
    OFFLINE = "OFFLINE"            # sala apagada, personagem ausente


ServiceStatus = Literal["online", "offline", "unavailable", "disabled"]
"""online = respondendo; offline = não responde; unavailable = ferramenta ausente
(ex.: nvidia-smi não encontrado); disabled = `enabled: false` no config."""

ServiceName = Literal["claude_code", "ollama", "llamacpp", "comfyui"]
ControlResult = Literal[
    "started", "already_running", "stopped", "not_running",
    "unloaded", "freed", "restarted", "killed", "forbidden", "error",
    "applied",    # modo de GPU aplicado
    "busy",       # recusado: serviço no meio de um trabalho (?force=true confirma)
    "low_vram",   # recusado: VRAM livre insuficiente (?force=true confirma)
]


class GpuInfo(TypedDict):
    index: int
    name: str
    vram_total_mb: int
    vram_used_mb: int
    utilization_pct: int | None
    temperature_c: int | None


class GpuProcess(TypedDict):
    pid: int
    name: str
    vram_mb: int | None
    system: bool  # parte do Windows: não pode ser encerrado pelo painel


class GpuSnapshot(TypedDict):
    status: Literal["ok", "unavailable", "error"]
    gpus: list[GpuInfo]
    processes: list[GpuProcess]


class RamSnapshot(TypedDict):
    total_mb: int
    used_mb: int
    percent: float


class HardwareSnapshot(TypedDict):
    gpu: GpuSnapshot
    ram: RamSnapshot


class StartInfo(TypedDict):
    """Serviço que o painel mandou ligar e ainda não respondeu."""

    state: Literal["starting", "failed"]
    detail: str | None
    log_tail: str | None  # últimas linhas do log desta tentativa


class NotificationsInfo(TypedDict):
    muted: bool  # modo silencioso


class AgentSnapshot(TypedDict):
    service: ServiceName
    status: ServiceStatus
    agent_state: str  # valor de AgentState
    detail: dict[str, Any]
    error: str | None
    start: StartInfo | None


class ContainerInfo(TypedDict):
    name: str
    image: str
    state: str  # "running" | "exited" | "paused" | "restarting" | "created" | "dead"
    status: str  # texto humano, ex.: "Up 2 hours"
    ports: list[str]
    project: str | None  # projeto do Docker Compose


class DockerSnapshot(TypedDict):
    status: ServiceStatus
    allow_control: bool
    containers: list[ContainerInfo]


class ModeInfo(TypedDict):
    id: str
    label: str
    start: list[str]
    active: bool


class Snapshot(TypedDict):
    type: Literal["snapshot"]
    timestamp: str  # ISO-8601 UTC
    hardware: HardwareSnapshot
    agents: dict[str, AgentSnapshot]
    docker: DockerSnapshot
    modes: list[ModeInfo]
    notifications: NotificationsInfo


class ControlResponse(TypedDict):
    """Resposta padrão de todas as rotas POST /api/control/... e /api/gpu/kill."""

    ok: bool
    result: ControlResult
    detail: str
