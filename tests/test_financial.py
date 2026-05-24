"""/api/financial/* 路由测试。"""

import pytest
from fastapi.testclient import TestClient

from qmt_bridge.server.app import create_app
from qmt_bridge.server.config import Settings, reset_settings


@pytest.fixture
def client():
    reset_settings(Settings())
    yield TestClient(create_app())
    reset_settings(None)


def test_data(client):
    r = client.get(
        "/api/financial/data",
        params={"stocks": "000001.SZ", "tables": "Balance"},
    )
    assert r.status_code == 200
    body = r.json()
    assert "000001.SZ" in body["data"]
    assert "Balance" in body["data"]["000001.SZ"]


def test_data_ori(client):
    r = client.get(
        "/api/financial/data_ori",
        params={"stocks": "000001.SZ", "tables": "Balance"},
    )
    assert r.status_code == 200
    assert "000001.SZ" in r.json()["data"]
