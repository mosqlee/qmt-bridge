"""/api/meta/* 除 health/restart 之外的端点测试。"""

import pytest
from fastapi.testclient import TestClient

from qmt_bridge.server.app import create_app
from qmt_bridge.server.config import Settings, reset_settings


@pytest.fixture
def client():
    reset_settings(Settings())
    yield TestClient(create_app())
    reset_settings(None)


def test_markets(client):
    r = client.get("/api/meta/markets")
    assert r.status_code == 200
    assert "SH" in r.json()["markets"]


def test_period_list(client):
    r = client.get("/api/meta/period_list")
    assert r.status_code == 200
    assert "1d" in r.json()["periods"]


def test_stock_list(client):
    r = client.get("/api/meta/stock_list", params={"category": "沪深A股"})
    assert r.status_code == 200
    body = r.json()
    assert body["category"] == "沪深A股"
    assert body["count"] > 0


def test_last_trade_date(client):
    r = client.get("/api/meta/last_trade_date", params={"market": "SH"})
    assert r.status_code == 200
    assert r.json()["market"] == "SH"


def test_version(client):
    r = client.get("/api/meta/version")
    assert r.status_code == 200
    assert "version" in r.json()


def test_xtdata_version(client):
    r = client.get("/api/meta/xtdata_version")
    assert r.status_code == 200


def test_connection_status(client):
    r = client.get("/api/meta/connection_status")
    assert r.status_code == 200
    assert r.json()["connected"] is True


def test_quote_server_status(client):
    r = client.get("/api/meta/quote_server_status")
    assert r.status_code == 200
