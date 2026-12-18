"""Coletor do Docker (Docker Desktop no Windows via named pipe).

Nome `docker_svc` evita conflito com o pacote `docker` (SDK).
"""
from __future__ import annotations

import asyncio
import json
import re
from typing import Any

from app.collectors._util import NO_WINDOW, err_text
from app.models import ContainerInfo, DockerSnapshot

CONTROL_ACTIONS = ("start", "stop", "restart")
CLI_TIMEOUT_SECONDS = 5.0
CONTROL_TIMEOUT_SECONDS = 60.0
# nomes de container válidos no Docker
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
PROJECT_LABEL = "com.docker.compose.project"
PROJECT_TIMEOUT_SECONDS = 180.0

_client: Any = None


def _get_client() -> Any:
    """Cliente do SDK reaproveitado; recriado se falhar."""
    global _client
    if _client is None:
        import docker  # import tardio: SDK opcional

        _client = docker.from_env(timeout=3)
    return _client


def _reset_client() -> None:
    global _client
    try:
        if _client is not None:
            _client.close()
    except Exception:  # noqa: BLE001
        pass
    _client = None


def _filter(containers: list[ContainerInfo], cfg: dict[str, Any]) -> list[ContainerInfo]:
    if cfg.get("monitor_all", True):
        return sorted(containers, key=lambda c: c["name"])
    watched = list(cfg.get("watched_containers") or [])
    by_name = {c["name"]: c for c in containers}
    return [by_name[n] for n in watched if n in by_name]


def _list_sdk() -> list[ContainerInfo]:
    """Lista via API de baixo nível: uma única chamada (sem inspect por container)."""
    try:
        items = _get_client().api.containers(all=True)
    except Exception:
        _reset_client()
        raise
    return [parse_api_container(d) for d in items or []]


def parse_api_container(d: dict[str, Any]) -> ContainerInfo:
    """Item de GET /containers/json -> ContainerInfo."""
    names = d.get("Names") or []
    ports = sorted({f"{p['PublicPort']}->{p.get('PrivatePort')}/{p.get('Type', 'tcp')}"
                    for p in d.get("Ports") or [] if p.get("PublicPort")})
    return {
        "name": (names[0] if names else d.get("Id", "")[:12]).lstrip("/"),
        "image": d.get("Image") or "",
        "state": (d.get("State") or "unknown").lower(),
        "status": d.get("Status") or "",
        "ports": ports,
        "project": (d.get("Labels") or {}).get(PROJECT_LABEL),
    }


def _cli_label(labels: str, key: str) -> str | None:
    """Valor de um rótulo em "a=1,b=2" (formato da CLI)."""
    for part in labels.split(","):
        name, sep, value = part.partition("=")
        if sep and name.strip() == key:
            return value
    return None


def parse_cli_ps(text: str) -> list[ContainerInfo]:
    """Converte `docker ps -a --format "{{json .}}"` em ContainerInfo."""
    result: list[ContainerInfo] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        ports = []
        for part in (d.get("Ports") or "").split(","):
            part = part.strip()
            if "->" in part:
                host, _, target = part.partition("->")
                ports.append(f"{host.rsplit(':', 1)[-1]}->{target}")
        result.append({
            "name": (d.get("Names") or "").split(",")[0],
            "image": d.get("Image") or "",
            "state": (d.get("State") or "unknown").lower(),
            "status": d.get("Status") or "",
            "ports": sorted(set(ports)),
            "project": _cli_label(d.get("Labels") or "", PROJECT_LABEL),
        })
    return result


async def _run_cli(*args: str, timeout: float = CLI_TIMEOUT_SECONDS) -> tuple[int, str, str]:
    proc = await asyncio.create_subprocess_exec(
        "docker", *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        creationflags=NO_WINDOW)
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        raise
    return proc.returncode or 0, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")


async def collect(cfg: dict[str, Any]) -> DockerSnapshot:
    """Lista containers (todos se monitor_all, senão watched_containers)."""
    allow = bool(cfg.get("allow_control_from_ui", False))
    if not cfg.get("enabled", True):
        return {"status": "disabled", "allow_control": allow, "containers": []}
    try:
        containers = await asyncio.to_thread(_list_sdk)
    except Exception:  # noqa: BLE001 - SDK ausente / daemon fora: tenta CLI
        try:
            rc, out, _ = await _run_cli("ps", "-a", "--format", "{{json .}}")
            if rc != 0:
                return {"status": "offline", "allow_control": allow, "containers": []}
            containers = parse_cli_ps(out)
        except Exception:  # noqa: BLE001
            return {"status": "offline", "allow_control": allow, "containers": []}
    return {"status": "online", "allow_control": allow, "containers": _filter(containers, cfg)}


def _is_allowed_name(cfg: dict[str, Any], name: str) -> bool:
    if not NAME_RE.match(name or ""):
        return False
    if cfg.get("monitor_all", True):
        return True
    return name in (cfg.get("watched_containers") or [])


async def control(cfg: dict[str, Any], container_name: str, action: str) -> dict[str, Any]:
    """start/stop/restart de um container. Respeita allow_control_from_ui."""
    if not cfg.get("allow_control_from_ui", False):
        return {"ok": False, "result": "forbidden", "detail": "controle do Docker desabilitado no config"}
    if action not in CONTROL_ACTIONS:
        return {"ok": False, "result": "error", "detail": f"ação inválida: {action}"}
    if not _is_allowed_name(cfg, container_name):
        return {"ok": False, "result": "forbidden", "detail": f"container não monitorado: {container_name}"}
    result = {"start": "started", "stop": "stopped", "restart": "restarted"}[action]

    def _sdk() -> None:
        try:
            container = _get_client().containers.get(container_name)
            getattr(container, action)()
        except Exception:
            _reset_client()
            raise

    try:
        await asyncio.wait_for(asyncio.to_thread(_sdk), timeout=CONTROL_TIMEOUT_SECONDS)
        return {"ok": True, "result": result, "detail": f"{container_name}: {action} ok"}
    except Exception as sdk_exc:  # noqa: BLE001
        try:
            rc, _, err = await _run_cli(action, container_name, timeout=CONTROL_TIMEOUT_SECONDS)
        except Exception:  # noqa: BLE001
            return {"ok": False, "result": "error", "detail": err_text(sdk_exc)}
        if rc == 0:
            return {"ok": True, "result": result, "detail": f"{container_name}: {action} ok"}
        return {"ok": False, "result": "error", "detail": err.strip()[:300] or err_text(sdk_exc)}


async def control_project(cfg: dict[str, Any], project: str, action: str) -> dict[str, Any]:
    """start/stop/restart de todos os containers de um projeto do Compose."""
    if not cfg.get("allow_control_from_ui", False):
        return {"ok": False, "result": "forbidden", "detail": "controle do Docker desabilitado no config"}
    if action not in CONTROL_ACTIONS:
        return {"ok": False, "result": "error", "detail": f"ação inválida: {action}"}
    snap = await collect(cfg)
    members = [c for c in snap["containers"] if c.get("project") == project]
    # só projetos que o Docker listou, com nome que não pode virar opção da CLI
    if not members or not NAME_RE.match(project):
        return {"ok": False, "result": "error", "detail": f"projeto não encontrado: {project}"}
    result = {"start": "started", "stop": "stopped", "restart": "restarted"}[action]
    if cfg.get("monitor_all", True):
        # o Compose respeita a ordem de dependências (banco antes da aplicação)
        try:
            rc, _, err = await _run_cli("compose", "-p", project, action, timeout=PROJECT_TIMEOUT_SECONDS)
        except asyncio.TimeoutError:
            return {"ok": False, "result": "error", "detail": f"{project}: {action} passou do tempo limite"}
        except OSError:
            pass  # sem CLI: um a um, abaixo
        else:
            if rc == 0:
                return {"ok": True, "result": result, "detail": f"{project}: {len(members)} containers"}
            return {"ok": False, "result": "error", "detail": err.strip()[-300:] or f"{project}: falhou"}
    running = [c["name"] for c in members if c["state"] == "running"]
    names = [c["name"] for c in members if c["name"] not in running] if action == "start" else running
    answers = await asyncio.gather(*(control(cfg, n, action) for n in names))
    failed = [a["detail"] for a in answers if not a["ok"]]
    if failed:
        return {"ok": False, "result": "error", "detail": "; ".join(failed)[:300]}
    return {"ok": True, "result": result, "detail": f"{project}: {len(names)} containers"}


async def logs(cfg: dict[str, Any], container_name: str, tail: int = 200) -> str:
    """Últimas `tail` linhas de log do container."""
    if not _is_allowed_name(cfg, container_name):
        raise PermissionError(f"container não monitorado: {container_name}")
    tail = max(1, min(int(tail), 5000))

    def _sdk() -> str:
        try:
            container = _get_client().containers.get(container_name)
            raw = container.logs(tail=tail, timestamps=False)
        except Exception:
            _reset_client()
            raise
        return raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw)

    try:
        return await asyncio.to_thread(_sdk)
    except Exception:  # noqa: BLE001
        rc, out, err = await _run_cli("logs", "--tail", str(tail), container_name)
        if rc != 0:
            raise RuntimeError(err.strip() or "falha ao ler logs")
        return out + err
