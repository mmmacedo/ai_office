"""Notificações do Windows: quem avisa, quando avisar e o modo silencioso.

Quem mostra é a bandeja (`app.tray`), que se registra em `NOTICES.listeners`.
"""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger("office.notices")

COMFY_GONE_SECONDS = 10.0  # ocupado, o ComfyUI às vezes demora a responder; mais que isto, caiu
MAX_SESSIONS = 50


class Notices:
    """Canal de notificações. No silencioso elas são descartadas, não acumuladas."""

    def __init__(self) -> None:
        self.listeners: list[Callable[[dict[str, str]], None]] = []
        self.muted = False
        self._path: Path | None = None

    def load(self, path: Path | None) -> None:
        """Lê a escolha gravada; arquivo ausente ou inválido = avisos ligados."""
        self._path = path
        self.muted = False
        if path is None:
            return
        try:
            self.muted = json.loads(path.read_text(encoding="utf-8")).get("muted") is True
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError):
            log.warning("não foi possível ler %s", path)

    def set_muted(self, muted: bool) -> None:
        """Vale na hora, mesmo que a gravação falhe (OSError sobe para quem pediu)."""
        self.muted = bool(muted)
        if self._path is not None:
            self._path.write_text(json.dumps({"muted": self.muted}) + "\n", encoding="utf-8")

    def push(self, title: str, message: str) -> bool:
        if self.muted:
            return False
        for listener in list(self.listeners):
            listener({"title": title, "message": message})
        return True


NOTICES = Notices()


def waiting_notice(signal: dict[str, Any]) -> None:
    """Ouvinte dos avisos de espera do Claude Code (`claude_hook.SIGNALS`)."""
    NOTICES.push(f"Claude Code esperando você: {signal['project']}",
                 signal["message"] or "Claude Code precisa da sua permissão.")


def duration(seconds: float) -> str:
    return f"{int(seconds)} s" if seconds < 90 else f"{round(seconds / 60)} min"


class DoneWatch:
    """Percebe o fim de trabalhos longos comparando snapshots seguidos.

    Só conta o que viu começar: abrir o painel não gera aviso de trabalho antigo.
    """

    def __init__(self) -> None:
        self._comfy_since: float | None = None
        self._comfy_seen = 0.0
        self._turns: dict[str, dict[str, Any]] = {}

    def observe(self, snapshot: dict[str, Any], services: dict[str, Any],
                now: float | None = None) -> list[tuple[str, str]]:
        """Chamado a cada coleta; devolve (título, mensagem) do que acabou de terminar."""
        now = time.monotonic() if now is None else now
        agents = snapshot.get("agents") or {}

        def minimum(name: str) -> float:
            return float((services.get(name) or {}).get("notify_done_min_seconds") or 0)

        return [*self._comfyui(agents.get("comfyui") or {}, minimum("comfyui"), now),
                *self._claude(agents.get("claude_code") or {}, minimum("claude_code"), now)]

    def _comfyui(self, agent: dict[str, Any], minimum: float, now: float) -> list[tuple[str, str]]:
        if agent.get("status") != "online":
            if now - self._comfy_seen > COMFY_GONE_SECONDS:
                self._comfy_since = None
            return []
        self._comfy_seen = now
        detail = agent.get("detail") or {}
        if (detail.get("queue_running") or 0) + (detail.get("queue_pending") or 0):
            if self._comfy_since is None:
                self._comfy_since = now
            return []
        since, self._comfy_since = self._comfy_since, None
        if since is None or minimum <= 0 or now - since < minimum:
            return []
        return [("ComfyUI terminou", f"A fila esvaziou depois de {duration(now - since)}.")]

    def _claude(self, agent: dict[str, Any], minimum: float, now: float) -> list[tuple[str, str]]:
        done = []
        for session in (agent.get("detail") or {}).get("sessions") or []:
            state, prompt = session.get("turn"), session.get("prompt_at")
            turn = self._turns.setdefault(session["id"], {"since": None, "prompt": None})
            if state == "running":
                if turn["since"] is None or (prompt and prompt != turn["prompt"]):
                    turn["since"] = now
            elif state == "done":
                since, turn["since"] = turn["since"], None
                if since is not None and minimum > 0 and now - since >= minimum:
                    done.append((f"Claude Code terminou: {session['project']}",
                                 f"Trabalhou por {duration(now - since)}."))
            elif state == "idle":
                turn["since"] = None
            turn["prompt"] = prompt or turn["prompt"]
        while len(self._turns) > MAX_SESSIONS:
            self._turns.pop(next(iter(self._turns)))
        return done
