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
    """Retorna o AgentState para um serviço. Nunca lança exceção."""
    if status != "online":
        return AgentState.OFFLINE
    try:
        detail = detail or {}
        if service == "claude_code":
            if detail.get("waiting_permission"):
                return AgentState.WAITING_USER
            return AgentState.WORKING if detail.get("active") else AgentState.IDLE
        if service == "ollama":
            return AgentState.WORKING if detail.get("models") else AgentState.IDLE
        if service == "llamacpp":
            busy = detail.get("slots_busy")
            return AgentState.WORKING if isinstance(busy, int) and busy > 0 else AgentState.IDLE
        if service == "comfyui":
            running = int(detail.get("queue_running") or 0)
            pending = int(detail.get("queue_pending") or 0)
            return AgentState.WORKING if running + pending > 0 else AgentState.IDLE
    except Exception:  # noqa: BLE001 - dado inesperado nunca derruba o painel
        pass
    return AgentState.IDLE
