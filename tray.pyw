"""Duplo clique: abre o painel com ícone na bandeja, sem janela de console.

    tray.pyw               sobe o painel e abre o navegador
    tray.pyw --no-browser  só sobe o painel (usado no início com o Windows)
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))

from app.tray import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
