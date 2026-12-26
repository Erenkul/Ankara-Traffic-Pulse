"""Sunucusuz yayın (GitHub Pages) için verileri JSON dosyalarına yazar.

    python export_static.py <çıktı-klasörü>

Yazılanlar:
  * metro-routes.json, metro-stations.json — OpenStreetMap'ten, olmazsa statik yedek
  * opendata-<katman>.json — otopark, bisiklet parkı, bisiklet yolu, teleferik
  * demo.json — tarayıcıdaki demo üreticisinin ayarları (koridorlar, saatlik profil,
    bölge kutuları). Böylece demo trafiğin tek kaynağı Python kodu kalır; tarayıcı
    yalnız aynı hesabı yapar.

Ağ yoksa ya da bir kaynak yanıt vermezse dosya yine yazılır (statik yedek ya da boş katman),
yayın hiçbir zaman bu yüzden durmaz.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import settings  # noqa: F401 — .env diğer importlardan önce
from districts import DISTRICT_BOXES, _CENTER_POINTS
from services import demo, metro, opendata, predict
from services.tomtom import ANKARA_GROUPS


def _write(out: Path, name: str, data) -> None:
    (out / name).write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def demo_config() -> dict:
    return {
        "groups": [[[lat, lng] for lat, lng in g] for g in ANKARA_GROUPS],
        "groupFactor": demo._GROUP_FACTOR,
        "freeFlow": demo._FREE_FLOW,
        "hourlyBase": predict._HOURLY_BASE,
        "weekendFactor": predict._WEEKEND_FACTOR,
        "lines": [[hat, gi] for hat, gi in demo._DEMO_LINES],
        "tripSeconds": demo._TRIP_SECONDS,
        "districtBoxes": DISTRICT_BOXES,
        "districtCenters": _CENTER_POINTS,
    }


async def export(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    _write(out, "demo.json", demo_config())

    await metro.refresh_metro_from_osm()  # başarısızsa get_* statik yedeği döner
    _write(out, "metro-routes.json", metro.get_metro_routes())
    _write(out, "metro-stations.json", metro.get_metro_stations())

    for i, key in enumerate(opendata.LAYERS):
        if i:
            await asyncio.sleep(10)  # genel Overpass sunucuları eşzamanlı sorguyu sevmez
        try:
            layer = await opendata.refresh_layer(key)
        except Exception as e:  # tek katman yayını durdurmasın
            print(f"{key}: {e}", file=sys.stderr)
            layer = opendata.get_layer(key)
        _write(out, f"opendata-{key}.json", layer)
        print(f"{key}: {len(layer['features'])} öğe")

    print(f"metro: {metro.get_metro_routes().get('source')}, {len(metro.get_metro_routes()['features'])} hat")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    asyncio.run(export(Path(sys.argv[1])))
