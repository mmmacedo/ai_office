"""Carregamento e normalização do `config.json`.

Regras (CLAUDE.md): nada hardcoded; caminhos expandidos com expandvars + expanduser;
aceitar `/` e `\\`. Funciona igual em Windows e POSIX.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config.json"


def expand_path(value: str | None) -> Path | None:
    """Expande `~` e `%VAR%`/`$VAR` e retorna um Path absoluto (ou None).

    TODO (Fase 1): implementar com os.path.expandvars + os.path.expanduser + Path.resolve().
    Caminhos relativos são resolvidos a partir de PROJECT_ROOT.
    """
    raise NotImplementedError


def load_config(path: Path = DEFAULT_CONFIG_PATH) -> dict[str, Any]:
    """Lê o config.json e devolve um dict normalizado.

    TODO (Fase 1):
    - json.load com encoding="utf-8".
    - Expandir `projects_dir`, `working_dir`, `server.logs_dir`.
    - Aplicar defaults (enabled=True, process_match=[], http_timeout_seconds=1.0,
      stop_grace_seconds=5, poll_interval_seconds=1.5).
    - Validar `server.host` == "127.0.0.1" (segurança local) — logar aviso se diferente.
    """
    raise NotImplementedError


def service_port(url: str) -> int | None:
    """Extrai a porta de uma URL (`http://127.0.0.1:8188` -> 8188).

    TODO (Fase 1): urllib.parse.urlparse(url).port
    """
    raise NotImplementedError
