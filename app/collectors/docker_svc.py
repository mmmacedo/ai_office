"""Coletor do Docker (Docker Desktop no Windows via named pipe).

Nome `docker_svc` evita conflito com o pacote `docker` (SDK).
"""
from __future__ import annotations

from typing import Any

from app.models import DockerSnapshot


async def collect(cfg: dict[str, Any]) -> DockerSnapshot:
    """Lista containers (todos se monitor_all, senão watched_containers).

    TODO (Fase 1):
    - docker.from_env() (bloqueante -> asyncio.to_thread); containers.list(all=True).
    - Fallback CLI: `docker ps -a --format "{{json .}}"` (uma linha JSON por container).
    - Docker Desktop fechado / SDK ausente -> status "offline", containers [].
    - ports formatados como "3000->8080/tcp".
    """
    raise NotImplementedError


async def control(cfg: dict[str, Any], container_name: str, action: str) -> dict[str, Any]:
    """start/stop/restart de um container (Fase 2). Respeitar allow_control_from_ui."""
    raise NotImplementedError


async def logs(cfg: dict[str, Any], container_name: str, tail: int = 200) -> str:
    """Últimas `tail` linhas de log do container (Fase 2)."""
    raise NotImplementedError
