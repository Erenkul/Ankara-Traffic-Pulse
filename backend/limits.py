"""İstek sınırı ve WebSocket bağlantı sınırı.

API herkese açık: sınır olmadan tek bir istemci TomTom kotasını ya da sunucuyu tüketebilir.
Ek paket yok; tek süreçli bir sunucu için bellekte kayan pencere yeterli.
"""
from __future__ import annotations

import math
import time
from collections import defaultdict, deque

from fastapi import Request, WebSocket
from fastapi.responses import JSONResponse

from settings import _int_env, TRUST_PROXY

RATE_LIMIT_PER_MINUTE = _int_env("RATE_LIMIT_PER_MINUTE", 120)  # IP başına, /api/ altında
# Haritayı kaydırmak bir anda onlarca karo ister; karoların kendi, daha geniş bütçesi var
TILE_LIMIT_PER_MINUTE = _int_env("TILE_LIMIT_PER_MINUTE", 600)
_TILE_PREFIX = "/api/v1/tiles/"
WS_MAX_CLIENTS = _int_env("WS_MAX_CLIENTS", 200)                # aynı anda toplam
WS_MAX_PER_IP = _int_env("WS_MAX_PER_IP", 5)                    # aynı adresten
_WINDOW = 60.0
_PRUNE_EVERY = 1000  # bu kadar istekte bir boşalmış adresler silinir

_hits: dict[tuple[str, str], deque] = defaultdict(deque)
_ws_counts: dict[str, int] = defaultdict(int)
_since_prune = 0


def reset() -> None:
    global _since_prune
    _hits.clear()
    _ws_counts.clear()
    _since_prune = 0


def client_ip(headers, peer: str | None) -> str:
    """İstemci adresi. Proxy (Railway) gerçek adresi X-Forwarded-For'un sonuna ekler;
    baştaki değerleri istemci kendisi yazabildiği için yalnız en sağdaki sayılır."""
    if TRUST_PROXY:
        forwarded = headers.get("x-forwarded-for")
        if forwarded:
            last = forwarded.split(",")[-1].strip()
            if last:
                return last
    return peer or "unknown"


def _prune(now: float) -> None:
    for k in [k for k, q in _hits.items() if not q or now - q[-1] > _WINDOW]:
        del _hits[k]


def check_rate(ip: str, bucket: str = "api") -> int:
    """İzin varsa 0, yoksa kaç saniye sonra yeniden denenebileceği."""
    global _since_prune
    limit = TILE_LIMIT_PER_MINUTE if bucket == "tiles" else RATE_LIMIT_PER_MINUTE
    now = time.monotonic()
    q = _hits[(bucket, ip)]
    while q and now - q[0] >= _WINDOW:
        q.popleft()
    if len(q) >= limit:
        return max(1, math.ceil(_WINDOW - (now - q[0])))
    q.append(now)
    _since_prune += 1
    if _since_prune >= _PRUNE_EVERY:
        _since_prune = 0
        _prune(now)
    return 0


async def rate_limit_middleware(request: Request, call_next):
    if request.url.path.startswith("/api/") and request.method != "OPTIONS":
        ip = client_ip(request.headers, request.client.host if request.client else None)
        wait = check_rate(ip, "tiles" if request.url.path.startswith(_TILE_PREFIX) else "api")
        if wait:
            return JSONResponse(
                {"detail": "Çok fazla istek, biraz sonra yeniden deneyin."},
                status_code=429,
                headers={"Retry-After": str(wait)},
            )
    return await call_next(request)


def ws_admit(websocket: WebSocket) -> str | None:
    """Bağlantıya yer varsa adresini sayar ve döner; yoksa None."""
    ip = client_ip(websocket.headers, websocket.client.host if websocket.client else None)
    if sum(_ws_counts.values()) >= WS_MAX_CLIENTS or _ws_counts[ip] >= WS_MAX_PER_IP:
        return None
    _ws_counts[ip] += 1
    return ip


def ws_release(ip: str) -> None:
    _ws_counts[ip] -= 1
    if _ws_counts[ip] <= 0:
        del _ws_counts[ip]
