"""Coletor do ComfyUI: GET {url}/queue e {url}/system_stats."""
from __future__ import annotations

import asyncio
from typing import Any

import httpx

from app.collectors._util import err_text
from app.config import service_port

MB = 1024 * 1024


async def collect(cfg: dict[str, Any], client: httpx.AsyncClient) -> dict[str, Any]:
    """Retorna {"status", "detail": {"url", "port", "queue_running", "queue_pending",
    "vram_used_mb", "vram_total_mb", "progress"}, "error"}."""
    url = (cfg.get("url") or "").rstrip("/")
    detail: dict[str, Any] = {"url": url, "port": service_port(url), "queue_running": 0,
                              "queue_pending": 0, "vram_used_mb": None, "vram_total_mb": None,
                              "progress": None}
    try:
        q_resp, s_resp = await asyncio.gather(
            client.get(f"{url}/queue"), client.get(f"{url}/system_stats"),
            return_exceptions=True)
        if isinstance(q_resp, Exception):
            raise q_resp
        q_resp.raise_for_status()
        queue = q_resp.json() or {}
        detail["queue_running"] = len(queue.get("queue_running") or [])
        detail["queue_pending"] = len(queue.get("queue_pending") or [])
        if not isinstance(s_resp, Exception) and s_resp.status_code == 200:
            devices = (s_resp.json() or {}).get("devices") or []
            if devices:
                total = devices[0].get("vram_total") or 0
                free = devices[0].get("vram_free") or 0
                detail["vram_total_mb"] = int(total // MB)
                detail["vram_used_mb"] = int(max(total - free, 0) // MB)
        return {"status": "online", "detail": detail, "error": None}
    except Exception as exc:  # noqa: BLE001
        return {"status": "offline", "detail": detail, "error": err_text(exc)}
