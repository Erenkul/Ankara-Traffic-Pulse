"""OpenStreetMap Overpass API istemcisi — birden fazla sunucuyu sırayla dener.

Başarılı yanıtlar diske yazılır: sunucu yeniden başlayınca metro ve açık veri katmanları
genel Overpass sunucularını beklemeden dolar, onlara da gereksiz yük binmez. Hiçbir sunucu
yanıt vermezse eski kopya, boş katmandan iyidir.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import time

import httpx

logger = logging.getLogger(__name__)

_DEFAULT_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]

# Ankara kent merkezi ve çevresi: güney, batı, kuzey, doğu
ANKARA_BBOX = "39.75,32.50,40.10,33.05"

# Railway'de kalıcı olması için bu klasöre bir Volume bağlanabilir (README)
CACHE_DIR = os.getenv(
    "OVERPASS_CACHE_DIR",
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "cache"),
)
# OSM'deki raylar, otoparklar, bisiklet yolları günler içinde değişir; 12 saat yeterince taze
CACHE_MAX_AGE = 12 * 3600


def endpoints() -> list[str]:
    env = os.getenv("OVERPASS_URLS")
    return [u.strip() for u in env.split(",") if u.strip()] if env else _DEFAULT_ENDPOINTS


def _cache_path(query: str) -> str:
    return os.path.join(CACHE_DIR, f"overpass-{hashlib.sha256(query.encode()).hexdigest()[:20]}.json")


def _read_cache(query: str, max_age: float | None) -> dict | None:
    path = _cache_path(query)
    try:
        if max_age is not None and time.time() - os.path.getmtime(path) > max_age:
            return None
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _write_cache(query: str, data: dict) -> None:
    path = _cache_path(query)
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        tmp = f"{path}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, path)  # yarım yazılmış dosya okunmasın
    except OSError as e:
        logger.debug(f"Overpass önbelleği yazılamadı: {e}")


async def overpass_query(query: str, timeout: float = 120, attempts: int = 2) -> dict:
    """Sorguyu sunuculara sırayla gönderir; ilk başarılı JSON yanıtını döner.

    Diskte taze bir kopya varsa ağa hiç çıkmaz. Genel Overpass sunucuları yoğunken
    429/504 döndürebilir; her sunucu kısa bir beklemeyle `attempts` kez denenir.
    """
    cached = _read_cache(query, CACHE_MAX_AGE)
    if cached is not None:
        return cached

    last_error: Exception | None = None
    async with httpx.AsyncClient(timeout=timeout) as client:
        for url in endpoints():
            for attempt in range(attempts):
                try:
                    r = await client.post(url, data={"data": query})
                    r.raise_for_status()
                    data = r.json()
                    _write_cache(query, data)
                    return data
                except Exception as e:  # tekrar dene ya da sonraki sunucu
                    last_error = e
                    logger.debug(f"Overpass {url} başarısız ({attempt + 1}): {e}")
                    await asyncio.sleep(3 * (attempt + 1))

    stale = _read_cache(query, None)
    if stale is not None:
        logger.warning(f"Overpass yanıt vermedi, diskteki eski kopya kullanılıyor: {last_error}")
        return stale
    raise RuntimeError(f"Hiçbir Overpass sunucusu yanıt vermedi: {last_error}")
