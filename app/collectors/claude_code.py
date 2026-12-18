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

from app import claude_hook
from app.collectors._util import err_text, file_stamp
from app.state import map_to_agent_state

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
MAX_SESSIONS = 4

# Campo do input mais descritivo por ferramenta.
TARGET_KEYS = ("file_path", "notebook_path", "path", "command", "pattern", "url", "query",
               "description", "prompt", "skill")


def find_sessions(projects_dir: Path | None) -> list[tuple[float, Path]]:
    """(mtime, .jsonl) de todas as sessões, da mais recente para a mais antiga."""
    if projects_dir is None or not Path(projects_dir).is_dir():
        return []
    found: list[tuple[float, Path]] = []
    for path in Path(projects_dir).glob("*/*.jsonl"):
        try:
            mtime = path.stat().st_mtime
        except OSError:
            continue
        found.append((mtime, path))
    return sorted(found, key=lambda item: item[0], reverse=True)


def find_latest_session(projects_dir: Path) -> Path | None:
    """Retorna o .jsonl modificado mais recentemente (qualquer projeto) ou None."""
    sessions = find_sessions(projects_dir)
    return sessions[0][1] if sessions else None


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


DONE_REASONS = ("end_turn", "stop_sequence", "max_tokens", "refusal")
# textos que o próprio Claude Code grava como "user" e que não iniciam um turno
NOT_A_TURN = ("[Request interrupted", "<local-command-", "<bash-")


def turn_state(events: list[dict[str, Any]]) -> tuple[str | None, str | None]:
    """(estado do turno, horário do último pedido): running | done | idle | None (não dá para saber)."""
    state: str | None = None
    prompt_at: str | None = None
    for ev in events:
        if ev.get("isSidechain") or ev.get("isMeta") or ev.get("isCompactSummary"):
            continue
        msg = ev.get("message") if isinstance(ev.get("message"), dict) else {}
        if ev.get("type") == "assistant":
            if msg.get("model") == "<synthetic>":  # erro da API, não uma resposta
                state = "idle"
            else:
                state = "done" if msg.get("stop_reason") in DONE_REASONS else "running"
        elif ev.get("type") == "user":
            raw = msg.get("content")
            blocks = _content(ev)
            text = raw if isinstance(raw, str) else next(
                (b["text"] for b in blocks if isinstance(b.get("text"), str)), "")
            text = text.strip()
            if text.startswith(NOT_A_TURN):
                state = "idle"
            elif any(b.get("type") == "tool_result" for b in blocks):
                state = "running"
            elif blocks or (text and not text.startswith("<system-reminder")):
                state, prompt_at = "running", str(ev.get("timestamp") or "") or None
    return state, prompt_at


def _project_name(path: Path, events: list[dict[str, Any]]) -> str:
    for ev in reversed(events):
        cwd = ev.get("cwd")
        if isinstance(cwd, str) and cwd:
            return Path(cwd.replace("\\", "/")).name or cwd
    return path.parent.name


_events_cache: dict[Path, tuple[tuple[int, int], list[dict[str, Any]]]] = {}


def _events(path: Path) -> list[dict[str, Any]]:
    """Eventos da sessão, relidos só quando o arquivo muda."""
    stamp = file_stamp(path)
    cached = _events_cache.get(path)
    if cached is None or cached[0] != stamp:
        cached = _events_cache[path] = (stamp, read_tail_events(path))
    return cached[1]


def _session_info(path: Path, mtime: float, now: float, cfg: dict[str, Any],
                  hooked: bool) -> dict[str, Any]:
    events = _events(path)
    since = max(0.0, now - mtime)
    activity = infer_activity(events, since, float(cfg.get("idle_timeout_seconds") or 15),
                              float(cfg.get("waiting_after_seconds") or WAITING_AFTER_SECONDS))
    if claude_hook.SIGNALS.is_waiting(path.stem, mtime):
        activity["waiting_permission"] = True
    elif hooked and activity["waiting_permission"]:
        # com o hook instalado, pendente sem aviso = ferramenta demorada, não permissão
        activity.update(waiting_permission=False, active=True)
    turn, prompt_at = turn_state(events)
    return {"id": path.stem, "turn": turn, "prompt_at": prompt_at, "project": _project_name(path, events), "last_activity_s": int(since),
            "agent_state": map_to_agent_state("claude_code", "online", activity).value, **activity}


def _collect_sync(cfg: dict[str, Any]) -> dict[str, Any]:
    projects_dir = cfg.get("projects_dir")
    detail: dict[str, Any] = {"project": None, "last_activity_s": None, "current_task": None,
                              "waiting_permission": False, "active": False,
                              "sessions_total": 0, "sessions": []}
    found = find_sessions(Path(projects_dir)) if projects_dir else []
    if not found:
        return {"status": "offline", "detail": detail, "error": "nenhuma sessão encontrada"}
    now = time.time()
    offline_after = float(cfg.get("offline_after_seconds") or 1800)
    recent = [(m, p) for m, p in found if now - m <= offline_after]
    for path in set(_events_cache) - {p for _, p in recent}:
        _events_cache.pop(path, None)
    if not recent:
        mtime, path = found[0]
        detail["project"] = _project_name(path, read_tail_events(path))
        detail["last_activity_s"] = int(now - mtime)
        return {"status": "offline", "detail": detail, "error": None}
    hooked = claude_hook.is_installed(claude_hook.settings_path(Path(projects_dir)))
    sessions = [_session_info(p, m, now, cfg, hooked) for m, p in recent]
    # quem espera o usuário primeiro, depois quem trabalha; empate: a mais recente
    sessions.sort(key=lambda s: (not s["waiting_permission"], not s["active"]))
    detail["sessions_total"] = len(sessions)
    detail["sessions"] = sessions[:max(1, int(cfg.get("max_sessions") or MAX_SESSIONS))]
    detail.update({k: sessions[0][k] for k in ("project", "last_activity_s", "current_task",
                                               "waiting_permission", "active")})
    return {"status": "online", "detail": detail, "error": None}


async def collect(cfg: dict[str, Any]) -> dict[str, Any]:
    """Retorna {"status", "detail": {"project", "last_activity_s", "current_task",
    "waiting_permission"}, "error"}. Sem sessões -> status "offline"."""
    try:
        return await asyncio.to_thread(_collect_sync, cfg)
    except Exception as exc:  # noqa: BLE001
        return {"status": "offline", "detail": {}, "error": err_text(exc)}
