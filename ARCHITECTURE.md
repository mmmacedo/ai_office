# Arquitetura Visual e Funcional - Escritório 2D (Estilo South Park)

## 1. Direção de Arte e Estados dos Agentes
- **Estilo:** Recorte de papel 2D (*construction paper* / *South Park*), contornos pretos grossos e cores chapadas.
- **Estados Visuais dos Agentes:**
  - `WORKING`: Sentado na estação da sua sala, animação de trabalho e balão com modelo/porta ativa.
  - `WAITING_USER`: Em pé ao lado da mesa com ícone `!` pulsante (Claude Code aguardando aprovação).
  - `IDLE / UNLOADED`: Personagem na **Copa / Café** (serviço está de pé, mas VRAM está vazia/livre).
  - `OFFLINE`: Luz da sala apagada e personagem ausente (ou placa "OFFLINE" na mesa). Clicar no interruptor da sala acende a luz e chama o personagem de volta (`start`).

---

## 2. Planta do Escritório e Controles Clicáveis (5 Zonas)

Cada sala possui um **Painel de Controle Contextual** ao clicar nos móveis/interruptores, com botões visuais claros: **Ligar (Verde)**, **Limpar VRAM (Amarelo)** e **Desligar (Vermelho)**.

### A. Sala de Guerra (Claude Code)
- **Visual:** Mesa central com múltiplos monitores e quadro branco.
- **Indicadores:** Tarefa atual e alerta visual quando aguarda permissão no terminal.

### B. Estúdio de Arte (ComfyUI)
- **Visual:** Cavalete digital, tablet e bancada de renderização.
- **Indicadores:** Porta configurada, barra de progresso do workflow e miniatura do último render na parede.
  - Miniatura: `GET {url}/api/jobs?status=completed&limit=1` (`preview_output`), com fallback `GET {url}/history?max_items=1`. Clique na tela do cavalete abre o render grande. O navegador busca a imagem em `GET /api/comfyui/last-output`, porque o ComfyUI recusa pedidos de outro site.
  - Progresso por passo: WebSocket `{url}/ws` do ComfyUI (`app/collectors/comfyui_ws.py`). O ComfyUI só envia `progress` ao cliente que enviou o prompt; quando o prompt veio de outro cliente (a UI do ComfyUI, por exemplo), o painel mostra uma barra listrada indeterminada enquanto a fila roda.
- **Controles Clicáveis (Interruptor & Bancada):**
  - **[Ligar Estúdio]:** Inicia o servidor do ComfyUI na porta configurada (`start`). O interruptor da sala faz o mesmo; com a luz acesa, ele abre o painel.
  - **[Limpar Cache GPU]:** Mantém o ComfyUI aberto, mas descarrega checkpoints/LoRAs da VRAM (`free`).
  - **[Desligar Estúdio]:** Encerra completamente o processo do ComfyUI (`stop`).

### C. Sala dos Servidores (Ollama & llama.cpp / Uncensored)
- **Visual:** Dois racks de servidores distintos com LEDs de status e etiquetas mostrando a **porta configurada**.
- **Controles Clicáveis por Rack:**
  - **Rack Ollama:** `[Ligar]` | `[Descarregar Modelo (VRAM 0)]` | `[Desligar Daemon]`.
  - **Rack llama.cpp (Uncensored):** `[Ligar Servidor]` | `[Derrubar Servidor]`.

### D. Doca de Containers (Docker)
- **Visual:** Doca lateral com contêineres em miniatura coloridos.
- **Indicadores:** Cada container monitorado aparece como um contêiner físico (Verde = `running` + portas; Cinza/Apagado = `exited`).
- **Controles Clicáveis:** Clicar em qualquer contêiner exibe os botões **`[Start]`**, **`[Stop]`** e **`[Restart]`**, além de um botão rápido para abrir os últimos logs do container em um modal.

### E. Copa / Área de Descanso & Painel Central de Hardware
- **Visual:** Máquina de café, sofá e **Monitor de Parede Gigante**.
- **Monitor de Parede:** Barra estilo RPG mostrando **VRAM Total vs. VRAM Usada** (`nvidia-smi`) e **RAM do Sistema** em tempo real. Ao clicar, abre um modal listando todos os PIDs consumindo GPU com opção de matar processos travados.

---

## 3. Contrato do Snapshot (`WS /ws` e `GET /api/status`)
Fonte da verdade: `app/models.py` (exemplo completo no docstring). Resumo:

```json
{
  "type": "snapshot",
  "timestamp": "2026-12-11T22:30:00Z",
  "hardware": {
    "gpu": {"status": "ok", "gpus": [{"index": 0, "name": "RTX 4090", "vram_total_mb": 24564, "vram_used_mb": 9120, "utilization_pct": 37}],
            "processes": [{"pid": 4321, "name": "ollama.exe", "vram_mb": 6100}]},
    "ram": {"total_mb": 65384, "used_mb": 21002, "percent": 32.1}
  },
  "agents": {
    "<claude_code|ollama|llamacpp|comfyui>": {
      "service": "ollama", "status": "online|offline|unavailable|disabled",
      "agent_state": "WORKING|WAITING_USER|IDLE|OFFLINE", "detail": {}, "error": null,
      "start": null
    }
  },
  "docker": {"status": "online", "allow_control": true,
             "containers": [{"name": "open-webui", "image": "...", "state": "running", "status": "Up 2 hours", "ports": ["3000->8080/tcp"]}]},
  "notifications": {"muted": false}
}
```
**Segurança (`app/security.py`):** HTTP e `/ws` só aceitam `Host` local (ou em `server.allowed_hosts`) e, se houver `Origin`, a do próprio painel. Assim outro site aberto no navegador não consegue controlar os serviços.

Rotas de controle respondem `{"ok": bool, "result": "...", "detail": "..."}`.

---

### Rotas além do lifecycle básico
- `POST /api/control/mode/{id}`: aplica um modo de `modes` no config (desliga, descarrega, depois liga). Resultado `applied`.
- `POST /api/control/docker-project/{projeto}/{start|stop|restart}`: todos os containers do projeto do Compose.
- `GET /api/history`: `{"window_s", "interval_s", "samples": [{"t", "vram_used_mb", "vram_total_mb", "temperature_c", "utilization_pct", "agents"}], "events": [{"t", "text"}]}`.
- `GET /api/logs/{service}?tail=200`: `{"ok", "logs", "modified", "detail"}`, fim do log gravado em `logs_dir`.
- `POST /api/notifications/{mute|unmute}`: modo silencioso, gravado em `server.state_file`.
- `GET /api/gpu/processes`: cada processo traz `system` (do Windows, não pode ser encerrado) e `service` (dono, se for um serviço do painel).
- `POST /api/claude/event`: recebe `session_id`, `notification_type`, `message` e `cwd` do hook.
- `start`, `stop` e `mode` podem responder HTTP 409 com `result` `busy` ou `low_vram`; repetir com `?force=true` confirma.

`agents.<serviço>.start` é `null`, ou `{"state": "starting|failed", "detail", "log_tail"}` enquanto um serviço ligado pelo painel não responde.

O contrato completo do snapshot, com `modes`, `detail.sessions`, `temperature_c` e `project`, está em `app/models.py`.

## 4. Estrutura de Pastas

```text
office_ai/
├── CLAUDE.md                 # Regras técnicas (contexto automático do Claude Code)
├── ARCHITECTURE.md           # Especificação visual, funcional e contrato JSON
├── ROADMAP.md                # Metas e tarefas por fase (checklist)
├── PROMPTS_COMFYUI.md        # Prompts para gerar os assets visuais
├── README.md
├── config.json               # Portas, paths, comandos start/stop e containers
├── requirements.txt          # fastapi, uvicorn, httpx, psutil, websockets, docker, pytest
├── pytest.ini
├── run.ps1                   # Atalho de execução no Windows
├── server.py                 # FastAPI: rotas, /ws e polling loop
├── tray.pyw                  # Painel sem console, com ícone na bandeja
├── app/
│   ├── config.py             # load_config + expansão de caminhos
│   ├── models.py             # AgentState + contrato do Snapshot (TypedDicts)
│   ├── state.py              # status bruto -> AgentState
│   ├── lifecycle.py          # start/stop/unload/free/kill (Windows-first)
│   ├── tray.py               # Servidor em thread + ícone (pystray)
│   ├── autostart.py          # Atalho na pasta Inicializar
│   ├── control.py            # Recusas (ocupado, pouca VRAM) e modos de GPU
│   ├── autofree.py           # Libera a VRAM do ComfyUI parado
│   ├── history.py            # Última hora em memória
│   ├── notices.py            # Notificações, trabalho concluído e modo silencioso
│   ├── starts.py             # Serviço ligando ou que falhou ao ligar
│   ├── service_logs.py       # Fim dos logs dos serviços
│   ├── claude_hook.py        # Avisos do Claude Code e instalação do hook
│   └── collectors/           # gpu, system, ollama, llamacpp, comfyui, docker_svc, claude_code
├── tools/claude_hook.py      # Script chamado pelo hook do Claude Code
├── tests/                    # pytest + fixtures (sem dependência de GPU/Docker)
├── logs/                     # Logs dos processos iniciados pela UI (ignorado no git)
└── static/
    ├── index.html            # Estrutura da tela e HUD
    ├── style.css             # Recorte de papel e layout das salas
    ├── app.js                # Cliente WebSocket e menus de controle
    ├── history.js            # Gráfico da última hora
    └── assets/               # room_*.jpg, agent_*.png, desk/rack/couch/coffee/mug.png
```

---

## 5. Roadmap
Ver [`ROADMAP.md`](ROADMAP.md) para metas e tarefas detalhadas por fase.
