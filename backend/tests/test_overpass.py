"""Overpass disk önbelleği: yeniden başlayınca katmanlar beklemeden dolsun."""
import os
import time

import pytest

from services import overpass


class _Resp:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._payload


@pytest.fixture
def net(monkeypatch, tmp_path):
    """Ağ çağrılarını sayan sahte istemci; önbellek geçici klasörde."""
    monkeypatch.setattr(overpass, "CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(overpass.asyncio, "sleep", _no_sleep)
    state = {"calls": 0, "fail": False, "payload": {"elements": [{"id": 1}]}}

    async def post(self, url, data):
        state["calls"] += 1
        if state["fail"]:
            raise RuntimeError("504")
        return _Resp(state["payload"])

    monkeypatch.setattr(overpass.httpx.AsyncClient, "post", post)
    return state


async def _no_sleep(_):
    return None


@pytest.mark.asyncio
async def test_fresh_disk_copy_skips_the_network(net):
    assert await overpass.overpass_query("q1") == {"elements": [{"id": 1}]}
    assert net["calls"] == 1
    net["payload"] = {"elements": [{"id": 2}]}
    # Sunucu yeniden başladı gibi: aynı sorgu diskten gelir
    assert await overpass.overpass_query("q1") == {"elements": [{"id": 1}]}
    assert net["calls"] == 1


@pytest.mark.asyncio
async def test_old_disk_copy_is_refreshed(net, tmp_path):
    await overpass.overpass_query("q1")
    old = time.time() - overpass.CACHE_MAX_AGE - 10
    for f in tmp_path.iterdir():
        os.utime(f, (old, old))
    net["payload"] = {"elements": [{"id": 2}]}
    assert await overpass.overpass_query("q1") == {"elements": [{"id": 2}]}
    assert net["calls"] == 2


@pytest.mark.asyncio
async def test_old_copy_is_used_when_every_server_fails(net, tmp_path):
    await overpass.overpass_query("q1")
    old = time.time() - overpass.CACHE_MAX_AGE - 10
    for f in tmp_path.iterdir():
        os.utime(f, (old, old))
    net["fail"] = True
    assert await overpass.overpass_query("q1") == {"elements": [{"id": 1}]}


@pytest.mark.asyncio
async def test_no_copy_and_no_server_still_raises(net):
    net["fail"] = True
    with pytest.raises(RuntimeError):
        await overpass.overpass_query("never-seen")


@pytest.mark.asyncio
async def test_different_queries_are_kept_apart(net):
    await overpass.overpass_query("q1")
    net["payload"] = {"elements": [{"id": 2}]}
    assert await overpass.overpass_query("q2") == {"elements": [{"id": 2}]}
    assert net["calls"] == 2
