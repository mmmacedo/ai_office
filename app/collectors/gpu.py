"""Coletor da GPU via nvidia-smi (Windows: vem no PATH com o driver NVIDIA)."""
from __future__ import annotations

import asyncio
import ntpath
import os
import shutil
from typing import Any

from app.collectors._util import NO_WINDOW
from app.models import GpuInfo, GpuProcess, GpuSnapshot

GPU_QUERY = [
    "--query-gpu=index,name,memory.total,memory.used,utilization.gpu,temperature.gpu",
    "--format=csv,noheader,nounits",
]
PROC_QUERY = [
    "--query-compute-apps=pid,process_name,used_memory",
    "--format=csv,noheader,nounits",
]
SMI_TIMEOUT_SECONDS = 3.0


def _to_int(value: str) -> int | None:
    value = value.strip()
    if not value or value.startswith("[") or value.upper() in ("N/A", "NA"):
        return None
    try:
        return int(float(value))
    except ValueError:
        return None


def parse_gpu_csv(text: str) -> list[GpuInfo]:
    """Converte a saída CSV de GPU_QUERY em lista de GpuInfo.

    Ex.: "0, NVIDIA GeForce RTX 4090, 24564, 9120, 37, 52"
    """
    gpus: list[GpuInfo] = []
    for line in text.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 6:
            continue
        # o nome pode conter vírgula: índice no início e 4 números no fim
        index = _to_int(parts[0])
        if index is None:
            continue
        name = ", ".join(parts[1:-4])
        gpus.append({
            "index": index,
            "name": name,
            "vram_total_mb": _to_int(parts[-4]) or 0,
            "vram_used_mb": _to_int(parts[-3]) or 0,
            "utilization_pct": _to_int(parts[-2]),
            "temperature_c": _to_int(parts[-1]),
        })
    return gpus


def is_system_process(path: str) -> bool:
    """Parte do Windows (explorer, dwm, menu Iniciar...): encerrar derruba a área de trabalho.

    O nvidia-smi mostra "[Insufficient Permissions]" no lugar do caminho de processos protegidos.
    """
    if path.startswith("["):
        return True
    root = ntpath.normcase(os.environ.get("SystemRoot") or r"C:\Windows").rstrip("\\")
    return ntpath.normcase(path).startswith(root + "\\")


def parse_processes_csv(text: str) -> list[GpuProcess]:
    """Converte a saída CSV de PROC_QUERY em lista de GpuProcess.

    Windows/WDDM: `used_memory` costuma vir "[N/A]" -> vram_mb=None; process_name é
    caminho completo (usa-se só o basename).
    """
    procs: list[GpuProcess] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        head, sep, rest = line.partition(",")
        pid = _to_int(head)
        if not sep or pid is None:
            continue
        name_part, _, mem = rest.rpartition(",")
        if not name_part:  # só dois campos
            name_part, mem = rest, ""
        path = name_part.strip()
        procs.append({"pid": pid, "name": ntpath.basename(path) or path, "vram_mb": _to_int(mem),
                      "system": is_system_process(path)})
    return procs


async def _run_smi(exe: str, args: list[str]) -> tuple[int, str, str]:
    proc = await asyncio.create_subprocess_exec(
        exe, *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        creationflags=NO_WINDOW)
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout=SMI_TIMEOUT_SECONDS)
    except asyncio.TimeoutError:
        proc.kill()
        raise
    return proc.returncode or 0, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")


async def collect(gpu_cfg: dict[str, Any]) -> GpuSnapshot:
    """Executa nvidia-smi e retorna GpuSnapshot. Ausente -> "unavailable"; erro -> "error"."""
    empty: GpuSnapshot = {"status": "unavailable", "gpus": [], "processes": []}
    if not gpu_cfg.get("enabled", True):
        return empty
    exe = gpu_cfg.get("nvidia_smi_path") or "nvidia-smi"
    resolved = shutil.which(exe) or exe
    try:
        (rc1, out1, _), (rc2, out2, _) = await asyncio.gather(
            _run_smi(resolved, GPU_QUERY), _run_smi(resolved, PROC_QUERY))
    except (FileNotFoundError, NotADirectoryError, PermissionError):
        return empty
    except Exception:  # noqa: BLE001
        return {"status": "error", "gpus": [], "processes": []}
    if rc1 != 0:
        return {"status": "error", "gpus": [], "processes": []}
    return {
        "status": "ok",
        "gpus": parse_gpu_csv(out1),
        "processes": parse_processes_csv(out2) if rc2 == 0 else [],
    }
