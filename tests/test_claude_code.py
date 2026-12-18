"""Testes do coletor do Claude Code (fixtures sintéticas, sem dados reais)."""
import os
import shutil
import time

from app.collectors import claude_code as cc
from app.models import AgentState
from app.state import map_to_agent_state
from tests.conftest import FIXTURES

SESSIONS = FIXTURES / "claude_sessions" / "proj-demo"


def test_read_tail_ignores_bad_lines():
    events = cc.read_tail_events(SESSIONS / "sessao_pendente.jsonl")
    assert len(events) == 5
    assert all(isinstance(e, dict) for e in events)


def test_read_tail_respects_max_lines(tmp_path):
    f = tmp_path / "big.jsonl"
    f.write_text("\n".join('{"type":"x","n":%d}' % i for i in range(500)), encoding="utf-8")
    events = cc.read_tail_events(f, max_lines=10)
    assert [e["n"] for e in events] == list(range(490, 500))


def test_read_tail_missing_file(tmp_path):
    assert cc.read_tail_events(tmp_path / "nao.jsonl") == []


def test_pending_tool_waits_for_permission():
    events = cc.read_tail_events(SESSIONS / "sessao_pendente.jsonl")
    act = cc.infer_activity(events, seconds_since_write=10, idle_timeout=15)
    assert act == {"waiting_permission": True, "active": True, "current_task": "Edit server.py"}


def test_pending_tool_recent_write_is_working():
    events = cc.read_tail_events(SESSIONS / "sessao_pendente.jsonl")
    act = cc.infer_activity(events, seconds_since_write=1, idle_timeout=15)
    assert act["waiting_permission"] is False and act["active"] is True


def test_finished_session_idle():
    events = cc.read_tail_events(SESSIONS / "sessao_concluida.jsonl")
    act = cc.infer_activity(events, seconds_since_write=60, idle_timeout=15)
    assert act["waiting_permission"] is False
    assert act["active"] is False
    assert act["current_task"] == "Bash pytest -q"


def test_find_latest_session(tmp_path):
    assert cc.find_latest_session(tmp_path / "nada") is None
    a = tmp_path / "p1" / "a.jsonl"
    b = tmp_path / "p2" / "b.jsonl"
    for f in (a, b):
        f.parent.mkdir()
        f.write_text("{}", encoding="utf-8")
    os.utime(a, (time.time() - 100, time.time() - 100))
    assert cc.find_latest_session(tmp_path) == b


async def test_collect_no_sessions(tmp_path):
    res = await cc.collect({"projects_dir": tmp_path})
    assert res["status"] == "offline"


async def test_collect_waiting_session(tmp_path):
    dest = tmp_path / "proj-demo"
    shutil.copytree(SESSIONS, dest)
    pend = dest / "sessao_pendente.jsonl"
    old = time.time() - 600
    os.utime(dest / "sessao_concluida.jsonl", (old, old))
    t = time.time() - 8
    os.utime(pend, (t, t))
    res = await cc.collect({"projects_dir": tmp_path, "idle_timeout_seconds": 15})
    assert res["status"] == "online"
    assert res["detail"]["project"] == "office_ai"
    assert res["detail"]["waiting_permission"] is True
    state = map_to_agent_state("claude_code", res["status"], res["detail"])
    assert state is AgentState.WAITING_USER


async def test_collect_stale_session_offline(tmp_path):
    dest = tmp_path / "proj-demo"
    shutil.copytree(SESSIONS, dest)
    old = time.time() - 99999
    for f in dest.iterdir():
        os.utime(f, (old, old))
    res = await cc.collect({"projects_dir": tmp_path, "offline_after_seconds": 1800})
    assert res["status"] == "offline"


def test_read_only_tool_pending_is_working_not_waiting():
    events = [{"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": "t1", "name": "Grep", "input": {"pattern": "foo"}}]}}]
    act = cc.infer_activity(events, seconds_since_write=120, idle_timeout=15)
    assert act["waiting_permission"] is False
    assert act["active"] is True
    assert act["current_task"] == "Grep foo"


def test_waiting_threshold_configurable():
    events = cc.read_tail_events(SESSIONS / "sessao_pendente.jsonl")
    assert cc.infer_activity(events, 10, 15, waiting_after=30)["waiting_permission"] is False
