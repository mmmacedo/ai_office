// Gráfico da última hora (VRAM, temperatura e serviços) no monitor da Copa.
// Usa `el` e `gb` de app.js. Dados: GET /api/history (app/history.py).
"use strict";

const HISTORY_SERVICES = [["comfyui", "ComfyUI"], ["llamacpp", "llama.cpp"], ["ollama", "Ollama"]];
const HISTORY_MIN_SPAN_S = 300;

function svg(tag, attrs = {}, text) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (text != null) node.textContent = text;
  return node;
}

const hhmm = (t) => new Date(t * 1000).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });

// Trechos contínuos: painel parado ou leitura ausente vira buraco, não linha reta.
function segments(samples, key, gap) {
  const out = [];
  let prev = null;
  for (const s of samples) {
    if (s[key] == null) { prev = null; continue; }
    if (!prev || s.t - prev.t > gap) out.push([]);
    out[out.length - 1].push(s);
    prev = s;
  }
  return out;
}

function historyChart(data, width) {
  const samples = data.samples;
  const left = 62, right = 12, gap = data.interval_s * 3;
  const end = samples[samples.length - 1].t;
  const start = Math.min(samples[0].t, end - HISTORY_MIN_SPAN_S);
  const x = (t) => left + ((t - start) / (end - start)) * (width - left - right);
  const plots = [
    { key: "vram_used_mb", title: "VRAM usada (GB)", top: 24, height: 120, min: 0,
      max: Math.max(...samples.map((s) => s.vram_total_mb || 0), 1), cls: "h-vram", label: (v) => gb(v) },
    { key: "temperature_c", title: "Temperatura da GPU (°C)", top: 180, height: 70, min: 20, max: 100,
      cls: "h-temp", label: (v) => String(Math.round(v)) },
  ];
  const lanesTop = 290, laneHeight = 18;
  const height = lanesTop + HISTORY_SERVICES.length * laneHeight + 26;
  const root = svg("svg", { class: "history", width, height, viewBox: `0 0 ${width} ${height}`, tabindex: 0,
    role: "img", "aria-label": "VRAM, temperatura e serviços na última hora; a tabela abaixo tem os mesmos dados" });

  for (const p of plots) {
    const y = (v) => p.top + p.height - ((Math.min(Math.max(v, p.min), p.max) - p.min) / (p.max - p.min)) * p.height;
    p.y = y;
    root.append(svg("text", { x: 0, y: p.top - 9, class: "h-title" }, p.title));
    for (const v of [p.min, (p.min + p.max) / 2, p.max]) {
      root.append(svg("line", { x1: left, x2: width - right, y1: y(v), y2: y(v), class: "h-grid" }),
        svg("text", { x: left - 8, y: y(v) + 4, class: "h-tick", "text-anchor": "end" }, p.label(v)));
    }
    for (const seg of segments(samples, p.key, gap)) {
      const line = seg.map((s) => `${x(s.t).toFixed(1)},${y(s[p.key]).toFixed(1)}`).join(" L");
      const first = x(seg[0].t).toFixed(1), last = x(seg[seg.length - 1].t).toFixed(1);
      if (p.key === "vram_used_mb") {
        root.append(svg("path", { d: `M${first},${y(p.min)} L${line} L${last},${y(p.min)} Z`, class: `${p.cls} h-area` }));
      }
      root.append(svg("path", { d: `M${line}`, class: `${p.cls} h-line` }));
    }
  }

  root.append(svg("text", { x: 0, y: lanesTop - 9, class: "h-title" }, "Serviços (claro: ligado · escuro: trabalhando)"));
  HISTORY_SERVICES.forEach(([key, label], row) => {
    const y = lanesTop + row * laneHeight;
    root.append(svg("text", { x: left - 8, y: y + 11, class: "h-tick", "text-anchor": "end" }, label),
      svg("line", { x1: left, x2: width - right, y1: y + 7, y2: y + 7, class: "h-grid" }));
    let run = null;
    const flush = () => {
      if (run) {
        root.append(svg("rect", { x: x(run.from), y: y + 1, height: 12, rx: 2,
          width: Math.max(2, x(run.to) - x(run.from)), class: run.state === "WORKING" ? "h-working" : "h-on" }));
      }
      run = null;
    };
    for (const s of samples) {
      const state = s.agents[key];
      if (run && (state !== run.state || s.t - run.to > gap)) {
        if (s.t - run.to <= gap) run.to = s.t;
        flush();
      }
      if (state !== "OFFLINE") run = run ? { ...run, to: s.t } : { state, from: s.t, to: s.t };
    }
    flush();
  });
  const ticks = width < 480 ? 2 : 4;
  for (let i = 0; i <= ticks; i++) {
    const t = start + ((end - start) * i) / ticks;
    root.append(svg("text", { x: x(t), y: height - 6, class: "h-tick",
      "text-anchor": i === 0 ? "start" : i === ticks ? "end" : "middle" }, hhmm(t)));
  }

  // cursor: vale para os três gráficos de uma vez
  const cursor = svg("line", { y1: plots[0].top, y2: height - 24, class: "h-cursor", visibility: "hidden" });
  const dots = plots.map((p) => svg("circle", { r: 4, class: `${p.cls} h-dot`, visibility: "hidden" }));
  root.append(cursor, ...dots);
  const tip = el("div", { class: "h-tip", hidden: true });
  let index = samples.length - 1;

  function show(i) {
    index = Math.max(0, Math.min(samples.length - 1, i));
    const s = samples[index];
    const px = x(s.t);
    cursor.setAttribute("x1", px);
    cursor.setAttribute("x2", px);
    cursor.setAttribute("visibility", "visible");
    plots.forEach((p, k) => {
      dots[k].setAttribute("visibility", s[p.key] == null ? "hidden" : "visible");
      if (s[p.key] != null) {
        dots[k].setAttribute("cx", px);
        dots[k].setAttribute("cy", p.y(s[p.key]));
      }
    });
    const up = HISTORY_SERVICES.filter(([key]) => s.agents[key] !== "OFFLINE")
      .map(([key, label]) => label + (s.agents[key] === "WORKING" ? " (trabalhando)" : ""));
    tip.replaceChildren(
      el("strong", {}, s.vram_used_mb == null ? "VRAM n/d" : `${gb(s.vram_used_mb)} GB`),
      el("span", {}, ` · ${s.temperature_c == null ? "n/d" : `${s.temperature_c} °C`} · ${hhmm(s.t)}`),
      el("div", {}, up.length ? up.join(", ") : "nenhum serviço ligado"));
    tip.hidden = false;
    const half = tip.offsetWidth / 2;
    tip.style.left = `${Math.max(half, Math.min(width - half, px))}px`;
  }
  function hide() {
    tip.hidden = true;
    for (const node of [cursor, ...dots]) node.setAttribute("visibility", "hidden");
  }
  root.addEventListener("pointermove", (ev) => {
    const t = start + ((ev.clientX - root.getBoundingClientRect().left - left) / (width - left - right)) * (end - start);
    let best = 0;
    samples.forEach((s, i) => { if (Math.abs(s.t - t) < Math.abs(samples[best].t - t)) best = i; });
    show(best);
  });
  root.addEventListener("pointerleave", hide);
  root.addEventListener("blur", hide);
  root.addEventListener("focus", () => { if (root.matches(":focus-visible")) show(index); });
  root.addEventListener("keydown", (ev) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[ev.key];
    if (!step) return;
    ev.preventDefault();
    show(index + step);
  });
  return el("div", { class: "history-wrap" }, root, tip);
}

// Mesmos dados em tabela: pico de cada 5 minutos.
function historyTable(samples) {
  const rows = new Map();
  for (const s of samples) {
    const t = Math.floor(s.t / 300) * 300;
    const r = rows.get(t) || { vram: null, temp: null, up: new Set() };
    if (s.vram_used_mb != null) r.vram = Math.max(r.vram ?? 0, s.vram_used_mb);
    if (s.temperature_c != null) r.temp = Math.max(r.temp ?? 0, s.temperature_c);
    for (const [key, label] of HISTORY_SERVICES) if (s.agents[key] !== "OFFLINE") r.up.add(label);
    rows.set(t, r);
  }
  const body = [...rows].reverse().map(([t, r]) => el("tr", {},
    el("td", { class: "num" }, hhmm(t)),
    el("td", { class: "num" }, r.vram == null ? "n/d" : `${gb(r.vram)} GB`),
    el("td", { class: "num" }, r.temp == null ? "n/d" : `${r.temp} °C`),
    el("td", {}, [...r.up].join(", ") || "nenhum")));
  return el("details", {}, el("summary", {}, "Ver em tabela (pico a cada 5 minutos)"),
    el("table", { class: "pids" },
      el("thead", {}, el("tr", {}, ...["Hora", "VRAM", "Temperatura", "Ligados"].map((h) => el("th", {}, h)))),
      el("tbody", {}, ...body)));
}

async function fillHistory(chartBox, restBox, withTable) {
  let data;
  try {
    data = await (await fetch("/api/history")).json();
  } catch (err) {
    chartBox.replaceChildren(el("p", {}, `Sem resposta do painel: ${err.message}`));
    return;
  }
  if (data.samples.length < 2) {
    chartBox.replaceChildren(el("p", { class: "panel-note" }, "O histórico começa quando o painel abre. Volte em alguns segundos."));
    return;
  }
  if (!chartBox.matches(":hover, :focus-within")) { // não trocar o gráfico sob o cursor
    chartBox.replaceChildren(historyChart(data, Math.max(300, chartBox.clientWidth)));
  }
  const events = [...data.events].reverse().slice(0, 8);
  const list = events.length
    ? el("ul", { class: "h-events" }, ...events.map((e) => el("li", {}, el("b", {}, hhmm(e.t)), ` ${e.text}`)))
    : el("p", { class: "panel-note" }, "Nenhuma mudança registrada ainda.");
  restBox.querySelector(".h-log").replaceChildren(list);
  if (withTable) restBox.querySelector(".h-table").replaceChildren(historyTable(data.samples));
}

// Bloco para o modal; para de atualizar sozinho quando sai da tela.
function historyBlock() {
  const chartBox = el("div", { class: "h-chart" }, "carregando…");
  const restBox = el("div", {}, el("h4", {}, "O que mudou"), el("div", { class: "h-log" }), el("div", { class: "h-table" }));
  const block = el("section", { class: "h-block" }, el("h4", {}, "Última hora"), chartBox, restBox);
  setTimeout(() => fillHistory(chartBox, restBox, true));
  const timer = setInterval(() => {
    if (!block.isConnected || !block.closest("dialog").open) clearInterval(timer);
    else fillHistory(chartBox, restBox, !restBox.querySelector("details")?.open);
  }, 10000);
  return block;
}
