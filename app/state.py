"""Tradução do status bruto de cada serviço para o estado visual (AgentState).

Regras (ARCHITECTURE.md §1):
- status != "online"                         -> OFFLINE
- claude_code aguardando permissão          -> WAITING_USER
- claude_code com atividade < idle_timeout  -> WORKING, senão IDLE
- ollama: algum modelo em /api/ps            -> WORKING, senão IDLE
- llamacpp: slot processando                 -> WORKING; online sem uso -> IDLE
  (obs.: llama-server com modelo carregado ocupa VRAM; se online, mostrar WORKING
   quando houver slot ativo, IDLE caso contrário)
- comfyui: fila running/pending > 0          -> WORKING, senão IDLE
"""
from __future__ import annotations

from typing import Any

from app.models import AgentState


def map_to_agent_state(service: str, status: str, detail: dict[str, Any]) -> AgentState:
    """Retorna o AgentState para um serviço.

    TODO (Fase 1): implementar as regras do docstring do módulo. Nunca lançar exceção:
    em caso de dado inesperado, retornar IDLE se online, OFFLINE caso contrário.
    """
    raise NotImplementedError
