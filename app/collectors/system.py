"""Coletor de RAM do sistema via psutil."""
from __future__ import annotations

from app.models import RamSnapshot


async def collect() -> RamSnapshot:
    """TODO (Fase 1): psutil.virtual_memory() -> total_mb, used_mb, percent."""
    raise NotImplementedError
