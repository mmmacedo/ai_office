"""Histórico em memória da última hora: VRAM, temperatura, estado dos serviços e eventos."""
from __future__ import annotations

import time
from collections import deque
from typing import Any

WINDOW_SECONDS = 3600
SAMPLE_SECONDS = 10
JUMP_MB = 2048  # variação entre amostras que vira evento
NAMES = {"ollama": "Ollama", "llamacpp": "llama.cpp", "comfyui": "ComfyUI"}


class History:
    def __init__(self, window: float = WINDOW_SECONDS, every: float = SAMPLE_SECONDS) -> None:
        self.window, self.every = window, every
        self.samples: deque[dict[str, Any]] = deque(maxlen=int(window / every) + 1)
        self.events: deque[dict[str, Any]] = deque(maxlen=100)
        self._status: dict[str, str] = {}
        self._pids: dict[int, str] = {}

    def note(self, text: str, now: float | None = None) -> None:
        self.events.append({"t": int(now if now is not None else time.time()), "text": text})

    def observe(self, snapshot: dict[str, Any], now: float | None = None) -> None:
        """Chamado a cada coleta; guarda uma amostra a cada `every` segundos."""
        now = time.time() if now is None else now
        agents = snapshot.get("agents") or {}
        for name, label in NAMES.items():
            status = (agents.get(name) or {}).get("status")
            before = self._status.get(name)
            if before is not None and status != before and "online" in (status, before):
                self.note(f"{label} {'ligou' if status == 'online' else 'saiu do ar'}", now)
            if status is not None:
                self._status[name] = status
        if self.samples and now - self.samples[-1]["t"] < self.every:
            return
        gpu = (snapshot.get("hardware") or {}).get("gpu") or {}
        first = (gpu.get("gpus") or [{}])[0]
        used = first.get("vram_used_mb")
        pids = {p["pid"]: p["name"] for p in gpu.get("processes") or []}
        previous = self.samples[-1]["vram_used_mb"] if self.samples else None
        if used is not None and previous is not None and abs(used - previous) >= JUMP_MB:
            up = used > previous
            here, there = (pids, self._pids) if up else (self._pids, pids)
            changed = sorted({name for pid, name in here.items() if pid not in there})
            who = f" ({'novo' if up else 'saiu'}: {', '.join(changed[:3])})" if changed else ""
            self.note(f"VRAM {'subiu' if up else 'caiu'} {abs(used - previous) / 1024:.1f} GB{who}", now)
        self._pids = pids
        self.samples.append({
            "t": int(now), "vram_used_mb": used, "vram_total_mb": first.get("vram_total_mb"),
            "temperature_c": first.get("temperature_c"),
            "utilization_pct": first.get("utilization_pct"),
            "agents": {n: (agents.get(n) or {}).get("agent_state", "OFFLINE") for n in NAMES}})

    def dump(self, now: float | None = None) -> dict[str, Any]:
        since = (time.time() if now is None else now) - self.window
        return {"window_s": int(self.window), "interval_s": int(self.every),
                "samples": [s for s in self.samples if s["t"] >= since],
                "events": [e for e in self.events if e["t"] >= since]}
