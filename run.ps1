# Inicia o Escritorio Virtual 2D (PowerShell, na raiz do repo).
#   .\run.ps1             -> cria a venv se preciso, sobe o servidor e abre o navegador
#   .\run.ps1 -NoBrowser  -> so sobe o servidor
#   .\run.ps1 -Tray       -> roda com icone na bandeja, sem janela
param([switch]$NoBrowser, [switch]$Tray)
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host "Criando a venv e instalando dependencias..."
    py -m venv .venv
    & $python -m pip install -r requirements.txt
}

if ($Tray) {
    # venv antiga pode nao ter as dependencias da bandeja
    & $python -c "import importlib.util as u, sys; sys.exit(not (u.find_spec('pystray') and u.find_spec('PIL')))"
    if ($LASTEXITCODE -ne 0) { & $python -m pip install -r requirements.txt }
    $trayArgs = @('tray.pyw')
    if ($NoBrowser) { $trayArgs += '--no-browser' }
    Start-Process -FilePath (Join-Path $PSScriptRoot ".venv\Scripts\pythonw.exe") -ArgumentList $trayArgs -WorkingDirectory $PSScriptRoot
    return
}

# host/porta vem do config.json (nada hardcoded)
$cfg = Get-Content -Raw -Encoding UTF8 "config.json" | ConvertFrom-Json
$hostName = if ($cfg.server.host) { $cfg.server.host } else { "127.0.0.1" }
$port = if ($cfg.server.port) { $cfg.server.port } else { 8000 }
$url = "http://${hostName}:${port}/"

if (-not $NoBrowser) {
    # espera o servidor responder (ate ~30s) e abre o navegador padrao
    Start-Job -ArgumentList $url -ScriptBlock {
        param($u)
        for ($i = 0; $i -lt 60; $i++) {
            try {
                Invoke-WebRequest -Uri "${u}api/status" -UseBasicParsing -TimeoutSec 2 | Out-Null
                Start-Process $u
                return
            } catch { Start-Sleep -Milliseconds 500 }
        }
    } | Out-Null
}

Write-Host "Escritorio em $url (Ctrl+C para parar; servicos iniciados pelo painel continuam rodando)"
& $python server.py
