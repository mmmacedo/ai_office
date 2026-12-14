"""Coletor do Ollama: GET {url}/api/ps."""
from __future__ import annotations

from typing import Any

import httpx


async def collect(cfg: dict[str, Any], client: httpx.AsyncClient) -> dict[str, Any]:
    """Retorna {"status", "detail": {"url", "port", "models": [{"name", "vram_mb"}]}, "error"}.

    TODO (Fase 1): /api/ps -> models[].name e models[].size_vram (bytes -> MB).
    Erro de conexão/timeout -> status "offline".
    """
    raise NotImplementedError
