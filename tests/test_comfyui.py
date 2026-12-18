"""Progresso (WebSocket) e último render do ComfyUI, sem ComfyUI real."""
import httpx

from app.collectors import comfyui
from app.collectors.comfyui_ws import ProgressWatcher

MB = 1024 * 1024
URL = "http://x:8188"


# ---------- watcher ----------

def test_progress_message():
    w = ProgressWatcher()
    w.handle({"type": "progress", "data": {"value": 5, "max": 20, "node": "3", "prompt_id": "p"}}, now=100)
    p = w.progress(now=101)
    assert p["fraction"] == 0.25 and (p["value"], p["max"], p["node"]) == (5, 20, "3")


def test_progress_state_picks_running_node():
    w = ProgressWatcher()
    w.handle({"type": "progress_state", "data": {"prompt_id": "p", "nodes": {
        "1": {"state": "finished", "value": 1, "max": 1},
        "7": {"state": "running", "value": 3, "max": 4}}}}, now=10)
    assert w.progress(now=10)["node"] == "7"


def test_progress_cleared_when_done():
    for done in ({"type": "executing", "data": {"node": None, "prompt_id": "p"}},
                 {"type": "execution_success", "data": {"prompt_id": "p"}},
                 {"type": "status", "data": {"status": {"exec_info": {"queue_remaining": 0}}}}):
        w = ProgressWatcher()
        w.handle({"type": "progress", "data": {"value": 1, "max": 2}}, now=0)
        w.handle(done, now=0)
        assert w.progress(now=0) is None


def test_progress_stale_and_garbage():
    w = ProgressWatcher()
    w.handle({"type": "progress", "data": {"value": 1, "max": 2}}, now=0)
    assert w.progress(now=999) is None
    w.handle({"type": "progress", "data": {"value": "x", "max": 0}}, now=0)
    w.handle({"type": "progress", "data": None}, now=0)
    w.handle({"type": "desconhecido"}, now=0)


def test_ws_url():
    assert ProgressWatcher.ws_url("http://127.0.0.1:8188/", "abc") == "ws://127.0.0.1:8188/ws?clientId=abc"
    assert ProgressWatcher.ws_url("https://h", "abc") == "wss://h/ws?clientId=abc"


# ---------- último render ----------

def test_output_from_jobs():
    data = {"jobs": [{"id": "p1", "preview_output": {"filename": "ComfyUI_0001_.png", "subfolder": "sub",
                                                     "type": "output", "mediaType": "images"}}]}
    out = comfyui.output_from_jobs(URL, data)
    assert out["kind"] == "image" and out["prompt_id"] == "p1"
    assert out["url"] == f"{URL}/view?filename=ComfyUI_0001_.png&subfolder=sub&type=output"


def test_output_from_history_prefers_output_over_temp():
    data = {"p1": {"outputs": {
        "9": {"images": [{"filename": "prev.png", "subfolder": "", "type": "temp"}]},
        "12": {"images": [{"filename": "final.png", "subfolder": "", "type": "output"}]}}}}
    assert comfyui.output_from_history(URL, data)["filename"] == "final.png"
    only_temp = {"p1": {"outputs": {"9": {"images": [{"filename": "prev.png", "type": "temp"}]}}}}
    assert comfyui.output_from_history(URL, only_temp)["type"] == "temp"
    assert comfyui.output_from_history(URL, {}) is None


def test_media_kind():
    assert comfyui.media_kind("a.PNG") == "image"
    assert comfyui.media_kind("a.mp4") == "video"
    assert comfyui.media_kind("a.txt") is None


def _client(routes):
    def handler(req):
        if req.url.path not in routes:
            return httpx.Response(404)
        return httpx.Response(200, json=routes[req.url.path])

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_collect_with_progress_and_thumbnail():
    w = ProgressWatcher()
    w.handle({"type": "progress", "data": {"value": 12, "max": 30}})
    client = _client({
        "/queue": {"queue_running": [[1]], "queue_pending": []},
        "/system_stats": {"devices": [{"vram_total": 1000 * MB, "vram_free": 400 * MB}]},
        "/api/jobs": {"jobs": [{"id": "p", "preview_output": {"filename": "r.png", "type": "output"}}]},
    })
    res = await comfyui.collect({"url": URL}, client, watcher=w)
    d = res["detail"]
    assert res["status"] == "online"
    assert d["progress"] == 0.4 and d["progress_steps"] == "12/30"
    assert d["last_output"]["filename"] == "r.png"


async def test_collect_history_fallback_and_no_progress_when_idle():
    w = ProgressWatcher()
    w.handle({"type": "progress", "data": {"value": 1, "max": 2}})
    client = _client({
        "/queue": {"queue_running": [], "queue_pending": []},
        "/history": {"p": {"outputs": {"5": {"images": [{"filename": "h.webp", "type": "output"}]}}}},
    })
    d = (await comfyui.collect({"url": URL}, client, watcher=w))["detail"]
    assert d["progress"] is None  # fila parada: progresso antigo não aparece
    assert d["last_output"]["filename"] == "h.webp"
