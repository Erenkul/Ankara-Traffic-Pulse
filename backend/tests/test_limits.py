"""İstek sınırı ve WebSocket bağlantı sınırı testleri."""
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import limits
from main import app
from ws_manager import manager


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    limits.reset()
    monkeypatch.setattr(limits, "RATE_LIMIT_PER_MINUTE", 3)
    yield
    limits.reset()


def test_too_many_requests_get_429_with_retry_after():
    client = TestClient(app)
    for _ in range(3):
        assert client.get("/api/v1/buses/live").status_code == 200
    r = client.get("/api/v1/buses/live")
    assert r.status_code == 429
    assert int(r.headers["retry-after"]) >= 1


def test_each_client_has_its_own_budget():
    client = TestClient(app)
    for _ in range(3):
        client.get("/api/v1/buses/live", headers={"X-Forwarded-For": "10.0.0.1"})
    assert client.get("/api/v1/buses/live", headers={"X-Forwarded-For": "10.0.0.1"}).status_code == 429
    assert client.get("/api/v1/buses/live", headers={"X-Forwarded-For": "10.0.0.2"}).status_code == 200


def test_rightmost_forwarded_address_counts():
    """Proxy gerçek adresi sona ekler; istemcinin yazdığı baştaki adres sınırı atlatamaz."""
    client = TestClient(app)
    for i in range(3):
        client.get("/api/v1/buses/live", headers={"X-Forwarded-For": f"1.1.1.{i}, 10.0.0.9"})
    r = client.get("/api/v1/buses/live", headers={"X-Forwarded-For": "1.1.1.99, 10.0.0.9"})
    assert r.status_code == 429


def test_budget_comes_back_after_a_minute(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(limits.time, "monotonic", lambda: now[0])
    client = TestClient(app)
    for _ in range(3):
        client.get("/api/v1/buses/live")
    assert client.get("/api/v1/buses/live").status_code == 429
    now[0] += 61
    assert client.get("/api/v1/buses/live").status_code == 200


def test_websocket_limit_per_address(monkeypatch):
    monkeypatch.setattr(limits, "WS_MAX_PER_IP", 1)
    client = TestClient(app)
    with client.websocket_connect("/ws/traffic") as first:
        assert first.receive_json()["type"] == "snapshot"
        with pytest.raises(WebSocketDisconnect) as refused:
            with client.websocket_connect("/ws/traffic") as second:
                second.receive_json()
        assert refused.value.code == 1013
    assert manager.active == []


def test_websocket_total_limit(monkeypatch):
    monkeypatch.setattr(limits, "WS_MAX_CLIENTS", 1)
    client = TestClient(app)
    with client.websocket_connect("/ws/traffic", headers={"X-Forwarded-For": "10.0.0.1"}) as first:
        first.receive_json()
        with pytest.raises(WebSocketDisconnect) as refused:
            with client.websocket_connect("/ws/traffic", headers={"X-Forwarded-For": "10.0.0.2"}) as second:
                second.receive_json()
        assert refused.value.code == 1013
