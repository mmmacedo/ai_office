// Cliente do Escritório Virtual 2D (Fase 3).
// Contrato do snapshot: app/models.py (fonte da verdade) / ARCHITECTURE.md "Contrato do Snapshot".
"use strict";

const AGENTS = ["claude_code", "comfyui", "ollama", "llamacpp"];
const NAMES = {
  claude_code: "Claude Code",
  comfyui: "ComfyUI",
  ollama: "Ollama",
  llamacpp: "llama.cpp",
};
const RESULT_TEXT = {
  started: "Iniciado",
  already_running: "Já estava rodando",
  stopped: "Desligado",
  not_running: "Não estava rodando",
  unloaded: "Modelos descarregados",
  freed: "VRAM liberada",
  restarted: "Reiniciado",
  killed: "Processo encerrado",
  forbidden: "Bloqueado pelo config.json",
  error: "Falhou",
};
const STATE_TEXT = {
  WORKING: "trabalhando",
  WAITING_USER: "aguardando você",
  IDLE: "na copa (VRAM livre)",
  OFFLINE: "fora do ar",
};

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

let snapshot = null;
let panel = null; // {kind: "agent"|"container", key}
const STARTING_TIMEOUT_MS = 180000; // serviço iniciado que ainda não respondeu
const starting = {}; // serviço -> instante em que o painel o iniciou
const busy = new Set(); // ações em andamento (desabilitam botões)
const agentPos = {};
let lastContainersSig = "";

// ---------------- WebSocket ----------------

function setWsStatus(state, text) {
  const el = $("#ws-status");
  el.dataset.state = state;
  el.textContent = text;
}

function connectWS(delay = 1000) {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws`);
  ws.onopen = () => {
    delay = 1000;
    setWsStatus("on", "ao vivo");
  };
  ws.onmessage = (ev) => {
    try {
      const data = JSON.parse(ev.data);
      if (data.type === "snapshot") render(data);
    } catch (err) {
      console.error("snapshot inválido", err);
    }
  };
  ws.onclose = () => {
    const next = Math.min(delay * 2, 10000);
    setWsStatus("retry", `reconectando em ${Math.round(delay / 1000)}s`);
    setTimeout(() => connectWS(next), delay);
  };
  ws.onerror = () => ws.close();
}

// ---------------- ações ----------------

async function control(path, label) {
  busy.add(path);
  refreshPanel();
  try {
    const res = await fetch(path, { method: "POST" });
    let body;
    try {
      body = await res.json();
    } catch {
      body = { ok: false, result: "error", detail: `HTTP ${res.status}` };
    }
    const start = path.match(/^\/api\/control\/(\w+)\/start$/);
    if (start && body.result === "started") starting[start[1]] = Date.now();
    const title = RESULT_TEXT[body.result] || body.result;
    toast(`${label}: ${title}${body.detail ? ` — ${body.detail}` : ""}`, body.ok);
    return body;
  } catch (err) {
    toast(`${label}: sem resposta do painel (${err.message})`, false);
    return { ok: false, result: "error", detail: String(err) };
  } finally {
    busy.delete(path);
    refreshPanel();
  }
}

function toast(text, ok = true) {
  const el = document.createElement("div");
  el.className = "toast" + (ok ? "" : " bad");
  el.textContent = text;
  $("#toasts").append(el);
  setTimeout(() => el.remove(), ok ? 4500 : 8000);
}

// ---------------- formatação ----------------

const gb = (mb) => (mb / 1024).toFixed(1);
const fmtMB = (mb) => (mb == null ? "—" : mb >= 1024 ? `${gb(mb)} GB` : `${mb} MB`);

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (v === true) node.setAttribute(k, "");
    else if (v !== false && v != null) node.setAttribute(k, v);
  }
  node.append(...children.filter((c) => c != null));
  return node;
}

function bubbleText(name, a) {
  const d = a.detail || {};
  if (name === "claude_code") return d.current_task || "";
  if (name === "ollama") return (d.models || []).map((m) => m.name).join(", ");
  if (name === "llamacpp") return d.model ? d.model.split(/[\\/]/).pop() : d.port ? `:${d.port}` : "";
  if (name === "comfyui") {
    const n = (d.queue_running || 0) + (d.queue_pending || 0);
    return n ? `fila: ${n}` : "";
  }
  return "";
}

// ---------------- render ----------------

function render(snap) {
  snapshot = snap;
  const t = new Date(snap.timestamp);
  $("#last-update").textContent = isNaN(t) ? "" : `atualizado às ${t.toLocaleTimeString("pt-BR")}`;
  renderRooms(snap.agents || {});
  renderHardware(snap.hardware || {});
  renderDock(snap.docker || { status: "offline", containers: [] });
  placeAgents();
  refreshPanel();
}

function isStarting(name) {
  return starting[name] != null && Date.now() - starting[name] < STARTING_TIMEOUT_MS;
}

function renderSwitch(name, a) {
  const online = a.status === "online";
  if (online) delete starting[name];
  const sw = $(`[data-switch="${name}"]`);
  if (!sw) return;
  const waiting = !online && (isStarting(name) || busy.has(`/api/control/${name}/start`));
  sw.classList.toggle("starting", waiting);
  sw.disabled = a.status === "disabled" || waiting;
  const label = waiting ? `${NAMES[name]} está ligando`
    : online ? `${NAMES[name]} ligado: abrir controles` : `Ligar ${NAMES[name]}`;
  sw.title = label;
  sw.setAttribute("aria-label", label);
}

// Apagado: liga o serviço. Aceso: abre o painel (desligar exige o botão vermelho).
async function flipSwitch(name) {
  const a = ((snapshot || {}).agents || {})[name];
  if (!a) return;
  if (a.status === "online") {
    openPanel("agent", name);
    return;
  }
  const request = control(`/api/control/${name}/start`, `Ligar ${NAMES[name]}`);
  renderSwitch(name, a);
  await request;
  renderRooms(snapshot.agents || {});
}

function renderRooms(agents) {
  for (const name of AGENTS) {
    const a = agents[name] || { status: "offline", agent_state: "OFFLINE", detail: {} };
    const room = $(`[data-room="${name}"]`);
    if (room) {
      room.classList.remove("state-WORKING", "state-WAITING_USER", "state-IDLE", "state-OFFLINE");
      room.classList.add(`state-${a.agent_state}`);
      room.classList.toggle("lights-off", a.agent_state === "OFFLINE");
    }
    renderSwitch(name, a);
    const agent = $(`.agent[data-agent="${name}"]`);
    agent.classList.remove("state-WORKING", "state-WAITING_USER", "state-IDLE", "state-OFFLINE");
    agent.classList.add(`state-${a.agent_state}`);
    $(".bubble", agent).textContent = a.agent_state === "WAITING_USER" ? "!" : bubbleText(name, a);

    const meta = $(`#meta-${name}`);
    const d = a.detail || {};
    if (meta) {
      const port = d.port ? ` · porta ${d.port}` : "";
      meta.textContent = a.status === "disabled" ? "desabilitado"
        : `${isStarting(name) ? "ligando…" : STATE_TEXT[a.agent_state]}${port}`;
    }
    const tag = $(`#tag-${name}`);
    if (tag) tag.textContent = `${NAMES[name]}${d.port ? ` :${d.port}` : ""}`;
  }
  const cc = agents.claude_code || {};
  const ccd = cc.detail || {};
  $("#war-task").textContent =
    cc.agent_state === "WAITING_USER"
      ? `Aguardando sua permissão: ${ccd.current_task || "ferramenta"}`
      : ccd.current_task || (cc.status === "online" ? "sem tarefa no momento" : "nenhuma sessão recente");
  renderStudio(agents.comfyui || {});
}

let lastThumbUrl = null;

function mediaNode(out, cls) {
  // via painel: o ComfyUI recusa imagens pedidas de outro site (localhost x 127.0.0.1)
  const src = `/api/comfyui/last-output?v=${encodeURIComponent(`${out.prompt_id}/${out.filename}`)}`;
  if (out.kind === "video") {
    return el("video", { src, class: cls, muted: true, autoplay: true, loop: true, playsinline: true });
  }
  return el("img", { src, class: cls, alt: `Último render: ${out.filename}` });
}

function renderStudio(a) {
  const d = a.detail || {};
  const online = a.status === "online";
  // progresso: real (por passo) quando o ComfyUI o envia; senão listras enquanto a fila roda
  const bar = $("#comfy-progress-bar");
  const running = online && (d.queue_running || 0) > 0;
  const hasStep = running && d.progress != null;
  bar.classList.toggle("indeterminate", running && !hasStep);
  $("#comfy-progress").style.width = hasStep ? `${Math.round(d.progress * 100)}%` : running ? "" : "0%";
  if (hasStep) bar.setAttribute("aria-valuenow", String(Math.round(d.progress * 100)));
  else bar.removeAttribute("aria-valuenow");
  $("#comfy-steps").textContent = hasStep ? `passo ${d.progress_steps}` : running ? "renderizando…" : "";

  // miniatura do último render na tela do cavalete (só recarrega quando muda)
  const out = online && d.last_output && d.last_output.kind ? d.last_output : null;
  const url = out ? out.url : null;
  if (url !== lastThumbUrl) {
    lastThumbUrl = url;
    $("#comfy-thumb").replaceChildren(...(out ? [mediaNode(out)] : []));
  }
  const canvas = $("#comfy-canvas");
  canvas.disabled = !out;
  canvas.classList.toggle("has-thumb", !!out);
  canvas.title = out ? `Último render: ${out.filename}` : "";
}

function openLastRender() {
  const out = (((snapshot || {}).agents || {}).comfyui || {}).detail?.last_output;
  if (!out || !out.kind) return;
  openModal("Último render do ComfyUI", mediaNode(out, "render-full"),
    el("p", { class: "render-name" }, out.subfolder ? `${out.subfolder}/${out.filename}` : out.filename));
}

function setBar(id, used, total) {
  const pct = total ? Math.min(100, (used / total) * 100) : 0;
  const bar = $(id);
  bar.style.width = `${pct}%`;
  bar.classList.toggle("warn", pct >= 70 && pct < 90);
  bar.classList.toggle("crit", pct >= 90);
}

function renderHardware(hw) {
  const g = hw.gpu || {};
  const first = (g.gpus || [])[0];
  if (g.status === "ok" && first) {
    setBar("#bar-vram", first.vram_used_mb, first.vram_total_mb);
    $("#txt-vram").textContent = `${gb(first.vram_used_mb)} / ${gb(first.vram_total_mb)} GB`;
    const util = first.utilization_pct != null ? ` · uso ${first.utilization_pct}%` : "";
    $("#gpu-name").textContent = `${first.name}${util} · clique para ver processos`;
  } else {
    setBar("#bar-vram", 0, 0);
    $("#txt-vram").textContent = g.status === "error" ? "erro no nvidia-smi" : "sem GPU NVIDIA";
    $("#gpu-name").textContent = "";
  }
  const ram = hw.ram || {};
  setBar("#bar-ram", ram.used_mb || 0, ram.total_mb || 0);
  $("#txt-ram").textContent = ram.total_mb ? `${gb(ram.used_mb)} / ${gb(ram.total_mb)} GB` : "—";
}

function renderDock(dock) {
  const showStopped = $("#show-stopped").checked;
  const all = dock.containers || [];
  const list = showStopped ? all : all.filter((c) => c.state === "running");
  const running = all.filter((c) => c.state === "running").length;
  $("#dock-count").textContent = dock.status === "online" ? `${running} rodando de ${all.length}` : "";

  $("#dock-worker").classList.toggle("away", dock.status !== "online");

  const sig = JSON.stringify([dock.status, showStopped, list]);
  if (sig === lastContainersSig) return;
  lastContainersSig = sig;

  const box = $("#containers");
  box.replaceChildren();
  if (dock.status === "disabled") {
    box.append(el("p", { class: "dock-empty" }, "Docker desabilitado no config.json."));
    return;
  }
  if (dock.status !== "online") {
    box.append(el("p", { class: "dock-empty" }, "Docker Desktop está fechado. Abra-o para ver os containers."));
    return;
  }
  if (!list.length) {
    box.append(el("p", { class: "dock-empty" },
      all.length ? "Nenhum container rodando. Marque “mostrar parados” para ver os outros." : "Nenhum container encontrado."));
    return;
  }
  for (const c of list) {
    box.append(
      el("button", {
        type: "button", class: "container-box", "data-state": c.state, "data-name": c.name,
        title: `${c.name}\n${c.image}\n${c.status}`,
        onclick: () => openPanel("container", c.name),
      },
      el("span", { class: "c-name" }, c.name),
      el("span", { class: "c-sub" }, c.ports.length ? c.ports.join(", ") : c.status)),
    );
  }
}

// ---------------- personagens ----------------

function slotPoint(slotName) {
  const slot = $(`[data-slot="${slotName}"]`);
  const office = $("#office");
  if (!slot) return null;
  const r = slot.getBoundingClientRect();
  const o = office.getBoundingClientRect();
  return { x: r.left - o.left, y: r.top - o.top };
}

function placeAgents() {
  if (!snapshot) return;
  const agents = snapshot.agents || {};
  let copa = 0;
  for (const name of AGENTS) {
    const state = (agents[name] || {}).agent_state || "OFFLINE";
    let slot = `desk-${name}`;
    if (state === "WAITING_USER") slot = `stand-${name}`;
    else if (state === "IDLE") slot = `copa-${copa++ % 4}`;
    const p = slotPoint(slot);
    if (!p) continue;
    const agent = $(`.agent[data-agent="${name}"]`);
    const prev = agentPos[name];
    const moved = prev && (Math.abs(prev.x - p.x) > 2 || Math.abs(prev.y - p.y) > 2);
    if (moved && prev.slot !== slot && state !== "OFFLINE") {
      agent.classList.add("walking");
      clearTimeout(agent._walkTimer);
      agent._walkTimer = setTimeout(() => agent.classList.remove("walking"), 1100);
    }
    // atrás da mesa só aparece da cintura para cima (racks não têm mesa)
    agent.classList.toggle("at-desk", slot === "desk-claude_code" || slot === "desk-comfyui");
    agent.style.left = `${p.x}px`;
    agent.style.top = `${p.y}px`;
    agentPos[name] = { ...p, slot };
  }
}

// ---------------- painel contextual ----------------

function openPanel(kind, key) {
  panel = { kind, key };
  lastPanelSig = "";
  $("#control-panel").hidden = false;
  refreshPanel();
  $("#control-panel .panel-close").focus();
}

function closePanel() {
  panel = null;
  $("#control-panel").hidden = true;
}

function actionButton(cls, label, path, enabled, toastLabel) {
  const running = busy.has(path);
  return el("button", {
    type: "button", class: `btn ${cls}`, disabled: !enabled || running,
    onclick: () => control(path, toastLabel),
  }, running ? `${label}…` : label);
}

function infoRows(rows) {
  const dl = $("#panel-info");
  dl.replaceChildren();
  for (const [k, v] of rows) {
    if (v == null || v === "") continue;
    dl.append(el("dt", {}, k), el("dd", {}, String(v)));
  }
}

let lastPanelSig = "";

// Assinatura só do que muda os botões (não inclui progresso, tarefa, tempo...):
// informações atualizam a cada snapshot, botões só quando ela muda.
function actionsSignature() {
  let data;
  if (panel.kind === "agent") {
    const a = (snapshot.agents || {})[panel.key] || {};
    data = [a.status, a.agent_state, ((a.detail || {}).models || []).length > 0];
  } else {
    const dock = snapshot.docker || {};
    const c = (dock.containers || []).find((x) => x.name === panel.key);
    data = [c ? c.state : null, dock.allow_control];
  }
  return JSON.stringify([panel, data, [...busy]]);
}

function refreshPanel() {
  if (!panel || !snapshot) return;
  const sig = actionsSignature();
  const rebuild = sig !== lastPanelSig;  // botões estáveis sob o cursor e foco preservado
  lastPanelSig = sig;
  const actions = rebuild ? $("#panel-actions") : null;
  if (actions) actions.replaceChildren();
  if (panel.kind === "agent") renderAgentPanel(panel.key, actions);
  else renderContainerPanel(panel.key, actions);
}

function renderAgentPanel(name, actions) {
  const a = (snapshot.agents || {})[name] || { status: "offline", agent_state: "OFFLINE", detail: {} };
  const d = a.detail || {};
  const online = a.status === "online";
  $("#panel-title").textContent = NAMES[name];

  const rows = [["Estado", STATE_TEXT[a.agent_state] || a.agent_state], ["Status", a.status]];
  if (d.url) rows.push(["Endereço", d.url]);
  if (name === "claude_code") {
    rows.push(["Projeto", d.project], ["Tarefa", d.current_task],
      ["Última escrita", d.last_activity_s != null ? `há ${d.last_activity_s}s` : null]);
  } else if (name === "ollama") {
    const models = (d.models || []).map((m) => `${m.name} (${fmtMB(m.vram_mb)})`).join(", ");
    rows.push(["Modelos na VRAM", online ? models || "nenhum" : null]);
  } else if (name === "llamacpp") {
    rows.push(["Saúde", d.health], ["Slots ocupados", d.slots_busy], ["Modelo", d.model]);
  } else if (name === "comfyui") {
    rows.push(["Fila", online ? `${d.queue_running || 0} rodando, ${d.queue_pending || 0} na espera` : null],
      ["Progresso", d.progress_steps ? `passo ${d.progress_steps}` : null],
      ["Último render", d.last_output ? d.last_output.filename : null],
      ["VRAM", d.vram_total_mb ? `${fmtMB(d.vram_used_mb)} de ${fmtMB(d.vram_total_mb)}` : null]);
  }
  if (a.error && !online) rows.push(["Último erro", a.error]);
  infoRows(rows);
  if (!actions) return;

  if (a.status === "disabled") {
    actions.append(el("p", { class: "panel-note" }, "Serviço desabilitado no config.json."));
    return;
  }
  if (name === "claude_code") {
    actions.append(el("p", { class: "panel-note" },
      "Somente leitura: o Claude Code é acompanhado pelas sessões em ~/.claude/projects."));
    return;
  }
  const base = `/api/control/${name}`;
  actions.append(actionButton("btn-on", name === "llamacpp" ? "Ligar servidor" : "Ligar", `${base}/start`, !online, `Ligar ${NAMES[name]}`));
  if (name === "ollama") {
    actions.append(actionButton("btn-free", "Descarregar modelos (VRAM 0)", `${base}/unload`,
      online && (d.models || []).length > 0, "Descarregar modelos"));
  }
  if (name === "comfyui") {
    actions.append(actionButton("btn-free", "Limpar cache da GPU", `${base}/free`, online, "Limpar cache da GPU"));
  }
  actions.append(actionButton("btn-off", name === "ollama" ? "Desligar daemon" : "Desligar", `${base}/stop`, online, `Desligar ${NAMES[name]}`));
}

function renderContainerPanel(cname, actions) {
  const dock = snapshot.docker || { containers: [] };
  const c = (dock.containers || []).find((x) => x.name === cname);
  $("#panel-title").textContent = cname;
  if (!c) {
    infoRows([["Status", "container não encontrado"]]);
    return;
  }
  infoRows([["Imagem", c.image], ["Estado", c.state], ["Status", c.status], ["Portas", c.ports.join(", ")]]);
  if (!actions) return;
  const base = `/api/control/docker/${encodeURIComponent(cname)}`;
  const allow = !!dock.allow_control;
  const running = c.state === "running";
  actions.append(
    actionButton("btn-on", "Iniciar", `${base}/start`, allow && !running, `Iniciar ${cname}`),
    actionButton("btn-free", "Reiniciar", `${base}/restart`, allow && running, `Reiniciar ${cname}`),
    actionButton("btn-off", "Parar", `${base}/stop`, allow && running, `Parar ${cname}`),
    el("button", { type: "button", class: "btn", onclick: () => openLogs(cname) }, "Ver logs"),
  );
  if (!allow) {
    actions.append(el("p", { class: "panel-note" }, "Controle do Docker desligado no config.json (allow_control_from_ui)."));
  }
}

// ---------------- modais ----------------

function openModal(title, ...content) {
  $("#modal-title").textContent = title;
  $("#modal-body").replaceChildren(...content);
  const dlg = $("#modal");
  if (!dlg.open) dlg.showModal();
}

async function openLogs(cname) {
  const pre = el("pre", { class: "logs" }, "carregando…");
  const reload = el("button", { type: "button", class: "btn btn-small", onclick: () => load() }, "Atualizar");
  openModal(`Logs: ${cname}`, el("p", {}, reload), pre);
  async function load() {
    pre.textContent = "carregando…";
    try {
      const res = await fetch(`/api/docker/${encodeURIComponent(cname)}/logs?tail=200`);
      const body = await res.json();
      pre.textContent = body.ok ? body.logs || "(sem logs)" : `Não foi possível ler os logs: ${body.detail}`;
      pre.scrollTop = pre.scrollHeight;
    } catch (err) {
      pre.textContent = `Sem resposta do painel: ${err.message}`;
    }
  }
  load();
}

async function openGpuProcesses() {
  const body = el("div", {}, el("p", {}, "carregando…"));
  openModal("Processos usando a GPU", body);
  let data;
  try {
    data = await (await fetch("/api/gpu/processes")).json();
  } catch (err) {
    body.replaceChildren(el("p", {}, `Sem resposta do painel: ${err.message}`));
    return;
  }
  if (data.status !== "ok") {
    body.replaceChildren(el("p", {}, "nvidia-smi não está disponível nesta máquina."));
    return;
  }
  const rows = [...data.processes].sort((a, b) => (b.vram_mb || 0) - (a.vram_mb || 0));
  const tbody = el("tbody");
  for (const p of rows) {
    let armed = false;
    let timer;
    const btn = el("button", { type: "button", class: "btn btn-off btn-small", disabled: !data.allow_kill }, "Encerrar");
    btn.addEventListener("click", async () => {
      if (!armed) {
        armed = true;
        btn.textContent = "Confirmar encerramento";
        timer = setTimeout(() => { armed = false; btn.textContent = "Encerrar"; }, 4000);
        return;
      }
      clearTimeout(timer);
      btn.disabled = true;
      btn.textContent = "Encerrando…";
      const res = await control(`/api/gpu/kill/${p.pid}`, `Encerrar ${p.name} (PID ${p.pid})`);
      if (res.ok) btn.closest("tr").remove();
      else { btn.disabled = false; btn.textContent = "Encerrar"; armed = false; }
    });
    tbody.append(el("tr", {},
      el("td", { class: "num" }, String(p.pid)),
      el("td", {}, p.name),
      el("td", { class: "num" }, p.vram_mb == null ? "n/d" : fmtMB(p.vram_mb)),
      el("td", {}, btn)));
  }
  const note = data.allow_kill ? null
    : el("p", { class: "panel-note" }, "Encerrar processos está desligado no config.json (allow_kill_from_ui).");
  const wddm = el("p", { class: "panel-note" },
    "No Windows (driver WDDM) a VRAM por processo costuma aparecer como n/d.");
  body.replaceChildren(
    el("table", { class: "pids" },
      el("thead", {}, el("tr", {}, el("th", {}, "PID"), el("th", {}, "Processo"), el("th", {}, "VRAM"), el("th", {}, ""))),
      tbody),
    wddm, note);
}

// ---------------- eventos ----------------

function bindEvents() {
  for (const target of $$("[data-room]")) {
    const open = (ev) => {
      ev.stopPropagation();
      openPanel("agent", target.dataset.room);
    };
    target.addEventListener("click", open);
    target.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") {
        ev.preventDefault();
        open(ev);
      }
    });
  }
  for (const sw of $$("[data-switch]")) {
    sw.addEventListener("click", (ev) => {
      ev.stopPropagation(); // não abrir o painel da sala
      flipSwitch(sw.dataset.switch);
    });
    sw.addEventListener("keydown", (ev) => ev.stopPropagation());
  }
  $("#control-panel .panel-close").addEventListener("click", closePanel);
  $("#wall-monitor").addEventListener("click", openGpuProcesses);
  $("#comfy-canvas").addEventListener("click", (ev) => {
    ev.stopPropagation(); // não abrir o painel da sala
    openLastRender();
  });
  $("#comfy-canvas").addEventListener("keydown", (ev) => ev.stopPropagation());
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && !$("#modal").open) closePanel();
  });
  const toggle = $("#show-stopped");
  toggle.checked = localStorage.getItem("office.showStopped") === "1";
  toggle.addEventListener("change", () => {
    localStorage.setItem("office.showStopped", toggle.checked ? "1" : "0");
    if (snapshot) renderDock(snapshot.docker || {});
  });
  let resizeTimer;
  window.addEventListener("resize", () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(placeAgents, 120);
  });
}

bindEvents();
fetch("/api/status").then((r) => r.json()).then(render).catch(() => {});
connectWS();
