"""Lifecycle Manager: iniciar, verificar e derrubar serviços locais (Fase 2).

Plataforma-alvo: Windows. Ver CLAUDE.md "Regras Críticas" 3–6.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

import psutil  # noqa: F401  (usado na implementação)

from app.models import ControlResponse

IS_WINDOWS = sys.platform == "win32"

if IS_WINDOWS:
    DETACHED_FLAGS = (
        subprocess.CREATE_NEW_PROCESS_GROUP
        | subprocess.DETACHED_PROCESS
        | subprocess.CREATE_NO_WINDOW
    )
else:
    DETACHED_FLAGS = 0


def split_command(command: str | list[str]) -> list[str]:
    """Converte `start_command` em lista de argumentos (sem shell=True).

    TODO (Fase 2): se lista, retornar como está; se string, shlex.split(command,
    posix=not IS_WINDOWS) e remover aspas residuais no Windows. Expandir `~`/%VAR%
    no primeiro argumento (executável).
    """
    raise NotImplementedError


def find_processes(process_match: list[str], working_dir: Path | None = None) -> list[Any]:
    """Retorna os psutil.Process que casam com o serviço.

    TODO (Fase 2):
    - Iterar psutil.process_iter(["pid", "name", "cmdline", "cwd"]).
    - Casar se o nome (sem ".exe", case-insensitive) ou algum item da cmdline
      termina com/contém um termo de `process_match`.
    - Para termos genéricos como "main.py", exigir também cwd == working_dir
      (quando working_dir não for None) para não matar o python errado.
    - Ignorar psutil.NoSuchProcess / AccessDenied.
    """
    raise NotImplementedError


async def is_running(service_cfg: dict[str, Any]) -> bool:
    """True se a URL do serviço responde OU se há processo correspondente.

    TODO (Fase 2): GET rápido em `url` (timeout do config) + find_processes().
    """
    raise NotImplementedError


async def start_service(name: str, service_cfg: dict[str, Any], logs_dir: Path) -> ControlResponse:
    """Inicia o serviço de forma idempotente e desacoplada.

    TODO (Fase 2):
    - Se is_running -> {"ok": True, "result": "already_running", ...}.
    - Abrir logs_dir / f"{name}.log" em modo append (manter o handle só até o Popen).
    - subprocess.Popen(args, cwd=working_dir, stdout=log, stderr=STDOUT,
      stdin=DEVNULL, creationflags=DETACHED_FLAGS (Windows) ou
      start_new_session=True (POSIX), close_fds=True).
    - Retornar "started" com o PID no detail. Erros -> "error" (sem exceção).
    """
    raise NotImplementedError


def terminate_tree(procs: list[Any], grace_seconds: float = 5.0) -> tuple[int, int]:
    """Encerra processos + filhos: terminate(), espera grace_seconds, depois kill().

    Retorna (encerrados_graciosamente, mortos_a_forca).

    TODO (Fase 2): coletar p.children(recursive=True), terminate em todos,
    psutil.wait_procs(..., timeout=grace_seconds), kill nos vivos.
    """
    raise NotImplementedError


async def stop_service(name: str, service_cfg: dict[str, Any], grace_seconds: float = 5.0) -> ControlResponse:
    """Derruba o serviço. "not_running" se nada for encontrado.

    TODO (Fase 2): find_processes (+ extra_stop_processes, se houver) -> terminate_tree.
    """
    raise NotImplementedError


async def ollama_unload(service_cfg: dict[str, Any]) -> ControlResponse:
    """Descarrega todos os modelos do Ollama da VRAM (daemon continua de pé).

    TODO (Fase 2): GET {url}/api/ps -> para cada modelo POST {url}{unload_endpoint}
    com {"model": nome, "keep_alive": 0}. Retornar "unloaded".
    """
    raise NotImplementedError


async def comfyui_free(service_cfg: dict[str, Any]) -> ControlResponse:
    """Libera a VRAM do ComfyUI sem fechá-lo.

    TODO (Fase 2): POST {url}{free_endpoint} com {"unload_models": true, "free_memory": true}.
    """
    raise NotImplementedError


def kill_gpu_process(pid: int, gpu_pids: set[int], grace_seconds: float = 5.0) -> ControlResponse:
    """Mata um processo da GPU, apenas se `pid` está em `gpu_pids` (lista do nvidia-smi).

    TODO (Fase 2): validar pid em gpu_pids (senão "forbidden"), terminate_tree([proc]).
    """
    raise NotImplementedError
