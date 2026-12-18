"""Utilitários compartilhados pelos coletores."""
from __future__ import annotations


def err_text(exc: BaseException) -> str:
    """Mensagem curta e legível de uma exceção (para o campo `error`)."""
    msg = str(exc)
    return f"{type(exc).__name__}: {msg}"[:200] if msg else type(exc).__name__
