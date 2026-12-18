"""Coletor de RAM do sistema via psutil."""
from __future__ import annotations

import psutil

from app.models import RamSnapshot

MB = 1024 * 1024


async def collect() -> RamSnapshot:
    """psutil.virtual_memory() -> total_mb, used_mb, percent."""
    try:
        vm = psutil.virtual_memory()
        return {"total_mb": int(vm.total // MB), "used_mb": int((vm.total - vm.available) // MB),
                "percent": float(vm.percent)}
    except Exception:  # noqa: BLE001
        return {"total_mb": 0, "used_mb": 0, "percent": 0.0}
