# ROADMAP — Escritório Virtual 2D de Agentes de IA

> Marque `[x]` ao concluir. Trabalhe na ordem das fases. Cada fase termina com `pytest` verde e um commit.
> Plataforma de execução: **Windows 10/11** (desktop principal). Ver `CLAUDE.md` para as regras.

## Metas do projeto
1. **Visibilidade:** ver em tempo real, num só lugar, quem está usando a GPU (VRAM por serviço/processo) e o estado de cada agente (Claude Code, Ollama, llama.cpp, ComfyUI, Docker).
2. **Controle:** ligar, liberar VRAM e desligar cada serviço com um clique, sem abrir terminais e sem duplicar processos.
3. **Robustez:** painel nunca quebra se um serviço estiver fora; processos iniciados pelo painel sobrevivem ao painel reiniciar.
4. **Diversão:** apresentação como escritório 2D em recorte de papel, com personagens que mudam de sala conforme o estado.
5. **Segurança local:** só `127.0.0.1`; ações destrutivas (kill de PID, controle Docker) podem ser desligadas no `config.json`.

---

## Fase 0 — Setup no Windows
**Meta:** repositório rodando o esqueleto no desktop principal.
- [x] Clonar o repositório no desktop Windows.
- [x] Instalar Python 3.11+ (`py --version`).
- [x] `py -m venv .venv` e `.\.venv\Scripts\pip install -r requirements.txt`.
- [x] Ajustar `config.json`: caminhos reais do ComfyUI, do llama.cpp e do modelo `.gguf` (o llama-server é o mesmo do projeto `eva`, porta 8130).
- [ ] ComfyUI portable? Trocar `start_command` para `python_embeded\python.exe -s ComfyUI\main.py --listen 127.0.0.1 --port 8188` e ajustar `working_dir`.
- [ ] Conferir ferramentas: `nvidia-smi`, `ollama --version`, `docker version`, `llama-server.exe --version`.
- [x] Conferir `%USERPROFILE%\.claude\projects` existe (Claude Code instalado no Windows) e copiar 2–3 `.jsonl` reais (sem dados sensíveis) para `tests/fixtures/claude_sessions/`. *(formato validado com sessões reais; fixtures são sintéticas para não expor dados)*
- [x] `pytest` roda (todos skip) e `python -m py_compile server.py` passa.

## Fase 1 — Back-end & Telemetria
**Meta:** `GET /api/status` e `WS /ws` entregam o Snapshot completo (contrato em `app/models.py`) a cada `poll_interval_seconds`, com serviços offline reportados sem exceção.
- [x] `app/config.py`: `expand_path`, `load_config` (defaults + expansão), `service_port`.
- [x] `app/collectors/system.py`: RAM via psutil.
- [x] `app/collectors/gpu.py`: parsers CSV + `collect` (nvidia-smi ausente → `unavailable`). Testar com `tests/fixtures/nvidia_smi_*.csv`.
- [x] `app/collectors/ollama.py`: `/api/ps` (modelos + VRAM).
- [x] `app/collectors/llamacpp.py`: `/health`, `/slots`, fallback por processo.
- [x] `app/collectors/comfyui.py`: `/queue`, `/system_stats`.
- [x] `app/collectors/docker_svc.py`: SDK via `asyncio.to_thread` + fallback CLI; Docker Desktop fechado → `offline`.
- [x] `app/collectors/claude_code.py`: sessão mais recente, tail do `.jsonl`, heurística working/waiting/idle (validar com sessões reais).
- [x] `app/state.py`: `map_to_agent_state`.
- [x] `app/collectors/__init__.py`: `collect_all` com `asyncio.gather`.
- [x] `server.py`: `lifespan`, `polling_loop`, `Broadcaster`, `/api/status`, `/ws`.
- [x] Testes: `test_config`, `test_gpu`, `test_state`, `test_collectors_offline` (tudo offline → snapshot válido), `test_claude_code`.
- [x] Validação manual: abrir `http://127.0.0.1:8765/api/status` com serviços ligados/desligados.
- **Pronto quando:** derrubar qualquer serviço muda seu status para `offline` no próximo ciclo sem stack trace no console.

## Fase 2 — Lifecycle Manager (Start / Unload / Stop)
**Meta:** controlar todos os serviços via rotas POST, de forma idempotente e segura no Windows.
- [x] `app/lifecycle.py`: `split_command`, `find_processes` (match por nome sem `.exe` + cmdline + cwd).
- [x] `is_running` (URL responde OU processo existe).
- [x] `start_service`: idempotente; `Popen` com `CREATE_NEW_PROCESS_GROUP | DETACHED_PROCESS | CREATE_NO_WINDOW`; log em `logs/<svc>.log`.
- [x] `terminate_tree` + `stop_service`: terminate → espera `stop_grace_seconds` → kill (inclui filhos).
- [x] `ollama_unload` (`keep_alive: 0` em cada modelo) e `comfyui_free`.
- [x] Docker: `control` (start/stop/restart) e `logs`, respeitando `allow_control_from_ui`.
- [x] GPU: `/api/gpu/processes` e `/api/gpu/kill/{pid}` (só PIDs do nvidia-smi; respeita `allow_kill_from_ui`).
- [x] Rotas em `server.py` retornando `ControlResponse`.
- [x] Testes com psutil/subprocess/httpx mockados: idempotência, escalonamento terminate→kill, PID fora da lista → `forbidden`.
- [x] Validação manual: iniciar ComfyUI pelo painel, fechar o painel (Ctrl+C) e confirmar que o ComfyUI continua de pé; derrubar e conferir VRAM liberada no `nvidia-smi`.
- **Pronto quando:** clicar "start" 2× não cria dois processos e "stop" libera a VRAM.

## Fase 3 — Front-end interativo (placeholders)
**Meta:** escritório 2D funcional com formas/emoji no lugar dos sprites.
- [x] Layout das 5 zonas em CSS grid (`static/style.css`), estilo recorte de papel.
- [x] `connectWS` com reconexão e indicador no HUD.
- [x] `render(snapshot)`: personagem na sala (WORKING), em pé com `!` (WAITING_USER), na Copa (IDLE), sala apagada (OFFLINE).
- [x] Transição animada do personagem entre sala e Copa.
- [x] Painel contextual por sala com botões Ligar (verde) / Limpar VRAM (amarelo) / Desligar (vermelho), desabilitados conforme o estado; toast com o `result`.
- [x] Racks Ollama/llama.cpp com LEDs e etiqueta da porta.
- [x] Doca: contêineres coloridos (verde running / cinza exited) + Start/Stop/Restart + modal de logs.
- [x] Monitor de parede: barras VRAM e RAM estilo RPG; clique abre modal de PIDs com "matar" (com confirmação).
- [x] Sala de Guerra: tarefa atual do Claude Code e alerta de permissão.
- **Pronto quando:** dá para operar todos os serviços só pelo navegador.

## Fase 4 — Assets finais
**Meta:** visual final em recorte de papel.
- [x] Gerar os cenários `room_*.jpg` (um por sala, para o layout continuar responsivo; substituem o `background.png` único), os móveis e os sprites `agent_*.png` com `PROMPTS_COMFYUI.md`.
- [x] Remover o fundo (BiRefNet), exportar PNG com transparência, salvar em `static/assets/`.
- [x] Variações por estado feitas em CSS com um único sprite (atrás da mesa / em pé / com caneca).
- [x] Trocar placeholders por sprites; ajustar posições.

## Fase 5 — Conveniência no Windows (opcional)
- [x] `run.ps1` completo (cria a venv, sobe o server e abre o navegador).
- [x] `run.bat` de duplo clique (chama o `run.ps1` com `-ExecutionPolicy Bypass`).
- [x] Atalho na pasta Inicializar (`app/autostart.py`).
- [x] Ícone na bandeja (`tray.pyw`, `pystray`).

## Fase 6 — Além do previsto
- [x] Modos de GPU com um clique (`app/control.py`) e aviso de VRAM insuficiente.
- [x] Proteção ao desligar: confirma se ocupado e só encerra o processo da porta configurada.
- [x] Aviso do Windows quando o Claude Code espera o usuário (`app/claude_hook.py`, `tools/claude_hook.py`).
- [x] Um personagem por sessão do Claude Code.
- [x] Liberação automática da VRAM do ComfyUI parado (`app/autofree.py`).
- [x] Histórico da última hora (`app/history.py`, `static/history.js`).
- [x] Containers agrupados por projeto do Compose.
- [x] CI no GitHub Actions (Windows, Python 3.11 e 3.12).
- [x] Processos do Windows protegidos na lista da GPU.
- [x] Falha ao ligar detectada na hora (`app/starts.py`) e logs dos serviços no painel (`app/service_logs.py`).
- [x] Aviso de trabalho concluído e modo silencioso (`app/notices.py`).
