"""Testes do coletor de GPU (sem nvidia-smi real)."""
from app.collectors import gpu
from tests.conftest import FIXTURES


def test_parse_gpu_csv_fixture():
    gpus = gpu.parse_gpu_csv((FIXTURES / "nvidia_smi_gpu.csv").read_text(encoding="utf-8"))
    assert gpus == [{"index": 0, "name": "NVIDIA GeForce RTX 4090", "vram_total_mb": 24564,
                     "vram_used_mb": 9120, "utilization_pct": 37, "temperature_c": 52}]


def test_parse_gpu_csv_na_and_garbage():
    gpus = gpu.parse_gpu_csv("0, GPU X, 8192, 100, [N/A], [N/A]\nlixo\n\n")
    assert gpus[0]["utilization_pct"] is None
    assert len(gpus) == 1


def test_parse_processes_csv_fixture_windows_paths():
    procs = gpu.parse_processes_csv((FIXTURES / "nvidia_smi_procs.csv").read_text(encoding="utf-8"))
    assert procs == [
        {"pid": 4321, "name": "ollama.exe", "vram_mb": None, "system": False},
        {"pid": 9876, "name": "python.exe", "vram_mb": 3500, "system": False},
    ]


def test_parse_processes_empty():
    assert gpu.parse_processes_csv("") == []
    assert gpu.parse_processes_csv("No running processes found") == []


async def test_collect_missing_nvidia_smi():
    snap = await gpu.collect({"enabled": True, "nvidia_smi_path": "__nao_existe__"})
    assert snap == {"status": "unavailable", "gpus": [], "processes": []}


async def test_collect_ok(monkeypatch):
    outputs = {
        tuple(gpu.GPU_QUERY): (FIXTURES / "nvidia_smi_gpu.csv").read_text(encoding="utf-8"),
        tuple(gpu.PROC_QUERY): (FIXTURES / "nvidia_smi_procs.csv").read_text(encoding="utf-8"),
    }

    async def fake_run(exe, args):
        return 0, outputs[tuple(args)], ""

    monkeypatch.setattr(gpu, "_run_smi", fake_run)
    snap = await gpu.collect({"enabled": True, "nvidia_smi_path": "nvidia-smi"})
    assert snap["status"] == "ok"
    assert snap["gpus"][0]["vram_used_mb"] == 9120
    assert [p["pid"] for p in snap["processes"]] == [4321, 9876]


async def test_collect_error_code(monkeypatch):
    async def fake_run(exe, args):
        return 9, "", "falhou"

    monkeypatch.setattr(gpu, "_run_smi", fake_run)
    snap = await gpu.collect({"enabled": True})
    assert snap["status"] == "error"
