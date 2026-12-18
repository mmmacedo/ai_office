# Escritório Virtual 2D de Agentes de IA

Painel local (FastAPI + HTML/JS) em forma de escritório 2D em recorte de papel para monitorar e controlar Claude Code, Ollama, llama.cpp, ComfyUI e containers Docker, com a VRAM da GPU em tempo real.

> **Status:** Fases 1–3 e 5 (run.ps1/run.bat) implementadas; Fase 4 (sprites finais) pendente. Ver [`ROADMAP.md`](ROADMAP.md).

## Rodar (Windows)
```powershell
git clone <url-do-repo> office_ai
cd office_ai
# edite config.json (caminhos C:/CAMINHO/PARA/...)
.\run.ps1            # ou duplo clique em run.bat
```
O navegador abre sozinho em `http://<server.host>:<server.port>` (padrão http://127.0.0.1:8765).
Se a porta estiver ocupada, troque `server.port` no `config.json`.

## Como usar
- Clique numa sala ou rack para abrir o painel: **Ligar** (verde), **Limpar VRAM / Descarregar** (amarelo), **Desligar** (vermelho).
- Clique num container da Doca para Iniciar / Reiniciar / Parar ou ver os logs.
- Clique no monitor da Copa para ver os PIDs na GPU e encerrar um processo travado (pede confirmação).
- Personagens: na mesa = trabalhando; em pé com `!` = Claude Code aguardando permissão; no sofá da Copa = serviço de pé com VRAM livre; sumido e sala apagada = fora do ar.
- Controle do Docker e kill de PID podem ser desligados no `config.json` (`allow_control_from_ui`, `allow_kill_from_ui`).

## Testes
```powershell
.\.venv\Scripts\python.exe -m pytest
```

## Documentos
- [`CLAUDE.md`](CLAUDE.md): regras técnicas e endpoints (contexto do Claude Code).
- [`ARCHITECTURE.md`](ARCHITECTURE.md): visual, salas, estados e o contrato JSON.
- [`ROADMAP.md`](ROADMAP.md): metas e tarefas por fase.
- [`PROMPTS_COMFYUI.md`](PROMPTS_COMFYUI.md): prompts dos assets.
