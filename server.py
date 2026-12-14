"""Back-end do Escritório Virtual 2D: telemetria + lifecycle manager + WebSocket.

Rodar (Windows, na raiz do repo, com a .venv ativa):
    python server.py
Abre em http://127.0.0.1:<server.port> (padrão 8000).
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import PROJECT_ROOT, load_config

STATIC_DIR = PROJECT_ROOT / "static"
LIFECYCLE_SERVICES = ("ollama", "llamacpp", "comfyui")


class Broadcaster:
    """Mantém as conexões WS e o último snapshot.

    TODO (Fase 1): connect/disconnect, broadcast(snapshot) tolerante a clientes mortos,
    `latest` para GET /api/status e para enviar imediatamente a quem conecta.
    """

    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()
        self.latest: dict[str, Any] | None = None


broadcaster = Broadcaster()


async def polling_loop(config: dict[str, Any]) -> None:
    """A cada poll_interval_seconds: collect_all(config) -> broadcaster.

    TODO (Fase 1): loop infinito com try/except por iteração (nunca morrer);
    reutilizar um único httpx.AsyncClient.
    """
    raise NotImplementedError


@asynccontextmanager
async def lifespan(app: FastAPI):
    """TODO (Fase 1): carregar config em app.state.config, criar a pasta de logs,
    iniciar polling_loop como task e cancelá-la no shutdown."""
    yield


app = FastAPI(title="Escritório Virtual 2D", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


# ---------- Fase 1: telemetria ----------

@app.get("/api/status")
async def get_status() -> dict[str, Any]:
    """Último Snapshot (ver app/models.py)."""
    raise NotImplementedError


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket) -> None:
    """Aceita a conexão, envia o último snapshot e mantém até desconectar."""
    raise NotImplementedError


# ---------- Fase 2: lifecycle ----------

@app.post("/api/control/{service}/start")
async def control_start(service: str) -> dict[str, Any]:
    """service ∈ LIFECYCLE_SERVICES -> app.lifecycle.start_service."""
    raise NotImplementedError


@app.post("/api/control/{service}/stop")
async def control_stop(service: str) -> dict[str, Any]:
    """service ∈ LIFECYCLE_SERVICES -> app.lifecycle.stop_service."""
    raise NotImplementedError


@app.post("/api/control/ollama/unload")
async def control_ollama_unload() -> dict[str, Any]:
    raise NotImplementedError


@app.post("/api/control/comfyui/free")
async def control_comfyui_free() -> dict[str, Any]:
    raise NotImplementedError


@app.post("/api/control/docker/{container_name}/{action}")
async def control_docker(container_name: str, action: str) -> dict[str, Any]:
    """action ∈ {start, stop, restart}; 403 se allow_control_from_ui=false."""
    raise NotImplementedError


@app.get("/api/docker/{container_name}/logs")
async def docker_logs(container_name: str, tail: int = 200) -> dict[str, Any]:
    raise NotImplementedError


@app.get("/api/gpu/processes")
async def gpu_processes() -> dict[str, Any]:
    raise NotImplementedError


@app.post("/api/gpu/kill/{pid}")
async def gpu_kill(pid: int) -> dict[str, Any]:
    """Só PIDs presentes no nvidia-smi; respeita gpu.allow_kill_from_ui."""
    raise NotImplementedError


def main() -> None:
    import uvicorn

    cfg = load_config()
    uvicorn.run("server:app", host=cfg["server"]["host"], port=cfg["server"]["port"])


if __name__ == "__main__":
    main()
