"""Coletor do llama.cpp (llama-server): GET {url}/health e {url}/slots."""
from __future__ import annotations

import asyncio
from typing import Any

import httpx

from app.collectors._util import err_text
from app.config import service_port


async def collect(cfg: dict[str, Any], client: httpx.AsyncClient) -> dict[str, Any]:
    """Retorna {"status", "detail": {"url", "port", "health", "slots_busy", "model"}, "error"}."""
    url = (cfg.get("url") or "").rstrip("/")
    detail: dict[str, Any] = {"url": url, "port": service_port(url), "health": None,
                              "slots_busy": None, "model": None}
    try:
        resp = await client.get(f"{url}/health")
        if resp.status_code == 200:
            detail["health"] = "ok"
        elif resp.status_code == 503:
            detail["health"] = "loading"
        else:
            # outra aplicação na porta: não é um llama-server
            raise RuntimeError(f"/health respondeu HTTP {resp.status_code}")
        try:
            slots_resp = await client.get(f"{url}/slots")
            if slots_resp.status_code == 200:
                slots = slots_resp.json()
                if isinstance(slots, list):
                    detail["slots_busy"] = sum(1 for s in slots if _slot_busy(s))
                    for s in slots:
                        model = s.get("model") if isinstance(s, dict) else None
                        if model:
                            detail["model"] = model
                            break
        except Exception:  # noqa: BLE001 - /slots opcional
            pass
        return {"status": "online", "detail": detail, "error": None}
    except Exception as exc:  # noqa: BLE001
        error = err_text(exc)
    # Fallback: processo existe mas HTTP não respondeu
    try:
        from app.lifecycle import find_processes

        procs = await asyncio.to_thread(find_processes, cfg.get("process_match") or [],
                                        cfg.get("working_dir"))
        if procs:
            detail["health"] = "unknown"
            return {"status": "online", "detail": detail, "error": error}
    except Exception:  # noqa: BLE001
        pass
    return {"status": "offline", "detail": detail, "error": error}


def _slot_busy(slot: Any) -> bool:
    if not isinstance(slot, dict):
        return False
    if "is_processing" in slot:
        return bool(slot["is_processing"])
    state = slot.get("state")
    return isinstance(state, int) and state != 0
