"""Coletor do llama.cpp (llama-server): GET {url}/health e {url}/slots."""
from __future__ import annotations

from typing import Any

import httpx


async def collect(cfg: dict[str, Any], client: httpx.AsyncClient) -> dict[str, Any]:
    """Retorna {"status", "detail": {"url", "port", "health", "slots_busy", "model"}, "error"}.

    TODO (Fase 1):
    - /health 200 -> online; 503 "loading model" -> online com detail.health="loading".
    - /slots pode estar desabilitado (404/501): tratar como slots_busy=None.
    - Fallback: se HTTP falhar mas houver processo `process_match` (app.lifecycle.find_processes),
      status "online" com detail.health="unknown".
    """
    raise NotImplementedError
