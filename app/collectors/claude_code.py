"""Coletor das sessões do Claude Code (somente leitura).

Fonte: `projects_dir` (padrão ~/.claude/projects -> %USERPROFILE%\\.claude\\projects).
Cada projeto é uma pasta com arquivos de sessão `.jsonl` (um evento JSON por linha).

O formato não é documentado oficialmente. Eventos relevantes:
- {"type": "assistant", "message": {"content": [{"type": "tool_use", "id", "name", "input"}]}}
- {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id"}]}}
Outros tipos (cost-state, attachment, last-prompt, ...) são ignorados pela heurística.
"""
from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path
from typing import Any

from app.collectors._util import err_text

# Arquivo parado há mais que isso com tool_use pendente -> aguardando permissão
# (sobrescrevível por `waiting_after_seconds` no config).
WAITING_AFTER_SECONDS = 3.0
# Ferramentas que normalmente não pedem permissão: pendentes = ainda executando.
NO_PERMISSION_TOOLS = frozenset({
    "Read", "Grep", "Glob", "LS", "TodoWrite", "TodoRead", "Task", "Agent", "ToolSearch",
    "NotebookRead", "Skill", "update_plan",
})
TAIL_BYTES_PER_LINE = 4096
MAX_TASK_LEN = 80

# Campo do input mais descritivo por ferramenta.
TARGET_KEYS = ("file_path", "notebook_path", "path", "command", "pattern", "url", "query",
               "description", "prompt", "skill")


def find_latest_session(projects_dir: Path) -> Path | None:
    """Retorna o .jsonl modificado mais recentemente (qualquer projeto) ou None."""
    if projects_dir is None or not Path(projects_dir).is_dir():
        return None
    best: tuple[float, Path] | None = None
    for path in Path(projects_dir).glob("*/*.jsonl"):
        try:
            mtime = path.stat().st_mtime
        except OSError:
            continue
        if best is None or mtime > best[0]:
            best = (mtime, path)
    return best[1] if best else None


def read_tail_events(path: Path, max_lines: int = 50) -> list[dict[str, Any]]:
    """Lê as últimas linhas do .jsonl sem carregar o arquivo inteiro."""
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            want = max_lines * TAIL_BYTES_PER_LINE
            start = max(0, size - want)
            fh.seek(start)
            data = fh.read()
    except OSError:
        return []
    lines = data.split(b"\n")
    if start > 0:
        lines = lines[1:]  # primeira linha provavelmente cortada
    events: list[dict[str, Any]] = []
    for raw in lines[-max_lines:]:
        raw = raw.strip()
        if not raw:
            continue
        try:
            obj = json.loads(raw.decode("utf-8", "replace"))
        except ValueError:
            continue
        if isinstance(obj, dict):
            events.append(obj)
    return events


def _content(event: dict[str, Any]) -> list[dict[str, Any]]:
    msg = event.get("message")
    if not isinstance(msg, dict):
        return []
    content = msg.get("content")
    if isinstance(content, list):
        return [c for c in content if isinstance(c, dict)]
    return []


def _describe_tool(block: dict[str, Any]) -> str:
    name = str(block.get("name") or "ferramenta")
    if name.startswith("mcp__"):
        name = name.split("__")[-1]
    inp = block.get("input") if isinstance(block.get("input"), dict) else {}
    target = ""
    for key in TARGET_KEYS:
        value = inp.get(key)
        if isinstance(value, str) and value.strip():
            target = value.strip().splitlines()[0]
            if key in ("file_path", "notebook_path", "path"):
                target = Path(target.replace("\\", "/")).name or target
            break
    text = f"{name} {target}".strip()
    return text if len(text) <= MAX_TASK_LEN else text[: MAX_TASK_LEN - 1] + "…"


def infer_activity(events: list[dict[str, Any]], seconds_since_write: float,
                   idle_timeout: float,
                   waiting_after: float = WAITING_AFTER_SECONDS) -> dict[str, Any]:
    """Infere {"waiting_permission": bool, "active": bool, "current_task": str | None}.

    Heurística:
    - último tool_use do assistant sem tool_result correspondente e arquivo parado
      há > WAITING_AFTER_SECONDS -> waiting_permission=True;
    - escrita recente (< idle_timeout) -> active=True;
    - current_task: nome da última ferramenta + alvo (ex.: "Edit server.py").
    """
    pending: dict[str, dict[str, Any]] = {}
    last_tool: dict[str, Any] | None = None
    last_text: str | None = None
    for ev in events:
        etype = ev.get("type")
        if etype == "assistant":
            for block in _content(ev):
                if block.get("type") == "tool_use":
                    last_tool = block
                    if block.get("id"):
                        pending[str(block["id"])] = block
                elif block.get("type") == "text" and isinstance(block.get("text"), str):
                    last_text = block["text"]
        elif etype == "user":
            for block in _content(ev):
                if block.get("type") == "tool_result":
                    pending.pop(str(block.get("tool_use_id")), None)

    # Só o tool_use mais recente conta como "pendente" (anteriores podem ter
    # resultados fora da janela lida).
    tool_pending = bool(last_tool and str(last_tool.get("id")) in pending)
    tool_name = str((last_tool or {}).get("name") or "").split("__")[-1]
    waiting = (tool_pending and tool_name not in NO_PERMISSION_TOOLS
               and seconds_since_write > waiting_after)
    # ferramenta ainda executando também conta como trabalho
    active = seconds_since_write < idle_timeout or (tool_pending and not waiting)
    current_task = None
    if last_tool is not None:
        current_task = _describe_tool(last_tool)
    elif last_text:
        first = last_text.strip().splitlines()[0] if last_text.strip() else ""
        current_task = first[:MAX_TASK_LEN] or None
    return {"waiting_permission": waiting, "active": active, "current_task": current_task}


def _project_name(path: Path, events: list[dict[str, Any]]) -> str:
    for ev in reversed(events):
        cwd = ev.get("cwd")
        if isinstance(cwd, str) and cwd:
            return Path(cwd.replace("\\", "/")).name or cwd
    return path.parent.name


def _collect_sync(cfg: dict[str, Any]) -> dict[str, Any]:
    projects_dir = cfg.get("projects_dir")
    detail: dict[str, Any] = {"project": None, "last_activity_s": None, "current_task": None,
                              "waiting_permission": False, "active": False}
    session = find_latest_session(Path(projects_dir)) if projects_dir else None
    if session is None:
        return {"status": "offline", "detail": detail, "error": "nenhuma sessão encontrada"}
    since = max(0.0, time.time() - session.stat().st_mtime)
    offline_after = float(cfg.get("offline_after_seconds") or 1800)
    events = read_tail_events(session)
    detail["project"] = _project_name(session, events)
    detail["last_activity_s"] = int(since)
    if since > offline_after:
        return {"status": "offline", "detail": detail, "error": None}
    detail.update(infer_activity(
        events, since, float(cfg.get("idle_timeout_seconds") or 15),
        float(cfg.get("waiting_after_seconds") or WAITING_AFTER_SECONDS)))
    return {"status": "online", "detail": detail, "error": None}


async def collect(cfg: dict[str, Any]) -> dict[str, Any]:
    """Retorna {"status", "detail": {"project", "last_activity_s", "current_task",
    "waiting_permission"}, "error"}. Sem sessões -> status "offline"."""
    try:
        return await asyncio.to_thread(_collect_sync, cfg)
    except Exception as exc:  # noqa: BLE001
        return {"status": "offline", "detail": {}, "error": err_text(exc)}
