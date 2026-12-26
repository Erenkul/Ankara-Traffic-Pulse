"""Ortak test ayarları."""
import pytest

from services import overpass


@pytest.fixture(autouse=True)
def _overpass_cache_in_tmp(monkeypatch, tmp_path_factory):
    """Testler depoya önbellek dosyası yazmasın, birbirinin kopyasını da okumasın."""
    monkeypatch.setattr(overpass, "CACHE_DIR", str(tmp_path_factory.mktemp("overpass")))
