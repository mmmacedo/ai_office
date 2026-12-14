// Cliente do Escritório Virtual 2D (Fase 3).
// Contrato do snapshot: app/models.py (fonte da verdade) / ARCHITECTURE.md "Contrato do Snapshot".
"use strict";

// TODO (Fase 3): connectWS() com reconexão (backoff 1s→10s); render(snapshot) por zona;
// moveAgent(service, agent_state) entre sala e Copa; painéis de controle chamando control().

function connectWS() {
  // const ws = new WebSocket(`ws://${location.host}/ws`);
}

async function control(path) {
  // POST /api/control/... -> {ok, result, detail}; mostrar toast com o resultado.
  const res = await fetch(path, { method: "POST" });
  return res.json();
}

function render(snapshot) {
  // Atualizar salas, racks, containers e o monitor de parede (VRAM/RAM).
}

connectWS();
