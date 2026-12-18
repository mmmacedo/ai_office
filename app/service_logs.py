"""Leitura do fim dos logs dos serviços (`logs_dir/<serviço>.log`)."""
from __future__ import annotations

import os
import re
from pathlib import Path

MAX_BYTES = 256 * 1024
MAX_LINES = 2000
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def log_path(logs_dir: Path, service: str) -> Path:
    return Path(logs_dir) / f"{service}.log"


def clean(text: str) -> str:
    """Tira cores do terminal; de uma barra de progresso (`\\r`) fica só o último estado."""
    lines = ANSI_RE.sub("", text).replace("\r\n", "\n").split("\n")
    return "\n".join(line.rstrip("\r").rsplit("\r", 1)[-1].rstrip() for line in lines)


def tail(path: Path, lines: int = 200, start: int = 0) -> str:
    """Últimas `lines` linhas a partir do byte `start`, sem carregar o arquivo inteiro."""
    with open(path, "rb") as fh:
        size = fh.seek(0, os.SEEK_END)
        begin = max(start if start <= size else 0, size - MAX_BYTES)
        fh.seek(begin)
        data = fh.read()
    if begin > start:
        data = data.partition(b"\n")[2]  # primeira linha provavelmente cortada
    kept = clean(data.decode("utf-8", "replace")).strip("\n").split("\n")
    return "\n".join(kept[-max(1, min(lines, MAX_LINES)):])
