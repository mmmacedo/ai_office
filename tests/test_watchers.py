"""Avisos do Claude Code (hook), várias sessões, histórico e liberação automática de VRAM."""
import io
import json
import os
import shutil
import time
from types import SimpleNamespace

import pytest

from app import claude_hook
from app.autofree import AutoFree
from app.collectors import claude_code as cc
from app.history import History
from tests.conftest import FIXTURES
from tools import claude_hook as script

SESSIONS = FIXTURES / "claude_sessions" / "proj-demo"
PROMPT = {"session_id": "abc", "notification_type": "permission_prompt", "message": "Bash?",
          "cwd": "D:\\Projetos\\eva"}


# ---------- sinais ----------

def test_signal_until_user_answers():
    s = claude_hook.Signals()
    seen = []
    s.listeners.append(seen.append)
    assert s.receive(PROMPT, now=100) is True
    assert seen[0]["project"] == "eva"
    assert s.is_waiting("abc", last_write=94) is True
    assert s.is_waiting("outra", last_write=94) is False
    assert s.is_waiting("abc", last_write=105) is False  # conversa andou: respondido
    assert s.is_waiting("abc", last_write=94) is False


@pytest.mark.parametrize("change", [{"notification_type": "idle_prompt"}, {"session_id": "../x"},
                                    {"session_id": None}])
def test_signal_rejects(change):
    s = claude_hook.Signals()
    assert s.receive({**PROMPT, **change}) is False
    assert s.waiting == {}


def test_signals_are_bounded():
    s = claude_hook.Signals()
    for i in range(claude_hook.MAX_SIGNALS + 5):
        s.receive({**PROMPT, "session_id": f"s{i}"})
    assert len(s.waiting) == claude_hook.MAX_SIGNALS and "s0" not in s.waiting


# ---------- instalação ----------

def test_install_preserves_other_settings(tmp_path):
    path = tmp_path / "settings.json"
    other = {"matcher": "", "hooks": [{"type": "command", "command": "beep"}]}
    original = {"theme": "dark", "hooks": {"Stop": [other], "Notification": [other]}, "x": "ação"}
    path.write_text(json.dumps(original), encoding="utf-8")
    assert claude_hook.is_installed(path) is False
    claude_hook.install(path)
    claude_hook.install(path)  # não duplica
    data = json.loads(path.read_text(encoding="utf-8"))
    assert claude_hook.is_installed(path) is True
    assert len(data["hooks"]["Notification"]) == 2 and data["theme"] == "dark"
    claude_hook.uninstall(path)
    assert json.loads(path.read_text(encoding="utf-8")) == original
    assert claude_hook.is_installed(path) is False
    assert [p.name for p in tmp_path.iterdir()] == ["settings.json"]


def test_install_from_scratch_and_invalid_file(tmp_path):
    path = tmp_path / "novo" / "settings.json"
    claude_hook.install(path)
    claude_hook.uninstall(path)
    assert json.loads(path.read_text(encoding="utf-8")) == {}
    path.write_text("{quebrado", encoding="utf-8")
    with pytest.raises(ValueError):
        claude_hook.install(path)
    assert path.read_text(encoding="utf-8") == "{quebrado"  # nunca sobrescreve


def test_hook_script_posts_only_needed_fields(monkeypatch):
    sent = []
    monkeypatch.setattr(script.sys, "stdin", SimpleNamespace(
        buffer=io.BytesIO(json.dumps({**PROMPT, "transcript_path": "segredo"}).encode())))
    monkeypatch.setattr(script.urllib.request, "build_opener", lambda *a: SimpleNamespace(
        open=lambda req, timeout: sent.append(req) or SimpleNamespace(close=lambda: None)))
    script.main()
    assert json.loads(sent[0].data) == PROMPT
    assert sent[0].full_url.endswith("/api/claude/event")


# ---------- várias sessões ----------

@pytest.fixture
def projects(tmp_path):
    """Uma sessão pendente (10s parada) e outra ativa, com a pasta `projects`."""
    root = tmp_path / "projects"
    now = time.time()
    for name, source, age in (("p1", "sessao_pendente", 10), ("p2", "sessao_concluida", 2),
                              ("p3", "sessao_concluida", 9999)):
        dest = root / name / f"{name}.jsonl"
        dest.parent.mkdir(parents=True)
        shutil.copy(SESSIONS / f"{source}.jsonl", dest)
        os.utime(dest, (now - age, now - age))
    return root


async def test_sessions_listed_waiting_first(projects):
    detail = (await cc.collect({"projects_dir": projects}))["detail"]
    assert [(s["id"], s["agent_state"]) for s in detail["sessions"]] == [
        ("p1", "WAITING_USER"), ("p2", "WORKING")]
    assert detail["sessions_total"] == 2 and detail["waiting_permission"] is True
    assert len((await cc.collect({"projects_dir": projects, "max_sessions": 1}))["detail"]["sessions"]) == 1


async def test_hook_replaces_the_guess(projects, monkeypatch):
    monkeypatch.setattr(claude_hook, "SIGNALS", claude_hook.Signals())
    claude_hook.install(projects.parent / "settings.json")

    async def state():
        sessions = (await cc.collect({"projects_dir": projects}))["detail"]["sessions"]
        return {s["id"]: s["agent_state"] for s in sessions}["p1"]

    assert await state() == "WORKING"  # ferramenta demorada, sem aviso
    claude_hook.SIGNALS.receive({**PROMPT, "session_id": "p1"})
    assert await state() == "WAITING_USER"


def same_time(path, write):
    """Regrava o arquivo mantendo o horário (relógio de baixa resolução)."""
    stat = path.stat()
    write()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))


def test_caches_notice_writes_in_the_same_clock_tick(tmp_path):
    settings = tmp_path / "settings.json"
    settings.write_text("{}", encoding="utf-8")
    assert claude_hook.is_installed(settings) is False
    same_time(settings, lambda: claude_hook.install(settings))
    assert claude_hook.is_installed(settings) is True

    session = tmp_path / "s.jsonl"
    session.write_text('{"n":1}\n', encoding="utf-8")
    assert len(cc._events(session)) == 1
    same_time(session, lambda: session.write_text('{"n":1}\n{"n":2}\n', encoding="utf-8"))
    assert len(cc._events(session)) == 2


# ---------- histórico ----------

def snap(vram=1000, comfy="offline", procs=(), **detail):
    return {"hardware": {"gpu": {"gpus": [{"vram_used_mb": vram, "vram_total_mb": 16000,
                                           "temperature_c": 50, "utilization_pct": 1}],
                                 "processes": [{"pid": p, "name": n} for p, n in procs]}},
            "agents": {"comfyui": {"status": comfy, "agent_state": "IDLE", "detail": detail}}}


def test_history_samples_and_events():
    h = History(window=100, every=10)
    h.observe(snap(), now=0)
    h.observe(snap(), now=5)  # cedo demais
    h.observe(snap(9000, "online", [(1, "python.exe")]), now=10)
    h.observe(snap(1000, "offline"), now=20)
    dump = h.dump(now=20)
    assert [s["t"] for s in dump["samples"]] == [0, 10, 20]
    assert [e["text"] for e in dump["events"]] == [
        "ComfyUI ligou", "VRAM subiu 7.8 GB (novo: python.exe)",
        "ComfyUI saiu do ar", "VRAM caiu 7.8 GB (saiu: python.exe)"]
    assert h.dump(now=115)["samples"][0]["t"] == 20


def test_history_without_gpu():
    h = History()
    h.observe({"hardware": {"gpu": {"gpus": [], "processes": []}}, "agents": {}}, now=1)
    assert h.dump(now=1)["samples"][0]["vram_used_mb"] is None


# ---------- liberação automática ----------

async def test_autofree_once_per_idle_period():
    calls = []

    async def free(cfg):
        calls.append(cfg)
        return {"ok": True}

    auto, cfg = AutoFree(free), {"auto_free_minutes": 1}
    last = {"prompt_id": "a"}
    assert await auto.observe(snap(comfy="online", last_output=last), cfg, now=1000) is False
    assert await auto.observe(snap(comfy="online", last_output=last), cfg, now=1059) is False
    assert await auto.observe(snap(comfy="online", last_output=last), cfg, now=1060) is True
    assert await auto.observe(snap(comfy="online", last_output=last), cfg, now=2000) is False
    # trabalho novo, mesmo curto, reinicia a contagem
    assert await auto.observe(snap(comfy="online", last_output={"prompt_id": "b"}), cfg, now=2001) is False
    assert await auto.observe(snap(comfy="online", queue_running=1, last_output={"prompt_id": "b"}), cfg, now=2060) is False
    assert await auto.observe(snap(comfy="online", last_output={"prompt_id": "b"}), cfg, now=2119) is False
    assert await auto.observe(snap(comfy="online", last_output={"prompt_id": "b"}), cfg, now=2120) is True
    assert len(calls) == 2


async def test_autofree_off_and_retry():
    results = [{"ok": False}, {"ok": True}]

    async def free(cfg):
        return results.pop(0)

    off = AutoFree(free)
    await off.observe(snap(comfy="online"), {}, now=1000)
    assert await off.observe(snap(comfy="online"), {}, now=99999) is False
    auto, cfg = AutoFree(free), {"auto_free_minutes": 1}
    await auto.observe(snap(comfy="online"), cfg, now=1000)
    assert await auto.observe(snap(comfy="online"), cfg, now=1060) is False
    assert await auto.observe(snap(comfy="online"), cfg, now=1090) is False  # espera antes de repetir
    assert await auto.observe(snap(comfy="online"), cfg, now=1120) is True
