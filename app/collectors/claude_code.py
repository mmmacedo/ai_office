"""Coletor das sessões do Claude Code (somente leitura).

Fonte: `projects_dir` (padrão ~/.claude/projects -> %USERPROFILE%\\.claude\\projects).
Cada projeto é uma pasta com arquivos de sessão `.jsonl` (um evento JSON por linha).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any


def find_latest_session(projects_dir: Path) -> Path | None:
    """Retorna o .jsonl modificado mais recentemente (qualquer projeto) ou None.

    TODO (Fase 1): glob("*/*.jsonl"), max por st_mtime.
    """
    raise NotImplementedError


def read_tail_events(path: Path, max_lines: int = 50) -> list[dict[str, Any]]:
    """Lê as últimas linhas do .jsonl sem carregar o arquivo inteiro.

    TODO (Fase 1): seek a partir do fim; ignorar linhas inválidas.
    """
    raise NotImplementedError


def infer_activity(events: list[dict[str, Any]], seconds_since_write: float,
                   idle_timeout: float) -> dict[str, Any]:
    """Infere {"waiting_permission": bool, "active": bool, "current_task": str | None}.

    TODO (Fase 1) — heurística, validar com sessões reais no Windows:
    - último evento do assistant é um tool_use sem tool_result correspondente
      e o arquivo está parado há > ~3s -> waiting_permission=True;
    - escrita recente (< idle_timeout) -> active=True;
    - current_task: nome da última ferramenta + alvo (ex.: "Edit server.py").
    O formato do .jsonl não é documentado oficialmente: escrever o parser de forma
    tolerante e cobrir com fixtures em tests/fixtures/.
    """
    raise NotImplementedError


async def collect(cfg: dict[str, Any]) -> dict[str, Any]:
    """Retorna {"status", "detail": {"project", "last_activity_s", "current_task",
    "waiting_permission"}, "error"}. Sem sessões -> status "offline".

    TODO (Fase 1): rodar I/O de disco com asyncio.to_thread.
    """
    raise NotImplementedError
