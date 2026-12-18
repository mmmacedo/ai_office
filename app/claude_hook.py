"""Aviso exato de "Claude Code esperando você", por um hook do próprio Claude Code.

O hook (evento `Notification`) chama `tools/claude_hook.py`, que repassa o evento ao painel.
Instalar altera o `settings.json` do Claude Code do usuário: só por pedido dele (menu da
bandeja ou `python -m app.claude_hook on|off|status`).
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

from app.autostart import pythonw
from app.collectors._util import file_stamp
from app.config import PROJECT_ROOT, load_config

HOOK_SCRIPT = PROJECT_ROOT / "tools" / "claude_hook.py"
EVENT = "Notification"
WAITING_TYPES = ("permission_prompt", "elicitation_dialog", "elicitation_url_dialog")
SESSION_RE = re.compile(r"^[A-Za-z0-9_-]{1,100}$")
MAX_SIGNALS = 50
# escrita na conversa depois disto = o usuário já respondeu
ANSWER_MARGIN_SECONDS = 1.0


class Signals:
    """Último aviso de espera por sessão (em memória)."""

    def __init__(self) -> None:
        self.waiting: dict[str, dict[str, Any]] = {}
        self.listeners: list[Callable[[dict[str, Any]], None]] = []

    def receive(self, payload: dict[str, Any], now: float | None = None) -> bool:
        """Registra o evento. False se não é um aviso de espera válido."""
        session = payload.get("session_id")
        if payload.get("notification_type") not in WAITING_TYPES \
                or not isinstance(session, str) or not SESSION_RE.match(session):
            return False
        cwd = payload.get("cwd")
        signal = {"session": session, "at": time.time() if now is None else now,
                  "message": str(payload.get("message") or "")[:200],
                  "project": Path(cwd.replace("\\", "/")).name if isinstance(cwd, str) else ""}
        self.waiting.pop(session, None)
        self.waiting[session] = signal
        while len(self.waiting) > MAX_SIGNALS:
            self.waiting.pop(next(iter(self.waiting)))
        for listener in self.listeners:
            listener(signal)
        return True

    def is_waiting(self, session: str, last_write: float) -> bool:
        signal = self.waiting.get(session)
        if signal is None:
            return False
        if last_write > signal["at"] + ANSWER_MARGIN_SECONDS:
            self.waiting.pop(session, None)
            return False
        return True


SIGNALS = Signals()


# ---------- instalação no settings.json ----------

def settings_path(projects_dir: Path | None = None) -> Path:
    """settings.json ao lado da pasta de projetos do config."""
    if projects_dir is None:
        projects_dir = load_config()["services"]["claude_code"]["projects_dir"]
    return Path(projects_dir).parent / "settings.json"


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError(f"{path} não contém um objeto JSON")
    return data


def _is_ours(hook: Any) -> bool:
    args = hook.get("args") if isinstance(hook, dict) else None
    return any(str(a).replace("\\", "/").endswith("tools/claude_hook.py") for a in args or [])


def _hooks_of(group: Any) -> list[Any]:
    return (group.get("hooks") or []) if isinstance(group, dict) else []


def _groups(data: dict[str, Any]) -> list[Any]:
    hooks = data.get("hooks")
    groups = hooks.get(EVENT) if isinstance(hooks, dict) else None
    return groups if isinstance(groups, list) else []


def _has_ours(data: dict[str, Any]) -> bool:
    return any(_is_ours(hook) for group in _groups(data) for hook in _hooks_of(group))


_cache: dict[Path, tuple[tuple[int, int], bool]] = {}


def is_installed(path: Path | None = None) -> bool:
    """Barato o bastante para cada coleta: só relê o arquivo quando ele muda."""
    try:
        path = path or settings_path()
        stamp = file_stamp(path)
        if path not in _cache or _cache[path][0] != stamp:
            _cache[path] = (stamp, _has_ours(_read(path)))
        return _cache[path][1]
    except (OSError, ValueError):
        return False


def _write(path: Path, data: dict[str, Any]) -> None:
    """Grava de uma vez só: uma falha no meio não pode estragar a config do Claude Code."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix="settings.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(tmp, path)
        _cache.pop(path, None)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _without_ours(data: dict[str, Any]) -> dict[str, Any]:
    """Tira só o hook do painel; o resto fica como está."""
    if not _has_ours(data):
        return data
    kept = []
    for group in _groups(data):
        hooks = _hooks_of(group)
        if any(map(_is_ours, hooks)):
            hooks = [h for h in hooks if not _is_ours(h)]
            if not hooks:
                continue
            group = {**group, "hooks": hooks}
        kept.append(group)
    if kept:
        data["hooks"][EVENT] = kept
    else:
        del data["hooks"][EVENT]
        if not data["hooks"]:
            del data["hooks"]
    return data


def uninstall(path: Path | None = None) -> None:
    path = path or settings_path()
    data = _read(path)
    if _has_ours(data):
        _write(path, _without_ours(data))


def install(path: Path | None = None) -> None:
    """Instala, ou atualiza os caminhos se o projeto mudou de pasta."""
    path = path or settings_path()
    data = _without_ours(_read(path))
    hooks = data.setdefault("hooks", {})
    if not isinstance(hooks, dict) or not isinstance(hooks.setdefault(EVENT, []), list):
        raise ValueError(f"formato inesperado em hooks de {path}")
    hooks[EVENT].append({
        "matcher": "|".join(WAITING_TYPES),
        "hooks": [{"type": "command", "command": pythonw().as_posix(),
                   "args": [HOOK_SCRIPT.as_posix()], "async": True, "timeout": 10}]})
    _write(path, data)


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "status"
    if action not in ("on", "off", "status"):
        sys.exit("uso: python -m app.claude_hook on|off|status")
    if action == "on":
        install()
    elif action == "off":
        uninstall()
    print(f"avisos do Claude Code: {'ligados' if is_installed() else 'desligados'}")
