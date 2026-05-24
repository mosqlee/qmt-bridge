"""/api/calendar/* 路由测试。"""

import pytest
from fastapi.testclient import TestClient

from qmt_bridge.server.app import create_app
from qmt_bridge.server.config import Settings, reset_settings


@pytest.fixture
def client():
    reset_settings(Settings())
    yield TestClient(create_app())
    reset_settings(None)


def test_trading_dates(client):
    r = client.get("/api/calendar/trading_dates", params={"market": "SH"})
    assert r.status_code == 200
    body = r.json()
    assert body["market"] == "SH"
    assert isinstance(body["dates"], list)


def test_holidays(client):
    r = client.get("/api/calendar/holidays")
    assert r.status_code == 200
    assert isinstance(r.json()["holidays"], list)


def test_trading_calendar(client):
    r = client.get("/api/calendar/trading_calendar", params={"market": "SH"})
    assert r.status_code == 200
    assert r.json()["market"] == "SH"


def test_trading_period(client):
    r = client.get("/api/calendar/trading_period", params={"stock": "000001.SZ"})
    assert r.status_code == 200


def test_is_trading_date(client):
    r = client.get("/api/calendar/is_trading_date", params={"market": "SH", "date": "20260101"})
    assert r.status_code == 200
    assert isinstance(r.json()["is_trading"], bool)


def test_prev_trading_date(client):
    r = client.get("/api/calendar/prev_trading_date", params={"market": "SH"})
    assert r.status_code == 200


def test_next_trading_date(client):
    r = client.get("/api/calendar/next_trading_date", params={"market": "SH"})
    assert r.status_code == 200


def test_trading_dates_count(client):
    r = client.get("/api/calendar/trading_dates_count", params={"market": "SH"})
    assert r.status_code == 200
    assert isinstance(r.json()["count"], int)
