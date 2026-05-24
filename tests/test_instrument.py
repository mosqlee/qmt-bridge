"""/api/instrument/* 路由测试。"""

import pytest
from fastapi.testclient import TestClient

from qmt_bridge.server.app import create_app
from qmt_bridge.server.config import Settings, reset_settings


@pytest.fixture
def client():
    reset_settings(Settings())
    yield TestClient(create_app())
    reset_settings(None)


def test_detail_list(client):
    r = client.get("/api/instrument/detail_list", params={"stocks": "000001.SZ,600000.SH"})
    assert r.status_code == 200
    body = r.json()
    assert "000001.SZ" in body["data"]
    assert body["data"]["000001.SZ"]["InstrumentName"].startswith("Mock-")


def test_type(client):
    r = client.get("/api/instrument/type", params={"stock": "000001.SZ"})
    assert r.status_code == 200
    assert r.json()["stock"] == "000001.SZ"


def test_ipo_info(client):
    r = client.get("/api/instrument/ipo_info")
    assert r.status_code == 200
    assert isinstance(r.json()["data"], list)


def test_index_weight(client):
    r = client.get("/api/instrument/index_weight", params={"index_code": "000300.SH"})
    assert r.status_code == 200
    assert r.json()["index_code"] == "000300.SH"


def test_his_st_data(client):
    r = client.get("/api/instrument/his_st_data", params={"stock": "000001.SZ"})
    assert r.status_code == 200
