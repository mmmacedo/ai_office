"""Iniciar com o Windows: atalho (.lnk) na pasta Inicializar do usuário, sem administrador."""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
from pathlib import Path

from app.config import PROJECT_ROOT

IS_WINDOWS = os.name == "nt"
SHORTCUT_NAME = "Escritorio Virtual.lnk"
TRAY_SCRIPT = PROJECT_ROOT / "tray.pyw"
CSIDL_STARTUP = 0x0007

# Valores chegam por variável de ambiente: caminhos com aspas ou `$` não viram código.
_CREATE_PS = (
    "$ErrorActionPreference='Stop';"
    "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:OFFICE_LNK);"
    "$s.TargetPath=$env:OFFICE_EXE;$s.Arguments=$env:OFFICE_ARGS;"
    "$s.WorkingDirectory=$env:OFFICE_DIR;$s.Description='Escritorio Virtual 2D';$s.Save()"
)


def startup_dir() -> Path:
    """Pasta Inicializar (respeita redirecionamento feito pelo usuário)."""
    if not IS_WINDOWS:
        raise OSError("iniciar com o sistema só é suportado no Windows")
    buf = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, CSIDL_STARTUP, None, 0, buf) != 0:
        raise OSError("pasta Inicializar não encontrada")
    return Path(buf.value)


def shortcut_path() -> Path:
    return startup_dir() / SHORTCUT_NAME


def pythonw() -> Path:
    """Python sem janela de console, do mesmo ambiente que está rodando."""
    exe = Path(sys.executable)
    candidate = exe.with_name("pythonw.exe")
    return candidate if candidate.is_file() else exe


def is_enabled() -> bool:
    try:
        return shortcut_path().is_file()
    except OSError:
        return False


def enable() -> Path:
    """Cria (ou atualiza) o atalho. No logon o painel sobe sem abrir o navegador."""
    link = shortcut_path()
    env = {**os.environ, "OFFICE_LNK": str(link), "OFFICE_EXE": str(pythonw()),
           "OFFICE_ARGS": f'"{TRAY_SCRIPT}" --no-browser', "OFFICE_DIR": str(PROJECT_ROOT)}
    done = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _CREATE_PS],
                          env=env, capture_output=True, timeout=30, stdin=subprocess.DEVNULL,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if done.returncode != 0 or not link.is_file():
        raise OSError("não foi possível criar o atalho: "
                      + done.stderr.decode("utf-8", "replace").strip()[:200])
    return link


def disable() -> None:
    shortcut_path().unlink(missing_ok=True)


if __name__ == "__main__":  # python -m app.autostart on|off|status
    action = sys.argv[1] if len(sys.argv) > 1 else "status"
    if action not in ("on", "off", "status"):
        sys.exit("uso: python -m app.autostart on|off|status")
    if action == "on":
        enable()
    elif action == "off":
        disable()
    print(f"iniciar com o Windows: {'ligado' if is_enabled() else 'desligado'}")
