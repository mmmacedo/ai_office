"""Fixtures compartilhadas. Testes NUNCA dependem de GPU, Docker ou serviços reais."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def sample_config() -> dict:
    """TODO (Fase 1): config mínimo com URLs em portas fechadas (tudo offline)."""
    raise NotImplementedError
