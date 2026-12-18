"""Controle com proteção: serviço ocupado, VRAM insuficiente e modos de GPU.

`app.lifecycle` faz (iniciar/derrubar); aqui se decide se deve fazer. Uma recusa volta como
`busy` ou `low_vram` e pode ser confirmada pelo usuário (`force=True`).
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import httpx

from app import lifecycle
from app.collectors import comfyui, gpu, llamacpp
from app.models import AgentState, ControlResponse
from app.state import map_to_agent_state

# O Ollama não informa se está gerando (só o modelo carregado), então não entra aqui.
BUSY_COLLECTORS = {"llamacpp": llamacpp.collect, "comfyui": comfyui.collect}
NAMES = {"ollama": "Ollama", "llamacpp": "llama.cpp", "comfyui": "ComfyUI"}
VRAM_RELEASE_SECONDS = 10.0

_mode_lock = asyncio.Lock()


def _resp(ok: bool, result: str, detail: str) -> ControlResponse:
    return {"ok": ok, "result": result, "detail": detail}  # type: ignore[typeddict-item]


def service_cfg(config: dict[str, Any], name: str) -> dict[str, Any]:
    """Config do serviço com o timeout HTTP global mesclado."""
    return {"http_timeout_seconds": config["server"].get("http_timeout_seconds", 1.0),
            **(config["services"].get(name) or {})}


async def is_busy(name: str, svc: dict[str, Any]) -> bool:
    """Consulta o serviço agora (não o último snapshot): há pedido em andamento?"""
    collect = BUSY_COLLECTORS.get(name)
    if collect is None:
        return False
    async with httpx.AsyncClient(timeout=float(svc.get("http_timeout_seconds") or 1.0)) as client:
        raw = await collect(svc, client)
    return map_to_agent_state(name, raw["status"], raw["detail"]) == AgentState.WORKING


async def free_vram_mb(config: dict[str, Any]) -> int | None:
    """VRAM livre na primeira GPU, ou None se não dá para saber."""
    snap = await gpu.collect(config["services"].get("gpu") or {})
    if snap["status"] != "ok" or not snap["gpus"]:
        return None
    first = snap["gpus"][0]
    return first["vram_total_mb"] - first["vram_used_mb"]


async def low_vram_reason(config: dict[str, Any], name: str, wait_seconds: float = 0.0) -> str | None:
    """Motivo para não ligar `name`, ou None. Espera até `wait_seconds` a VRAM ser devolvida."""
    needed = service_cfg(config, name).get("vram_needed_mb")
    if not needed:
        return None
    free = await free_vram_mb(config)
    waited = 0.0
    while free is not None and free < needed and waited < wait_seconds:
        await asyncio.sleep(0.5)
        waited += 0.5
        free = await free_vram_mb(config)
    if free is None or free >= needed:
        return None
    return (f"{NAMES.get(name, name)} costuma usar {needed / 1024:.1f} GB de VRAM "
            f"e só há {free / 1024:.1f} GB livres")


async def start(config: dict[str, Any], name: str, force: bool = False,
                vram_wait: float = 0.0) -> ControlResponse:
    svc = service_cfg(config, name)
    if not force and svc.get("vram_needed_mb") and not await lifecycle.is_running(svc):
        reason = await low_vram_reason(config, name, vram_wait)
        if reason:
            return _resp(False, "low_vram", reason)
    return await lifecycle.start_service(name, svc, Path(config["server"]["logs_dir"]))


async def stop(config: dict[str, Any], name: str, force: bool = False) -> ControlResponse:
    svc = service_cfg(config, name)
    if not force and await is_busy(name, svc):
        return _resp(False, "busy", f"{NAMES.get(name, name)} está no meio de um trabalho")
    if name == "ollama":
        await lifecycle.ollama_unload(svc)  # melhor esforço
    return await lifecycle.stop_service(name, svc, float(config["server"].get("stop_grace_seconds", 5)))


# ---------- modos de GPU ----------

def modes_status(config: dict[str, Any], agents: dict[str, Any]) -> list[dict[str, Any]]:
    """Modos do config para o snapshot. `active`: o que liga está de pé e o que desliga, fora."""
    def online(name: str) -> bool:
        return (agents.get(name) or {}).get("status") == "online"

    def loaded(name: str) -> bool:
        return bool(((agents.get(name) or {}).get("detail") or {}).get("models"))

    return [{"id": mode_id, "label": mode["label"], "start": mode["start"],
             "active": (all(map(online, mode["start"])) and not any(map(online, mode["stop"]))
                        and not any(map(loaded, mode["unload"])))}
            for mode_id, mode in (config.get("modes") or {}).items()]


async def apply_mode(config: dict[str, Any], mode_id: str, force: bool = False) -> ControlResponse:
    """Desliga/descarrega e depois liga. Se algo estiver ocupado, nada é alterado."""
    mode = config["modes"][mode_id]
    if _mode_lock.locked():
        return _resp(False, "error", "outra troca de modo está em andamento")
    async with _mode_lock:
        if not force:
            states = await asyncio.gather(*(is_busy(n, service_cfg(config, n)) for n in mode["stop"]))
            busy = [NAMES[n] for n, b in zip(mode["stop"], states) if b]
            if busy:
                return _resp(False, "busy", f"{', '.join(busy)} está no meio de um trabalho")
        done: list[str] = []
        for name in mode["stop"]:
            res = await stop(config, name, force=True)  # ocupação já conferida acima
            if not res["ok"]:
                return _resp(False, "error", "; ".join([*done, res["detail"]]))
            if res["result"] == "stopped":
                done.append(f"{NAMES[name]} desligado")
        for name in mode["unload"]:
            svc = service_cfg(config, name)
            if await lifecycle.is_running(svc):
                res = await (lifecycle.ollama_unload(svc) if name == "ollama"
                             else lifecycle.comfyui_free(svc))
                if not res["ok"]:
                    return _resp(False, "error", "; ".join([*done, res["detail"]]))
                done.append(f"VRAM do {NAMES[name]} liberada")
        for name in mode["start"]:
            res = await start(config, name, force=force, vram_wait=VRAM_RELEASE_SECONDS)
            if not res["ok"]:
                return _resp(False, res["result"], "; ".join([*done, res["detail"]]))
            done.append(f"{NAMES[name]} "
                        + ("ligando" if res["result"] == "started" else "já estava ligado"))
        return _resp(True, "applied", "; ".join(done))
