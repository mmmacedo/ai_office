# Escritório Virtual 2D de Agentes de IA

Painel local (FastAPI + HTML/JS) em forma de escritório 2D em recorte de papel para monitorar e controlar Claude Code, Ollama, llama.cpp, ComfyUI e containers Docker, com a VRAM da GPU em tempo real.

> **Status:** Fases 1–5 implementadas. Ver [`ROADMAP.md`](ROADMAP.md).

## Rodar (Windows)
```powershell
git clone <url-do-repo> office_ai
cd office_ai
# edite config.json (caminhos C:/CAMINHO/PARA/...)
.\run.ps1            # ou duplo clique em run.bat
```
O navegador abre sozinho em `http://<server.host>:<server.port>` (padrão http://127.0.0.1:8765).
Se a porta estiver ocupada, troque `server.port` no `config.json`.

### Ícone na bandeja
```powershell
.\run.ps1 -Tray
```
Roda sem janela, com ícone perto do relógio. Clique abre o painel; passe o mouse para ver a VRAM. Botão direito: abrir logs, **Iniciar com o Windows** e sair (os serviços ligados continuam rodando).

O início com o Windows é um atalho na pasta Inicializar, sem precisar de administrador. Pelo terminal: `.\.venv\Scripts\python.exe -m app.autostart on` (ou `off`, `status`). Se mover a pasta do projeto, desligue e ligue de novo. Erros do painel ficam em `logs/painel.log`.

## Como usar
- Clique numa sala ou rack para abrir o painel: **Ligar** (verde), **Limpar VRAM / Descarregar** (amarelo), **Desligar** (vermelho).
- Clique num container da Doca para Iniciar / Reiniciar / Parar ou ver os logs.
- Clique no monitor da Copa para ver os PIDs na GPU e encerrar um processo travado (pede confirmação).
- Personagens: na mesa = trabalhando; em pé com `!` = Claude Code aguardando permissão; no sofá da Copa = serviço de pé com VRAM livre; sumido e sala apagada = fora do ar.
- Controle do Docker e kill de PID podem ser desligados no `config.json` (`allow_control_from_ui`, `allow_kill_from_ui`).

- O interruptor na parede liga o serviço; com a luz acesa, abre os controles.

## Configurar um serviço (`config.json`)
- `start_command` aceita texto ou lista (use lista se houver espaços nos caminhos). `%VAR%` e `~` são expandidos.
- `env` ajusta variáveis de ambiente do serviço; `null` remove. O ComfyUI usa `"SSLKEYLOGFILE": null` porque o Avast injeta essa variável e derruba o Python dele (`no OPENSSL_Applink`).
- Se um serviço não subir, veja `logs/<servico>.log`.

## Testes
```powershell
.\.venv\Scripts\python.exe -m pytest
```

## Documentos
- [`CLAUDE.md`](CLAUDE.md): regras técnicas e endpoints (contexto do Claude Code).
- [`ARCHITECTURE.md`](ARCHITECTURE.md): visual, salas, estados e o contrato JSON.
- [`ROADMAP.md`](ROADMAP.md): metas e tarefas por fase.
- [`PROMPTS_COMFYUI.md`](PROMPTS_COMFYUI.md): prompts dos assets.
