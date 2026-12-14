"""Coletores assíncronos de telemetria (Fase 1).

Contrato de todos os coletores:
- assíncronos, com timeout curto (server.http_timeout_seconds);
- NUNCA lançam exceção: capturam tudo e retornam status "offline"/"unavailable" com `error`;
- recebem o dict de config do serviço já normalizado por app.config.load_config.

`collect_all(config)` roda todos em paralelo (asyncio.gather) e monta o Snapshot.
"""
from __future__ import annotations

from typing import Any

from app.models import Snapshot


async def collect_all(config: dict[str, Any]) -> Snapshot:
    """Executa todos os coletores habilitados e monta o Snapshot (ver app/models.py).

    TODO (Fase 1):
    - asyncio.gather(gpu.collect, system.collect, ollama.collect, llamacpp.collect,
      comfyui.collect, claude_code.collect, docker_svc.collect, return_exceptions=True).
    - Serviço com enabled=false -> status "disabled", agent_state OFFLINE.
    - Preencher agent_state com app.state.map_to_agent_state.
    - timestamp em UTC ISO-8601.
    """
    raise NotImplementedError
