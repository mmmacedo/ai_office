# Escritório Virtual 2D de Agentes de IA

Painel local (FastAPI + HTML/JS) em forma de escritório 2D em recorte de papel para monitorar e controlar Claude Code, Ollama, llama.cpp, ComfyUI e containers Docker, com a VRAM da GPU em tempo real.

> **Status:** esqueleto. A implementação segue o [`ROADMAP.md`](ROADMAP.md).

## Rodar (Windows)
```powershell
git clone <url-do-repo> office_ai
cd office_ai
# edite config.json (caminhos C:/CAMINHO/PARA/...)
.\run.ps1
```
Depois abra http://127.0.0.1:8000.

## Documentos
- [`CLAUDE.md`](CLAUDE.md): regras técnicas e endpoints (contexto do Claude Code).
- [`ARCHITECTURE.md`](ARCHITECTURE.md): visual, salas, estados e o contrato JSON.
- [`ROADMAP.md`](ROADMAP.md): metas e tarefas por fase.
- [`PROMPTS_COMFYUI.md`](PROMPTS_COMFYUI.md): prompts dos assets.
