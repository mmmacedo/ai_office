"""Testes do Lifecycle Manager com psutil/subprocess/httpx mockados."""
from pathlib import Path

import httpx
import psutil
import pytest

import app.lifecycle as lc


# ---------- split_command ----------

def test_split_command_list_passthrough():
    assert lc.split_command(["a", "b c"]) == ["a", "b c"]


def test_split_command_windows_quotes(monkeypatch):
    monkeypatch.setattr(lc, "IS_WINDOWS", True)
    args = lc.split_command('"C:/Program Files/x/llama-server.exe" -m C:/m.gguf --port 8080')
    assert args == ["C:/Program Files/x/llama-server.exe", "-m", "C:/m.gguf", "--port", "8080"]


def test_split_command_expands_all_arguments(monkeypatch):
    monkeypatch.setenv("OFFICE_BIN", "/opt/bin")
    args = lc.split_command(["$OFFICE_BIN/tool", "--dir", "$OFFICE_BIN/com espaco", "--x=1"])
    assert args == ["/opt/bin/tool", "--dir", "/opt/bin/com espaco", "--x=1"]


# ---------- process matching ----------

def _info(name, cmdline, cwd=None):
    return {"pid": 1, "name": name, "cmdline": cmdline, "cwd": cwd}


def test_match_by_name_without_exe_case_insensitive():
    assert lc.process_matches(_info("Ollama.EXE", ["ollama.exe", "serve"]), ["ollama"])
    assert lc.process_matches(_info("ollama app.exe", []), ["ollama app"])
    assert not lc.process_matches(_info("ollamax.exe", []), ["ollama"])


def test_match_by_cmdline_executable():
    info = _info("llama-server", [r"C:\llama\llama-server.exe", "-m", "x.gguf"])
    assert lc.process_matches(info, ["llama-server"])


def test_generic_script_requires_working_dir(tmp_path):
    comfy = tmp_path / "ComfyUI"
    other = tmp_path / "Outro"
    info_ok = _info("python.exe", ["python.exe", "main.py", "--port", "8188"], str(comfy))
    info_other = _info("python.exe", ["python.exe", "main.py"], str(other))
    assert lc.process_matches(info_ok, ["main.py"], comfy)
    assert not lc.process_matches(info_other, ["main.py"], comfy)
    assert not lc.process_matches(info_ok, ["main.py"], None)


def test_generic_script_absolute_path(tmp_path):
    comfy = tmp_path / "ComfyUI"
    info = _info("python.exe", ["python.exe", str(comfy / "main.py")], "C:/elsewhere")
    assert lc.process_matches(info, ["main.py"], comfy)


def test_never_matches_plain_python():
    info = _info("python.exe", ["python.exe", "outro.py"], "C:/x")
    assert not lc.process_matches(info, ["main.py"], Path("C:/x"))


# ---------- is_running / start_service ----------

class FakePopen:
    calls = []

    def __init__(self, args, **kwargs):
        FakePopen.calls.append((args, kwargs))
        self.pid = 4242


@pytest.fixture
def fake_popen(monkeypatch):
    FakePopen.calls = []
    monkeypatch.setattr(lc.subprocess, "Popen", FakePopen)
    return FakePopen


async def test_start_is_idempotent(monkeypatch, fake_popen, tmp_path):
    async def running(cfg):
        return "PID 10"

    monkeypatch.setattr(lc, "running_reason", running)
    res = await lc.start_service("ollama", {"start_command": "ollama serve"}, tmp_path)
    assert res == {"ok": True, "result": "already_running", "detail": "ollama já está rodando (PID 10)"}
    assert fake_popen.calls == []


async def test_start_twice_creates_one_process(monkeypatch, fake_popen, tmp_path):
    state = {"up": False}

    async def running(cfg):
        return "PID 4242" if state["up"] else None

    monkeypatch.setattr(lc, "running_reason", running)
    r1 = await lc.start_service("svc", {"start_command": ["tool", "--x"]}, tmp_path / "logs")
    state["up"] = True
    r2 = await lc.start_service("svc", {"start_command": ["tool", "--x"]}, tmp_path / "logs")
    assert r1["result"] == "started" and "4242" in r1["detail"]
    assert r2["result"] == "already_running"
    assert len(fake_popen.calls) == 1
    args, kwargs = fake_popen.calls[0]
    assert args == ["tool", "--x"]
    assert kwargs["stdin"] == lc.subprocess.DEVNULL
    assert kwargs["stderr"] == lc.subprocess.STDOUT
    assert kwargs["close_fds"] is True
    if lc.IS_WINDOWS:
        assert kwargs["creationflags"] == lc.DETACHED_FLAGS
    else:
        assert kwargs["start_new_session"] is True
    assert (tmp_path / "logs" / "svc.log").exists()


async def test_start_missing_command_or_dir(monkeypatch, fake_popen, tmp_path):
    async def running(cfg):
        return None

    monkeypatch.setattr(lc, "running_reason", running)
    r = await lc.start_service("x", {"start_command": None}, tmp_path)
    assert r["result"] == "error"
    r = await lc.start_service("x", {"start_command": "a", "working_dir": tmp_path / "nao"}, tmp_path)
    assert r["result"] == "error" and "working_dir" in r["detail"]
    assert fake_popen.calls == []


async def test_start_executable_not_found(monkeypatch, tmp_path):
    async def running(cfg):
        return None

    def popen(*a, **k):
        raise FileNotFoundError(2, "nope", "tool.exe")

    monkeypatch.setattr(lc, "running_reason", running)
    monkeypatch.setattr(lc.subprocess, "Popen", popen)
    r = await lc.start_service("x", {"start_command": "tool.exe"}, tmp_path)
    assert r["ok"] is False and r["result"] == "error"


async def test_is_running_url_or_process(monkeypatch):
    async def no_url(url, timeout):
        return False

    async def yes_url(url, timeout):
        return True

    monkeypatch.setattr(lc, "_url_responds", yes_url)
    monkeypatch.setattr(lc, "find_processes", lambda m, w=None: [])
    assert await lc.is_running({"url": "http://x"}) is True
    monkeypatch.setattr(lc, "_url_responds", no_url)
    assert await lc.is_running({"url": "http://x"}) is False
    monkeypatch.setattr(lc, "find_processes", lambda m, w=None: [FakeProc(7)])
    assert await lc.is_running({"url": "http://x", "process_match": ["x"]}) is True


# ---------- terminate_tree / stop_service ----------

class FakeProc:
    def __init__(self, pid, children=(), stubborn=False):
        self.pid = pid
        self._children = list(children)
        self.stubborn = stubborn
        self.terminated = False
        self.killed = False

    def children(self, recursive=False):
        return self._children

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.killed = True


def _fake_wait(procs, timeout=None):
    gone = [p for p in procs if not p.stubborn or p.killed]
    alive = [p for p in procs if p not in gone]
    return gone, alive


def test_terminate_then_kill_escalation(monkeypatch):
    child = FakeProc(2, stubborn=True)
    parent = FakeProc(1, [child])
    monkeypatch.setattr(lc.psutil, "wait_procs", _fake_wait)
    graceful, killed = lc.terminate_tree([parent], grace_seconds=0.1)
    assert parent.terminated and child.terminated
    assert child.killed and not parent.killed
    assert (graceful, killed) == (1, 1)


def test_terminate_empty():
    assert lc.terminate_tree([]) == (0, 0)


async def test_stop_not_running(monkeypatch):
    monkeypatch.setattr(lc, "find_processes", lambda m, w=None: [])
    r = await lc.stop_service("ollama", {"process_match": ["ollama"]})
    assert r["result"] == "not_running" and r["ok"] is True


async def test_stop_includes_extra_processes(monkeypatch):
    main, tray = FakeProc(10), FakeProc(11)
    found = {"ollama": [main], "ollama app": [tray]}
    monkeypatch.setattr(lc, "find_processes", lambda m, w=None: [p for t in m for p in found.get(t, [])])
    monkeypatch.setattr(lc.psutil, "wait_procs", _fake_wait)
    r = await lc.stop_service("ollama", {"process_match": ["ollama"],
                                         "extra_stop_processes": ["ollama app"]}, 0.1)
    assert r["result"] == "stopped"
    assert main.terminated and tray.terminated


# ---------- ollama_unload / comfyui_free ----------

def _patch_httpx(monkeypatch, handler):
    real = httpx.AsyncClient

    def factory(*a, **k):
        k["transport"] = httpx.MockTransport(handler)
        return real(*a, **k)

    monkeypatch.setattr(lc.httpx, "AsyncClient", factory)


async def test_ollama_unload_each_model(monkeypatch):
    posted = []

    def handler(req):
        if req.url.path == "/api/ps":
            return httpx.Response(200, json={"models": [{"name": "a"}, {"name": "b"}]})
        import json
        posted.append(json.loads(req.content))
        return httpx.Response(200, json={})

    _patch_httpx(monkeypatch, handler)
    r = await lc.ollama_unload({"url": "http://x:11434", "unload_endpoint": "/api/generate"})
    assert r["result"] == "unloaded"
    assert posted == [{"model": "a", "keep_alive": 0}, {"model": "b", "keep_alive": 0}]


async def test_ollama_unload_offline():
    r = await lc.ollama_unload({"url": "http://127.0.0.1:1", "http_timeout_seconds": 0.2})
    assert r["ok"] is False and r["result"] == "error"


async def test_comfyui_free(monkeypatch):
    seen = {}

    def handler(req):
        import json
        seen["path"] = req.url.path
        seen["body"] = json.loads(req.content)
        return httpx.Response(200)

    _patch_httpx(monkeypatch, handler)
    r = await lc.comfyui_free({"url": "http://x:8188", "free_endpoint": "/free"})
    assert r["result"] == "freed"
    assert seen == {"path": "/free", "body": {"unload_models": True, "free_memory": True}}


# ---------- kill_gpu_process ----------

def test_kill_pid_not_in_list_forbidden(monkeypatch):
    called = []
    monkeypatch.setattr(lc, "terminate_tree", lambda *a, **k: called.append(1))
    r = lc.kill_gpu_process(999, {1, 2})
    assert r["result"] == "forbidden" and not called


def test_kill_pid_in_list(monkeypatch):
    monkeypatch.setattr(lc.psutil, "Process", lambda pid: FakeProc(pid))
    monkeypatch.setattr(lc, "terminate_tree", lambda procs, g=5.0: (1, 0))
    r = lc.kill_gpu_process(77, {77})
    assert r["result"] == "killed"


def test_kill_pid_already_gone(monkeypatch):
    def gone(pid):
        raise psutil.NoSuchProcess(pid)

    monkeypatch.setattr(lc.psutil, "Process", gone)
    assert lc.kill_gpu_process(5, {5})["result"] == "not_running"


# ---------- ambiente do serviço ----------

async def test_start_applies_env_overrides(monkeypatch, fake_popen, tmp_path):
    async def running(cfg):
        return None

    monkeypatch.setattr(lc, "running_reason", running)
    monkeypatch.setenv("SSLKEYLOGFILE", "x")
    monkeypatch.setenv("OFFICE_KEEP", "1")
    await lc.start_service("svc", {"start_command": ["tool"],
                                   "env": {"SSLKEYLOGFILE": None, "OFFICE_NEW": 2}}, tmp_path)
    env = fake_popen.calls[0][1]["env"]
    assert "SSLKEYLOGFILE" not in env
    assert env["OFFICE_KEEP"] == "1" and env["OFFICE_NEW"] == "2"


def test_build_env_inherits_when_unset():
    assert lc.build_env(None) is None
