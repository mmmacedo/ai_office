# Inicia o Escritorio Virtual 2D (rodar na raiz do repo, PowerShell)
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot
if (-not (Test-Path ".venv")) {
    py -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
}
# TODO (Fase 5): abrir o navegador automaticamente apos o servidor subir
.\.venv\Scripts\python.exe server.py
