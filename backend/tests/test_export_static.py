"""Sunucusuz yayının veri dosyaları."""
import json

import pytest

import export_static
from services import metro, opendata


@pytest.mark.asyncio
async def test_export_writes_every_file_even_offline(monkeypatch, tmp_path):
    async def offline_metro():
        return False

    async def offline_layer(key):
        raise RuntimeError("ağ yok")

    monkeypatch.setattr(metro, "refresh_metro_from_osm", offline_metro)
    monkeypatch.setattr(opendata, "refresh_layer", offline_layer)
    monkeypatch.setattr(export_static.asyncio, "sleep", _no_sleep)

    await export_static.export(tmp_path)

    names = {p.name for p in tmp_path.iterdir()}
    assert {"demo.json", "metro-routes.json", "metro-stations.json"} <= names
    assert {f"opendata-{k}.json" for k in opendata.LAYERS} <= names
    routes = json.loads((tmp_path / "metro-routes.json").read_text(encoding="utf-8"))
    assert routes["source"] == "static" and len(routes["features"]) == 5
    layer = json.loads((tmp_path / "opendata-parking.json").read_text(encoding="utf-8"))
    assert layer["features"] == []


def test_demo_config_matches_the_python_demo():
    cfg = export_static.demo_config()
    assert len(cfg["groups"]) == len(cfg["groupFactor"]) == len(cfg["freeFlow"]) == 8
    assert len(cfg["hourlyBase"]) == 24
    assert cfg["groups"][0][0] == [39.9334, 32.8597]  # (enlem, boylam) sırası korunur
    assert "Kızılay" in cfg["districtBoxes"]


async def _no_sleep(_):
    return None
