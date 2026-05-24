"""/api/sector/* 路由测试。"""

import pytest
from fastapi.testclient import TestClient

from qmt_bridge.server.app import create_app
from qmt_bridge.server.config import Settings, reset_settings


@pytest.fixture
def client():
    reset_settings(Settings())
    yield TestClient(create_app())
    reset_settings(None)


def test_list(client):
    r = client.get("/api/sector/list")
    assert r.status_code == 200
    sectors = r.json()["sectors"]
    assert isinstance(sectors, list) and "沪深A股" in sectors


def test_stocks(client):
    r = client.get("/api/sector/stocks", params={"sector": "沪深A股"})
    assert r.status_code == 200
    body = r.json()
    assert body["sector"] == "沪深A股"
    assert body["count"] == len(body["stocks"])


def test_info(client):
    r = client.get("/api/sector/info", params={"sector": "沪深A股"})
    assert r.status_code == 200
    assert "data" in r.json()


def test_create_folder(client, mock_xtdata):
    r = client.post("/api/sector/create_folder", json={"folder_name": "MyFolder"})
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert ("create_folder", "MyFolder") in mock_xtdata.calls["sector_write"]


def test_create(client, mock_xtdata):
    r = client.post(
        "/api/sector/create",
        json={"sector_name": "我的板块", "parent_node": "MyFolder"},
    )
    assert r.status_code == 200
    assert any(c[0] == "create" for c in mock_xtdata.calls["sector_write"])


def test_add_stocks(client, mock_xtdata):
    r = client.post(
        "/api/sector/add_stocks",
        json={"sector_name": "我的板块", "stocks": ["000001.SZ"]},
    )
    assert r.status_code == 200
    assert any(c[0] == "add" for c in mock_xtdata.calls["sector_write"])


def test_remove_stocks(client, mock_xtdata):
    r = client.post(
        "/api/sector/remove_stocks",
        json={"sector_name": "我的板块", "stocks": ["000001.SZ"]},
    )
    assert r.status_code == 200
    assert any(c[0] == "remove_stocks" for c in mock_xtdata.calls["sector_write"])


def test_remove(client, mock_xtdata):
    r = client.delete("/api/sector/remove", params={"sector_name": "我的板块"})
    assert r.status_code == 200
    assert any(c[0] == "remove_sector" for c in mock_xtdata.calls["sector_write"])


def test_reset(client, mock_xtdata):
    r = client.post(
        "/api/sector/reset",
        json={"sector_name": "我的板块", "stocks": ["000001.SZ"]},
    )
    assert r.status_code == 200
    assert any(c[0] == "reset" for c in mock_xtdata.calls["sector_write"])
