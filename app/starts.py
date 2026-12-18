"""Acompanha os serviços que o painel mandou ligar: ainda subindo, ou já morreram?"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from app import service_logs

TAIL_LINES = 6
TAIL_CHARS = 800


@dataclass
class _Start:
    proc: Any  # subprocess.Popen
    log_path: Path
    offset: int  # onde começa o log desta tentativa
    failure: dict[str, Any] | None = None


def describe_exit(code: int) -> str:
    """Códigos de falha do Windows (0xC0000135...) só fazem sentido em hexadecimal."""
    return f"código 0x{code & 0xFFFFFFFF:08X}" if code < 0 or code > 0xFFFF else f"código {code}"


def is_ready(agent: dict[str, Any]) -> bool:
    """Respondendo de verdade; o llama.cpp aparece `online` já enquanto carrega o modelo."""
    health = (agent.get("detail") or {}).get("health")
    return agent.get("status") == "online" and health not in ("loading", "unknown")


class Starts:
    def __init__(self) -> None:
        self._items: dict[str, _Start] = {}

    def begin(self, name: str, proc: Any, log_path: Path, offset: int) -> None:
        self._items[name] = _Start(proc, log_path, offset)

    def clear(self, name: str) -> None:
        self._items.pop(name, None)

    def status(self, name: str, ready: bool, alive: Callable[[], bool]) -> dict[str, Any] | None:
        """None | {"state": "starting"|"failed", "detail", "log_tail"}.

        `alive` procura o processo do serviço: um lançador pode terminar e deixar o serviço de pé.
        """
        item = self._items.get(name)
        if item is None:
            return None
        if ready:
            self.clear(name)
            return None
        if item.failure is None:
            code = item.proc.poll()
            if code is None or alive():
                return {"state": "starting", "detail": None, "log_tail": None}
            try:
                text = service_logs.tail(item.log_path, TAIL_LINES, item.offset)[-TAIL_CHARS:]
            except OSError:
                text = ""
            item.failure = {"state": "failed", "log_tail": text or None,
                            "detail": f"o processo terminou antes de responder ({describe_exit(code)})"}
        return item.failure

    async def annotate(self, agents: dict[str, Any], services: dict[str, Any]) -> None:
        """Preenche `start` em cada agente do snapshot."""
        from app.lifecycle import service_processes  # tardio: lifecycle usa este módulo

        for name, agent in agents.items():
            cfg = services.get(name) or {}
            agent["start"] = None
            if name in self._items:
                agent["start"] = await asyncio.to_thread(
                    self.status, name, is_ready(agent), lambda cfg=cfg: bool(service_processes(cfg)))


STARTS = Starts()
