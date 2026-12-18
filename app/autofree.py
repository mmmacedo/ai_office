"""Libera sozinho a VRAM do ComfyUI parado há `auto_free_minutes` (0 desliga)."""
from __future__ import annotations

import time
from typing import Any, Awaitable, Callable

from app import lifecycle

RETRY_SECONDS = 60.0


class AutoFree:
    def __init__(self, free: Callable[[dict[str, Any]], Awaitable[Any]] | None = None) -> None:
        self._free = free
        self._active_at: float | None = None  # última atividade vista
        self._last_prompt: Any = None
        self._done = False
        self._retry_at = 0.0

    async def observe(self, snapshot: dict[str, Any], cfg: dict[str, Any],
                      now: float | None = None) -> bool:
        """Chamado a cada coleta. True quando acabou de liberar (uma vez por período parado)."""
        now = time.monotonic() if now is None else now
        agent = (snapshot.get("agents") or {}).get("comfyui") or {}
        if agent.get("status") != "online":
            self._active_at = None
            return False
        detail = agent.get("detail") or {}
        # trabalhos mais curtos que o intervalo de coleta aparecem só como um render novo
        prompt = (detail.get("last_output") or {}).get("prompt_id")
        queued = (detail.get("queue_running") or 0) + (detail.get("queue_pending") or 0)
        if self._active_at is None or queued or prompt != self._last_prompt:
            self._active_at, self._last_prompt, self._done = now, prompt, False
            return False
        minutes = float(cfg.get("auto_free_minutes") or 0)
        if minutes <= 0 or self._done or now < self._retry_at or now - self._active_at < minutes * 60:
            return False
        result = await (self._free or lifecycle.comfyui_free)(cfg)
        self._done = bool(result["ok"])
        self._retry_at = now + RETRY_SECONDS
        return self._done
