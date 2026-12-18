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

### Modos da GPU
Os botões no topo trocam o que ocupa a placa: **Modo imagem** desliga o llama.cpp e liga o ComfyUI; **Modo conversa** faz o inverso. Se algo estiver trabalhando, nada muda e o painel pergunta antes. Os modos ficam em `modes` no `config.json`.

### Proteções
- Desligar um serviço no meio de um trabalho pede confirmação (llama.cpp e ComfyUI; o Ollama não informa se está gerando).
- Só é encerrado o processo da porta configurada. Outra cópia do mesmo programa em outra porta não é tocada.
- Ligar algo que não cabe na VRAM livre pede confirmação (`vram_needed_mb`).

### Claude Code: várias sessões e avisos
Cada sessão dos últimos 30 minutos tem um personagem com o nome do projeto (até `max_sessions`). Sem o hook, "aguardando você" é uma dedução e pode errar em comandos longos.

Para ter o sinal exato e uma notificação do Windows, marque **Avisar quando o Claude Code esperar** no menu da bandeja. Isso adiciona um hook `Notification` ao seu `~/.claude/settings.json`; desmarcar remove só ele. O aviso chega cerca de 6 segundos depois do pedido de permissão, e a notificação só aparece com o painel rodando pela bandeja. Pelo terminal: `.\.venv\Scripts\python.exe -m app.claude_hook on` (ou `off`, `status`).

### Trabalho concluído e modo silencioso
Com o painel na bandeja, uma notificação do Windows avisa quando a fila do ComfyUI esvazia ou quando o Claude Code termina uma tarefa. Só contam trabalhos longos: `notify_done_min_seconds` (30 s no ComfyUI, 120 s no Claude Code; `0` desativa). Não depende do hook.

**Silencioso**, no topo da página ou no menu da bandeja, desativa todas as notificações até você religar. O escritório continua mostrando tudo, e o que aconteceu no período não é avisado depois. A escolha fica em `estado.json`.

### Quando um serviço não liga
Se o processo morre antes de responder, a sala mostra **falhou ao ligar**, e o painel do serviço traz o motivo e as últimas linhas do log. **Ver logs** abre o log completo, gravado só quando o serviço é ligado pelo painel.

### Processos da GPU
O monitor da Copa lista primeiro os processos dos seus serviços. Os do Windows (`explorer.exe`, menu Iniciar etc.) ficam à parte e não podem ser encerrados.

### Histórico da GPU
Clique no monitor da Copa: VRAM, temperatura e serviços na última hora, com a lista do que mudou. Fica só em memória e recomeça quando o painel reinicia.

### Containers por projeto
Os containers são agrupados pelo projeto do Docker Compose, com botões para ligar ou parar todos de uma vez. Projetos com tudo parado só aparecem com **mostrar parados** marcado.

## Configurar um serviço (`config.json`)
- `vram_needed_mb`: VRAM que o serviço costuma usar, para o aviso ao ligar. `null` desativa.
- `auto_free_minutes` (ComfyUI): libera a VRAM após esse tempo parado. `0` desativa.
- `start_command` aceita texto ou lista (use lista se houver espaços nos caminhos). `%VAR%` e `~` são expandidos.
- `env` ajusta variáveis de ambiente do serviço; `null` remove. O ComfyUI usa `"SSLKEYLOGFILE": null` porque o Avast injeta essa variável e derruba o Python dele (`no OPENSSL_Applink`).
- Se um serviço não subir, veja `logs/<servico>.log`.

## Testes
```powershell
.\.venv\Scripts\python.exe -m pytest
```

Os mesmos testes rodam no GitHub a cada pull request (`.github/workflows/tests.yml`).

## Documentos
- [`CLAUDE.md`](CLAUDE.md): regras técnicas e endpoints (contexto do Claude Code).
- [`ARCHITECTURE.md`](ARCHITECTURE.md): visual, salas, estados e o contrato JSON.
- [`ROADMAP.md`](ROADMAP.md): metas e tarefas por fase.
- [`PROMPTS_COMFYUI.md`](PROMPTS_COMFYUI.md): prompts dos assets.
