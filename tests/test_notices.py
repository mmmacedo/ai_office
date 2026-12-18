"""Testes de avisos, modo silencioso, acompanhamento do início e logs dos serviços."""
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import server
from app import lifecycle, service_logs
from app.collectors import claude_code as cc
from app.collectors import gpu
from app.notices import NOTICES, DoneWatch, Notices, waiting_notice
from app.starts import STARTS, Starts, describe_exit, is_ready

CFG = {"comfyui": {"notify_done_min_seconds": 30}, "claude_code": {"notify_done_min_seconds": 120}}


@pytest.fixture
def client(sample_config, monkeypatch):
    monkeypatch.setattr(server.app.state, "config", sample_config, raising=False)
    monkeypatch.setattr(server.broadcaster, "latest", None)
    return TestClient(server.app, base_url="http://127.0.0.1:8765")


# ---------- modo silencioso ----------

def test_mute_drops_notices_and_is_remembered(tmp_path):
    path = tmp_path / "estado.json"
    notices, seen = Notices(), []
    notices.listeners.append(seen.append)
    notices.load(path)  # ainda não existe
    assert notices.push("a", "b") is True
    notices.set_muted(True)
    assert notices.push("c", "d") is False
    assert seen == [{"title": "a", "message": "b"}]

    again = Notices()
    again.load(path)
    assert again.muted is True
    path.write_text("[quebrado", encoding="utf-8")
    again.load(path)
    assert again.muted is False


def test_waiting_signal_respects_mute():
    seen = []
    NOTICES.listeners.append(seen.append)
    signal = {"project": "eva", "message": ""}
    waiting_notice(signal)
    NOTICES.set_muted(True)
    waiting_notice(signal)
    assert [n["title"] for n in seen] == ["Claude Code esperando você: eva"]


def test_mute_route_updates_snapshot(client):
    server.broadcaster.latest = {"type": "snapshot", "notifications": {"muted": False}}
    assert client.post("/api/notifications/mute").json()["result"] == "applied"
    assert NOTICES.muted and client.get("/api/status").json()["notifications"] == {"muted": True}
    assert client.post("/api/notifications/unmute").json()["ok"] and not NOTICES.muted
    assert client.post("/api/notifications/x").status_code == 404


# ---------- trabalho concluído ----------

def comfy(queue=0, status="online"):
    return {"agents": {"comfyui": {"status": status, "detail": {"queue_running": queue}}}}


def run(watch, steps, cfg=CFG):
    return [title for now, snap in steps for title, _ in watch.observe(snap, cfg, now)]


def test_comfyui_done_only_after_long_work():
    assert run(DoneWatch(), [(0, comfy()), (10, comfy(2)), (30, comfy(1)), (41, comfy())]) == ["ComfyUI terminou"]
    assert run(DoneWatch(), [(0, comfy(1)), (20, comfy()), (90, comfy())]) == []
    assert run(DoneWatch(), [(0, comfy(1)), (99, comfy())], {}) == []  # desativado


def test_comfyui_slow_answer_is_not_a_crash():
    off = comfy(status="offline")
    assert run(DoneWatch(), [(0, comfy(1)), (40, comfy(1)), (43, off), (46, comfy())]) == ["ComfyUI terminou"]
    assert run(DoneWatch(), [(0, comfy(1)), (40, comfy(1)), (43, off), (60, off), (62, comfy())]) == []


def claude(turn, prompt="p1"):
    return {"agents": {"claude_code": {"detail": {"sessions": [
        {"id": "s", "project": "eva", "turn": turn, "prompt_at": prompt}]}}}}


def test_claude_done_once_per_long_turn():
    steps = [(0, claude("running")), (60, claude(None, None)), (130, claude("done")), (131, claude("done"))]
    assert run(DoneWatch(), steps) == ["Claude Code terminou: eva"]
    assert run(DoneWatch(), [(0, claude("done")), (500, claude("done"))]) == []
    assert run(DoneWatch(), [(0, claude("running")), (200, claude("idle")), (201, claude("done"))]) == []


def test_claude_new_prompt_restarts_the_clock():
    steps = [(0, claude("running")), (500, claude("running", "p2")), (510, claude("done", "p2"))]
    assert run(DoneWatch(), steps) == []


def user(content, **extra):
    return {"type": "user", "timestamp": "T", "message": {"content": content}, **extra}


def assistant(reason, **msg):
    return {"type": "assistant", "message": {"stop_reason": reason, "content": [], **msg}}


def test_turn_state():
    result = user([{"type": "tool_result", "tool_use_id": "1"}])
    assert cc.turn_state([]) == (None, None)
    assert cc.turn_state([user("oi")]) == ("running", "T")
    assert cc.turn_state([user("oi"), assistant("tool_use"), result]) == ("running", "T")
    assert cc.turn_state([user("oi"), assistant("end_turn"), {"type": "cost-state"}]) == ("done", "T")
    assert cc.turn_state([assistant("end_turn"), user("x", isMeta=True)]) == ("done", None)
    assert cc.turn_state([assistant("end_turn"), assistant("tool_use") | {"isSidechain": True}]) == ("done", None)
    stopped = user([{"type": "text", "text": "[Request interrupted by user]"}])
    assert cc.turn_state([user("oi"), stopped])[0] == "idle"
    assert cc.turn_state([user("<command-name>/config"), user("<local-command-stdout>ok")])[0] == "idle"
    assert cc.turn_state([user("oi"), assistant("stop_sequence", model="<synthetic>")])[0] == "idle"


# ---------- início que falha ----------

def proc(code):
    return SimpleNamespace(pid=1, poll=lambda: code)


def test_failed_start_reports_code_and_only_its_own_log(tmp_path):
    log = tmp_path / "x.log"
    log.write_bytes(b"tentativa antiga\n")
    starts = Starts()
    starts.begin("x", proc(1), log, log.stat().st_size)
    with open(log, "ab") as fh:
        fh.write(b"\x1b[31merro:\x1b[0m modelo ausente\r\n")
    status = starts.status("x", False, lambda: False)
    assert status["state"] == "failed" and "(código 1)" in status["detail"]
    assert status["log_tail"] == "erro: modelo ausente"
    assert starts.status("x", True, lambda: False) is None  # alguém ligou por fora
    assert starts.status("x", False, lambda: False) is None


def test_start_in_progress(tmp_path):
    starts = Starts()
    starts.begin("x", proc(None), tmp_path / "x.log", 0)
    assert starts.status("x", False, lambda: False)["state"] == "starting"
    starts.begin("x", proc(0), tmp_path / "x.log", 0)  # lançador saiu, serviço ficou
    assert starts.status("x", False, lambda: True)["state"] == "starting"
    assert starts.status("x", False, lambda: False)["state"] == "failed"


def test_llamacpp_loading_is_not_ready():
    assert is_ready({"status": "online", "detail": {}})
    assert not is_ready({"status": "online", "detail": {"health": "loading"}})
    assert not is_ready({"status": "offline", "detail": {}})
    assert describe_exit(3221225781) == describe_exit(-1073741515) == "código 0xC0000135"


async def test_stop_during_start_is_not_a_failure(monkeypatch, tmp_path):
    monkeypatch.setattr(lifecycle, "service_processes", lambda cfg: [])
    STARTS.begin("comfyui", proc(1), tmp_path / "x.log", 0)
    await lifecycle.stop_service("comfyui", {})
    assert STARTS.status("comfyui", False, lambda: False) is None


def test_snapshot_shows_failed_start(client, tmp_path):
    STARTS.begin("ollama", proc(2), tmp_path / "x.log", 0)
    agents = client.get("/api/status").json()["agents"]
    assert agents["ollama"]["start"]["state"] == "failed"
    assert agents["llamacpp"]["start"] is None


# ---------- logs ----------

def test_log_tail_cleans_colors_and_progress_bars(tmp_path):
    path = tmp_path / "x.log"
    path.write_bytes("um\r\n 10%\r 50%\r100%\r\n\x1b[32mfim ç\x1b[0m\r\n".encode())
    assert service_logs.tail(path) == "um\n100%\nfim ç"
    assert service_logs.tail(path, 1) == "fim ç"


def test_log_tail_reads_only_the_end(tmp_path, monkeypatch):
    monkeypatch.setattr(service_logs, "MAX_BYTES", 12)
    path = tmp_path / "x.log"
    path.write_bytes(b"linha longa cortada\nfim\n")
    assert service_logs.tail(path) == "fim"


def test_log_route(client, sample_config):
    missing = client.get("/api/logs/llamacpp").json()
    assert missing["ok"] is False and "ainda não há log" in missing["detail"]
    logs = sample_config["server"]["logs_dir"]
    logs.mkdir()
    (logs / "llamacpp.log").write_text("pronto\n", encoding="utf-8")
    body = client.get("/api/logs/llamacpp").json()
    assert body["ok"] and body["logs"] == "pronto" and body["modified"]
    assert client.get("/api/logs/painel").status_code == 404
    assert client.get("/api/logs/..%2Fconfig").status_code == 404


# ---------- processos do Windows ----------

def test_system_processes_are_flagged(monkeypatch):
    monkeypatch.setenv("SystemRoot", r"C:\WINDOWS")
    assert gpu.is_system_process(r"c:\windows\explorer.exe")
    assert gpu.is_system_process("[Insufficient Permissions]")
    assert not gpu.is_system_process(r"C:\WindowsApps\x.exe")
    assert not gpu.is_system_process(r"D:\ComfyUI\python.exe")


def test_system_process_cannot_be_killed(client, sample_config, monkeypatch):
    sample_config["services"]["gpu"]["allow_kill_from_ui"] = True

    async def collect(cfg):
        return {"status": "ok", "gpus": [], "processes": [
            {"pid": 7, "name": "explorer.exe", "vram_mb": None, "system": True},
            {"pid": 8, "name": "python.exe", "vram_mb": None, "system": False}]}

    monkeypatch.setattr(server.gpu, "collect", collect)
    monkeypatch.setattr(lifecycle, "kill_gpu_process",
                        lambda pid, pids, grace: {"ok": True, "result": "killed", "detail": str(pid)})
    monkeypatch.setattr(lifecycle, "service_pids", lambda services: {8: "comfyui"})
    refused = client.post("/api/gpu/kill/7")
    assert refused.status_code == 403 and "protegido" in refused.json()["detail"]
    assert client.post("/api/gpu/kill/8").json()["ok"]
    assert [p["service"] for p in client.get("/api/gpu/processes").json()["processes"]] == [None, "comfyui"]
