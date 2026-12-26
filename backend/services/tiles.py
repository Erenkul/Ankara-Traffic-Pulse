"""TomTom trafik akış karoları (raster), sunucu üzerinden.

32 noktalık ölçüm şehrin küçük bir kısmını gösterir; akış karoları bütün yolları renkli
çizgi olarak verir. Karolar tarayıcıdan doğrudan istenseydi TomTom anahtarı herkese
görünürdü, bu yüzden istek buradan geçer. Kota korunur:
  * yalnız Ankara kutusu ve 10–16 yakınlaştırma (başka şehir için anahtar harcanmaz),
  * her karo 5 dk bellekte (aynı karoyu isteyen herkese tek TomTom isteği),
  * günlük üst sınır. TomTom'un ücretsiz karo hakkı belgelerinde günde 50.000 ya da ayda
    200.000 diye geçiyor; 5.000/gün ikisinin de altında kalır.
"""
from __future__ import annotations

import logging
import math
import os
import time
from collections import OrderedDict
from datetime import datetime, timezone

import httpx

from services.overpass import ANKARA_BBOX
from settings import _int_env

logger = logging.getLogger(__name__)

MIN_ZOOM, MAX_ZOOM = 10, 16
DAILY_CAP = _int_env("FLOW_TILES_DAILY_CAP", 5000)
_TTL = 300
_MAX_TILES = 2000  # ~2000 × 20 KB ≈ 40 MB bellek
_URL = "https://api.tomtom.com/traffic/map/4/tile/flow/relative0-dark/{z}/{x}/{y}.png"

_cache: OrderedDict[tuple[int, int, int], tuple[float, bytes]] = OrderedDict()
_day = {"date": None, "count": 0}

_south, _west, _north, _east = (float(v) for v in ANKARA_BBOX.split(","))


def reset() -> None:
    _cache.clear()
    _day.update(date=None, count=0)


def _tile_x(lon: float, z: int) -> int:
    return int((lon + 180) / 360 * 2 ** z)


def _tile_y(lat: float, z: int) -> int:
    r = math.radians(lat)
    return int((1 - math.asinh(math.tan(r)) / math.pi) / 2 * 2 ** z)


def in_ankara(z: int, x: int, y: int) -> bool:
    if not MIN_ZOOM <= z <= MAX_ZOOM:
        return False
    return (_tile_x(_west, z) <= x <= _tile_x(_east, z)
            and _tile_y(_north, z) <= y <= _tile_y(_south, z))


def _budget_left() -> bool:
    today = datetime.now(timezone.utc).date()
    if _day["date"] != today:
        _day.update(date=today, count=0)
    return _day["count"] < DAILY_CAP


def available() -> bool:
    """Arayüz düğmeyi göstersin mi: anahtar var ve bugünkü hak bitmedi."""
    return bool(os.getenv("TOMTOM_API_KEY")) and _budget_left()


async def get_flow_tile(z: int, x: int, y: int) -> bytes | None:
    """Karo PNG'si; yoksa (anahtar yok, hak bitti, TomTom hata verdi) None."""
    key = (z, x, y)
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < _TTL:
        _cache.move_to_end(key)
        return hit[1]

    api_key = os.getenv("TOMTOM_API_KEY")
    if not api_key or not _budget_left():
        return hit[1] if hit else None  # eski karo boş karodan iyidir

    _day["count"] += 1
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.get(_URL.format(z=z, x=x, y=y), params={"key": api_key, "tileSize": 256})
            r.raise_for_status()
            png = r.content
    except Exception as e:
        logger.debug(f"Akış karosu alınamadı {key}: {e}")
        return hit[1] if hit else None

    _cache[key] = (time.monotonic(), png)
    _cache.move_to_end(key)
    while len(_cache) > _MAX_TILES:
        _cache.popitem(last=False)
    return png
