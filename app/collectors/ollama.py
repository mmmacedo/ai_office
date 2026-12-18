"""Coletor do Ollama: GET {url}/api/ps."""
from __future__ import annotations

from typing import Any

import httpx

from app.collectors._util import err_text
from app.config import service_port

MB = 1024 * 1024


async def collect(cfg: dict[str, Any], client: httpx.AsyncClient) -> dict[str, Any]:
    """Retorna {"status", "detail": {"url", "port", "models": [{"name", "vram_mb"}]}, "error"}."""
    url = (cfg.get("url") or "").rstrip("/")
    detail: dict[str, Any] = {"url": url, "port": service_port(url), "models": []}
    try:
        resp = await client.get(f"{url}/api/ps")
        resp.raise_for_status()
        data = resp.json() or {}
        detail["models"] = [
            {"name": m.get("name") or m.get("model") or "?",
             "vram_mb": int((m.get("size_vram") or 0) // MB)}
            for m in data.get("models") or []
        ]
        return {"status": "online", "detail": detail, "error": None}
    except Exception as exc:  # noqa: BLE001
        return {"status": "offline", "detail": detail, "error": err_text(exc)}

