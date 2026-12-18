"""Utilitários compartilhados pelos coletores."""
from __future__ import annotations

import subprocess
from pathlib import Path

# Painel sem console (tray.pyw): sem isto cada chamada piscaria uma janela preta.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def err_text(exc: BaseException) -> str:
    """Mensagem curta e legível de uma exceção (para o campo `error`)."""
    msg = str(exc)
    return f"{type(exc).__name__}: {msg}"[:200] if msg else type(exc).__name__


def file_stamp(path: Path) -> tuple[int, int]:
    """Versão do arquivo para caches: só o horário repete em gravações muito próximas."""
    stat = path.stat()
    return stat.st_mtime_ns, stat.st_size
