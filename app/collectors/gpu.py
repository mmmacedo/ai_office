"""Coletor da GPU via nvidia-smi (Windows: vem no PATH com o driver NVIDIA)."""
from __future__ import annotations

from typing import Any

from app.models import GpuInfo, GpuProcess, GpuSnapshot

GPU_QUERY = [
    "--query-gpu=index,name,memory.total,memory.used,utilization.gpu",
    "--format=csv,noheader,nounits",
]
PROC_QUERY = [
    "--query-compute-apps=pid,process_name,used_memory",
    "--format=csv,noheader,nounits",
]


def parse_gpu_csv(text: str) -> list[GpuInfo]:
    """Converte a saída CSV de GPU_QUERY em lista de GpuInfo.

    Ex.: "0, NVIDIA GeForce RTX 4090, 24564, 9120, 37"
    TODO (Fase 1): split por linha e por ", "; tratar "[N/A]" como None.
    """
    raise NotImplementedError


def parse_processes_csv(text: str) -> list[GpuProcess]:
    """Converte a saída CSV de PROC_QUERY em lista de GpuProcess.

    Obs. Windows: com driver WDDM, `used_memory` costuma vir "[N/A]" -> vram_mb=None,
    e process_name vem como caminho completo (usar só o basename).
    Obs. 2: processos gráficos não aparecem em compute-apps; isso é esperado.
    TODO (Fase 1).
    """
    raise NotImplementedError


async def collect(gpu_cfg: dict[str, Any]) -> GpuSnapshot:
    """Executa nvidia-smi (asyncio.create_subprocess_exec) e retorna GpuSnapshot.

    TODO (Fase 1): FileNotFoundError -> status "unavailable"; código != 0 -> "error".
    """
    raise NotImplementedError
