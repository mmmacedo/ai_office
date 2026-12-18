"""Back-end do Escritório Virtual 2D: telemetria + lifecycle manager + WebSocket.

Rodar (Windows, na raiz do repo, com a .venv ativa):
    python server.py
Abre em http://127.0.0.1:<server.port> (padrão 8765).
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from starlette.background import BackgroundTask
from fastapi.staticfiles import StaticFiles

from app import control, lifecycle, service_logs
from app.autofree import AutoFree
from app.claude_hook import SIGNALS
from app.collectors import collect_all, comfyui_ws, docker_svc, gpu
from app.config import PROJECT_ROOT, load_config
from app.history import History
from app.notices import NOTICES, DoneWatch, waiting_notice
from app.security import LocalOnlyMiddleware

log = logging.getLogger("office")

STATIC_DIR = PROJECT_ROOT / "static"
LIFECYCLE_SERVICES = ("ollama", "llamacpp", "comfyui")


class Broadcaster:
    """Mantém as conexões WS e o último snapshot."""

    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()
        self.latest: dict[str, Any] | None = None

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.clients.add(ws)
        if self.latest is not None:
            await ws.send_json(self.latest)

    def disconnect(self, ws: WebSocket) -> None:
        self.clients.discard(ws)

    async def broadcast(self, snapshot: dict[str, Any]) -> None:
        self.latest = snapshot
        dead: list[WebSocket] = []
        for ws in list(self.clients):
            try:
                await asyncio.wait_for(ws.send_json(snapshot), timeout=2.0)
            except Exception:  # noqa: BLE001 - cliente morto/lento
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)


broadcaster = Broadcaster()
history = History()
auto_free = AutoFree()
done_watch = DoneWatch()
SIGNALS.listeners.append(waiting_notice)


async def refresh(config: dict[str, Any], client: httpx.AsyncClient) -> dict[str, Any]:
    snapshot = await collect_all(config, client)
    await broadcaster.broadcast(snapshot)  # type: ignore[arg-type]
    history.observe(snapshot)  # type: ignore[arg-type]
    if await auto_free.observe(snapshot, control.service_cfg(config, "comfyui")):  # type: ignore[arg-type]
        history.note("VRAM do ComfyUI liberada por inatividade")
    for title, message in done_watch.observe(snapshot, config["services"]):  # type: ignore[arg-type]
        history.note(title)
        NOTICES.push(title, message)
    return snapshot  # type: ignore[return-value]


async def polling_loop(config: dict[str, Any]) -> None:
    """A cada poll_interval_seconds: collect_all(config) -> broadcaster. Nunca morre."""
    interval = float(config["server"].get("poll_interval_seconds", 1.5))
    timeout = float(config["server"].get("http_timeout_seconds", 1.0))
    async with httpx.AsyncClient(timeout=timeout) as client:
        while True:
            try:
                await refresh(config, client)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                log.exception("falha no ciclo de coleta")
            await asyncio.sleep(interval)


@asynccontextmanager
async def lifespan(app: FastAPI):
    config = load_config()
    app.state.config = config
    Path(config["server"]["logs_dir"]).mkdir(parents=True, exist_ok=True)
    NOTICES.load(config["server"].get("state_file"))
    task = asyncio.create_task(polling_loop(config))
    comfyui_ws.WATCHER.start(config["services"].get("comfyui") or {})
    try:
        yield
    finally:
        await comfyui_ws.WATCHER.stop()
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


app = FastAPI(title="Escritório Virtual 2D", lifespan=lifespan)
app.add_middleware(LocalOnlyMiddleware,
                   get_allowed_hosts=lambda: _config()["server"].get("allowed_hosts") or ())
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.exception_handler(HTTPException)
async def _http_error(request: Any, exc: HTTPException) -> JSONResponse:
    """Erros das rotas de API também seguem {ok, result, detail}."""
    result = "forbidden" if exc.status_code == 403 else "error"
    return _refused(exc.status_code, result, str(exc.detail))


def _config() -> dict[str, Any]:
    cfg = getattr(app.state, "config", None)
    if cfg is None:
        cfg = load_config()
        app.state.config = cfg
    return cfg


def _service_cfg(name: str) -> dict[str, Any]:
    """Config do serviço com timeout HTTP global mesclado. 404 se desconhecido/desabilitado."""
    cfg = _config()
    svc = cfg["services"].get(name)
    if svc is None:
        raise HTTPException(status_code=404, detail=f"serviço desconhecido: {name}")
    if not svc.get("enabled", True):
        raise HTTPException(status_code=409, detail=f"serviço desabilitado no config: {name}")
    return {"http_timeout_seconds": cfg["server"].get("http_timeout_seconds", 1.0), **svc}


def _refused(status: int, result: str, detail: str) -> JSONResponse:
    """Erro HTTP mantendo o contrato {ok, result, detail} das rotas de controle."""
    return JSONResponse(status_code=status, content={"ok": False, "result": result, "detail": detail})


def _control_answer(result: Any) -> Any:
    """Recusa que o usuário pode confirmar vira 409, no mesmo contrato."""
    if result["result"] in ("busy", "low_vram"):
        return _refused(409, result["result"], result["detail"])
    return dict(result)


def _check_lifecycle(service: str) -> dict[str, Any]:
    if service not in LIFECYCLE_SERVICES:
        raise HTTPException(status_code=404, detail=f"serviço sem lifecycle: {service}")
    return _service_cfg(service)


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


# ---------- Fase 1: telemetria ----------

@app.get("/api/status")
async def get_status() -> dict[str, Any]:
    """Último Snapshot (ver app/models.py)."""
    if broadcaster.latest is None:
        return await collect_all(_config())  # type: ignore[return-value]
    return broadcaster.latest


@app.get("/api/comfyui/last-output")
async def comfyui_last_output() -> Any:
    """Repassa o último render (só o do snapshot atual).

    O ComfyUI responde 403 a imagens pedidas de outro site, e `localhost` e `127.0.0.1`
    contam como sites diferentes; por isso o navegador pede ao painel.
    """
    agent = ((broadcaster.latest or {}).get("agents") or {}).get("comfyui") or {}
    out = (agent.get("detail") or {}).get("last_output")
    if not out or not out.get("kind"):
        return _refused(404, "error", "nenhum render disponível")
    client = httpx.AsyncClient(timeout=10.0)
    try:
        upstream = await client.send(client.build_request("GET", out["url"]), stream=True)
    except httpx.HTTPError as exc:
        await client.aclose()
        return _refused(502, "error", f"ComfyUI não respondeu: {type(exc).__name__}")

    async def close() -> None:
        await upstream.aclose()
        await client.aclose()

    media_type = upstream.headers.get("content-type", "")
    if upstream.status_code != 200 or not media_type.startswith(("image/", "video/")):
        await close()
        return _refused(502, "error", f"ComfyUI respondeu HTTP {upstream.status_code}")
    return StreamingResponse(upstream.aiter_bytes(), media_type=media_type,
                             headers={"X-Content-Type-Options": "nosniff"},
                             background=BackgroundTask(close))


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket) -> None:
    """Aceita a conexão, envia o último snapshot e mantém até desconectar."""
    await broadcaster.connect(ws)
    try:
        while True:
            await ws.receive_text()  # mensagens do cliente são ignoradas (ping)
    except WebSocketDisconnect:
        pass
    except Exception:  # noqa: BLE001
        pass
    finally:
        broadcaster.disconnect(ws)


# ---------- Fase 2: lifecycle ----------
# Rotas específicas antes das genéricas /{service}/... para não serem capturadas.

@app.post("/api/control/ollama/unload")
async def control_ollama_unload() -> dict[str, Any]:
    return dict(await lifecycle.ollama_unload(_service_cfg("ollama")))


@app.post("/api/control/comfyui/free")
async def control_comfyui_free() -> dict[str, Any]:
    return dict(await lifecycle.comfyui_free(_service_cfg("comfyui")))


@app.post("/api/control/mode/{mode_id}")
async def control_mode(mode_id: str, force: bool = False) -> Any:
    """Troca de modo de GPU (config `modes`): desliga uns serviços e liga outros."""
    if mode_id not in _config()["modes"]:
        raise HTTPException(status_code=404, detail=f"modo desconhecido: {mode_id}")
    return _control_answer(await control.apply_mode(_config(), mode_id, force))


@app.post("/api/control/docker-project/{project}/{action}")
async def control_docker_project(project: str, action: str) -> Any:
    """start/stop/restart de todos os containers de um projeto do Compose."""
    result = await docker_svc.control_project(_service_cfg("docker"), project, action)
    if result["result"] == "forbidden":
        return _refused(403, "forbidden", result["detail"])
    return result


@app.post("/api/control/docker/{container_name}/{action}")
async def control_docker(container_name: str, action: str) -> Any:
    """action ∈ {start, stop, restart}; 403 se allow_control_from_ui=false."""
    svc = _service_cfg("docker")
    if not svc.get("allow_control_from_ui", False):
        return _refused(403, "forbidden", "controle do Docker desabilitado no config")
    if action not in docker_svc.CONTROL_ACTIONS:
        return _refused(400, "error", f"ação inválida: {action}")
    result = await docker_svc.control(svc, container_name, action)
    if result.get("result") == "forbidden":
        return _refused(403, "forbidden", result.get("detail", ""))
    return result


@app.post("/api/control/{service}/start")
async def control_start(service: str, force: bool = False) -> Any:
    """409 `low_vram` se não couber na GPU; `?force=true` confirma."""
    _check_lifecycle(service)
    return _control_answer(await control.start(_config(), service, force))


@app.post("/api/control/{service}/stop")
async def control_stop(service: str, force: bool = False) -> Any:
    """409 `busy` se estiver trabalhando; `?force=true` confirma."""
    _check_lifecycle(service)
    return _control_answer(await control.stop(_config(), service, force))


@app.get("/api/docker/{container_name}/logs")
async def docker_logs(container_name: str, tail: int = 200) -> dict[str, Any]:
    svc = _service_cfg("docker")
    try:
        text = await docker_svc.logs(svc, container_name, tail)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "container": container_name, "logs": "", "detail": str(exc)[:300]}
    return {"ok": True, "container": container_name, "logs": text, "detail": ""}


@app.get("/api/logs/{service}")
async def service_log(service: str, tail: int = 200) -> dict[str, Any]:
    """Fim do log do serviço. Só existe se ele já foi ligado pelo painel."""
    _check_lifecycle(service)
    path = service_logs.log_path(_config()["server"]["logs_dir"], service)
    try:
        text = await asyncio.to_thread(service_logs.tail, path, tail)
        modified = int(path.stat().st_mtime)
    except FileNotFoundError:
        return {"ok": False, "logs": "", "modified": None,
                "detail": "ainda não há log: ele é gravado quando o serviço é ligado pelo painel"}
    except OSError as exc:
        return {"ok": False, "logs": "", "modified": None, "detail": str(exc)[:300]}
    return {"ok": True, "logs": text, "modified": modified, "detail": ""}


@app.post("/api/notifications/{state}")
async def set_notifications(state: str) -> Any:
    """`mute` liga o modo silencioso; `unmute` desliga. A escolha fica gravada."""
    if state not in ("mute", "unmute"):
        raise HTTPException(status_code=404, detail=f"opção desconhecida: {state}")
    muted = state == "mute"
    try:
        NOTICES.set_muted(muted)
        saved = ""
    except OSError as exc:
        saved = f" (só até fechar o painel: {exc})"
    if broadcaster.latest is not None:  # todos os navegadores abertos veem na hora
        await broadcaster.broadcast({**broadcaster.latest, "notifications": {"muted": muted}})
    return {"ok": True, "result": "applied",
            "detail": f"notificações {'desativadas' if muted else 'ativadas'}{saved}"}


@app.get("/api/history")
async def get_history() -> dict[str, Any]:
    """Última hora de VRAM, temperatura, estado dos serviços e eventos (só em memória)."""
    return history.dump()


@app.post("/api/claude/event")
async def claude_event(event: dict[str, Any]) -> dict[str, Any]:
    """Recebe o hook `Notification` do Claude Code (tools/claude_hook.py)."""
    return {"ok": SIGNALS.receive(event)}


@app.get("/api/gpu/processes")
async def gpu_processes() -> dict[str, Any]:
    cfg = _config()["services"].get("gpu") or {}
    services = {n: control.service_cfg(_config(), n) for n in LIFECYCLE_SERVICES}
    snap, owners = await asyncio.gather(gpu.collect(cfg),
                                        asyncio.to_thread(lifecycle.service_pids, services))
    return {"status": snap["status"], "allow_kill": bool(cfg.get("allow_kill_from_ui", False)),
            "processes": [{**p, "service": owners.get(p["pid"])} for p in snap["processes"]]}


@app.post("/api/gpu/kill/{pid}")
async def gpu_kill(pid: int) -> Any:
    """Só PIDs presentes no nvidia-smi que não sejam do Windows; respeita gpu.allow_kill_from_ui."""
    cfg = _config()
    gpu_cfg = cfg["services"].get("gpu") or {}
    if not gpu_cfg.get("allow_kill_from_ui", False):
        return _refused(403, "forbidden", "kill de PID desabilitado no config")
    snap = await gpu.collect(gpu_cfg)
    if any(p["pid"] == pid and p.get("system") for p in snap["processes"]):
        return _refused(403, "forbidden", f"PID {pid} é do Windows e está protegido")
    pids = {p["pid"] for p in snap["processes"]}
    grace = float(cfg["server"].get("stop_grace_seconds", 5))
    result = await asyncio.to_thread(lifecycle.kill_gpu_process, pid, pids, grace)
    if result["result"] == "forbidden":
        return _refused(403, "forbidden", result["detail"])
    return dict(result)


def main() -> None:
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = load_config()
    uvicorn.run("server:app", host=cfg["server"]["host"], port=cfg["server"]["port"])


if __name__ == "__main__":
    main()
