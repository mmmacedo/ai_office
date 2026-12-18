"""Proteção ao ligar/desligar, modos de GPU, porta do processo e projetos do Docker."""
from types import SimpleNamespace

import pytest

from app import control, lifecycle
from app.collectors import docker_svc
from app.config import load_modes


def gpu_free(monkeypatch, *values):
    """VRAM livre em cada consulta; o último valor se repete."""
    queue = list(values)

    async def fake(config):
        return queue.pop(0) if len(queue) > 1 else queue[0]

    monkeypatch.setattr(control, "free_vram_mb", fake)


@pytest.fixture
def world(sample_config, monkeypatch):
    """Serviços falsos: `up` quem está de pé, `busy` quem trabalha, `calls` o que foi feito."""
    w = SimpleNamespace(up=set(), busy=set(), calls=[], config=sample_config)
    sample_config["services"]["comfyui"] = {"enabled": True, "url": "http://x:1", "name": "comfyui",
                                            "vram_needed_mb": 8000}
    for name in ("ollama", "llamacpp"):
        sample_config["services"][name]["name"] = name
    sample_config["modes"] = load_modes(
        {"imagem": {"label": "Modo imagem", "stop": ["llamacpp"], "unload": ["ollama"],
                    "start": ["comfyui"]}}, sample_config["services"])

    async def is_busy(name, svc):
        return name in w.busy

    async def is_running(svc):
        return svc["name"] in w.up

    async def start_service(name, svc, logs_dir):
        w.calls.append(f"start {name}")
        w.up.add(name)
        return {"ok": True, "result": "started", "detail": name}

    async def stop_service(name, svc, grace):
        w.calls.append(f"stop {name}")
        was = name in w.up
        w.up.discard(name)
        return {"ok": True, "result": "stopped" if was else "not_running", "detail": name}

    async def unload(svc):
        w.calls.append("unload ollama")
        return {"ok": True, "result": "unloaded", "detail": ""}

    monkeypatch.setattr(control, "is_busy", is_busy)
    monkeypatch.setattr(lifecycle, "is_running", is_running)
    monkeypatch.setattr(lifecycle, "start_service", start_service)
    monkeypatch.setattr(lifecycle, "stop_service", stop_service)
    monkeypatch.setattr(lifecycle, "ollama_unload", unload)
    return w


async def test_stop_busy_needs_force(world):
    world.up, world.busy = {"llamacpp"}, {"llamacpp"}
    assert (await control.stop(world.config, "llamacpp"))["result"] == "busy"
    assert world.calls == []
    assert (await control.stop(world.config, "llamacpp", force=True))["result"] == "stopped"


async def test_start_low_vram_needs_force(world, monkeypatch):
    gpu_free(monkeypatch, 5000)
    res = await control.start(world.config, "comfyui")
    assert res["result"] == "low_vram" and "4.9 GB livres" in res["detail"]
    assert world.calls == []
    assert (await control.start(world.config, "comfyui", force=True))["result"] == "started"


async def test_start_without_gpu_info_is_allowed(world, monkeypatch):
    gpu_free(monkeypatch, None)
    assert (await control.start(world.config, "comfyui"))["ok"] is True


async def test_mode_stops_then_waits_vram_then_starts(world, monkeypatch):
    world.up = {"llamacpp", "ollama"}
    gpu_free(monkeypatch, 5000, 14000)  # a VRAM volta um pouco depois do desligamento
    res = await control.apply_mode(world.config, "imagem")
    assert res["result"] == "applied", res
    assert world.calls == ["stop llamacpp", "unload ollama", "start comfyui"]


async def test_mode_busy_changes_nothing(world):
    world.up, world.busy = {"llamacpp"}, {"llamacpp"}
    res = await control.apply_mode(world.config, "imagem")
    assert res["result"] == "busy" and "llama.cpp" in res["detail"]
    assert world.calls == []


async def test_mode_does_not_start_if_stop_fails(world, monkeypatch):
    async def fail(name, svc, grace):
        return {"ok": False, "result": "error", "detail": "negado"}

    monkeypatch.setattr(lifecycle, "stop_service", fail)
    assert (await control.apply_mode(world.config, "imagem"))["result"] == "error"
    assert world.calls == []


async def test_real_busy_check(monkeypatch):
    async def collect(svc, client):
        return {"status": "online", "detail": {"slots_busy": 1}}

    monkeypatch.setitem(control.BUSY_COLLECTORS, "llamacpp", collect)
    assert await control.is_busy("llamacpp", {}) is True
    assert await control.is_busy("ollama", {}) is False


def test_modes_status(world):
    def active(**status):
        agents = {n: {"status": s, "detail": {}} for n, s in status.items()}
        return control.modes_status(world.config, agents)[0]["active"]

    assert active(comfyui="online", llamacpp="offline", ollama="offline") is True
    assert active(comfyui="online", llamacpp="online", ollama="offline") is False
    assert active(comfyui="offline", llamacpp="offline", ollama="offline") is False


def test_load_modes_ignores_unknown_and_disabled():
    services = {"ollama": {"enabled": False}, "llamacpp": {}, "comfyui": {}}
    modes = load_modes({"a": {"start": ["llamacpp"], "stop": ["comfyui", "docker"], "unload": ["ollama"]},
                        "b": {"start": ["ollama"]}}, services)
    assert modes == {"a": {"label": "a", "start": ["llamacpp"], "stop": ["comfyui"], "unload": []}}


# ---------- só o processo da porta configurada ----------

def proc(*args, listening=()):
    conns = [SimpleNamespace(status="LISTEN", laddr=SimpleNamespace(port=p)) for p in listening]
    return SimpleNamespace(pid=id(args), cmdline=lambda: list(args), net_connections=lambda kind: conns)


@pytest.mark.parametrize("candidate, expected", [
    (proc("llama-server", "--port", "8130"), True),
    (proc("llama-server", "--port=8130"), True),
    (proc("llama-server", "--port", "9000"), False),
    (proc("llama-server", listening=[8130]), True),
    (proc("llama-server", listening=[8080]), False),
    (proc("llama-server"), True),  # ainda carregando
])
def test_serves_port(candidate, expected):
    assert lifecycle.serves_port(candidate, 8130) is expected


async def test_stop_spares_same_program_on_other_port(monkeypatch):
    mine, other = proc("llama-server", "--port", "8130"), proc("llama-server", "--port", "9000")
    killed = []
    monkeypatch.setattr(lifecycle, "find_processes", lambda *a: [mine, other])
    monkeypatch.setattr(lifecycle, "terminate_tree", lambda procs, grace: killed.extend(procs) or (1, 0))
    res = await lifecycle.stop_service("llamacpp", {"url": "http://127.0.0.1:8130",
                                                    "process_match": ["llama-server"]})
    assert res["result"] == "stopped" and killed == [mine]


# ---------- projetos do Docker ----------

@pytest.fixture
def dock(monkeypatch):
    d = SimpleNamespace(cli=[], each=[], rc=0)
    items = [{"name": "app", "state": "exited", "project": "gaia"},
             {"name": "db", "state": "running", "project": "gaia"},
             {"name": "solto", "state": "running", "project": None}]

    async def collect(cfg):
        return {"containers": items}

    async def run_cli(*args, timeout=0):
        d.cli.append(args)
        if d.rc is None:
            raise FileNotFoundError("docker")
        return d.rc, "", "falhou"

    async def one(cfg, name, action):
        d.each.append((name, action))
        return {"ok": True, "result": "x", "detail": ""}

    monkeypatch.setattr(docker_svc, "collect", collect)
    monkeypatch.setattr(docker_svc, "_run_cli", run_cli)
    monkeypatch.setattr(docker_svc, "control", one)
    return d


ALLOW = {"allow_control_from_ui": True, "monitor_all": True}


async def test_project_uses_compose(dock):
    assert (await docker_svc.control_project(ALLOW, "gaia", "stop"))["result"] == "stopped"
    assert dock.cli == [("compose", "-p", "gaia", "stop")]


async def test_project_without_cli_goes_one_by_one(dock):
    dock.rc = None
    assert (await docker_svc.control_project(ALLOW, "gaia", "start"))["ok"] is True
    assert dock.each == [("app", "start")]  # só o que está parado


async def test_project_watched_only_never_touches_the_rest(dock):
    cfg = {**ALLOW, "monitor_all": False}
    await docker_svc.control_project(cfg, "gaia", "stop")
    assert dock.cli == [] and dock.each == [("db", "stop")]


async def test_project_refusals(dock):
    assert (await docker_svc.control_project({}, "gaia", "stop"))["result"] == "forbidden"
    assert (await docker_svc.control_project(ALLOW, "gaia", "rm"))["ok"] is False
    assert (await docker_svc.control_project(ALLOW, "--all", "stop"))["ok"] is False
    assert dock.cli == []
    dock.rc = 1
    assert (await docker_svc.control_project(ALLOW, "gaia", "stop"))["detail"] == "falhou"
