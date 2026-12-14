"""Coletor do ComfyUI: GET {url}/queue e {url}/system_stats."""
from __future__ import annotations

from typing import Any

import httpx


async def collect(cfg: dict[str, Any], client: httpx.AsyncClient) -> dict[str, Any]:
    """Retorna {"status", "detail": {"url", "port", "queue_running", "queue_pending",
    "vram_used_mb", "vram_total_mb", "progress"}, "error"}.

    TODO (Fase 1):
    - /queue -> len(queue_running), len(queue_pending).
    - /system_stats -> devices[0].vram_total / vram_free (bytes -> MB).
    - progress: None por ora (Fase 3 pode usar o WS do próprio ComfyUI para progresso).
    """
    raise NotImplementedError
