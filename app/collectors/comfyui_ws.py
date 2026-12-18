"""Progresso do ComfyUI via o WebSocket dele ({url}/ws).

Limitação do ComfyUI: mensagens `progress`/`progress_state`/`executing` vão só para o
cliente que enviou o prompt (`client_id`). Um monitor passivo só as recebe quando o
prompt foi enviado sem `client_id` (scripts de API). Fora disso, `progress()` retorna
None e o front mostra uma barra indeterminada enquanto a fila roda.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from typing import Any

log = logging.getLogger(__name__)

STALE_AFTER_SECONDS = 30.0
RECONNECT_MIN_SECONDS = 2.0
RECONNECT_MAX_SECONDS = 15.0
DONE_EVENTS = ("execution_success", "execution_error", "execution_interrupted")


class ProgressWatcher:
    """Mantém o último progresso conhecido de um ComfyUI."""

    def __init__(self) -> None:
        self.state: dict[str, Any] | None = None
        self.connected = False
        self._task: asyncio.Task | None = None
        self.client_id = f"office-monitor-{uuid.uuid4().hex[:8]}"

    # ---------- estado ----------

    def handle(self, msg: dict[str, Any], now: float | None = None) -> None:
        """Atualiza o estado a partir de uma mensagem JSON do ComfyUI."""
        now = time.time() if now is None else now
        mtype = msg.get("type")
        data = msg.get("data") if isinstance(msg.get("data"), dict) else {}
        if mtype == "progress":
            self._set(data.get("value"), data.get("max"), data.get("node"), data.get("prompt_id"), now)
        elif mtype == "progress_state":
            nodes = data.get("nodes") if isinstance(data.get("nodes"), dict) else {}
            running = [(nid, n) for nid, n in nodes.items()
                       if isinstance(n, dict) and n.get("state") == "running"]
            if running:
                nid, node = running[-1]
                self._set(node.get("value"), node.get("max"), nid, data.get("prompt_id"), now)
        elif mtype == "executing" and data.get("node") is None:
            self.state = None
        elif mtype in DONE_EVENTS:
            self.state = None
        elif mtype == "status":
            exec_info = (data.get("status") or {}).get("exec_info") or {}
            if exec_info.get("queue_remaining") == 0:
                self.state = None

    def _set(self, value: Any, maximum: Any, node: Any, prompt_id: Any, now: float) -> None:
        try:
            value, maximum = float(value), float(maximum)
        except (TypeError, ValueError):
            return
        if maximum <= 0:
            return
        self.state = {"value": int(value), "max": int(maximum),
                      "fraction": max(0.0, min(1.0, value / maximum)),
                      "node": None if node is None else str(node),
                      "prompt_id": prompt_id, "updated": now}

    def progress(self, now: float | None = None) -> dict[str, Any] | None:
        """Último progresso, ou None se não há ou ficou velho (> STALE_AFTER_SECONDS)."""
        if self.state is None:
            return None
        now = time.time() if now is None else now
        if now - self.state["updated"] > STALE_AFTER_SECONDS:
            return None
        return self.state

    # ---------- conexão ----------

    @staticmethod
    def ws_url(http_url: str, client_id: str) -> str:
        base = http_url.rstrip("/")
        if base.startswith("https://"):
            base = "wss://" + base[len("https://"):]
        elif base.startswith("http://"):
            base = "ws://" + base[len("http://"):]
        return f"{base}/ws?clientId={client_id}"

    async def run(self, http_url: str) -> None:
        """Loop de conexão com reconexão (backoff). Nunca lança, exceto cancelamento."""
        from websockets.asyncio.client import connect

        delay = RECONNECT_MIN_SECONDS
        url = self.ws_url(http_url, self.client_id)
        while True:
            try:
                async with connect(url, open_timeout=2, max_size=2 ** 25, ping_interval=20) as ws:
                    self.connected = True
                    delay = RECONNECT_MIN_SECONDS
                    async for message in ws:
                        if isinstance(message, (bytes, bytearray)):
                            continue  # pré-visualizações binárias
                        try:
                            obj = json.loads(message)
                        except ValueError:
                            continue
                        if isinstance(obj, dict):
                            self.handle(obj)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - ComfyUI fora: tenta de novo
                log.debug("ComfyUI WS indisponível: %s", exc)
            self.connected = False
            self.state = None
            await asyncio.sleep(delay)
            delay = min(delay * 2, RECONNECT_MAX_SECONDS)

    def start(self, cfg: dict[str, Any]) -> None:
        if self._task is None and cfg.get("enabled", True) and cfg.get("url"):
            self._task = asyncio.create_task(self.run(cfg["url"]))

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None


WATCHER = ProgressWatcher()
