"""Coletores assíncronos de telemetria (Fase 1).

Contrato de todos os coletores:
- assíncronos, com timeout curto (server.http_timeout_seconds);
- NUNCA lançam exceção: capturam tudo e retornam status "offline"/"unavailable" com `error`;
- recebem o dict de config do serviço já normalizado por app.config.load_config.

`collect_all(config)` roda todos em paralelo (asyncio.gather) e monta o Snapshot.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

import httpx

from app.collectors import claude_code, comfyui, docker_svc, gpu, llamacpp, ollama, system
from app.collectors._util import err_text
from app.models import AgentSnapshot, AgentState, Snapshot
from app.notices import NOTICES
from app.starts import STARTS
from app.state import map_to_agent_state

AGENT_SERVICES = ("claude_code", "ollama", "llamacpp", "comfyui")


def _disabled(service: str) -> AgentSnapshot:
    return {"service": service, "status": "disabled", "agent_state": AgentState.OFFLINE.value,
            "detail": {}, "error": None, "start": None}


def _agent(service: str, raw: Any) -> AgentSnapshot:
    if isinstance(raw, BaseException):
        return {"service": service, "status": "offline", "agent_state": AgentState.OFFLINE.value,
                "detail": {}, "error": err_text(raw), "start": None}
    status = raw.get("status", "offline")
    detail = raw.get("detail") or {}
    return {"service": service, "status": status,
            "agent_state": map_to_agent_state(service, status, detail).value,
            "detail": detail, "error": raw.get("error"), "start": None}


async def collect_all(config: dict[str, Any], client: httpx.AsyncClient | None = None) -> Snapshot:
    """Executa todos os coletores habilitados e monta o Snapshot (ver app/models.py)."""
    services = config.get("services", {})
    own_client = client is None
    if own_client:
        timeout = float(config.get("server", {}).get("http_timeout_seconds", 1.0))
        client = httpx.AsyncClient(timeout=timeout)
    try:
        async def _none() -> None:
            return None

        def svc(name: str) -> dict[str, Any]:
            return services.get(name) or {}

        def enabled(name: str) -> bool:
            return bool(svc(name).get("enabled", True))

        coros = {
            "gpu": gpu.collect(svc("gpu")),
            "ram": system.collect(),
            "docker": docker_svc.collect(svc("docker")),
            "claude_code": claude_code.collect(svc("claude_code")) if enabled("claude_code") else _none(),
            "ollama": ollama.collect(svc("ollama"), client) if enabled("ollama") else _none(),
            "llamacpp": llamacpp.collect(svc("llamacpp"), client) if enabled("llamacpp") else _none(),
            "comfyui": comfyui.collect(svc("comfyui"), client) if enabled("comfyui") else _none(),
        }
        results = dict(zip(coros, await asyncio.gather(*coros.values(), return_exceptions=True)))
    finally:
        if own_client:
            await client.aclose()

    gpu_snap = results["gpu"]
    if isinstance(gpu_snap, BaseException):
        gpu_snap = {"status": "error", "gpus": [], "processes": []}
    ram = results["ram"]
    if isinstance(ram, BaseException):
        ram = {"total_mb": 0, "used_mb": 0, "percent": 0.0}
    docker_snap = results["docker"]
    if isinstance(docker_snap, BaseException):
        docker_snap = {"status": "offline",
                       "allow_control": bool(svc("docker").get("allow_control_from_ui", False)),
                       "containers": []}

    from app.control import modes_status  # tardio: control importa os coletores

    agents: dict[str, AgentSnapshot] = {}
    for name in AGENT_SERVICES:
        agents[name] = _agent(name, results[name]) if enabled(name) else _disabled(name)
    await STARTS.annotate(agents, services)

    return {
        "type": "snapshot",
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "hardware": {"gpu": gpu_snap, "ram": ram},
        "agents": agents,
        "docker": docker_snap,
        "modes": modes_status(config, agents),
        "notifications": {"muted": NOTICES.muted},
    }
