"""Ícone na bandeja: roda o servidor do painel sem janela de console."""
from __future__ import annotations

import ctypes
import logging
import os
import sys
import threading
import webbrowser
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

import httpx
import uvicorn

from app import autostart
from app.config import PROJECT_ROOT, load_config

log = logging.getLogger("office.tray")

TITLE = "Escritório dos agentes"
ICON_IMAGE = PROJECT_ROOT / "static" / "assets" / "agent_claude.png"
START_TIMEOUT_SECONDS = 30.0
TOOLTIP_SECONDS = 5.0


def panel_url(server_cfg: dict[str, Any]) -> str:
    return f"http://{server_cfg['host']}:{server_cfg['port']}/"


def panel_responds(url: str, timeout: float = 2.0) -> bool:
    """True só se quem responde na porta é este painel (não outro programa)."""
    try:
        with httpx.Client(timeout=timeout, trust_env=False) as client:
            return client.get(f"{url}api/status").json().get("type") == "snapshot"
    except Exception:  # noqa: BLE001 - fora do ar ou outro programa
        return False


def tooltip(snapshot: dict[str, Any] | None) -> str:
    """Texto ao passar o mouse: VRAM usada e serviços de pé (limite do Windows: 127)."""
    if not snapshot:
        return TITLE
    parts = [TITLE]
    gpus = ((snapshot.get("hardware") or {}).get("gpu") or {}).get("gpus") or []
    if gpus:
        used, total = gpus[0]["vram_used_mb"] / 1024, gpus[0]["vram_total_mb"] / 1024
        parts.append(f"VRAM {used:.1f} / {total:.1f} GB")
    up = [name for name, agent in (snapshot.get("agents") or {}).items()
          if name != "claude_code" and agent.get("status") == "online"]
    parts.append("ligados: " + (", ".join(up) or "nenhum"))
    return "\n".join(parts)[:127]


def setup_logging(logs_dir: Path) -> Path:
    """Sem console (pythonw) stdout/stderr são None; tudo vai para logs/painel.log."""
    logs_dir.mkdir(parents=True, exist_ok=True)
    path = logs_dir / "painel.log"
    handler = RotatingFileHandler(path, maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))  # noqa: SIM115
    return path


class PanelServer:
    """Uvicorn em uma thread (a thread principal é do ícone)."""

    def __init__(self, server_cfg: dict[str, Any]) -> None:
        self.server = uvicorn.Server(uvicorn.Config(
            "server:app", host=server_cfg["host"], port=server_cfg["port"],
            log_config=None, access_log=False, timeout_graceful_shutdown=3))
        self.thread = threading.Thread(target=self._run, name="painel", daemon=True)
        self._settled = threading.Event()

    def _run(self) -> None:
        try:
            self.server.run()
        except SystemExit:  # uvicorn sai assim quando a porta está ocupada
            log.error("o servidor não subiu (porta ocupada?)")
        except Exception:  # noqa: BLE001
            log.exception("o servidor caiu")
        finally:
            self._settled.set()

    def start(self, timeout: float = START_TIMEOUT_SECONDS) -> bool:
        """Sobe e espera ficar pronto. False se morreu ou não ficou pronto a tempo."""
        self.thread.start()
        waited = 0.0
        while not self.server.started and waited < timeout:
            if self._settled.wait(0.1):
                return False
            waited += 0.1
        return self.server.started

    def stop(self, timeout: float = 10.0) -> None:
        self.server.should_exit = True
        self.thread.join(timeout)


def show_error(message: str) -> None:
    log.error(message)
    if os.name == "nt":
        ctypes.windll.user32.MessageBoxW(None, message, TITLE, 0x10)  # MB_ICONERROR


def load_icon() -> Any:
    """Rosto do programador em quadrado (a parte de cima do sprite)."""
    from PIL import Image

    sprite = Image.open(ICON_IMAGE).convert("RGBA")
    side = sprite.width
    return sprite.crop((0, 0, side, min(side, sprite.height))).resize((64, 64), Image.LANCZOS)


def run_icon(panel: PanelServer, url: str, logs_dir: Path) -> None:
    """Mostra o ícone e bloqueia até "Sair"."""
    import pystray

    from server import broadcaster

    stopping = threading.Event()

    def toggle_autostart(icon: Any, _item: Any) -> None:
        try:
            autostart.disable() if autostart.is_enabled() else autostart.enable()
        except Exception as exc:  # noqa: BLE001
            log.exception("falha ao mudar o início com o Windows")
            icon.notify(str(exc)[:200], TITLE)

    def quit_panel(icon: Any, _item: Any) -> None:
        stopping.set()
        icon.stop()

    def keep_updated(icon: Any) -> None:
        icon.visible = True
        while not stopping.wait(TOOLTIP_SECONDS):
            if not panel.thread.is_alive():
                icon.notify("O painel parou. Veja logs/painel.log.", TITLE)
                return
            icon.title = tooltip(broadcaster.latest)

    icon = pystray.Icon("escritorio-virtual", load_icon(), TITLE, menu=pystray.Menu(
        pystray.MenuItem("Abrir painel", lambda: webbrowser.open(url), default=True),
        pystray.MenuItem("Abrir pasta de logs", lambda: os.startfile(logs_dir)),
        pystray.MenuItem("Iniciar com o Windows", toggle_autostart,
                         checked=lambda _item: autostart.is_enabled()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Sair (serviços continuam ligados)", quit_panel),
    ))
    icon.run(setup=keep_updated)


def main(argv: list[str] | None = None) -> int:
    open_browser = "--no-browser" not in (sys.argv[1:] if argv is None else argv)
    try:
        cfg = load_config()["server"]
        logs_dir = Path(cfg["logs_dir"])
        setup_logging(logs_dir)
    except Exception as exc:  # noqa: BLE001 - sem console, o erro precisa aparecer
        show_error(f"Não foi possível ler o config.json:\n{exc}")
        return 1
    url = panel_url(cfg)
    panel = None
    if not panel_responds(url):
        panel = PanelServer(cfg)
        if not panel.start():
            if not panel_responds(url):  # outra cópia pode ter subido ao mesmo tempo
                show_error(f"O painel não subiu em {url}\nA porta {cfg['port']} pode estar em uso "
                           "por outro programa. Veja logs/painel.log.")
                return 1
            panel = None
    if open_browser:
        webbrowser.open(url)
    if panel is None:
        log.info("o painel já estava aberto em %s", url)
        return 0
    log.info("painel em %s", url)
    try:
        run_icon(panel, url, logs_dir)
    except Exception as exc:  # noqa: BLE001
        show_error(f"O ícone da bandeja falhou:\n{exc}")
        return 1
    finally:
        panel.stop()
        log.info("painel encerrado")
    return 0
