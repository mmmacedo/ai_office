# CLAUDE.md - Escritório Virtual 2D de Agentes de IA

## Visão Geral do Projeto
Aplicação web local que funciona como um **escritório virtual interativo em 2D (estilo recorte de papel / construction paper)** para monitorar e controlar o ciclo de vida completo (Iniciar, Descarregar VRAM e Derrubar) de ferramentas de IA e containers Docker rodando localmente.

- **Plataforma-alvo:** Windows 10/11 (desktop principal com GPU NVIDIA), Python 3.11+, PowerShell.
- Código deve funcionar em Windows primeiro; ramos POSIX (Linux/macOS) são fallback opcional.

## Como trabalhar neste repo
1. Leia `ROADMAP.md` e trabalhe **na ordem das fases**. Ao concluir uma tarefa, marque o checkbox `[x]`.
2. Leia `ARCHITECTURE.md` para visual, estados dos agentes e o **contrato JSON do `/ws`** (fonte da verdade em `app/models.py`).
3. Os arquivos em `app/`, `server.py`, `tests/` e `static/` são **stubs** com assinaturas e `TODO (Fase N)`. Mantenha as assinaturas públicas, a menos que haja motivo e o contrato seja atualizado nos dois lados (back e front).
4. Rode `pytest` após cada fase. Testes nunca dependem de GPU, Docker ou serviços reais (use mocks).

## Stack Tecnológica
- **Back-end:** Python 3.11+ com FastAPI, Uvicorn e WebSockets (`fastapi`, `uvicorn`, `websockets`, `psutil`, `httpx`, `docker`).
- **Front-end:** HTML5, CSS3 e JavaScript puro (ou HTML5 Canvas) sem build, servido pelo FastAPI a partir de `static/`.
- **Monitoramento de Hardware:** `nvidia-smi` (vem no PATH com o driver NVIDIA no Windows) via subprocesso assíncrono, para VRAM total/usada e processos ativos na GPU. Se `nvidia-smi` não existir → GPU com status `"unavailable"`, sem exceção.

## Regras Críticas de Configuração e Processos
1. **NUNCA hardcode portas, URLs, caminhos ou comandos.** Leia tudo de `config.json` via `app/config.py`.
2. **Caminhos:** sempre `pathlib.Path` + `os.path.expandvars` + `os.path.expanduser` (aceitar `~`, `%USERPROFILE%` e barras `/` ou `\`).
3. **Prevenção de Duplicidade (Idempotência):** antes de executar `start_command`, verifique se a URL/porta já responde **ou** se já existe processo cujo nome/`cmdline` casa com `process_match`. Se sim, retorne `already_running` sem iniciar outro.
4. **Identificação de processos:** compare nome **sem `.exe`** e case-insensitive, e para scripts Python (ComfyUI = `python.exe ... main.py`) use a `cmdline` + `cwd`/`working_dir`. Nunca mate processos só por nome genérico como `python.exe`.
5. **Execução em Background Desacoplada (Windows):**
   ```python
   flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS | subprocess.CREATE_NO_WINDOW
   subprocess.Popen(args, cwd=working_dir, stdout=log, stderr=subprocess.STDOUT,
                    stdin=subprocess.DEVNULL, creationflags=flags, close_fds=True)
   ```
   - Em POSIX (fallback): `start_new_session=True`.
   - `start_command` é string no config: divida com `shlex.split(cmd, posix=False)` no Windows (ou aceite lista). Não use `shell=True`.
   - stdout/stderr vão para `logs/<servico>.log` (pasta de `logs_dir` no config), para o processo não morrer nem travar se o painel reiniciar.
6. **Encerramento Limpo:** no Windows não existe SIGTERM real. Use `psutil`:
   - pegue o processo + `children(recursive=True)`; chame `terminate()` em todos; `psutil.wait_procs(procs, timeout=5)`; nos que sobrarem, `kill()`.
   - Para Ollama, prefira primeiro descarregar modelos (`unload`) e depois encerrar `ollama.exe` e `ollama app.exe` se configurado.
7. **Docker Desktop:** `docker.from_env()` usa o named pipe `npipe:////./pipe/docker_engine` automaticamente. Se o Docker Desktop estiver fechado → status `"offline"`, sem exceção. Fallback CLI: `docker ps -a --format "{{json .}}"`.

## Serviços Locais e Endpoints de Controle

1. **Claude Code (`services.claude_code`):**
   - Monitora as sessões em `projects_dir` (padrão `~/.claude/projects` → `%USERPROFILE%\.claude\projects`), lendo o fim dos `.jsonl` mais recentes para inferir: trabalhando, aguardando permissão ou idle (sem escrita há `idle_timeout_seconds`).
   - Somente leitura; sem controle de lifecycle.
2. **Ollama (`services.ollama`):**
   - Status: `GET {url}/api/ps` (modelos carregados + VRAM por modelo).
   - **Iniciar:** `POST /api/control/ollama/start` (roda `start_command`).
   - **Descarregar VRAM (Soft):** `POST /api/control/ollama/unload` → para cada modelo em `/api/ps`, `POST {url}/api/generate` com `{"model": "<modelo>", "keep_alive": 0}`.
   - **Derrubar Serviço (Hard):** `POST /api/control/ollama/stop`.
3. **llama.cpp / Locally Uncensored (`services.llamacpp`):**
   - Status: `GET {url}/health` e `GET {url}/slots` (fallback: processo `llama-server` via psutil).
   - **Iniciar:** `POST /api/control/llamacpp/start` (roda `start_command` em `working_dir`).
   - **Derrubar Serviço:** `POST /api/control/llamacpp/stop` (libera a VRAM).
4. **ComfyUI (`services.comfyui`):**
   - Status: `GET {url}/queue` e `GET {url}/system_stats`.
   - **Iniciar:** `POST /api/control/comfyui/start` (roda `start_command` em `working_dir`; pode ser a versão portable com `python_embeded\python.exe`).
   - **Limpar Cache VRAM (Soft):** `POST /api/control/comfyui/free` → `POST {url}/free` com `{"unload_models": true, "free_memory": true}`.
   - **Derrubar Serviço (Hard):** `POST /api/control/comfyui/stop`.
5. **Docker (`services.docker`):**
   - Status: SDK (`docker.from_env()`) ou CLI, listando containers parados e em execução (todos se `monitor_all`, senão só `watched_containers`).
   - **Iniciar / Parar / Reiniciar:** `POST /api/control/docker/{container_name}/{action}` (`start`, `stop`, `restart`). Só se `allow_control_from_ui` for `true`.
   - **Logs:** `GET /api/docker/{container_name}/logs?tail=200`.
6. **GPU (Monitor de Parede):**
   - `GET /api/gpu/processes` lista PIDs que usam a GPU.
   - `POST /api/gpu/kill/{pid}` só para PIDs presentes na lista do `nvidia-smi`, nunca para processos do Windows (`system: true`).

Todas as rotas de controle retornam `{"ok": bool, "result": "<started|already_running|stopped|not_running|unloaded|freed|error>", "detail": "..."}`.

## Diretrizes de Desenvolvimento
- **Simplicidade:** arquivos estáticos em `static/` servidos pelo FastAPI; sem bundler.
- **Segurança Local:** escutar apenas em `127.0.0.1` (o firewall do Windows não deve pedir permissão de rede pública).
- **Resiliência:** serviços offline nunca geram exceções não tratadas; o coletor retorna status `"offline"` e o snapshot segue via WebSocket `/ws`. Cada coletor tem timeout curto (≤ 1s HTTP) e roda em paralelo (`asyncio.gather`).
- **Subprocessos assíncronos:** use `asyncio.create_subprocess_exec` para `nvidia-smi`/`docker` (no Windows o event loop padrão Proactor suporta isso).
- **Idioma:** documentação e mensagens de UI em português; identificadores de código em inglês.
