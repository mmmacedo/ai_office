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
  applied: "Pronto",
  busy: "Ocupado",
  low_vram: "Pouca VRAM",
};
const STATE_TEXT = {
  WORKING: "trabalhando",
  WAITING_USER: "aguardando você",
  IDLE: "na copa",
  OFFLINE: "fora do ar",
};

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

let snapshot = null;
let panel = null; // {kind: "agent"|"container", key}
const STARTING_TIMEOUT_MS = 5000; // até o próximo snapshot trazer `start` do servidor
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

// Recusas que o usuário pode confirmar: texto do botão que insiste.
const FORCE_TEXT = { busy: "Interromper mesmo assim", low_vram: "Ligar mesmo assim" };

function refreshActions() {
  refreshPanel();
  if (!snapshot) return;
  renderModes(snapshot.modes || []);
  renderRooms(snapshot.agents || {});
  renderDock(snapshot.docker || {});
}

async function control(path, label) {
  const body = await request(path, label);
  if (!FORCE_TEXT[body.result]) return body;
  const yes = await confirmDialog(`${label}?`, `${body.detail}.`, FORCE_TEXT[body.result]);
  return yes ? request(path, label, true) : body;
}

function confirmDialog(title, text, yesLabel) {
  const dlg = $("#confirm");
  if (dlg.open) return Promise.resolve(false);
  $("#confirm-title").textContent = title;
  $("#confirm-text").textContent = text;
  $("#confirm-yes").textContent = yesLabel;
  dlg.returnValue = "no"; // Esc fecha sem confirmar
  dlg.showModal();
  return new Promise((resolve) => {
    dlg.addEventListener("close", () => resolve(dlg.returnValue === "yes"), { once: true });
  });
}

async function request(path, label, force = false) {
  busy.add(path);
  refreshActions();
  try {
    const res = await fetch(force ? `${path}?force=true` : path, { method: "POST" });
    let body;
    try {
      body = await res.json();
    } catch {
      body = { ok: false, result: "error", detail: `HTTP ${res.status}` };
    }
    const start = path.match(/^\/api\/control\/(\w+)\/start$/);
    if (start && body.result === "started") starting[start[1]] = Date.now();
    if (FORCE_TEXT[body.result] && !force) return body; // a confirmação explica
    const title = RESULT_TEXT[body.result] || body.result;
    toast(`${label}: ${title}${body.detail ? ` — ${body.detail}` : ""}`, body.ok);
    return body;
  } catch (err) {
    toast(`${label}: sem resposta do painel (${err.message})`, false);
    return { ok: false, result: "error", detail: String(err) };
  } finally {
    busy.delete(path);
    refreshActions();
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

const ago = (s) => (s < 90 ? `há ${s}s` : `há ${Math.round(s / 60)} min`);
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
  renderModes(snap.modes || []);
  renderMute(snap.notifications || {});
  renderRooms(snap.agents || {});
  renderHardware(snap.hardware || {});
  renderDock(snap.docker || { status: "offline", containers: [] });
  placeAgents();
  refreshPanel();
}

let lastModesSig = "";

function renderModes(modes) {
  const running = modes.some((m) => busy.has(`/api/control/mode/${m.id}`));
  const sig = JSON.stringify([modes, running]);
  if (sig === lastModesSig) return;
  lastModesSig = sig;
  $("#modes").replaceChildren(...modes.map((m) => el("button", {
    type: "button", class: "mode", "aria-pressed": String(m.active), disabled: running,
    title: m.active ? `${m.label} já está ativo` : `Trocar para ${m.label}: desliga o resto e liga ${m.start.map((n) => NAMES[n]).join(", ")}`,
    onclick: () => setMode(m),
  }, m.label)));
}

async function setMode(m) {
  if (m.active) return;
  const body = await control(`/api/control/mode/${encodeURIComponent(m.id)}`, m.label);
  if (!body.ok) return;
  for (const name of m.start) {
    if (((snapshot.agents || {})[name] || {}).status !== "online") starting[name] = Date.now();
  }
  renderRooms(snapshot.agents || {});
}

function renderMute(notifications) {
  const button = $("#mute");
  button.setAttribute("aria-pressed", String(!!notifications.muted));
  button.title = notifications.muted
    ? "Notificações do Windows desativadas. Clique para ativar"
    : "Desativar as notificações do Windows (o escritório continua mostrando tudo)";
}

async function toggleMute() {
  const button = $("#mute");
  button.disabled = true;
  await control(`/api/notifications/${button.getAttribute("aria-pressed") === "true" ? "unmute" : "mute"}`, "Avisos");
  button.disabled = false;
}

const startInfo = (name) => (((snapshot || {}).agents || {})[name] || {}).start || null;
const startFailed = (name) => !isStarting(name) && (startInfo(name) || {}).state === "failed";

function isStarting(name) {
  if (busy.has(`/api/control/${name}/start`) || (startInfo(name) || {}).state === "starting") return true;
  return starting[name] != null && Date.now() - starting[name] < STARTING_TIMEOUT_MS;
}

const failureSeen = {};

// Avisa uma vez por falha; quem abre a página depois vê só a placa na sala.
function announceFailures() {
  for (const name of AGENTS) {
    const failed = startFailed(name);
    if (failed && failureSeen[name] === false) {
      toast(`${NAMES[name]} falhou ao ligar: ${startInfo(name).detail}`, false);
    }
    failureSeen[name] = failed;
  }
}

function renderSwitch(name, a) {
  const online = a.status === "online";
  if (online) delete starting[name];
  const sw = $(`[data-switch="${name}"]`);
  if (!sw) return;
  const waiting = isStarting(name);
  const failed = startFailed(name);
  sw.classList.toggle("starting", waiting);
  sw.classList.toggle("failed", failed);
  sw.disabled = a.status === "disabled" || waiting;
  const label = waiting ? `${NAMES[name]} está ligando`
    : failed ? `${NAMES[name]} falhou ao ligar: tentar de novo`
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
  announceFailures();
  for (const name of AGENTS) {
    const a = agents[name] || { status: "offline", agent_state: "OFFLINE", detail: {} };
    const room = $(`[data-room="${name}"]`);
    if (room) {
      room.classList.remove("state-WORKING", "state-WAITING_USER", "state-IDLE", "state-OFFLINE");
      room.classList.add(`state-${a.agent_state}`);
      room.classList.toggle("lights-off", a.agent_state === "OFFLINE");
      const sign = $(".offline-sign", room);
      if (sign) sign.textContent = startFailed(name) ? "falhou ao ligar" : isStarting(name) ? "ligando…" : "fora do ar";
    }
    renderSwitch(name, a);
    const meta = $(`#meta-${name}`);
    const d = a.detail || {};
    if (meta) {
      const port = d.port ? ` · porta ${d.port}` : "";
      meta.textContent = a.status === "disabled" ? "desabilitado"
        : `${isStarting(name) ? "ligando…" : startFailed(name) ? "falhou ao ligar" : STATE_TEXT[a.agent_state]}${port}`;
    }
    const tag = $(`#tag-${name}`);
    if (tag) {
      tag.textContent = NAMES[name] + (isStarting(name) ? ": ligando…" : startFailed(name) ? ": falhou" : d.port ? ` :${d.port}` : "");
    }
  }
  const cc = agents.claude_code || {};
  const ccd = cc.detail || {};
  renderPeople(agents);
  renderWhiteboard(cc, ccd);
  renderStudio(agents.comfyui || {});
}

function taskText(s) {
  return s.agent_state === "WAITING_USER"
    ? `Aguardando sua permissão: ${s.current_task || "ferramenta"}`
    : s.current_task || "sem tarefa no momento";
}

function renderWhiteboard(cc, ccd) {
  const sessions = ccd.sessions || [];
  const many = sessions.length > 1;
  $("#war-label").textContent = many ? `tarefas atuais (${ccd.sessions_total} sessões)` : "tarefa atual";
  const task = $("#war-task");
  task.classList.toggle("many", many);
  if (many) {
    task.replaceChildren(...sessions.slice(0, 3).map((s) => el("span", {}, el("b", {}, `${s.project}: `), taskText(s))));
  } else {
    task.textContent = cc.status === "online" ? taskText({ ...ccd, agent_state: cc.agent_state }) : "nenhuma sessão recente";
  }
}

// Quem está no escritório: um personagem por serviço e um por sessão do Claude Code.
function people(agents) {
  const list = [];
  for (const name of AGENTS) {
    const a = agents[name] || { agent_state: "OFFLINE", detail: {} };
    if (name !== "claude_code") {
      list.push({ key: name, name, state: a.agent_state, bubble: bubbleText(name, a), tag: "" });
      continue;
    }
    const sessions = a.status === "online" ? (a.detail || {}).sessions || [] : [];
    const working = sessions.filter((s) => s.agent_state === "WORKING").length;
    for (const s of sessions) {
      list.push({ key: `claude_code:${s.id}`, name, state: s.agent_state,
        bubble: working > 1 ? "" : s.current_task || "", tag: sessions.length > 1 ? s.project : "" });
    }
  }
  return list;
}

function renderPeople(agents) {
  const list = people(agents);
  const keep = new Set(list.map((p) => p.key));
  for (const node of $$(".agent[data-session]")) {
    if (!keep.has(node.dataset.agent)) {
      delete agentPos[node.dataset.agent];
      node.remove();
    }
  }
  for (const p of list) {
    let node = agentNode(p.key);
    if (!node) {
      node = $('.agent[data-agent="claude_code"]').cloneNode(true);
      node.hidden = false;
      node.dataset.agent = p.key;
      node.dataset.session = "";
      $("#agents").append(node);
    }
    node.classList.remove("state-WORKING", "state-WAITING_USER", "state-IDLE", "state-OFFLINE");
    node.classList.add(`state-${p.state}`);
    $(".bubble", node).textContent = p.state === "WAITING_USER" ? "!" : p.bubble;
    let tag = $(".nametag", node);
    if (p.tag && !tag) node.append(tag = el("span", { class: "nametag" }));
    if (tag) tag.textContent = p.tag;
  }
}

const agentNode = (key) => $(`.agent[data-agent="${CSS.escape(key)}"]`);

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
    const temp = first.temperature_c != null ? ` · ${first.temperature_c} °C` : "";
    $("#gpu-name").textContent = `${first.name}${util}${temp} · clique para ver histórico e processos`;
  } else {
    setBar("#bar-vram", 0, 0);
    $("#txt-vram").textContent = g.status === "error" ? "erro no nvidia-smi" : "sem GPU NVIDIA";
    $("#gpu-name").textContent = "";
  }
  const ram = hw.ram || {};
  setBar("#bar-ram", ram.used_mb || 0, ram.total_mb || 0);
  $("#txt-ram").textContent = ram.total_mb ? `${gb(ram.used_mb)} / ${gb(ram.total_mb)} GB` : "—";
}

function projectCount(all, project) {
  const members = all.filter((c) => c.project === project);
  return { total: members.length, running: members.filter((c) => c.state === "running").length };
}

async function controlProject(project, action, count) {
  const label = `${action === "start" ? "Ligar" : "Parar"} projeto ${project}`;
  if (action === "stop"
    && !await confirmDialog(`${label}?`, `${count.running} containers serão parados. Os dados continuam salvos.`, "Parar todos")) return;
  control(`/api/control/docker-project/${encodeURIComponent(project)}/${action}`, label);
}

function projectHeader(project, count, allow) {
  const base = `/api/control/docker-project/${encodeURIComponent(project)}`;
  const acting = busy.has(`${base}/start`) || busy.has(`${base}/stop`);
  const button = (cls, text, action, enabled) => el("button", {
    type: "button", class: `btn btn-small ${cls}`, disabled: !allow || acting || !enabled,
    "aria-label": `${text} todos os containers de ${project}`, onclick: () => controlProject(project, action, count),
  }, text);
  return el("div", { class: "project-head" },
    el("b", { class: "project-name", title: project }, project),
    el("span", { class: "project-count" }, acting ? "aguarde…" : `${count.running} de ${count.total}`),
    button("btn-on", "Ligar", "start", count.running < count.total),
    button("btn-off", "Parar", "stop", count.running > 0));
}

function containerBox(c) {
  return el("button", {
    type: "button", class: "container-box", "data-state": c.state, "data-name": c.name,
    title: `${c.name}\n${c.image}\n${c.status}`,
    onclick: () => openPanel("container", c.name),
  },
  el("span", { class: "c-name" }, c.name),
  el("span", { class: "c-sub" }, c.ports.length ? c.ports.join(", ") : c.status));
}

function renderDock(dock) {
  const showStopped = $("#show-stopped").checked;
  const all = dock.containers || [];
  const list = showStopped ? all : all.filter((c) => c.state === "running");
  const running = all.filter((c) => c.state === "running").length;
  $("#dock-count").textContent = dock.status === "online" ? `${running} rodando de ${all.length}` : "";

  $("#dock-worker").classList.toggle("away", dock.status !== "online");

  // projeto todo parado também só aparece com "mostrar parados"
  const projects = [...new Set(list.map((c) => c.project).filter(Boolean))].sort();
  const pending = [...busy].filter((p) => p.startsWith("/api/control/docker-project/"));
  const sig = JSON.stringify([dock.status, dock.allow_control, showStopped, list, projects.map((p) => [p, projectCount(all, p)]), pending]);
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
  for (const project of projects) {
    box.append(projectHeader(project, projectCount(all, project), !!dock.allow_control),
      ...list.filter((c) => c.project === project).map(containerBox));
  }
  const loose = list.filter((c) => !c.project);
  if (loose.length && projects.length) {
    box.append(el("div", { class: "project-head" }, el("b", { class: "project-name" }, "sem projeto")));
  }
  box.append(...loose.map(containerBox));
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

const DESK_STEP = 62; // distância entre sessões na mesma mesa
const STAND_OFFSETS = [0, -244, -40, -204]; // em pé: direita, esquerda e depois mais para dentro

function placeAgents() {
  if (!snapshot) return;
  const list = people(snapshot.agents || {});
  const idle = list.filter((p) => p.state === "IDLE");
  const working = list.filter((p) => p.name === "claude_code" && p.state === "WORKING");
  const waiting = list.filter((p) => p.name === "claude_code" && p.state === "WAITING_USER");
  for (const person of list) {
    const { key, name, state } = person;
    let slot = `desk-${name}`;
    let p;
    if (state === "WAITING_USER") {
      slot = `stand-${name}`;
      p = slotPoint(slot);
      if (p) p.x += STAND_OFFSETS[waiting.indexOf(person) % STAND_OFFSETS.length];
    } else if (state === "IDLE") {
      const i = idle.indexOf(person);
      slot = "copa";
      p = slotPoint(`copa-${Math.min(i, 3)}`);
      const a = slotPoint("copa-0"), b = slotPoint("copa-3");
      if (p && idle.length > 4) p = { x: a.x + ((b.x - a.x) * i) / (idle.length - 1), y: a.y };
    } else {
      p = slotPoint(slot);
      if (p && name === "claude_code") p.x += (working.indexOf(person) - (working.length - 1) / 2) * DESK_STEP;
    }
    if (!p) continue;
    const agent = agentNode(key);
    const prev = agentPos[key];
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
    agentPos[key] = { ...p, slot };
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
    data = [a.status, a.agent_state, ((a.detail || {}).models || []).length > 0, a.start, isStarting(panel.key)];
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
    for (const s of d.sessions || []) {
      rows.push([s.project, `${STATE_TEXT[s.agent_state] || s.agent_state}, última escrita ${ago(s.last_activity_s)}. ${taskText(s)}`]);
    }
    const more = (d.sessions_total || 0) - (d.sessions || []).length;
    if (more > 0) rows.push(["Outras", `${more} sessões recentes`]);
    if (!(d.sessions || []).length) rows.push(["Último projeto", d.project]);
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
  if (startFailed(name)) rows.push(["Falhou ao ligar", a.start.detail]);
  else if (a.error && !online && !isStarting(name)) rows.push(["Último erro", a.error]);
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
  const coming = isStarting(name);
  if (startFailed(name) && a.start.log_tail) {
    actions.append(el("pre", { class: "logs logs-short" }, a.start.log_tail));
  }
  actions.append(actionButton("btn-on", startFailed(name) ? "Tentar de novo" : name === "llamacpp" ? "Ligar servidor" : "Ligar",
    `${base}/start`, !online && !coming, `Ligar ${NAMES[name]}`));
  if (name === "ollama") {
    actions.append(actionButton("btn-free", "Descarregar modelos (VRAM 0)", `${base}/unload`,
      online && (d.models || []).length > 0, "Descarregar modelos"));
  }
  if (name === "comfyui") {
    actions.append(actionButton("btn-free", "Limpar cache da GPU", `${base}/free`, online, "Limpar cache da GPU"));
  }
  actions.append(actionButton("btn-off", name === "ollama" ? "Desligar daemon" : "Desligar", `${base}/stop`, online || coming, `Desligar ${NAMES[name]}`),
    el("button", { type: "button", class: "btn", onclick: () => openLogs(NAMES[name], `/api/logs/${name}`) }, "Ver logs"));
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
    el("button", { type: "button", class: "btn", onclick: () => openLogs(cname, `/api/docker/${encodeURIComponent(cname)}/logs`) }, "Ver logs"),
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

async function openLogs(title, url) {
  const pre = el("pre", { class: "logs" }, "carregando…");
  const reload = el("button", { type: "button", class: "btn btn-small", onclick: () => load() }, "Atualizar");
  const when = el("span", { class: "logs-when" });
  openModal(`Logs: ${title}`, el("p", {}, reload, when), pre);
  async function load() {
    pre.textContent = "carregando…";
    try {
      const res = await fetch(`${url}?tail=200`);
      const body = await res.json();
      pre.textContent = body.ok ? body.logs || "(sem logs)" : `Não foi possível ler os logs: ${body.detail}`;
      pre.scrollTop = pre.scrollHeight;
      when.textContent = body.modified ? `última escrita em ${new Date(body.modified * 1000).toLocaleString("pt-BR")}` : "";
    } catch (err) {
      pre.textContent = `Sem resposta do painel: ${err.message}`;
    }
  }
  load();
}

async function openGpuProcesses() {
  const body = el("div", {}, el("p", {}, "carregando…"));
  openModal("Monitor da GPU", historyBlock(), el("h4", {}, "Processos usando a GPU"), body);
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
  // serviços do painel primeiro; os do Windows ficam à parte, sem botão
  const rows = data.processes.filter((p) => !p.system)
    .sort((a, b) => !!b.service - !!a.service || (b.vram_mb || 0) - (a.vram_mb || 0));
  const system = data.processes.filter((p) => p.system).map((p) => p.name).sort();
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
    tbody.append(el("tr", p.service ? { class: "ours" } : {},
      el("td", { class: "num" }, String(p.pid)),
      el("td", {}, p.name, p.service ? el("b", { class: "service-tag" }, NAMES[p.service]) : null),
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
    system.length ? el("details", {}, el("summary", {}, `${system.length} processos do Windows, protegidos`),
      el("p", { class: "panel-note" }, `${system.join(", ")}. Encerrá-los pode derrubar a área de trabalho.`)) : null,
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
  $("#mute").addEventListener("click", toggleMute);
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
