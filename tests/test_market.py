"""/api/market/* 路由测试。"""

import pytest
from fastapi.testclient import TestClient

from qmt_bridge.server.app import create_app
from qmt_bridge.server.config import Settings, reset_settings


@pytest.fixture
def client():
    reset_settings(Settings())
    yield TestClient(create_app())
    reset_settings(None)


def test_full_tick(client):
    r = client.get("/api/market/full_tick", params={"stocks": "000001.SH,000001.SZ"})
    assert r.status_code == 200
    body = r.json()
    assert "data" in body
    assert "000001.SH" in body["data"]


def test_indices(client):
    r = client.get("/api/market/indices")
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body["indices"], list) and len(body["indices"]) >= 7
    assert "data" in body


def test_market_data_ex(client):
    r = client.get("/api/market/market_data_ex", params={"stocks": "000001.SZ", "period": "1d"})
    assert r.status_code == 200
    body = r.json()
    assert "000001.SZ" in body["data"]
    assert isinstance(body["data"]["000001.SZ"], list)


def test_local_data(client):
    r = client.get("/api/market/local_data", params={"stocks": "000001.SZ"})
    assert r.status_code == 200
    assert "000001.SZ" in r.json()["data"]


def test_divid_factors(client):
    r = client.get("/api/market/divid_factors", params={"stock": "000001.SZ"})
    assert r.status_code == 200
    assert r.json()["stock"] == "000001.SZ"


def test_market_data(client):
    r = client.get(
        "/api/market/market_data",
        params={"stocks": "000001.SZ,600000.SH", "fields": "open,close"},
    )
    assert r.status_code == 200
    assert "000001.SZ" in r.json()["data"]


def test_market_data3(client):
    r = client.get("/api/market/market_data3", params={"stocks": "000001.SZ"})
    assert r.status_code == 200
    assert "000001.SZ" in r.json()["data"]


def test_full_kline(client):
    r = client.get("/api/market/full_kline", params={"stock": "000001.SZ"})
    assert r.status_code == 200
    assert r.json()["stock"] == "000001.SZ"


def test_fullspeed_orderbook(client):
    r = client.get("/api/market/fullspeed_orderbook", params={"stock": "000001.SZ"})
    assert r.status_code == 200


def test_transactioncount(client):
    r = client.get("/api/market/transactioncount", params={"stock": "000001.SZ"})
    assert r.status_code == 200
