"""Tudo offline -> snapshot válido, sem exceções. Coletores HTTP com respostas mockadas."""
import httpx

from app.collectors import collect_all, comfyui, docker_svc, llamacpp, ollama

MB = 1024 * 1024


def _mock_client(routes: dict) -> httpx.AsyncClient:
    def handler(request: httpx.Request) -> httpx.Response:
        key = request.url.path
        if key not in routes:
            return httpx.Response(404)
        status, body = routes[key]
        return httpx.Response(status, json=body)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_collect_all_everything_offline(sample_config):
    snap = await collect_all(sample_config)
    assert snap["type"] == "snapshot"
    assert snap["timestamp"].endswith("Z")
    assert snap["hardware"]["gpu"]["status"] == "unavailable"
    assert snap["hardware"]["ram"]["total_mb"] > 0
    agents = snap["agents"]
    assert set(agents) == {"claude_code", "ollama", "llamacpp", "comfyui"}
    for name, a in agents.items():
        assert a["service"] == name
        assert a["agent_state"] == "OFFLINE"
    assert agents["ollama"]["status"] == "offline"
    assert agents["ollama"]["error"]
    assert agents["comfyui"]["status"] == "disabled"
    assert snap["docker"]["status"] == "disabled"


async def test_collect_all_is_json_serializable(sample_config):
    import json

    json.dumps(await collect_all(sample_config))


async def test_ollama_online():
    client = _mock_client({"/api/ps": (200, {"models": [{"name": "llama3.1:8b", "size_vram": 6100 * MB}]})})
    res = await ollama.collect({"url": "http://x:11434"}, client)
    assert res["status"] == "online"
    assert res["detail"]["port"] == 11434
    assert res["detail"]["models"] == [{"name": "llama3.1:8b", "vram_mb": 6100}]


async def test_comfyui_online():
    client = _mock_client({
        "/queue": (200, {"queue_running": [[1]], "queue_pending": []}),
        "/system_stats": (200, {"devices": [{"vram_total": 1000 * MB, "vram_free": 400 * MB}]}),
    })
    res = await comfyui.collect({"url": "http://x:8188"}, client)
    assert res["status"] == "online"
    assert res["detail"]["queue_running"] == 1
    assert res["detail"]["vram_used_mb"] == 600


async def test_comfyui_http_error_offline():
    client = _mock_client({"/queue": (500, {})})
    res = await comfyui.collect({"url": "http://x:8188"}, client)
    assert res["status"] == "offline"


async def test_llamacpp_health_and_slots():
    client = _mock_client({
        "/health": (200, {"status": "ok"}),
        "/slots": (200, [{"id": 0, "is_processing": True, "model": "m.gguf"}, {"id": 1, "is_processing": False}]),
    })
    res = await llamacpp.collect({"url": "http://x:8080"}, client)
    assert res["status"] == "online"
    assert res["detail"]["slots_busy"] == 1
    assert res["detail"]["model"] == "m.gguf"


async def test_llamacpp_loading_and_slots_disabled():
    client = _mock_client({"/health": (503, {"error": "loading"}), "/slots": (501, {})})
    res = await llamacpp.collect({"url": "http://x:8080"}, client)
    assert res["status"] == "online"
    assert res["detail"]["health"] == "loading"
    assert res["detail"]["slots_busy"] is None


async def test_llamacpp_process_fallback(monkeypatch, sample_config):
    import app.lifecycle as lc

    monkeypatch.setattr(lc, "find_processes", lambda match, wd=None: [object()])
    async with httpx.AsyncClient(timeout=0.5) as client:
        res = await llamacpp.collect(sample_config["services"]["llamacpp"], client)
    assert res["status"] == "online"
    assert res["detail"]["health"] == "unknown"


def test_docker_api_and_cli_parse():
    api_item = {"Id": "abc", "Names": ["/open-webui"], "Image": "img", "State": "running",
                "Status": "Up 2 hours",
                "Ports": [{"IP": "0.0.0.0", "PrivatePort": 8080, "PublicPort": 3000, "Type": "tcp"},
                          {"IP": "::", "PrivatePort": 8080, "PublicPort": 3000, "Type": "tcp"},
                          {"PrivatePort": 9000, "Type": "tcp"}],
                "Labels": {"com.docker.compose.project": "chat"}}
    assert docker_svc.parse_api_container(api_item) == {
        "name": "open-webui", "image": "img", "state": "running", "status": "Up 2 hours",
        "ports": ["3000->8080/tcp"], "project": "chat"}
    line = ('{"Names":"open-webui","Image":"ghcr.io/open-webui/open-webui:main","State":"running",'
            '"Status":"Up 2 hours","Ports":"0.0.0.0:3000->8080/tcp, :::3000->8080/tcp",'
            '"Labels":"a=1,com.docker.compose.project=chat"}')
    assert docker_svc.parse_cli_ps(line + "\nnão json\n") == [{
        "name": "open-webui", "image": "ghcr.io/open-webui/open-webui:main", "state": "running",
        "status": "Up 2 hours", "ports": ["3000->8080/tcp"], "project": "chat"}]


async def test_docker_offline_when_sdk_and_cli_fail(monkeypatch):
    def boom():
        raise RuntimeError("pipe fechado")

    async def cli_fail(*a, **k):
        raise FileNotFoundError("docker")

    monkeypatch.setattr(docker_svc, "_list_sdk", boom)
    monkeypatch.setattr(docker_svc, "_run_cli", cli_fail)
    snap = await docker_svc.collect({"enabled": True, "allow_control_from_ui": True})
    assert snap == {"status": "offline", "allow_control": True, "containers": []}


async def test_docker_watched_filter(monkeypatch):
    def fake():
        return [{"name": n, "image": "i", "state": "running", "status": "Up", "ports": []}
                for n in ("b", "a", "c")]

    monkeypatch.setattr(docker_svc, "_list_sdk", fake)
    snap = await docker_svc.collect({"monitor_all": False, "watched_containers": ["c", "a", "zz"]})
    assert [c["name"] for c in snap["containers"]] == ["c", "a"]
    snap = await docker_svc.collect({"monitor_all": True})
    assert [c["name"] for c in snap["containers"]] == ["a", "b", "c"]


async def test_docker_control_forbidden():
    res = await docker_svc.control({"allow_control_from_ui": False}, "x", "start")
    assert res["result"] == "forbidden"
    res = await docker_svc.control({"allow_control_from_ui": True, "monitor_all": False,
                                    "watched_containers": ["a"]}, "b", "start")
    assert res["result"] == "forbidden"
    res = await docker_svc.control({"allow_control_from_ui": True}, "a", "rm")
    assert res["result"] == "error"


async def test_llamacpp_other_app_on_port_is_offline(monkeypatch):
    import app.lifecycle as lc

    monkeypatch.setattr(lc, "find_processes", lambda match, wd=None: [])
    client = _mock_client({})  # tudo 404
    res = await llamacpp.collect({"url": "http://x:8080", "process_match": ["llama-server"]}, client)
    assert res["status"] == "offline"
    assert "404" in res["error"]
