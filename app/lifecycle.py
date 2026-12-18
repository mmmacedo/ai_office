"""Lifecycle Manager: iniciar, verificar e derrubar serviços locais (Fase 2).

Plataforma-alvo: Windows. Ver CLAUDE.md "Regras Críticas" 3–6.
"""
from __future__ import annotations

import asyncio
import os
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

import httpx
import psutil

from app.collectors._util import err_text
from app.config import service_port
from app.models import ControlResponse
from app.service_logs import log_path as service_log_path
from app.starts import STARTS

IS_WINDOWS = sys.platform == "win32"

if IS_WINDOWS:
    DETACHED_FLAGS = (
        subprocess.CREATE_NEW_PROCESS_GROUP
        | subprocess.DETACHED_PROCESS
        | subprocess.CREATE_NO_WINDOW
    )
else:
    DETACHED_FLAGS = 0

# Termos que identificam um script genérico (ex.: "main.py"): exigem cwd == working_dir.
GENERIC_SUFFIXES = (".py", ".js", ".bat", ".cmd", ".ps1")
DEFAULT_HTTP_TIMEOUT = 1.0


def _resp(ok: bool, result: str, detail: str) -> ControlResponse:
    return {"ok": ok, "result": result, "detail": detail}  # type: ignore[typeddict-item]


def split_command(command: str | list[str]) -> list[str]:
    """Converte `start_command` em lista de argumentos (sem shell=True)."""
    if isinstance(command, (list, tuple)):
        args = [str(a) for a in command]
    else:
        args = shlex.split(str(command), posix=not IS_WINDOWS)
        if IS_WINDOWS:
            args = [a[1:-1] if len(a) >= 2 and a[0] == a[-1] and a[0] in "\"'" else a for a in args]
    return [os.path.expanduser(os.path.expandvars(a)) for a in args]


def build_env(overrides: dict[str, Any] | None) -> dict[str, str] | None:
    """Ambiente do serviço: herda o do painel e aplica `env` do config (null remove a variável)."""
    if not overrides:
        return None
    removed = {k.upper() for k in overrides}
    env = {k: v for k, v in os.environ.items() if k.upper() not in removed}
    env.update({k: os.path.expandvars(str(v)) for k, v in overrides.items() if v is not None})
    return env


def _norm(text: str) -> str:
    text = text.lower()
    return text[:-4] if text.endswith(".exe") else text


def _same_dir(a: str | None, b: Path | None) -> bool:
    if not a or b is None:
        return False
    try:
        return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(str(b)))
    except (OSError, ValueError):
        return False


def process_matches(info: dict[str, Any], process_match: list[str],
                    working_dir: Path | None = None) -> bool:
    """Decide se um processo (dict com name/cmdline/cwd) pertence ao serviço."""
    name = _norm(info.get("name") or "")
    cmdline = [str(c) for c in (info.get("cmdline") or [])]
    exe_base = _basename(cmdline[0]) if cmdline else ""
    for term in process_match:
        t = _norm(str(term))
        if not t:
            continue
        if not t.endswith(GENERIC_SUFFIXES):
            # executável: nome do processo ou primeiro argumento da cmdline
            if t in (name, exe_base):
                return True
            continue
        # script genérico (ex.: main.py): nunca casar sem saber o diretório
        if working_dir is None:
            continue
        for arg in cmdline[1:]:
            if _basename(arg) != t:
                continue
            if _same_dir(info.get("cwd"), working_dir):
                return True
            # caminho absoluto do script dentro do working_dir também vale
            if os.path.isabs(arg) and _same_dir(os.path.dirname(arg), working_dir):
                return True
    return False


def _basename(arg: str) -> str:
    return _norm(Path(str(arg).replace("\\", "/")).name)


def find_processes(process_match: list[str], working_dir: Path | None = None) -> list[Any]:
    """Retorna os psutil.Process que casam com o serviço."""
    if not process_match:
        return []
    me = os.getpid()
    found: list[Any] = []
    for proc in psutil.process_iter(["pid", "name", "cmdline", "cwd"]):
        try:
            info = proc.info
            if info.get("pid") in (me, 0):
                continue
            if process_matches(info, process_match, working_dir):
                found.append(proc)
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    return found


def serves_port(proc: Any, port: int | None) -> bool:
    """False se o processo é claramente de outra porta (outra cópia do mesmo programa).

    Vale `--port N` da linha de comando; sem ele, as portas que o processo escuta. Na dúvida
    (ainda carregando, acesso negado) considera que é o serviço.
    """
    if port is None:
        return True
    try:
        args = [str(a) for a in proc.cmdline()]
        for i, arg in enumerate(args):
            flag, sep, value = arg.partition("=")
            if flag == "--port":
                return (value if sep else "".join(args[i + 1:i + 2])) == str(port)
        listening = {c.laddr.port for c in proc.net_connections(kind="inet")
                     if c.status == psutil.CONN_LISTEN}
        return not listening or port in listening
    except (psutil.Error, OSError, AttributeError):
        return True


def service_processes(service_cfg: dict[str, Any]) -> list[Any]:
    """Processos do serviço: casam com `process_match` e não são de outra porta."""
    port = service_port(service_cfg.get("url") or "")
    return [p for p in find_processes(service_cfg.get("process_match") or [],
                                      service_cfg.get("working_dir")) if serves_port(p, port)]


def service_pids(services: dict[str, dict[str, Any]]) -> dict[int, str]:
    """PID -> serviço, com os filhos (o python da .venv abre outro python)."""
    owners: dict[int, str] = {}
    for name, cfg in services.items():
        for proc in service_processes(cfg):
            owners[proc.pid] = name
            try:
                owners.update({child.pid: name for child in proc.children(recursive=True)})
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
    return owners


async def _url_responds(url: str | None, timeout: float) -> bool:
    if not url:
        return False
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            await client.get(url)
        return True
    except Exception:  # noqa: BLE001
        return False


async def running_reason(service_cfg: dict[str, Any]) -> str | None:
    """Motivo pelo qual o serviço é considerado de pé, ou None se não está."""
    timeout = float(service_cfg.get("http_timeout_seconds") or DEFAULT_HTTP_TIMEOUT)
    procs = await asyncio.to_thread(service_processes, service_cfg)
    if procs:
        return "PID " + ", ".join(str(p.pid) for p in procs[:5])
    url = service_cfg.get("url")
    if await _url_responds(url, timeout):
        return f"{url} já responde (processo não identificado: outro programa ou container na porta?)"
    return None


async def is_running(service_cfg: dict[str, Any]) -> bool:
    """True se a URL do serviço responde OU se há processo correspondente."""
    return await running_reason(service_cfg) is not None


async def start_service(name: str, service_cfg: dict[str, Any], logs_dir: Path) -> ControlResponse:
    """Inicia o serviço de forma idempotente e desacoplada."""
    try:
        reason = await running_reason(service_cfg)
        if reason:
            return _resp(True, "already_running", f"{name} já está rodando ({reason})")
        command = service_cfg.get("start_command")
        if not command:
            return _resp(False, "error", f"{name}: start_command não configurado")
        args = split_command(command)
        if not args:
            return _resp(False, "error", f"{name}: start_command vazio")
        working_dir = service_cfg.get("working_dir")
        if working_dir is not None and not Path(working_dir).is_dir():
            return _resp(False, "error", f"{name}: working_dir não existe: {working_dir}")
        logs_dir = Path(logs_dir)
        logs_dir.mkdir(parents=True, exist_ok=True)
        log_path = service_log_path(logs_dir, name)
        kwargs: dict[str, Any] = {
            "cwd": str(working_dir) if working_dir else None,
            "env": build_env(service_cfg.get("env")),
            "stdin": subprocess.DEVNULL,
            "stderr": subprocess.STDOUT,
            "close_fds": True,
        }
        if IS_WINDOWS:
            kwargs["creationflags"] = DETACHED_FLAGS
        else:
            kwargs["start_new_session"] = True
        with open(log_path, "ab") as log:
            offset = log.tell()
            proc = subprocess.Popen(args, stdout=log, **kwargs)
        STARTS.begin(name, proc, log_path, offset)
        return _resp(True, "started", f"{name} iniciado (PID {proc.pid}); log em {log_path}")
    except FileNotFoundError as exc:
        return _resp(False, "error", f"{name}: executável não encontrado ({exc.filename or exc})")
    except Exception as exc:  # noqa: BLE001
        return _resp(False, "error", f"{name}: {err_text(exc)}")


def terminate_tree(procs: list[Any], grace_seconds: float = 5.0) -> tuple[int, int]:
    """Encerra processos + filhos: terminate(), espera grace_seconds, depois kill().

    Retorna (encerrados_graciosamente, mortos_a_forca).
    """
    everything: dict[int, Any] = {}
    for p in procs:
        try:
            everything[p.pid] = p
            for child in p.children(recursive=True):
                everything[child.pid] = child
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    targets = list(everything.values())
    if not targets:
        return (0, 0)
    for p in targets:
        try:
            p.terminate()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    gone, alive = psutil.wait_procs(targets, timeout=grace_seconds)
    killed = 0
    for p in alive:
        try:
            p.kill()
            killed += 1
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    if alive:
        psutil.wait_procs(alive, timeout=2)
    return (len(gone), killed)


async def stop_service(name: str, service_cfg: dict[str, Any], grace_seconds: float = 5.0) -> ControlResponse:
    """Derruba o serviço. "not_running" se nada for encontrado."""
    try:
        def _stop() -> tuple[int, tuple[int, int]]:
            procs = service_processes(service_cfg)
            extra = service_cfg.get("extra_stop_processes") or []
            if extra:
                procs += find_processes(extra, service_cfg.get("working_dir"))
            unique = {p.pid: p for p in procs}
            return len(unique), terminate_tree(list(unique.values()), grace_seconds)

        count, (graceful, killed) = await asyncio.to_thread(_stop)
        STARTS.clear(name)  # desligar durante o início não é falha
        if count == 0:
            return _resp(True, "not_running", f"{name} não estava rodando")
        return _resp(True, "stopped",
                     f"{name} encerrado ({graceful} graciosamente, {killed} à força)")
    except Exception as exc:  # noqa: BLE001
        return _resp(False, "error", f"{name}: {err_text(exc)}")


async def ollama_unload(service_cfg: dict[str, Any]) -> ControlResponse:
    """Descarrega todos os modelos do Ollama da VRAM (daemon continua de pé)."""
    url = (service_cfg.get("url") or "").rstrip("/")
    endpoint = service_cfg.get("unload_endpoint") or "/api/generate"
    timeout = float(service_cfg.get("http_timeout_seconds") or DEFAULT_HTTP_TIMEOUT)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(f"{url}/api/ps")
            resp.raise_for_status()
            models = [m.get("name") or m.get("model") for m in (resp.json() or {}).get("models") or []]
            models = [m for m in models if m]
            if not models:
                return _resp(True, "unloaded", "nenhum modelo carregado")
            failed = []
            for model in models:
                r = await client.post(f"{url}{endpoint}", json={"model": model, "keep_alive": 0},
                                      timeout=max(timeout, 30.0))
                if r.status_code >= 400:
                    failed.append(model)
        if failed:
            return _resp(False, "error", f"falha ao descarregar: {', '.join(failed)}")
        return _resp(True, "unloaded", f"descarregados: {', '.join(models)}")
    except Exception as exc:  # noqa: BLE001
        return _resp(False, "error", f"ollama: {err_text(exc)}")


async def comfyui_free(service_cfg: dict[str, Any]) -> ControlResponse:
    """Libera a VRAM do ComfyUI sem fechá-lo."""
    url = (service_cfg.get("url") or "").rstrip("/")
    endpoint = service_cfg.get("free_endpoint") or "/free"
    timeout = float(service_cfg.get("http_timeout_seconds") or DEFAULT_HTTP_TIMEOUT)
    try:
        async with httpx.AsyncClient(timeout=max(timeout, 10.0)) as client:
            r = await client.post(f"{url}{endpoint}",
                                  json={"unload_models": True, "free_memory": True})
            r.raise_for_status()
        return _resp(True, "freed", "cache de VRAM do ComfyUI liberado")
    except Exception as exc:  # noqa: BLE001
        return _resp(False, "error", f"comfyui: {err_text(exc)}")


def kill_gpu_process(pid: int, gpu_pids: set[int], grace_seconds: float = 5.0) -> ControlResponse:
    """Mata um processo da GPU, apenas se `pid` está em `gpu_pids` (lista do nvidia-smi)."""
    if pid not in gpu_pids:
        return _resp(False, "forbidden", f"PID {pid} não está na lista do nvidia-smi")
    if pid == os.getpid():
        return _resp(False, "forbidden", "não é possível encerrar o próprio painel")
    try:
        proc = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return _resp(True, "not_running", f"PID {pid} já terminou")
    except Exception as exc:  # noqa: BLE001
        return _resp(False, "error", err_text(exc))
    try:
        graceful, killed = terminate_tree([proc], grace_seconds)
        return _resp(True, "killed", f"PID {pid} encerrado ({graceful} graciosamente, {killed} à força)")
    except Exception as exc:  # noqa: BLE001
        return _resp(False, "error", err_text(exc))
