"""Coletor do ComfyUI: /queue, /system_stats, último render (/api/jobs ou /history)
e progresso (WebSocket, ver comfyui_ws)."""
from __future__ import annotations

import asyncio
from typing import Any
from urllib.parse import urlencode

import httpx

from app.collectors import comfyui_ws
from app.collectors._util import err_text
from app.config import service_port

MB = 1024 * 1024
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")
VIDEO_EXT = (".mp4", ".webm", ".mov", ".mkv")


def media_kind(filename: str) -> str | None:
    """"image" | "video" | None, pela extensão."""
    name = (filename or "").lower()
    if name.endswith(IMAGE_EXT):
        return "image"
    if name.endswith(VIDEO_EXT):
        return "video"
    return None


def build_output(url: str, item: dict[str, Any], prompt_id: Any = None) -> dict[str, Any] | None:
    """Item de saída do ComfyUI ({filename, subfolder, type}) -> last_output do detail."""
    filename = item.get("filename") if isinstance(item, dict) else None
    if not filename:
        return None
    query = urlencode({"filename": filename, "subfolder": item.get("subfolder") or "",
                       "type": item.get("type") or "output"})
    return {"filename": filename, "subfolder": item.get("subfolder") or "",
            "type": item.get("type") or "output", "kind": media_kind(filename),
            "prompt_id": prompt_id, "url": f"{url}/view?{query}"}


def output_from_jobs(url: str, data: Any) -> dict[str, Any] | None:
    """Resposta de GET /api/jobs?status=completed&limit=1 -> last_output."""
    jobs = (data or {}).get("jobs") if isinstance(data, dict) else None
    for job in jobs or []:
        preview = job.get("preview_output") if isinstance(job, dict) else None
        if preview:
            return build_output(url, preview, job.get("id"))
    return None


def output_from_history(url: str, data: Any) -> dict[str, Any] | None:
    """Resposta de GET /history?max_items=1 (ComfyUI antigo) -> last_output.

    Prefere imagens com type "output"; senão a primeira pré-visualização (temp)."""
    if not isinstance(data, dict):
        return None
    for prompt_id, entry in reversed(list(data.items())):
        outputs = (entry or {}).get("outputs") or {}
        fallback = None
        for node_out in outputs.values():
            if not isinstance(node_out, dict):
                continue
            for items in node_out.values():
                if not isinstance(items, list):
                    continue
                for item in items:
                    if not isinstance(item, dict) or not media_kind(item.get("filename", "")):
                        continue
                    if item.get("type") == "output":
                        return build_output(url, item, prompt_id)
                    fallback = fallback or item
        if fallback:
            return build_output(url, fallback, prompt_id)
    return None


async def _last_output(client: httpx.AsyncClient, url: str) -> dict[str, Any] | None:
    try:
        r = await client.get(f"{url}/api/jobs", params={"status": "completed", "limit": 1})
        if r.status_code == 200:
            return output_from_jobs(url, r.json())
        r = await client.get(f"{url}/history", params={"max_items": 1})
        if r.status_code == 200:
            return output_from_history(url, r.json())
    except Exception:  # noqa: BLE001 - miniatura é opcional
        pass
    return None


async def collect(cfg: dict[str, Any], client: httpx.AsyncClient,
                  watcher: comfyui_ws.ProgressWatcher | None = None) -> dict[str, Any]:
    """Retorna {"status", "detail": {"url", "port", "queue_running", "queue_pending",
    "vram_used_mb", "vram_total_mb", "progress", "progress_steps", "last_output"}, "error"}."""
    url = (cfg.get("url") or "").rstrip("/")
    watcher = watcher or comfyui_ws.WATCHER
    detail: dict[str, Any] = {"url": url, "port": service_port(url), "queue_running": 0,
                              "queue_pending": 0, "vram_used_mb": None, "vram_total_mb": None,
                              "progress": None, "progress_steps": None, "last_output": None}
    try:
        q_resp, s_resp, last = await asyncio.gather(
            client.get(f"{url}/queue"), client.get(f"{url}/system_stats"),
            _last_output(client, url), return_exceptions=True)
        if isinstance(q_resp, Exception):
            raise q_resp
        q_resp.raise_for_status()
        queue = q_resp.json() or {}
        detail["queue_running"] = len(queue.get("queue_running") or [])
        detail["queue_pending"] = len(queue.get("queue_pending") or [])
        if not isinstance(s_resp, Exception) and s_resp.status_code == 200:
            devices = (s_resp.json() or {}).get("devices") or []
            if devices:
                total = devices[0].get("vram_total") or 0
                free = devices[0].get("vram_free") or 0
                detail["vram_total_mb"] = int(total // MB)
                detail["vram_used_mb"] = int(max(total - free, 0) // MB)
        if isinstance(last, dict):
            detail["last_output"] = last
        prog = watcher.progress()
        if prog and detail["queue_running"] > 0:
            detail["progress"] = round(prog["fraction"], 3)
            detail["progress_steps"] = f"{prog['value']}/{prog['max']}"
        return {"status": "online", "detail": detail, "error": None}
    except Exception as exc:  # noqa: BLE001
        return {"status": "offline", "detail": detail, "error": err_text(exc)}
