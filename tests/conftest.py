import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(autouse=True)
def no_real_ai(monkeypatch, tmp_path):
    """Testler gerçek anahtarı görmez, Google'a istek atamaz."""
    monkeypatch.setenv("GEMINI_API_KEY", "")
    from src import quota
    monkeypatch.setattr(quota, "FILE", tmp_path / "kota.json")  # gerçek sayaç testlerden etkilenmez
    from google import genai

    def refuse(*args, **kwargs):
        raise AssertionError("Test gerçek yapay zeka servisine bağlanmaya çalıştı")
    monkeypatch.setattr(genai, "Client", refuse)
