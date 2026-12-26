"""TomTom trafik akış karoları: anahtar tarayıcıya gitmesin, kota boşa harcanmasın."""
import pytest
from fastapi.testclient import TestClient

import limits
from main import app
from services import tiles

# Kızılay'ın 13. yakınlaştırmadaki karosu; Ankara dışından biri (İstanbul)
ANKARA = (13, 4843, 3103)
ISTANBUL = (13, 4755, 3071)


class _Resp:
    status_code = 200
    content = b"\x89PNG-fake"

    def raise_for_status(self):
        pass


@pytest.fixture
def tomtom(monkeypatch):
    tiles.reset()
    limits.reset()
    monkeypatch.setenv("TOMTOM_API_KEY", "test-key")
    state = {"calls": 0, "urls": []}

    async def get(self, url, params=None):
        state["calls"] += 1
        state["urls"].append((url, params))
        return _Resp()

    monkeypatch.setattr(tiles.httpx.AsyncClient, "get", get)
    yield state
    tiles.reset()


def _url(z, x, y):
    return f"/api/v1/tiles/flow/{z}/{x}/{y}.png"


def test_tile_is_proxied_once_then_cached(tomtom):
    client = TestClient(app)
    r = client.get(_url(*ANKARA))
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/png"
    assert r.content == _Resp.content
    assert client.get(_url(*ANKARA)).status_code == 200
    assert tomtom["calls"] == 1
    # Anahtar yalnız sunucudan TomTom'a gider, yanıtta yok
    assert "test-key" not in r.text


def test_tiles_outside_ankara_are_refused(tomtom):
    assert TestClient(app).get(_url(*ISTANBUL)).status_code == 404
    assert tomtom["calls"] == 0


@pytest.mark.parametrize("z", [9, 17])
def test_zoom_outside_range_is_refused(tomtom, z):
    assert TestClient(app).get(_url(z, 0, 0)).status_code == 404


def test_no_key_means_empty_tile_and_no_request(tomtom, monkeypatch):
    monkeypatch.delenv("TOMTOM_API_KEY")
    assert TestClient(app).get(_url(*ANKARA)).status_code == 204
    assert tomtom["calls"] == 0


def test_daily_cap_stops_new_tiles(tomtom, monkeypatch):
    monkeypatch.setattr(tiles, "DAILY_CAP", 1)
    client = TestClient(app)
    assert client.get(_url(*ANKARA)).status_code == 200
    z, x, y = ANKARA
    assert client.get(_url(z, x + 1, y)).status_code == 204
    assert tomtom["calls"] == 1
    # Önbellekteki karo sınır dolunca da verilir
    assert client.get(_url(*ANKARA)).status_code == 200


def test_tiles_have_their_own_rate_budget(tomtom, monkeypatch):
    """Haritayı kaydırmak dakikada yüzlerce karo ister; API bütçesini tüketmemeli."""
    monkeypatch.setattr(limits, "RATE_LIMIT_PER_MINUTE", 2)
    client = TestClient(app)
    z, x, y = ANKARA
    for i in range(5):
        assert client.get(_url(z, x, y + (i % 2))).status_code == 200
    assert client.get("/api/v1/buses/live").status_code == 200


def test_meta_says_whether_flow_tiles_work(tomtom, monkeypatch):
    client = TestClient(app)
    assert client.get("/api/v1/meta").json()["flowTiles"] is True
    monkeypatch.delenv("TOMTOM_API_KEY")
    assert client.get("/api/v1/meta").json()["flowTiles"] is False
